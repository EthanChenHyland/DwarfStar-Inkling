"""M6: backup and restore with a real chat. In Inkling's own data root, through the Workstation service and the live
model: a chat with an attached image and a code word; `dsink backup`; restore into an empty temporary root (byte
comparison); delete the chat and empty it from the trash; `dsink restore --apply`; then a follow-up turn in the
restored chat must recall both the code word and the image (the agent session was restored too). A tampered copy and a
backup labelled as another product must be refused. The synthetic chat is removed at the end.

    PYTHONPATH=src python3 -B scripts/validate/backup_roundtrip.py EVIDENCE_DIR
"""
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

CODE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE / "src"))
sys.path.insert(0, str(CODE / "scripts/validate"))
os.environ.setdefault("DSINK_MODEL", "inkling2-mini")

from workstation_chats import call, start_service, stop_service, turn  # noqa: E402
from dsink import backup, paths  # noqa: E402
import target  # noqa: E402


def tree(root: Path) -> dict:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


def wait_reply(chat_id):
    while True:
        value = call("GET", f"/api/chats/{chat_id}")
        if not value.get("progress") and value["chat"]["messages"] and value["chat"]["messages"][-1]["role"] in ("assistant", "error"):
            return value["chat"]["messages"][-1].get("text", "")
        time.sleep(0.5)


def dsink(*args):
    out = subprocess.run([str(CODE / "bin/dsink"), *args], cwd=CODE, capture_output=True, text=True, timeout=600)
    return json.loads(out.stdout[out.stdout.index("{"):]) if "{" in out.stdout else {"ok": False, "stdout": out.stdout, "stderr": out.stderr}


def main(evidence):
    evidence = Path(evidence)
    evidence.mkdir(parents=True, exist_ok=True)
    scratch = paths.CACHE / "validate" / "m6"
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(parents=True)
    trash = paths.CHATS / ".deleted"
    trash_before = sorted(p.name for p in trash.iterdir()) if trash.is_dir() else []
    report, checks = {}, {}
    child = start_service(evidence / "backup-service.log")
    try:
        chat = call("POST", "/api/chats", {"profile": target.PROFILE})["chat"]
        cid = chat["id"]
        data = base64.b64encode((CODE / "tests/fixtures/vision/shapes.png").read_bytes()).decode()
        call("POST", f"/api/chats/{cid}/messages", {"text": "Remember the code word PELICAN-58. Which shape is on the left of this image? One sentence.",
                                                     "images": [{"mimeType": "image/png", "data": data}]})
        report["first_reply"] = wait_reply(cid)
    finally:
        stop_service(child)
    # What a backup is designed to keep of this chat (backup.collect): the record, its images and the agent's session
    # files. Everything else in the folder (agent caches, settings, locks) is recreatable and listed as excluded.
    whole = tree(paths.CHATS / cid)
    kept = {str(Path(src).relative_to(paths.CHATS / cid)) for _, src in backup.collect() if Path(src).is_relative_to(paths.CHATS / cid)}
    original = {k: v for k, v in whole.items() if k in kept}
    report["kept"], report["excluded"] = sorted(kept), sorted(set(whole) - kept)
    made = dsink("backup", "--out", str(scratch))
    zip_path = Path(made["backup"])
    checks["backup holds the chat"] = made.get("ok") and made.get("chats", 0) >= 1
    # 1. Restore into an empty root: the chat's files come back byte for byte.
    empty = scratch / "empty-root"
    fresh = backup.restore(zip_path, data=empty, check_service=False)
    checks["restore into an empty root is byte-identical"] = fresh["ok"] and len(original) >= 3 and tree(empty / "chats" / cid) == original
    # 2. Tampering and a foreign product are refused before anything is written.
    tampered = scratch / "tampered.zip"
    with zipfile.ZipFile(zip_path) as src, zipfile.ZipFile(tampered, "w") as dst:
        for item in src.infolist():
            blob = src.read(item.filename)
            if item.filename.endswith("chat.json"):
                blob = blob.replace(b"PELICAN-58", b"PELICAN-59")
            dst.writestr(item, blob)
    foreign = scratch / "foreign.zip"
    with zipfile.ZipFile(zip_path) as src, zipfile.ZipFile(foreign, "w") as dst:
        for item in src.infolist():
            blob = src.read(item.filename)
            if item.filename == "manifest.json":
                m = json.loads(blob)
                m["product"] = "DwarfStar Q4"
                blob = json.dumps(m).encode()
            dst.writestr(item, blob)
    refusals = {}
    for name, path in (("tampered", tampered), ("foreign product", foreign)):
        try:
            backup.read(path)
            refusals[name] = "ACCEPTED"
        except ValueError as error:
            refusals[name] = str(error)[:160]
    report["refusals"] = refusals
    checks["a tampered backup is refused"] = refusals["tampered"] != "ACCEPTED"
    checks["another product's backup is refused"] = refusals["foreign product"] != "ACCEPTED"
    # 3. Lose the chat in the real root, restore it, and continue it.
    child = start_service(evidence / "backup-service.log")
    try:
        call("POST", f"/api/chats/{cid}/delete", {"confirm": cid})
        if trash.is_dir() and sorted(p.name for p in trash.iterdir() if p.name not in trash_before) and \
                len([p for p in trash.iterdir() if p.is_dir()]) == 1:
            call("POST", "/api/chats-trash/empty", {"confirm": "empty trash"})
        checks["the chat was gone before the restore"] = not (paths.CHATS / cid).exists()
    finally:
        stop_service(child)
    applied = dsink("restore", str(zip_path), "--apply")
    report["restore"] = applied
    checks["restore --apply brought the chat back"] = applied.get("ok") and cid in applied.get("chats_added", []) and tree(paths.CHATS / cid) == original
    child = start_service(evidence / "backup-service.log")
    try:
        follow = turn(cid, "What was the code word I gave you, and what colour was the circle? Answer in a few words.")
        report["follow_up"] = follow["text"]
        checks["the restored chat continues with its memory"] = "PELICAN-58" in (follow["text"] or "").upper() and "red" in (follow["text"] or "").lower()
        call("POST", f"/api/chats/{cid}/delete", {"confirm": cid})
        if trash.is_dir() and len([p for p in trash.iterdir() if p.is_dir()]) == 1 and not trash_before:
            call("POST", "/api/chats-trash/empty", {"confirm": "empty trash"})
    finally:
        stop_service(child)
    report["checks"], report["ok"] = checks, all(checks.values())
    (evidence / "backup-roundtrip.json").write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps(checks, indent=1), "\nfollow-up:", report.get("follow_up"))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
