"""M7: agent endurance. One ACP session (Ask, every request approved once) of eight consecutive turns that build and
change a small project; then its tests must pass, every turn must end normally, Splash's memory must stay within its
governor's limit (finished requests' KV stays as prefix cache), and no agent process may be left.

    PYTHONPATH=src python3 -B scripts/validate/agent_endurance.py EVIDENCE_DIR
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

CODE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE / "src"))
sys.path.insert(0, str(CODE / "scripts/validate"))
os.environ.setdefault("DSINK_MODEL", "inkling2-mini")

from acp_client import run_session  # noqa: E402
from m2_agent import Approver  # noqa: E402
from dsink import paths  # noqa: E402

TURNS = [
    "Create inventory.py with a class Inventory that stores item quantities in a dict, with add(name, qty) and count(name) (0 if unknown).",
    "Add test_inventory.py using unittest that tests add and count, then run the tests with python3 -m unittest.",
    "Add remove(name, qty) that raises ValueError if removing more than is stored, with tests. Run the tests.",
    "Add total() returning the sum of all quantities, with a test. Run the tests.",
    "Add to_json() and a classmethod from_json(text) that round-trip the inventory, with a test. Run the tests.",
    "Rename the method count to quantity everywhere, including the tests. Run the tests.",
    "Add a short README.md describing the Inventory API.",
    "List the files in the project and summarise in two sentences what you built.",
]


def metal():
    s = json.load(urllib.request.urlopen("http://127.0.0.1:8230/status", timeout=10))
    return {**(s.get("memory_actual") or {}), "governor": s.get("memory_governor") or {}}


def main(evidence):
    evidence = Path(evidence)
    ws = paths.CACHE / "validate" / "m7" / "endurance" / "ws"
    shutil.rmtree(ws.parent, ignore_errors=True)
    ws.mkdir(parents=True)
    before = metal()
    started = time.monotonic()
    approver = Approver()
    result = run_session(evidence / "endurance", ["bin/dsink-acp", "--profile", "inkling2-mini-high"], ws,
                         [{"text": t, "timeout": 1200} for t in TURNS], turn_timeout=1200, permission_reply=approver)
    after = metal()
    turns = result.get("turns") or []
    tests = subprocess.run([sys.executable, "-m", "unittest", "-q"], cwd=ws, capture_output=True, text=True, timeout=120)
    source = (ws / "inventory.py").read_text() if (ws / "inventory.py").exists() else ""
    tests_src = (ws / "test_inventory.py").read_text() if (ws / "test_inventory.py").exists() else ""
    leftover = subprocess.run(["pgrep", "-f", "dsink-acp|omp.*inkling2-mini-l3"], capture_output=True, text=True).stdout.split()
    checks = {
        "all eight turns ended normally": len(turns) == len(TURNS) and all((t.get("stop") or {}).get("stopReason", t.get("stop")) in ("end_turn", "endTurn") for t in turns),
        "tests pass at the end": tests.returncode == 0,
        "rename applied (quantity, no count)": "def quantity" in source and "def count" not in source and ".count(" not in tests_src,
        "remove, total and json round trip present": all(x in source for x in ("def remove", "def total", "def to_json", "def from_json")),
        "README written": (ws / "README.md").exists(),
        "approvals asked": len(approver.requests) >= 5,
        "no agent process left": not leftover,
        # Splash keeps finished requests' KV pages as prefix cache in a pool its memory governor bounds, so memory rises
        # with the context served and is not returned until the model stops; the invariant is the governor's bound.
        "Splash memory within its governor's limit, with headroom": 0 < after["governor"].get("charged_bytes", 0) <= after["governor"].get("limit_bytes", 0)
        and after["governor"].get("headroom_bytes", 0) > 0,
    }
    report = {"checks": checks, "ok": all(checks.values()), "minutes": round((time.monotonic() - started) / 60, 1),
              "approvals": len(approver.requests), "stop_reasons": [t.get("stop") for t in turns],
              "metal_before": before, "metal_after": after, "tests_stderr": tests.stderr[-600:], "exception": result.get("exception")}
    (evidence / "agent-endurance.json").write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps(checks, indent=1), "\nminutes", report["minutes"], "approvals", report["approvals"], "stops", report["stop_reasons"])
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
