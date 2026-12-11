"""M4: an Inkling Zed entry (the one for DSINK_MODEL's profile), exercised through its exact launch contract: read from the real Zed
settings file, its command and args spawned with the project folder as cwd (no --workspace, as Zed does), ACP over
stdio. Runs the M2 coding (with restart and session/load), edit/write, git-push and an image turn. Zed's own UI is not
driven by this script.

    PYTHONPATH=src python3 -B scripts/validate/zed_contract.py EVIDENCE_DIR
"""
import json
import os
import shutil
import sys
from pathlib import Path

CODE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE / "src"))
sys.path.insert(0, str(CODE / "scripts/validate"))
os.environ.setdefault("DSINK_MODEL", "inkling2-mini")

import m2_agent  # noqa: E402
from acp_client import run_session  # noqa: E402
from dsink import paths  # noqa: E402


def main(evidence):
    evidence = Path(evidence)
    settings = json.loads(Path(os.path.expanduser("~/.config/zed/settings.json")).read_text())
    import target  # the model under test (DSINK_MODEL): its profile picks its own entry

    ours = {n: v for n, v in settings["agent_servers"].items()
            if n.startswith("Inkling · ") and v.get("args") == ["--profile", target.PROFILE]}
    assert len(ours) == 1, f"one Inkling entry for {target.PROFILE}, found {list(ours)}; run `bin/dsink zed --apply`"
    name, entry = next(iter(ours.items()))
    m2_agent.LAUNCHER = [entry["command"], *entry["args"]]
    m2_agent.WORKSPACE_FLAG = False
    report = {"entry": {"name": name, **entry}}
    root = paths.CACHE / "validate" / "m4"
    root.mkdir(parents=True, exist_ok=True)
    for scenario in ("coding", "edit", "push"):
        report[scenario] = getattr(m2_agent, scenario)(root, evidence)
        print(scenario, "OK" if report[scenario]["ok"] else "FAIL", json.dumps(report[scenario]["checks"]))
    ws = root / "image" / "ws"
    shutil.rmtree(ws.parent, ignore_errors=True)
    ws.mkdir(parents=True)
    image = run_session(evidence / "image", m2_agent.LAUNCHER, ws, [{"text": "What text is written in the pasted image? Reply with the text only.",
                        "image": str(CODE / "tests/fixtures/vision/text.png")}], workspace_flag=False, permission_reply=m2_agent.Approver())
    reply = (image.get("turns") or [{}])[0].get("reply", "")
    report["image"] = {"ok": "INKLING VISION 482" in reply.upper(), "reply": reply}
    print("image", "OK" if report["image"]["ok"] else "FAIL", repr(reply[:60]))
    report["ok"] = all(report[k]["ok"] for k in ("coding", "edit", "push", "image"))
    (evidence / "zed-contract.json").write_text(json.dumps(report, indent=1, default=str))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
