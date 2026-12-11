"""M1 first bring-up of Inkling 2 Mini on Inkling's own Splash: preflight, cold start, memory, three text checks, stop.

    PYTHONPATH=src python3 -B scripts/validate/bringup.py EVIDENCE_DIR [--keep-running]

Preflight (refuses to start otherwise): no production DwarfStar, DwarfStar Q4, Inkling or other heavyweight runtime;
every guarded port free; target and draft complete and verified; the installed checkpoint's loop_config is 3 passes over
layers 6-17; the memory plan fits Metal's working set. Then `bin/dsink runtime start` (Inkling's lifecycle: pinned
runtime, generated configuration, admission) with the process tree's resident memory sampled every 0.25 s, Splash's own
/status read once ready, three short greedy chat requests streamed through the OpenAI API (arithmetic, a factual prompt,
a short code prompt) and `bin/dsink runtime stop`. These are readiness measurements, not a quality benchmark.
The served context is the catalog's (131072). Writes EVIDENCE_DIR/bringup.json.
"""
from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

CODE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE / "src"))
os.environ.setdefault("DSINK_MODEL", "inkling2-mini")

from dsink import acquire, catalog, identity, instance, paths, runtime_control  # noqa: E402

MODEL = os.environ["DSINK_MODEL"]  # Inkling M8: any catalog model (default the official one)
GIB = 1 << 30
PROMPTS = [
    ("arithmetic", "What is 17 * 23? Reply with just the number.", lambda text: re.sub(r"[^\d]", "", text) == "391"),
    ("factual", "What is the capital of France? Reply with one word.", lambda text: "paris" in text.lower()),
    ("code", "Write a Python function is_prime(n) that returns True if n is prime. Reply with only the code in one "
             "```python block.", None),
    # A ~2,000-token prompt, so the prefill rate is not dominated by fixed per-request overhead. Readiness only.
    ("prefill_probe", "Here is a list of inventory entries.\n" + "\n".join(
        f"Entry {i}: crate {i * 7 % 997} holds {i * 13 % 89} widgets and {i * 31 % 53} gears, stored in aisle {i % 17}."
        for i in range(1, 81)) + "\nWhat is the number of the last entry? Reply with just the number.",
     lambda text: re.sub(r"[^\d]", "", text) == "80"),
]
SPECIALS = ("<|end_message|>", "<|content_thinking|>", "<|content_text|>", "<|message_model|>", "<|content_model_end_sampling|>",
            "<|message_user|>", "<|message_system|>", "<|content_invoke_tool_json|>")


def dsink(*args, timeout=900) -> dict:
    out = subprocess.run([str(CODE / "bin/dsink"), *args], capture_output=True, text=True, timeout=timeout, cwd=CODE)
    text = out.stdout.strip()
    try:
        value = json.loads(text[text.index("{"):]) if "{" in text else {"raw": text}
    except ValueError:
        value = {"raw": text[-3000:]}
    return {"returncode": out.returncode, **value, **({"stderr": out.stderr[-3000:]} if out.returncode else {})}


def get(url: str, timeout: float = 5) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return json.load(response)


class Sampler(threading.Thread):
    """Resident memory (RSS) of every process running from Inkling's runtime directory, sampled every 0.25 s."""

    def __init__(self, runtime: Path):
        super().__init__(daemon=True)
        self.runtime, self.samples, self.stopping = str(runtime), [], threading.Event()

    def run(self):
        start = time.monotonic()
        while not self.stopping.is_set():
            table = subprocess.run(["/bin/ps", "-axo", "pid=,rss=,command="], capture_output=True, text=True).stdout
            rss = sum(int(line.split(None, 2)[1]) for line in table.splitlines()
                      if len(line.split(None, 2)) == 3 and self.runtime in line.split(None, 2)[2]) * 1024
            self.samples.append((round(time.monotonic() - start, 2), rss))
            self.stopping.wait(0.25)

    def peak(self) -> int:
        return max((s[1] for s in self.samples), default=0)


