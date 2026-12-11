"""M5: Inkling's privacy-safe inference telemetry, live. Starts its own `dsink serve --no-ui` child, subscribes to
/api/events as a Workstation window does, sends one direct request and one agent session carrying canary text (in the
prompt and as a file path), and checks that inference snapshots and per-request receipts arrive with useful numbers and
that no canary, workspace path or response text appears anywhere in the telemetry.

    PYTHONPATH=src python3 -B scripts/validate/telemetry_check.py EVIDENCE_DIR
"""
import json
import os
import shutil
import sys
import threading
import time
import urllib.request
from pathlib import Path

CODE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE / "src"))
sys.path.insert(0, str(CODE / "scripts/validate"))
os.environ.setdefault("DSINK_MODEL", "inkling2-mini")

from acp_client import run_session  # noqa: E402
from m2_agent import Approver  # noqa: E402
from workstation_chats import start_service, stop_service  # noqa: E402
from dsink import paths  # noqa: E402
import target  # noqa: E402

CANARY = "ZEBRA-CANARY-7731"


def main(evidence):
    evidence = Path(evidence)
    evidence.mkdir(parents=True, exist_ok=True)
    events, stop = [], threading.Event()
    child = start_service(evidence / "telemetry-service.log")

    def listen():
        with urllib.request.urlopen("http://127.0.0.1:8238/api/events", timeout=600) as stream:
            for raw in stream:
                if stop.is_set():
                    return
                line = raw.decode(errors="replace").strip()
                if line.startswith("data:"):
                    events.append(line[5:].strip())

    threading.Thread(target=listen, daemon=True).start()
    try:
        time.sleep(2)
        body = {"model": target.SERVED, "temperature": 0, "max_tokens": 256, "reasoning_effort": "high",
                "messages": [{"role": "user", "content": f"Repeat this code word once: {CANARY}"}]}
        direct = json.load(urllib.request.urlopen(urllib.request.Request(target.BASE + "/v1/chat/completions", data=json.dumps(body).encode(),
                                                                         headers={"Content-Type": "application/json"}), timeout=300))
        ws = paths.CACHE / "validate" / "m5" / f"ws-{CANARY}"
        shutil.rmtree(ws.parent, ignore_errors=True)
        ws.mkdir(parents=True)
        (ws / f"{CANARY}.txt").write_text(f"secret {CANARY}\n")
        agent = run_session(evidence / "agent", ["bin/dsink-acp", "--profile", target.PROFILE], ws,
                            [{"text": f"Read the file {CANARY}.txt and tell me its content."}], permission_reply=Approver(),
                            extra_env={"DSINK_TELEMETRY": "1"})
        time.sleep(3)
        live = json.load(urllib.request.urlopen("http://127.0.0.1:8238/api/live", timeout=10))
    finally:
        stop.set()
        stop_service(child)
    blob = "\n".join(events) + json.dumps(live)
    parsed = [json.loads(e) for e in events if e.startswith("{")]
    kinds = {}
    for e in parsed:
        for item in (e if isinstance(e, list) else [e]):
            kinds[item.get("type") or item.get("kind") or item.get("event") or "?"] = kinds.get(item.get("type") or item.get("kind") or item.get("event") or "?", 0) + 1
    inference = [x for x in parsed if "dsink.inference/1" in json.dumps(x)]
    receipts = [x for x in parsed if "inference_request" in json.dumps(x)]
    sample = inference[-1] if inference else {}
    answer = direct["choices"][0]["message"].get("content") or ""
    leaks = [s for s in (CANARY, str(ws), "secret", answer.strip()) if s and s in blob]
    checks = {"inference snapshots arrived (Splash /status)": len(inference) >= 3,
              "a per-request receipt arrived from the agent": len(receipts) >= 1,
              "snapshots carry decode, prefill, memory and draft numbers": all(k in json.dumps(sample) for k in ("decode", "prefill", "memory", "draft")),
              "no canary, path or response text in telemetry": not leaks}
    report = {"checks": checks, "ok": all(checks.values()), "event_kinds": kinds, "inference_events": len(inference), "receipts": len(receipts),
              "sample_snapshot": sample, "sample_receipt": receipts[-1] if receipts else None, "leaks": leaks, "agent_reply": (agent.get("turns") or [{}])[0].get("reply")}
    (evidence / "telemetry-check.json").write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps(checks, indent=1), "\nkinds:", kinds)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
