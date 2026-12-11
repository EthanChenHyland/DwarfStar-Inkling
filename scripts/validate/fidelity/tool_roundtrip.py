"""Live tool-call round trips against Inkling's Splash (127.0.0.1:8230), before any agent (ported from DwarfStar Q4):
declaration → call → parsed name and exact JSON arguments → tool result → continuation. Greedy; harmless test tools only
(no filesystem, no shell). Also: two sequential calls, multi-turn history with replayed reasoning, and a malformed call in
the history.

    python3 -B scripts/validate/fidelity/tool_roundtrip.py OUT.json
"""
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import target  # noqa: E402

BASE, MODEL = target.BASE, target.SERVED
GET = {"type": "function", "function": {"name": "get_test_value", "description": "Return the test value stored under a name.",
                                        "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}}
NOTE = {"type": "function", "function": {"name": "write_note", "description": "Store a note with a title and exact text.",
                                         "parameters": {"type": "object", "properties": {"title": {"type": "string"}, "text": {"type": "string"}},
                                                        "required": ["title", "text"]}}}
VALUES = {"alpha": "42", "beta gamma": "7", "beta": "7"}
STRESS = 'He said "hi" & <b>bold</b> {"a": [1, 2], "b": "x:y"} \\path\\to\\file and  two  spaces'
LEAKS = ("<|message_model|>", "<|content_thinking|>", "<|content_text|>", "<|end_message|>", "<|content_invoke_tool_json|>",
         "<|content_model_end_sampling|>", "<|message_user|>", "<|message_tool|>", "<|message_system|>")


def post(body, timeout=600):
    started = time.monotonic()
    request = urllib.request.Request(BASE + "/v1/chat/completions", data=json.dumps({"model": MODEL, "temperature": 0, **body}).encode(),
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            value = json.load(response)
    except urllib.error.HTTPError as error:
        return {"_http_error": error.code, "_body": error.read().decode(errors="replace")[:2000], "_seconds": round(time.monotonic() - started, 3)}
    value["_seconds"] = round(time.monotonic() - started, 3)
    return value


def leaks(text):
    return [tag for tag in LEAKS if tag in (text or "")]


def tool_result(call):
    arguments = json.loads(call["function"]["arguments"])
    return VALUES.get(arguments.get("name"), "unknown") if call["function"]["name"] == "get_test_value" else "stored"


def converse(name, messages, tools, effort="low", tool_choice=None, expect=None, rounds=4):
    """Run the conversation until the model answers without a tool call; return every call and the final answer."""
    record = {"name": name, "effort": effort, "calls": [], "leaks": [], "finish_reasons": []}
    history = list(messages)
    for step in range(rounds):
        body = {"messages": history, "tools": tools, "reasoning_effort": effort, "max_tokens": 2048}
        if tool_choice is not None and step == 0:
            body["tool_choice"] = tool_choice
        reply = post(body)
        if "_http_error" in reply:
            record["error"] = reply
            record["ok"] = False
            return record
        choice = reply["choices"][0]
        message = choice["message"]
        record["finish_reasons"].append(choice["finish_reason"])
        record["leaks"] += leaks(message.get("content")) + leaks(message.get("reasoning_content"))
        calls = message.get("tool_calls") or []
        if not calls:
            record["final"] = message.get("content")
            record["final_reasoning_chars"] = len(message.get("reasoning_content") or "")
            break
        for call in calls:
            try:
                arguments = json.loads(call["function"]["arguments"])
            except ValueError as error:
                record["calls"].append({"name": call["function"]["name"], "raw": call["function"]["arguments"], "json_error": str(error)})
                record["ok"] = False
                return record
            record["calls"].append({"name": call["function"]["name"], "arguments": arguments, "raw": call["function"]["arguments"],
                                    "id": call.get("id")})
            record["leaks"] += leaks(json.dumps(arguments))
        history.append({"role": "assistant", "content": message.get("content") or "", "tool_calls": calls,
                        **({"reasoning_content": message["reasoning_content"]} if message.get("reasoning_content") else {})})
        for call in calls:
            history.append({"role": "tool", "tool_call_id": call.get("id"), "content": tool_result(call)})
    record["expect"] = expect(record) if expect else True
    record["ok"] = bool(record.get("final") is not None and not record["leaks"] and record["expect"])
    return record


def main(out):
    ask = [{"role": "user", "content": "What is the test value named alpha? Use the tool, then answer with just the value."}]
    first_args = lambda want: (lambda r: bool(r["calls"]) and r["calls"][0]["arguments"] == want)  # noqa: E731
    results = [
        converse("auto_single_call", ask, [GET], expect=lambda r: first_args({"name": "alpha"})(r) and "42" in (r.get("final") or "")),
        converse("required", [{"role": "user", "content": "Look up the test value named beta gamma, then tell me what it is."}], [GET],
                 tool_choice="required", expect=lambda r: first_args({"name": "beta gamma"})(r) and "7" in (r.get("final") or "")),
        converse("named", [{"role": "user", "content": "Look up the test value named alpha, then reply with it."}], [GET, NOTE],
                 tool_choice={"type": "function", "function": {"name": "get_test_value"}}, expect=first_args({"name": "alpha"})),
        converse("exact_arguments", [{"role": "user", "content": "Call write_note once with title `stress` and text exactly (copy every "
                 "character, including quotes, backslashes and spacing): " + STRESS + "\nThen say done."}], [NOTE],
                 expect=lambda r: bool(r["calls"]) and r["calls"][0]["arguments"] == {"title": "stress", "text": STRESS}),
        converse("sequential_calls", [{"role": "user", "content": "Look up the test values named alpha and beta, one tool call at a "
                 "time, then reply with their sum as a number."}], [GET],
                 expect=lambda r: {c["arguments"].get("name") for c in r["calls"]} >= {"alpha", "beta"} and "49" in (r.get("final") or "")),
        converse("history_with_reasoning", [
            {"role": "system", "content": "You are a terse assistant."},
            {"role": "user", "content": "Remember the code word: pelican."},
            {"role": "assistant", "content": "Noted.", "reasoning_content": "The user wants me to remember pelican."},
            {"role": "user", "content": "What was the code word? One word."}], [GET],
            expect=lambda r: "pelican" in (r.get("final") or "").lower() and not r["calls"]),
        converse("tool_result_follow_up", ask + [
            {"role": "assistant", "content": "", "tool_calls": [{"id": "call_a", "type": "function",
                                                                "function": {"name": "get_test_value", "arguments": "{\"name\": \"alpha\"}"}}]},
            {"role": "tool", "tool_call_id": "call_a", "content": "42"},
            {"role": "assistant", "content": "42"},
            {"role": "user", "content": "Now double it. Reply with just the number."}], [GET],
            expect=lambda r: "84" in (r.get("final") or "")),
    ]
    # A malformed call in the history (arguments that are not JSON): Splash must refuse it cleanly, never render it.
    malformed = post({"messages": ask + [{"role": "assistant", "content": "", "tool_calls": [{"id": "bad", "type": "function",
                      "function": {"name": "get_test_value", "arguments": "{\"name\": \"alpha\""}}]},
                      {"role": "tool", "tool_call_id": "bad", "content": "error: invalid arguments"}], "tools": [GET], "max_tokens": 256})
    malformed_record = {"name": "malformed_history", "http_error": malformed.get("_http_error"), "body": malformed.get("_body"),
                        "answered": "choices" in malformed}
    status = json.load(urllib.request.urlopen(BASE + "/status", timeout=10))
    report = {"results": results, "malformed_history": malformed_record, "rejected_tool_calls": status.get("tool_calls"),
              "all_ok": all(r["ok"] for r in results)}
    with open(out, "w") as stream:
        json.dump(report, stream, indent=1, ensure_ascii=False)
    for r in results:
        print(json.dumps({"name": r["name"], "ok": r["ok"], "calls": [(c["name"], c.get("arguments")) for c in r["calls"]],
                          "final": (r.get("final") or "")[:80], "leaks": r["leaks"]}, ensure_ascii=False))
    print("malformed:", json.dumps(malformed_record)[:400])
    print("splash tool_calls:", json.dumps(report["rejected_tool_calls"]), "all_ok:", report["all_ok"])
    return 0 if report["all_ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