def shingle_ratio(text: str, n: int = 8) -> float:
    words = text.split()
    grams = [tuple(words[i:i + n]) for i in range(max(0, len(words) - n + 1))]
    return round(len(set(grams)) / len(grams), 3) if grams else 1.0


def chat(endpoint: str, prompt: str, effort: str, max_tokens: int = 4096) -> dict:
    body = {"model": catalog.model(MODEL)["served_model_id"], "messages": [{"role": "user", "content": prompt}],
            "stream": True, "stream_options": {"include_usage": True}, "temperature": 0, "max_tokens": max_tokens,
            "reasoning_effort": effort}
    request = urllib.request.Request(endpoint + "/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    started = time.monotonic()
    first = first_content = None
    reasoning, content, usage, extra, finish = [], [], None, {}, None
    with urllib.request.urlopen(request, timeout=900) as response:
        for raw in response:
            line = raw.decode().strip()
            if not line.startswith("data:") or line == "data: [DONE]":
                continue
            chunk = json.loads(line[5:])
            for key in chunk:
                if key not in ("id", "object", "created", "model", "choices", "usage", "system_fingerprint"):
                    extra[key] = chunk[key]
            if chunk.get("usage"):
                usage = chunk["usage"]
            for choice in chunk.get("choices") or []:
                delta = choice.get("delta") or {}
                piece_r, piece_c = delta.get("reasoning_content") or delta.get("reasoning") or "", delta.get("content") or ""
                if (piece_r or piece_c) and first is None:
                    first = time.monotonic()
                if piece_c and first_content is None:
                    first_content = time.monotonic()
                reasoning.append(piece_r)
                content.append(piece_c)
                finish = choice.get("finish_reason") or finish
    ended = time.monotonic()
    reasoning_text, content_text = "".join(reasoning), "".join(content)
    completion = (usage or {}).get("completion_tokens")
    prompt_tokens = (usage or {}).get("prompt_tokens")
    ttft = (first or ended) - started
    return {"effort": effort, "prompt_tokens": prompt_tokens, "completion_tokens": completion, "finish_reason": finish,
            "ttft_s": round(ttft, 3), "first_content_s": round((first_content or ended) - started, 3), "total_s": round(ended - started, 3),
            "client_prefill_tok_s": round(prompt_tokens / ttft, 1) if prompt_tokens and ttft else None,
            "client_decode_tok_s": round((completion - 1) / (ended - first), 2) if completion and first and ended > first else None,
            "reasoning_chars": len(reasoning_text), "content": content_text, "reasoning_excerpt": reasoning_text[:600],
            "special_tokens_leaked": [s for s in SPECIALS if s in content_text or s in reasoning_text],
            "content_shingle_ratio": shingle_ratio(content_text), "reasoning_shingle_ratio": shingle_ratio(reasoning_text),
            "usage": usage, "server_extra": extra}


def code_ok(text: str) -> tuple[bool, str]:
    match = re.search(r"```(?:python)?\n(.*?)```", text, re.S)
    source = match.group(1) if match else text
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return False, f"syntax error: {error}"
    names = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    if "is_prime" not in names:
        return False, f"no is_prime function ({names})"
    namespace: dict = {}
    import math

    def only_math(name, *args, **kwargs):  # a correct answer may `import math` (isqrt); nothing else is importable
        if name != "math":
            raise ImportError(f"{name} is not available to the checked code")
        return math

    namespace["__builtins__"] = {"range": range, "int": int, "abs": abs, "True": True, "False": False, "isinstance": isinstance,
                                 "round": round, "pow": pow, "len": len, "__import__": only_math}
    expected = {n: n in {2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 97} for n in (0, 1, 2, 3, 4, 5, 9, 11, 15, 17, 21, 23, 25, 29, 97, 100)}
    try:  # one namespace, so a module-level import is visible inside the function
        exec(compile(tree, "<model>", "exec"), namespace)
        wrong = {n: namespace["is_prime"](n) for n, want in expected.items() if namespace["is_prime"](n) != want}
    except Exception as error:  # the model's code failed: graded wrong, never a crash
        return False, f"the code raised {error!r}"
    return not wrong, f"is_prime checked on {len(expected)} values; wrong: {wrong}"


def preflight() -> dict:
    model = catalog.model(MODEL)
    heavy = runtime_control.heavyweight_processes()
    ports = sorted({*runtime_control.FOREIGN_PORTS, model["port"], identity.SERVICE_PORT})
    busy = [p for p in ports if runtime_control.occupied(p)]
    verified = acquire.verify_model(MODEL)
    loop = instance.loop_check(MODEL)
    plan = catalog.memory_plan(MODEL)
    checks = {"no heavyweight runtime": not heavy, "guarded ports free": not busy, "assets complete and verified": verified["ok"],
              "loop count 3 (catalog and installed config)": loop["ok"] and model["loop"]["count"] == 3,
              "memory plan fits Metal": plan["metal_headroom_gib"] > 0}
    return {"ok": all(checks.values()), "checks": checks, "heavyweight": heavy, "busy_ports": busy, "loop": loop,
            "memory_plan": plan, "verify": verified}


def main(argv: list[str]) -> int:
    evidence = Path(argv[0])
    keep = "--keep-running" in argv
    report = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    report["preflight"] = preflight()
    if not report["preflight"]["ok"]:
        print(json.dumps(report["preflight"]["checks"], indent=1))
        (evidence / "bringup-refused.json").write_text(json.dumps(report, indent=1, default=str))
        return 1
    config = instance.runtime_config(MODEL)
    report["runtime_config"] = {k: config[k] for k in ("instance_key", "loop", "port", "context", "endpoint", "argv", "environment")}
    sampler = Sampler(instance.runtime_directory(MODEL))
    sampler.start()
    t0 = time.monotonic()
    started = dsink("runtime", "--model", MODEL, "start", timeout=1200)
    ready = time.monotonic() - t0
    report["start"] = {"wall_s": round(ready, 2), "result": started}
    if started.get("returncode") or not started.get("ok"):
        sampler.stopping.set()
        report["sampler"] = sampler.samples[-40:]
        (evidence / "bringup-failed.json").write_text(json.dumps(report, indent=1, default=str))
        print(json.dumps(started, indent=1)[:4000])
        return 1
    endpoint = config["endpoint"]
    base = endpoint.removesuffix("/v1")
    report["startup_peak_rss_bytes"] = sampler.peak()
    report["status_ready"] = get(base + "/status")
    report["models"] = get(endpoint + "/models")
    report["requests"] = {}
    for name, prompt, verify in PROMPTS:
        before = get(base + "/status")
        result = chat(endpoint, prompt, effort="low")
        after = get(base + "/status")
        if verify is not None:
            result["correct"] = bool(verify(result["content"]))
        else:
            result["correct"], result["code_check"] = code_ok(result["content"])
        result["status_before"], result["status_after"] = before.get("metrics"), after.get("metrics")
        report["requests"][name] = result
        print(f"{name}: ttft {result['ttft_s']} s, decode {result['client_decode_tok_s']} tok/s, tokens {result['completion_tokens']}, "
              f"correct {result['correct']}, leaked {result['special_tokens_leaked']}")
    report["status_after"] = get(base + "/status")
    report["runtime_status"] = dsink("runtime", "--model", MODEL, "status")
    report["peak_rss_bytes"] = sampler.peak()
    if not keep:
        t1 = time.monotonic()
        report["stop"] = {"result": dsink("runtime", "--model", MODEL, "stop", timeout=300), "wall_s": round(time.monotonic() - t1, 2)}
        time.sleep(2)
        report["ports_after_stop"] = {p: runtime_control.occupied(p) for p in identity.PORTS}
    sampler.stopping.set()
    sampler.join(2)
    report["rss_timeline"] = sampler.samples[::8]
    name = "bringup.json"
    (evidence / name).write_text(json.dumps(report, indent=1, default=str))
    print(f"ready in {ready:.1f} s; peak RSS {report['peak_rss_bytes'] / GIB:.2f} GiB; evidence {evidence / name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
