"""M7: Inkling under memory pressure, live. A ballast child holds incompressible memory (random 64 MiB blocks, touched)
until a target amount stays available, backing off at once if the kernel reports critical pressure.

  A. Start gate: model stopped, ballast until less than the model's requirement is available; `runtime start` must refuse
     with nothing started; ballast released; the start must then succeed.
  B. Serving under pressure: model running, ballast until about 10 GiB stays available; a 32K-token retrieval request and a
     short request must be answered correctly; records Splash's governor, swapouts and the pressure level.

The kernel's available figure counts memory it can compress or swap, so reaching these targets pushes the Mac into
critical pressure and tens of GB of swap (measured: 2.8M swapouts). Run it deliberately, with nothing else open.

    python3 -B scripts/validate/memory_pressure.py OUT.json
"""
import json
import subprocess
import sys
import time
from pathlib import Path

CODE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE / "scripts/validate"))
import context_ladder  # noqa: E402

BALLAST = r'''
import os, subprocess, sys, time
os.environ.setdefault("DSINK_MODEL", "inkling2-mini")
from dsink.runtime_control import available_memory_gib as available
target_available, step = float(sys.argv[1]), 1 << 30
block = os.urandom(64 << 20)
held = []
def critical():
    return int(subprocess.run(["sysctl", "-n", "kern.memorystatus_vm_pressure_level"], capture_output=True, text=True).stdout.strip() or 1) >= 4
while available() > target_available and not critical():
    chunk = bytearray(step)
    for offset in range(0, step, len(block)):
        chunk[offset:offset + len(block)] = block
    held.append(chunk)
if critical() and held:
    held.pop()
print(f"READY {len(held)}", flush=True)
sys.stdin.read()
'''


def dsink(*args, timeout=900):
    out = subprocess.run([str(CODE / "bin/dsink"), *args], cwd=CODE, capture_output=True, text=True, timeout=timeout)
    text = out.stdout
    return json.loads(text[text.index("{"):]) if "{" in text else {"ok": False, "raw": (out.stdout + out.stderr)[-400:]}


def available():
    return dsink("runtime", "--model", "inkling2-mini", "requirement")["available_gib"]


def pressure():
    level = int(subprocess.run(["sysctl", "-n", "kern.memorystatus_vm_pressure_level"], capture_output=True, text=True).stdout.strip())
    swapouts = int(next(line for line in subprocess.run(["vm_stat"], capture_output=True, text=True).stdout.splitlines()
                        if line.startswith("Swapouts")).split()[-1].rstrip("."))
    return {"pressure_level": {1: "normal", 2: "warning", 4: "critical"}.get(level, level), "swapouts": swapouts}


def ballast(target_gib):
    import os

    child = subprocess.Popen([sys.executable, "-c", BALLAST, str(target_gib)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                             env={**os.environ, "PYTHONPATH": str(CODE / "src")}, cwd=CODE)
    line = child.stdout.readline()
    if not line.startswith("READY"):  # a ballast that holds nothing makes the whole test meaningless
        child.kill()
        raise RuntimeError(f"the ballast did not start (exit {child.wait()}); see stderr above")
    return child, int(line.split()[1])


def release(child):
    child.stdin.close()
    child.wait(timeout=60)
    time.sleep(3)


def main(out):
    report = {}
    # A. start gate
    dsink("runtime", "--model", "inkling2-mini", "stop")
    need = dsink("runtime", "--model", "inkling2-mini", "requirement")["required_gib"]
    child, held = ballast(need - 6)
    try:
        a_available = available()
        refused = dsink("runtime", "--model", "inkling2-mini", "start")
        listening = subprocess.run(["/usr/sbin/lsof", "-nP", "-iTCP:8230", "-sTCP:LISTEN"], capture_output=True).returncode == 0
        report["start_gate"] = {"required_gib": need, "ballast_gib": held, "available_gib": a_available, "start": refused,
                                "port_8230_listening": listening, **pressure()}
    finally:
        release(child)
    started = dsink("runtime", "--model", "inkling2-mini", "start")
    report["start_after_release"] = {"ok": started.get("ok"), "load_seconds": started.get("load_seconds"), "available_gib": available()}
    # B. serving under pressure
    before = pressure()
    child, held = ballast(10)
    try:
        doc = context_ladder.document(int((32768 - 200) / 1.631))  # ~32K tokens (1.631 tokens per word, measured in the ladder)
        under = {"ballast_gib": held, "available_gib": available(), **pressure()}
        long_q = context_ladder.ask(doc, "Answer three questions from the log, one line each: 1) What is the vault combination? "
                                         "2) What is the courier's name? 3) How much did the final shipment weigh?")
        short_q = context_ladder.ask("The sky was clear.", "What is 17 * 23? Number only.", 512)
        status = context_ladder.status()
        report["under_pressure"] = {**under, "long": {k: long_q[k] for k in ("prompt_tokens", "seconds", "prefill_tok_s", "decode_tok_s", "finish")},
                                    "long_correct": all(e.lower() in long_q["answer"].lower() for _, e in context_ladder.FACTS),
                                    "short_correct": "391" in short_q["answer"], "short_seconds": short_q["seconds"],
                                    "governor": status.get("memory_governor"), "after": pressure(),
                                    "swapouts_during": pressure()["swapouts"] - before["swapouts"]}
    finally:
        release(child)
    report["health_after"] = dsink("runtime", "--model", "inkling2-mini", "health").get("ok")
    a, b = report["start_gate"], report["under_pressure"]
    checks = {"ballast created real pressure (A below the requirement, B near 10 GiB)": a["ballast_gib"] > 0 and b["ballast_gib"] > 0 and b["available_gib"] < 16,
              "start refused below the requirement, nothing started": a["available_gib"] < need and not a["start"].get("ok") and not a["port_8230_listening"],
              "the refusal names the requirement": "requires approximately" in (a["start"].get("error") or ""),
              "start succeeds once memory is back": bool(report["start_after_release"]["ok"]),
              "under pressure: 32K retrieval correct": b["long_correct"] and b["long"]["finish"] == "stop",
              "under pressure: short request correct": b["short_correct"],
              "model healthy after the ballast is released": bool(report["health_after"])}
    report["checks"], report["ok"] = checks, all(checks.values())
    Path(out).write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps(checks, indent=1))
    print(json.dumps({"start_gate": {k: a[k] for k in ("required_gib", "ballast_gib", "available_gib", "pressure_level")},
                      "under": {k: b[k] for k in ("ballast_gib", "available_gib", "pressure_level", "swapouts_during", "short_seconds")},
                      "long": b["long"], "governor": {k: round(v / 2**30, 2) if isinstance(v, int) and v > 1e6 else v for k, v in (b["governor"] or {}).items()}}, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
