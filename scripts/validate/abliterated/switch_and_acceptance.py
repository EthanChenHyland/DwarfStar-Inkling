"""M8: switching between the two models through the Workstation service, and DFlash2 draft acceptance on an identical
workload. Its own `dsink serve --no-ui` child on 8238. Stops everything, then for each model in turn switches to it (a
fresh start, so Splash's lifetime counters hold only this workload), runs the effort study's eight puzzles greedy at
effort high, and reads drafted and accepted tokens from /status. Each switch must leave exactly the chosen model running
on its own port and the other's port closed.

    PYTHONPATH=src python3 -B scripts/validate/abliterated/switch_and_acceptance.py OUT.json
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

CODE = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(CODE / "src"))
sys.path.insert(0, str(CODE / "scripts/validate"))
os.environ.setdefault("DSINK_MODEL", "inkling2-mini")
from dsink import catalog  # noqa: E402
from workstation_chats import call, start_service, stop_service  # noqa: E402
import effort_study  # noqa: E402

ORDER = [("inkling2-mini-abliterated", "inkling2-mini-abliterated-high"), ("inkling2-mini", "inkling2-mini-high")]


def listening(port):
    return subprocess.run(["/usr/sbin/lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN"], capture_output=True).returncode == 0


def main(out):
    report, child = {"runs": {}}, start_service(Path(out).with_suffix(".service.log"))
    try:
        call("POST", "/api/stop", {"wait": True})
        report["stopped_first"] = {m: not listening(catalog.model(m)["port"]) for m, _ in ORDER}
        for model_id, profile in ORDER:
            model = catalog.model(model_id)
            t0 = time.monotonic()
            switched = call("POST", "/api/switch", {"profile": profile, "wait": True})
            state = call("GET", "/api/state")
            other = [m for m, _ in ORDER if m != model_id][0]
            row = {"switch_ok": bool(switched.get("ok")), "switch_s": round(time.monotonic() - t0, 1), "running": state.get("running_models"),
                   "own_port_open": listening(model["port"]), "other_port_closed": not listening(catalog.model(other)["port"])}
            effort_study.BASE, effort_study.MODEL = f"http://127.0.0.1:{model['port']}", model["served_model_id"]
            answers = [effort_study.ask(prompt, "high") for _, prompt, _ in effort_study.TASKS]
            metrics = json.load(urllib.request.urlopen(effort_study.BASE + "/status", timeout=10)).get("metrics", {})
            row.update(drafted=metrics.get("drafted_tokens"), accepted=metrics.get("accepted_draft_tokens"),
                       acceptance=metrics.get("draft_acceptance_rate"), finishes=sorted({a.get("finish") for a in answers}),
                       decode_tok_s=metrics.get("decode_tokens_per_second") or metrics.get("decode_tok_s"))
            report["runs"][model_id] = row
            print(model_id, json.dumps(row), flush=True)
        call("POST", "/api/stop", {"wait": True})
        report["stopped_after"] = {m: not listening(catalog.model(m)["port"]) for m, _ in ORDER}
    finally:
        stop_service(child)
    runs = report["runs"].values()
    report["ok"] = all(report["stopped_first"].values()) and all(report["stopped_after"].values()) and all(
        r["switch_ok"] and r["own_port_open"] and r["other_port_closed"] and len(r["running"]) == 1 for r in runs)
    Path(out).write_text(json.dumps(report, indent=1))
    print("ok", report["ok"])
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
