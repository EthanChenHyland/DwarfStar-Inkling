"""Workstation settings, persistence and error handling, live, through the service API (its own `dsink serve --no-ui`
child on 8238, Inkling's real data root, the running model). Settings are restored and synthetic chats removed at the end.

Settings that must survive a service restart: approval mode (Full Auto refused without confirmation), selected profile,
a folder, and a chat's title, pin, star, tags, folder and archive state.
Errors that must be refused cleanly, with the service still answering: unknown profile, endpoint and chat; a fake and an
oversized image; a second message while a reply is running; a delete without its confirmation; a foreign Host header.
Lifecycle: a message with the model stopped; the model restarted from the Workstation; Splash killed in the middle of a
reply (the chat records the error, keeps its history, and the next message works after the restart); the service stopped
in the middle of a reply (no agent process may outlive it, and the chat says the reply was interrupted).

    PYTHONPATH=src python3 -B scripts/validate/workstation_settings.py EVIDENCE_DIR
"""
import base64
import http.client
import json
import os
import subprocess
import sys
import time
import urllib.error
from pathlib import Path

CODE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE / "src"))
sys.path.insert(0, str(CODE / "scripts/validate"))
os.environ.setdefault("DSINK_MODEL", "inkling2-mini")

from workstation_chats import call, start_service, stop_service, turn  # noqa: E402
from dsink import paths  # noqa: E402

import target  # noqa: E402

PROFILE = target.PROFILE


def refused(method, path, body=None):
    try:
        value = call(method, path, body)
        return {"status": 200, "ok": value.get("ok", True), "error": value.get("error")}
    except urllib.error.HTTPError as error:
        try:
            detail = json.loads(error.read() or b"{}").get("error")
        except ValueError:
            detail = None
        return {"status": error.code, "ok": False, "error": detail}


def foreign_host():
    connection = http.client.HTTPConnection("127.0.0.1", 8238, timeout=10)
    connection.request("GET", "/api/state", headers={"Host": "evil.example"})
    status = connection.getresponse().status
    connection.close()
    return status


