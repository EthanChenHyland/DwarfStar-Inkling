"""Model-free tool-call round trip through Splash 1.7.7-m1's own Inkling 2 code (ported from DwarfStar Q4's check).

Each call is rendered by Splash's generation path (Inkling 2's chat template, as a prior assistant turn); the call text
the template wrote (<|message_model|>NAME<|content_invoke_tool_json|>{"name":...,"args":{...}}<|end_message|>) is cut out
and Splash's StreamingToolCallProjector, the parser every response goes through, reads it back, whole and streamed a
few characters at a time. The arguments must come back identical. Run with Inkling's own runtime Python:

  <assets>/Runtimes/splash-m1-1.7.7-m1/python/bin/python3 -I -B splash_tool_parse.py RUNTIME PREPARED_MODEL_DIR OUT.json
"""
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

runtime, prepared, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
sys.path.insert(0, str(runtime))
from transformers import AutoTokenizer  # noqa: E402

from install import families  # noqa: E402
from server.chat_templates import ChatTemplates  # noqa: E402
from server.frontend import Frontend  # noqa: E402
from server.output import StreamingToolCallProjector  # noqa: E402

STRESS = 'He said "hi" & <b>bold</b> {"a": [1, 2], "b": "x:y"} \\path\\to\\file and  two  spaces\ttab'
CALLS = {
    "simple": ("get_test_value", {"name": "alpha"}),
    "space_in_value": ("get_test_value", {"name": "beta gamma"}),
    "argument_stress": ("write_note", {"title": "stress", "text": STRESS}),
    "multiline_code": ("write_note", {"title": "code", "text": "def f(x):\n    return {'k': [x, \"y\"]}\n"}),
    "unicode": ("write_note", {"title": "ünï", "text": "naïve café — 東京 🙂"}),
    "nested_json": ("configure", {"options": {"depth": 3, "flags": [True, False, None], "ratio": 0.25, "empty": {}}}),
    "empty_args": ("ping", {}),
}
# Text that spells one of Inkling 2's special tokens inside an argument: reported, not required (the tokenizer turns it
# into the token itself, so the model cannot write it as text either).
EDGE = {"special_token_text": ("write_note", {"title": "edge", "text": "a literal <|end_message|> inside"})}
GET = {"type": "function", "function": {"name": "get_test_value", "description": "Return the test value stored under a name.",
                                        "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}}
NOTE = {"type": "function", "function": {"name": "write_note", "description": "Store a note with a title and exact text.",
                                         "parameters": {"type": "object", "properties": {"title": {"type": "string"}, "text": {"type": "string"}},
                                                        "required": ["title", "text"]}}}
CONFIGURE = {"type": "function", "function": {"name": "configure", "description": "Apply options.",
                                              "parameters": {"type": "object", "properties": {"options": {"type": "object"}}, "required": ["options"]}}}
PING = {"type": "function", "function": {"name": "ping", "description": "No arguments.", "parameters": {"type": "object", "properties": {}}}}
tools = [GET, NOTE, CONFIGURE, PING]

family = families.named("Inkling-2-Mini")
tokenizer = AutoTokenizer.from_pretrained(prepared / "tokenizer", local_files_only=True, trust_remote_code=False)
templates = ChatTemplates(tokenizer, opens_own_message=family.chat_format.opens_own_message)
backend = SimpleNamespace(runtime=SimpleNamespace(capabilities=SimpleNamespace(max_concurrent_requests=1, vision=False, max_context_tokens=131072)))
frontend = Frontend(tokenizer, backend, "thinkingmachines/Inkling-2-Mini", 600, constraint_factory=None, chat_templates=templates,
                    chat_format=family.chat_format, thinking_codec=None, response_store=None, served_model_names=("inkling-2-mini",))
syntax = family.chat_format.call_syntax


def parse(policy, text, step=None):
    projector = StreamingToolCallProjector(policy, "test", False, syntax, family.chat_format.think_close, streaming=step is not None)
    for start in range(0, len(text), step or len(text)):
        projector.put(text[start:start + (step or len(text))])
    content, calls, _ = projector.finish(False)
    return content, calls, list(projector.rejections)


def case(function, arguments):
    body = {"model": "inkling-2-mini", "tools": tools, "reasoning_effort": "low", "messages": [
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "call_1", "type": "function",
                                                             "function": {"name": function, "arguments": json.dumps(arguments)}}]}]}
    deadline = time.monotonic() + 60
    with frontend.preparation(deadline) as without_slot:
        prompt = frontend._prepare_prompt(body, None, deadline=deadline, without_slot=without_slot)
        rendered = frontend._render_prompt(prompt, deadline, 0, check_context=False, add_generation_prompt=False)
    text = rendered.text
    tag = syntax.name_close
    middle = text.rindex(tag)
    start = text.rindex(syntax.call_tag, 0, middle)
    end = text.index(syntax.call_close, middle) + len(syntax.call_close)
    written = text[start:end]
    record = {"function": function, "written": written}
    for mode, step in (("whole", None), ("streamed_3", 3), ("streamed_1", 1)):
        content, calls, rejections = parse(prompt.tool_policy, written, step)
        got = [(c["function"]["name"], json.loads(c["function"]["arguments"])) for c in calls]
        record[mode] = {"ok": got == [(function, arguments)] and not rejections and not content.strip(),
                        "calls": len(calls), "rejections": rejections, "content": content}
    record["ok"] = all(record[m]["ok"] for m in ("whole", "streamed_3", "streamed_1"))
    return record


results = {name: case(*spec) for name, spec in CALLS.items()}
edge = {}
for name, spec in EDGE.items():
    try:
        edge[name] = case(*spec)
    except Exception as error:  # noqa: BLE001 - reported, not required
        edge[name] = {"ok": False, "error": f"{type(error).__name__}: {error}"}
report = {"all_ok": all(r["ok"] for r in results.values()), "cases": results, "edge_cases_reported": edge}
out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
print(json.dumps({**{k: v["ok"] for k, v in results.items()}, **{"edge:" + k: v["ok"] for k, v in edge.items()}}))
sys.exit(0 if report["all_ok"] else 1)
