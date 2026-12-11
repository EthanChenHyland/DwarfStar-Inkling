"""Vision through the agent (ACP image block via bin/dsink-acp) and a Workstation chat (attached image, then a text-only
follow-up about it), Ask mode, live model. The synthetic chat is deleted and the trash emptied if it holds nothing else.

    PYTHONPATH=src python3 -B scripts/validate/vision/agent_workstation_vision.py FIXTURES_DIR EVIDENCE_DIR
"""
import base64
import json
import os
import shutil
import sys
from pathlib import Path

CODE = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(CODE / "src"))
sys.path.insert(0, str(CODE / "scripts/validate"))
os.environ.setdefault("DSINK_MODEL", "inkling2-mini")

from m2_agent import Approver, session  # noqa: E402
from workstation_chats import call, start_service, stop_service, turn  # noqa: E402
from dsink import paths  # noqa: E402


def main(fixtures, evidence):
    fixtures, evidence = Path(fixtures), Path(evidence)
    evidence.mkdir(parents=True, exist_ok=True)
    ws = paths.CACHE / "validate" / "m3" / "vision" / "ws"
    shutil.rmtree(ws.parent, ignore_errors=True)
    ws.mkdir(parents=True)
    from acp_client import run_session
    approver = Approver()
    result = run_session(evidence / "agent", ["bin/dsink-acp", "--profile", "inkling2-mini-high"], ws,
                         [{"text": "Look at the attached screenshot. What is TIMEOUT_MS, and what is the bug in total()? Answer briefly; no tools needed.",
                           "image": str(fixtures / "code.png"), "timeout": 900}], permission_reply=approver)
    agent_reply = (result.get("turns") or [{}])[0].get("reply", "")
    report = {"agent": {"reply": agent_reply, "approvals": approver.requests, "exception": result.get("exception")}}
    child = start_service(evidence / "workstation-service.log")
    try:
        chat = call("POST", "/api/chats", {"profile": "inkling2-mini-high"})["chat"]
        data = base64.b64encode((fixtures / "shapes.png").read_bytes()).decode()
        accepted = call("POST", f"/api/chats/{chat['id']}/messages", {"text": "Which shape and colour is on the left of this image? One short sentence.",
                                                                     "images": [{"mimeType": "image/png", "data": data}]})
        first = turn.__wrapped__(chat["id"]) if hasattr(turn, "__wrapped__") else None
        from workstation_chats import call as c2
        import time
        while True:
            value = c2("GET", f"/api/chats/{chat['id']}")
            if not value.get("progress") and value["chat"]["messages"] and value["chat"]["messages"][-1]["role"] in ("assistant", "error"):
                break
            time.sleep(0.5)
        stored = [m for m in value["chat"]["messages"] if m["role"] == "user"][0].get("images", [])
        first_reply = value["chat"]["messages"][-1].get("text", "")
        follow = turn(chat["id"], "Without looking again: what colour was the triangle in that image? One word.")
        report["workstation"] = {"accepted": accepted, "stored_images": stored, "first_reply": first_reply, "follow_up": follow["text"]}
        call("POST", f"/api/chats/{chat['id']}/delete", {"confirm": chat["id"]})
        trash = paths.DATA / "chats" / ".deleted"
        if trash.is_dir() and len([p for p in trash.iterdir() if p.is_dir()]) == 1:
            report["trash_emptied"] = call("POST", "/api/chats-trash/empty", {"confirm": "empty trash"})
    finally:
        stop_service(child)
    ws_r = report["workstation"]
    checks = {"agent read the screenshot": "4500" in agent_reply.replace(",", "") and ("+=" in agent_reply or "accumulat" in agent_reply.lower() or "overwrit" in agent_reply.lower()),
              "workstation stored the image once, by hash, without the bytes in the transcript": len(ws_r["stored_images"]) == 1 and set(ws_r["stored_images"][0]) == {"file", "mime_type", "bytes"},
              "workstation answer used the image": "red" in ws_r["first_reply"].lower() and "circle" in ws_r["first_reply"].lower(),
              "follow-up remembered the image": "green" in (ws_r["follow_up"] or "").lower()}
    report["checks"], report["ok"] = checks, all(checks.values())
    (evidence / "agent-workstation-vision.json").write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps(checks, indent=1), "\nagent:", agent_reply[:200], "\nworkstation:", ws_r["first_reply"][:150], "|", (ws_r["follow_up"] or "")[:60])
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
