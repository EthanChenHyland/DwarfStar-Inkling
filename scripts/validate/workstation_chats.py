"""M2: Workstation text chats end to end through Inkling's own service API (127.0.0.1:8238), Ask mode, live model.

    PYTHONPATH=src python3 -B scripts/validate/workstation_chats.py EVIDENCE_DIR

Starts its own `bin/dsink serve --no-ui` child (and only ever stops that child): a new chat; a first turn whose tool
approvals are answered allow-once through the chat's own approval endpoint while phases and the streamed answer are
sampled; a follow-up; a service restart and a resumed turn on the same agent session; then the synthetic chat is moved
to the trash and, if the trash holds nothing else, emptied. Reasoning text is never recorded (the Workstation keeps none).
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

CODE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import target  # noqa: E402

BASE = "http://127.0.0.1:8238"
FIRST = "Create a file named greet.py with a function greet(name) that returns 'Hello, ' + name + '!', then run python3 -c \"import greet; print(greet.greet('Ada'))\" to show it works."
SECOND = "Now add a function shout(name) to greet.py that returns greet(name).upper(), and run it once for 'Ada'."
THIRD = "Without running anything: which two functions are in greet.py, and what does shout('Ada') return?"


def call(method, path, body=None, timeout=30):
    request = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def start_service(log: Path):
    child = subprocess.Popen([str(CODE / "bin/dsink"), "serve", "--no-ui"], cwd=CODE, stdout=log.open("a"), stderr=subprocess.STDOUT,
                             start_new_session=True)
    for _ in range(120):
        try:
            call("GET", "/api/state", timeout=2)
            return child
        except (urllib.error.URLError, ConnectionError, OSError):
            time.sleep(0.5)
    child.terminate()
    raise RuntimeError("the Workstation service did not start")


def stop_service(child):
    child.terminate()
    try:
        child.wait(timeout=30)
    except subprocess.TimeoutExpired:
        child.kill()


def turn(chat_id: str, text: str, limit=900) -> dict:
    accepted = call("POST", f"/api/chats/{chat_id}/messages", {"text": text})
    started, phases, approvals, lengths = time.time(), [], [], []
    while time.time() - started < limit:
        value = call("GET", f"/api/chats/{chat_id}")
        progress = value.get("progress")
        if progress:
            if progress.get("phase") not in phases:
                phases.append(progress.get("phase"))
            lengths.append(len(progress.get("text") or ""))
            pending = progress.get("permission")
            if pending:
                option = next((o for o in pending["options"] if o["kind"] == "allow_once"), None)
                approvals.append({"title": pending.get("title"), "kind": pending.get("kind"), "offered": [o["kind"] for o in pending["options"]]})
                call("POST", f"/api/chats/{chat_id}/permission", {"option": option["id"] if option else None})
        elif value["chat"]["messages"] and value["chat"]["messages"][-1]["role"] in ("assistant", "error"):
            last = value["chat"]["messages"][-1]
            growth = sorted(set(lengths))
            return {"accepted": accepted.get("ok", True), "phases": phases, "approvals": approvals, "elapsed_s": round(time.time() - started, 1),
                    "role": last["role"], "text": last.get("text"), "tools": last.get("tools"),
                    "streamed_text_samples": len(growth), "agent_session_id": value["chat"].get("agent_session_id")}
        time.sleep(0.3)
    raise TimeoutError("chat turn did not finish")


def main(evidence: Path) -> int:
    evidence.mkdir(parents=True, exist_ok=True)
    log = evidence / "workstation-service.log"
    report, child = {}, start_service(log)
    try:
        state = call("GET", "/api/state")
        report["model_running"] = bool(state.get("running_models"))
        chat = call("POST", "/api/chats", {"profile": target.PROFILE})["chat"]
        report["chat"] = {k: chat.get(k) for k in ("id", "profile", "model", "reasoning", "context")}
        report["first"] = turn(chat["id"], FIRST)
        report["second"] = turn(chat["id"], SECOND)
        stop_service(child)
        report["port_closed_between"] = subprocess.run(["/usr/sbin/lsof", "-nP", "-iTCP:8238", "-sTCP:LISTEN"], capture_output=True).returncode != 0
        child = start_service(log)
        report["listed_after_restart"] = chat["id"] in {c["id"] for c in call("GET", "/api/chats").get("chats", [])}
        report["third"] = turn(chat["id"], THIRD)
        from dsink import paths  # this checkout's configured data root (a clean install may use another)

        workspace = paths.CHATS / chat["id"] / "workspace"
        greet = (workspace / "greet.py").read_text() if (workspace / "greet.py").exists() else ""
        report["deleted"] = call("POST", f"/api/chats/{chat['id']}/delete", {"confirm": chat["id"]})
        trash_dir = paths.CHATS / ".deleted"
        trashed = sorted(p.name for p in trash_dir.iterdir() if p.is_dir()) if trash_dir.is_dir() else []
        report["trash_status"] = call("GET", "/api/chats-trash")
        report["in_trash"] = any(name.startswith(chat["id"]) or chat["id"] in name for name in trashed)
        if len(trashed) == 1 and report["in_trash"]:  # only the synthetic chat: empty it permanently
            report["trash_emptied"] = call("POST", "/api/chats-trash/empty", {"confirm": "empty trash"})
            report["trash_after"] = call("GET", "/api/chats-trash")
        report["remaining_chats"] = len(call("GET", "/api/chats").get("chats", []))
    finally:
        stop_service(child)
    third = report["third"]
    checks = {
        "model running and chat created on the Inkling profile": report["model_running"] and report["chat"]["profile"] == target.PROFILE,
        "first turn answered with tools approved through the chat (Ask)": report["first"]["role"] == "assistant" and len(report["first"]["approvals"]) > 0,
        "bash never offered allow_always": all("allow_always" not in a["offered"] for a in report["first"]["approvals"] + report["second"]["approvals"]
                                               if a.get("kind") == "execute"),
        "phases include thinking and answering": "thinking" in report["first"]["phases"] and "answering" in report["first"]["phases"],
        "the answer streamed (several partial lengths)": report["first"]["streamed_text_samples"] >= 2 or report["second"]["streamed_text_samples"] >= 2,
        "follow-up answered": report["second"]["role"] == "assistant",
        "files right": "def greet" in greet and "def shout" in greet,
        "service restarted, chat still listed": report["port_closed_between"] and report["listed_after_restart"],
        "resumed on the same agent session": third["agent_session_id"] == report["second"]["agent_session_id"] and third["role"] == "assistant",
        "resumed answer recalls the work": "shout" in (third["text"] or "").lower() and "HELLO, ADA!" in (third["text"] or ""),
        "synthetic chat deleted to the trash": bool(report["deleted"].get("ok", True)) and report["in_trash"],
    }
    report["checks"] = checks
    report["ok"] = all(checks.values())
    (evidence / "workstation-chats.json").write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps(checks, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
