"""Reasoning-effort study on Inkling's Splash (127.0.0.1:8230): eight puzzles with checkable answers at each effort the
chat template knows, greedy, with the agent's inherited caps (max 32,768, reasoning budget 24,576). Measures reasoning
tokens, correctness and time per effort; prompts and outputs stay in the evidence file only.

    python3 -B scripts/validate/effort_study.py OUT.json [EFFORT ...]
"""
import json
import re
import sys
import time
import urllib.error
import urllib.request

BASE, MODEL = "http://127.0.0.1:8230", "inkling-2-mini"
TASKS = [
    ("bat_ball", "A bat and a ball cost $1.10 in total. The bat costs $1.00 more than the ball. How much does the ball cost, in cents?", "5"),
    ("letters", "How many times does the letter r appear in the words 'strawberry raspberry' combined?", "6"),
    ("arithmetic", "Compute 37*43 - 29*31.", "692"),
    ("sequence", "What is the next number in the sequence 2, 6, 12, 20, 30?", "42"),
    ("weekday", "Today is Wednesday. What day of the week will it be 100 days from now?", "friday"),
    ("divisible", "How many positive integers less than 1000 are divisible by 7 but not by 11?", "130"),
    ("digits", "What is the sum of the digits of 2 to the power 20?", "31"),
    ("coins", "How many ways can you make 50 cents using any number of 1, 5, 10 and 25 cent coins?", "49"),
]
SUFFIX = " Reply with only the final answer."


def ask(prompt, effort):
    body = {"model": MODEL, "temperature": 0, "messages": [{"role": "user", "content": prompt + SUFFIX}], "max_tokens": 32768,
            "thinking_token_budget": 24576, "reasoning_effort": effort}
    started = time.monotonic()
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + "/v1/chat/completions", data=json.dumps(body).encode(),
                                                           headers={"Content-Type": "application/json"}), timeout=1800) as r:
            value = json.load(r)
    except urllib.error.HTTPError as error:
        return {"http_error": error.code, "body": error.read().decode(errors="replace")[:500]}
    m = value["choices"][0]["message"]
    usage = value.get("usage") or {}
    return {"content": m.get("content"), "reasoning_tokens": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
            "completion_tokens": usage.get("completion_tokens"), "finish": value["choices"][0]["finish_reason"],
            "seconds": round(time.monotonic() - started, 2), "reasoning_excerpt": (m.get("reasoning_content") or "")[:300]}


def main(out, efforts):
    report = {"efforts": {}}
    for effort in efforts:
        rows = []
        for name, prompt, answer in TASKS:
            r = ask(prompt, effort)
            got = re.sub(r"[^a-z0-9]", "", (r.get("content") or "").lower())
            r.update(name=name, correct=answer in got if answer.isalpha() else got.endswith(answer) and got.lstrip("0").find(answer) >= 0)
            rows.append(r)
        ok = [r for r in rows if "http_error" not in r]
        summary = {"correct": sum(r["correct"] for r in ok), "of": len(TASKS), "errors": len(rows) - len(ok),
                   "reasoning_tokens_total": sum(r["reasoning_tokens"] or 0 for r in ok),
                   "reasoning_tokens_max": max([r["reasoning_tokens"] or 0 for r in ok] or [0]),
                   "seconds_total": round(sum(r["seconds"] for r in ok), 1), "finishes": sorted({r["finish"] for r in ok})}
        report["efforts"][effort] = {"summary": summary, "rows": rows}
        print(effort, json.dumps(summary))
        json.dump(report, open(out, "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2:] or ["none", "minimal", "low", "medium", "high", "xhigh"]))