def splash_pid():
    out = subprocess.run(["/usr/sbin/lsof", "-t", "-nP", f"-iTCP:{target.PORT}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout.split()
    return int(out[0]) if out else None


def wait_idle(chat_id, limit=600):
    started = time.time()
    while time.time() - started < limit:
        value = call("GET", f"/api/chats/{chat_id}")
        if not value.get("progress"):
            return value["chat"]
        time.sleep(0.5)
    raise TimeoutError(chat_id)


def main(evidence):
    evidence = Path(evidence)
    evidence.mkdir(parents=True, exist_ok=True)
    log = evidence / "settings-service.log"
    trash = paths.CHATS / ".deleted"
    trash_before = sorted(p.name for p in trash.iterdir()) if trash.is_dir() else []
    report, created_chats, folder_id = {}, [], None
    child = start_service(log)
    try:
        original_mode = call("GET", "/api/state")["permissions"]["approval_mode"]
    except Exception:
        stop_service(child)
        raise
    try:
        # --- settings, then a restart ---
        report["full_auto_unconfirmed"] = refused("POST", "/api/permissions", {"mode": "full_auto"})
        report["set_mode"] = call("POST", "/api/permissions", {"mode": "safe_auto"})["permissions"]["approval_mode"]
        call("POST", "/api/select", {"profile": PROFILE})
        folder_id = call("POST", "/api/folders", {"name": "Settings check"})["folder"]["id"]
        chat = call("POST", "/api/chats", {"profile": PROFILE})["chat"]
        created_chats.append(chat["id"])
        call("POST", f"/api/chats/{chat['id']}/rename", {"title": "Settings check chat"})
        call("POST", f"/api/chats/{chat['id']}/organize", {"pinned": True, "starred": True, "tags": ["check"]})
        call("POST", f"/api/chats/{chat['id']}/folder", {"folder": folder_id})
        call("POST", f"/api/chats/{chat['id']}/archive", {"archived": True})
        stop_service(child)
        child = start_service(log)
        state = call("GET", "/api/state")
        listed = {c["id"]: c for c in call("GET", "/api/chats?archived=1").get("chats", [])} or {}
        record = call("GET", f"/api/chats/{chat['id']}")["chat"]
        folders = call("GET", "/api/folders").get("folders", [])
        report["after_restart"] = {"mode": state["permissions"]["approval_mode"], "selected": state.get("selected_profile"),
                                   "title": record.get("title"), "pinned": record.get("pinned"), "starred": record.get("starred"),
                                   "tags": record.get("tags"), "folder": record.get("folder"), "archived": record.get("archived"),
                                   "folder_listed": any(f.get("id") == folder_id for f in folders), "chat_listed": chat["id"] in listed}
        call("POST", "/api/permissions", {"mode": original_mode})
        call("POST", f"/api/chats/{chat['id']}/archive", {"archived": False})
        # --- refusals ---
        png = base64.b64encode(b"not an image at all").decode()
        big = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\0" * (9 << 20)).decode()
        report["refusals"] = {
            "unknown profile": refused("POST", "/api/select", {"profile": "qwen4-high"}),
            "unknown endpoint": refused("POST", "/api/nonexistent", {}),
            "unknown chat": refused("POST", "/api/chats/c00000000000000-000000/messages", {"text": "hi"}),
            "fake image": refused("POST", f"/api/chats/{chat['id']}/messages", {"text": "look", "images": [{"mimeType": "image/png", "data": png}]}),
            "oversized image": refused("POST", f"/api/chats/{chat['id']}/messages", {"text": "look", "images": [{"mimeType": "image/png", "data": big}]}),
            "delete without confirmation": refused("POST", f"/api/chats/{chat['id']}/delete", {"confirm": "yes"}),
        }
        report["foreign_host_status"] = foreign_host()
        # --- a second message while a reply runs ---
        call("POST", f"/api/chats/{chat['id']}/messages", {"text": "Count from 1 to 30, one number per line, no tools."})
        time.sleep(1)
        report["refusals"]["second message while answering"] = refused("POST", f"/api/chats/{chat['id']}/messages", {"text": "and again"})
        first = wait_idle(chat["id"])
        report["first_reply_role"] = first["messages"][-1]["role"]
        # --- model stopped ---
        call("POST", "/api/stop", {"wait": True})
        report["message_with_model_stopped"] = refused("POST", f"/api/chats/{chat['id']}/messages", {"text": "are you there?"})
        report["chat_after_stopped_message"] = wait_idle(chat["id"])["messages"][-1]["role"]
        report["restart_from_workstation"] = call("POST", "/api/switch", {"profile": PROFILE, "wait": True}).get("ok")
        # --- Splash killed in the middle of a reply ---
        call("POST", f"/api/chats/{chat['id']}/messages", {"text": "Write a 300-word story about a lighthouse keeper. No tools."})
        started = time.time()
        while time.time() - started < 120 and not (call("GET", f"/api/chats/{chat['id']}").get("progress") or {}).get("phase") in ("thinking", "answering"):
            time.sleep(0.3)
        time.sleep(2)
        victim = splash_pid()
        os.kill(victim, 9)
        killed = wait_idle(chat["id"], 300)
        report["after_kill"] = {"killed_pid": victim, "last_role": killed["messages"][-1]["role"], "last_text": killed["messages"][-1].get("text", "")[:240],
                                # two user messages were stored before this one's reply: "count", then this story
                                # ("are you there?" was refused while the model was stopped, so it is not in the chat)
                                "user_messages": len([m for m in killed["messages"] if m["role"] == "user"]),
                                "history_kept": len([m for m in killed["messages"] if m["role"] == "user"]) >= 2
                                and killed["messages"][0]["role"] == "user" and "Count from 1 to 30" in killed["messages"][0].get("text", ""),
                                "service_answering": bool(call("GET", "/api/state"))}
        report["restart_after_kill"] = call("POST", "/api/switch", {"profile": PROFILE, "wait": True}).get("ok")
        recovered = turn(chat["id"], "What is 6 times 7? Number only.")
        report["after_recovery"] = {"role": recovered["role"], "text": recovered["text"]}
        # --- the service stopped while an agent is answering ---
        call("POST", f"/api/chats/{chat['id']}/messages", {"text": "Write a 400-word story about a clockmaker. No tools."})
        time.sleep(8)
        stop_service(child)
        time.sleep(2)
        leftover = subprocess.run(["pgrep", "-f", chat["id"]], capture_output=True, text=True).stdout.split()
        child = start_service(log)
        interrupted = wait_idle(chat["id"])["messages"][-1]
        report["service_stopped_mid_reply"] = {"agent_processes_left": leftover, "last_role": interrupted["role"],
                                               "last_text": interrupted.get("text", "")[:200]}
    finally:
        try:
            call("POST", "/api/permissions", {"mode": original_mode})
            for cid in created_chats:
                call("POST", f"/api/chats/{cid}/delete", {"confirm": cid})
            if folder_id:
                call("POST", f"/api/folders/{folder_id}/delete", {})
            if trash.is_dir() and not trash_before and len([p for p in trash.iterdir() if p.is_dir()]) == len(created_chats):
                call("POST", "/api/chats-trash/empty", {"confirm": "empty trash"})
            report["mode_restored"] = call("GET", "/api/state")["permissions"]["approval_mode"]
        finally:
            stop_service(child)
    r, a = report["refusals"], report["after_restart"]
    checks = {
        "Full Auto refused without confirmation": report["full_auto_unconfirmed"]["status"] == 400,
        "approval mode persisted across a restart": a["mode"] == "safe_auto",
        "selected profile persisted": a["selected"] == PROFILE,
        "chat title, pin, star, tags, folder and archive persisted": a["title"] == "Settings check chat" and a["pinned"] and a["starred"]
        and a["tags"] == ["check"] and a["folder"] == folder_id and a["archived"] and a["folder_listed"],
        "unknown profile, endpoint and chat refused": r["unknown profile"]["status"] == 400 and r["unknown endpoint"]["status"] == 404
        and not r["unknown chat"]["ok"],
        "fake and oversized images refused": not r["fake image"]["ok"] and not r["oversized image"]["ok"],
        "delete without confirmation refused": not r["delete without confirmation"]["ok"],
        "foreign Host refused": report["foreign_host_status"] in (400, 403, 421),
        "second message while answering refused": not r["second message while answering"]["ok"],
        "a message with the model stopped fails cleanly": not report["message_with_model_stopped"]["ok"] or report["chat_after_stopped_message"] in ("error", "notice"),
        "model restarted from the Workstation": bool(report["restart_from_workstation"]),
        "Splash killed mid-reply: the chat records an error and keeps its history": report["after_kill"]["last_role"] in ("error", "notice")
        and report["after_kill"]["history_kept"] and report["after_kill"]["service_answering"],
        "after the restart the chat continues": bool(report["restart_after_kill"]) and report["after_recovery"]["role"] == "assistant"
        and "42" in (report["after_recovery"]["text"] or ""),
        "service stopped mid-reply: no agent process left, the chat says it was interrupted": not report["service_stopped_mid_reply"]["agent_processes_left"]
        and report["service_stopped_mid_reply"]["last_role"] == "error" and "Interrupted" in report["service_stopped_mid_reply"]["last_text"],
        "approval mode restored to Ask": report.get("mode_restored") == "ask",
    }
    report["checks"], report["ok"] = checks, all(checks.values())
    (evidence / "workstation-settings.json").write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps(checks, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
