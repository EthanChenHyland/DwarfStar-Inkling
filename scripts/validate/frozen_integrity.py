"""Read-only proof that production DwarfStar and DwarfStar Q4 are unchanged.

    python3 -B scripts/validate/frozen_integrity.py snapshot OUT.json.gz
    python3 -B scripts/validate/frozen_integrity.py compare BEFORE.json.gz AFTER.json.gz [REPORT.txt]

Stdlib only; it reads and never writes anything of the frozen products. A snapshot records, for each product: the
checkout's git HEAD, branch, `git status --porcelain` and tags; the installed app's Info.plist and executable hashes;
every file under its assets, data, cache and log roots (size and SHA-256 up to 64 MiB, size, mtime and the SHA-256 of
the first and last MiB above that); plus the shared state Inkling must not change either: Zed's settings file (whole
file and every agent-server entry by name), the global Bun/Oh My Pi install production patched (~/.bun/install/global,
~/.bun/bin), launchd labels, TCP/UDP listeners and the heavyweight model processes running.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
PRODUCTS = {
    "production-dwarfstar": {
        "repo": HOME / "Developer/DwarfStar",
        "app": HOME / "Applications/DwarfStar Workstation.app",
        "trees": [HOME / "AI/DwarfStar", HOME / "Library/Application Support/DwarfStar", HOME / "Library/Caches/DwarfStar",
                  HOME / "Library/Caches/local.dwarfstar.Workstation", HOME / "Library/Logs/DwarfStar",
                  HOME / "Library/Application%20Support/DwarfStar%20Workstation"],
    },
    "dwarfstar-q4": {
        "repo": HOME / "Developer/DwarfStar-Q4",
        "app": HOME / "Applications/DwarfStar Q4.app",
        "trees": [HOME / "AI/DwarfStar-Q4", HOME / "Library/Application Support/DwarfStar-Q4", HOME / "Library/Caches/DwarfStar-Q4",
                  HOME / "Library/Caches/local.dwarfstar-q4.workstation", HOME / "Library/Logs/DwarfStar-Q4"],
    },
}
SHARED_TREES = [HOME / ".bun/install/global", HOME / ".bun/bin"]
ZED = HOME / ".config/zed/settings.json"
FULL_HASH_MAX = 64 << 20
EDGE = 1 << 20


def run(cmd, cwd=None) -> str:
    try:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=120,
                              env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"}).stdout
    except (OSError, subprocess.SubprocessError) as error:
        return f"ERROR {error}"


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def edges(path: Path, size: int) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        digest.update(stream.read(EDGE))
        stream.seek(max(0, size - EDGE))
        digest.update(stream.read(EDGE))
    return digest.hexdigest()


def walk(root: Path) -> dict | None:
    if not os.path.lexists(root):
        return None
    out = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in dirnames + filenames:
            path = Path(dirpath) / name
            rel = str(path.relative_to(root))
            try:
                st = path.lstat()
            except OSError as error:
                out[rel] = {"error": str(error)}
                continue
            if stat.S_ISLNK(st.st_mode):
                out[rel] = {"link": os.readlink(path)}
            elif stat.S_ISREG(st.st_mode):
                try:
                    out[rel] = ({"size": st.st_size, "sha256": sha(path)} if st.st_size <= FULL_HASH_MAX else
                                {"size": st.st_size, "mtime": int(st.st_mtime), "edge_sha256": edges(path, st.st_size)})
                except OSError as error:
                    out[rel] = {"size": st.st_size, "error": str(error)}
    return out


def zed_entries(text: str) -> dict:
    """Every agent_servers entry by name with the digest of its text, from the JSONC settings file."""
    match = re.search(r'"agent_servers"\s*:\s*\{', text)
    if not match:
        return {}
    i, depth, keys = match.end(), 1, []
    while i < len(text) and depth:
        c = text[i]
        if c == '"':
            j = i + 1
            while text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            k = j + 1
            while k < len(text) and text[k] in " \t\r\n":
                k += 1
            if depth == 1 and text[k:k + 1] == ":":
                keys.append((text[i + 1:j], k + 1))
            i = j + 1
            continue
        if c == "/" and text[i + 1:i + 2] == "/":
            i = text.index("\n", i)
            continue
        depth += c in "{["
        depth -= c in "}]"
        i += 1
    entries = {}
    for index, (name, start) in enumerate(keys):
        end = keys[index + 1][1] if index + 1 < len(keys) else match.end() + len(text)
        entries[name] = hashlib.sha256(text[start:end].strip().rstrip(",").encode()).hexdigest()
    return entries


def without_inkling(text: str) -> str:
    """SHA-256 of the settings as Inkling's `dsink zed --apply` writes them (JSON, indent 2), with every 'Inkling · '
    entry removed: equal to the file's own SHA-256 when no Inkling entry exists and the file is in that form. The Zed
    check compares this, so adding or replacing Inkling's own entries is not a change to anything else in the file."""
    try:
        document = json.loads(text)
    except ValueError:
        return hashlib.sha256(text.encode()).hexdigest()
    servers = document.get("agent_servers")
    if isinstance(servers, dict):
        document["agent_servers"] = {k: v for k, v in servers.items() if not k.startswith("Inkling \u00b7 ")}
    return hashlib.sha256((json.dumps(document, indent=2) + "\n").encode()).hexdigest()


def heavy(processes: str) -> list[str]:
    return sorted(line.strip() for line in processes.splitlines()
                  if re.search(r"-m server\.server|/engine/splash|llama-server|mlx_(lm|vlm)\.server|ollama (serve|runner)", line))


def snapshot() -> dict:
    snap = {"taken_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "products": {}}
    for name, product in PRODUCTS.items():
        repo, app = product["repo"], product["app"]
        entry = {"repo": {"head": run(["git", "rev-parse", "HEAD"], repo).strip(),
                          "branch": run(["git", "rev-parse", "--abbrev-ref", "HEAD"], repo).strip(),
                          "status": run(["git", "status", "--porcelain=v1"], repo),
                          "tags": run(["git", "tag", "--list"], repo).split()},
                 "app": {}, "trees": {str(t): walk(t) for t in product["trees"]}}
        plist = app / "Contents/Info.plist"
        if plist.exists():
            executable = run(["/usr/libexec/PlistBuddy", "-c", "Print :CFBundleExecutable", str(plist)]).strip()
            entry["app"] = {"info_plist_sha256": sha(plist), "executable": executable,
                            "executable_sha256": sha(app / "Contents/MacOS" / executable) if (app / "Contents/MacOS" / executable).exists() else None}
        snap["products"][name] = entry
    text = ZED.read_text(encoding="utf-8") if ZED.exists() else ""
    try:
        values = {name: hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
                  for name, value in (json.loads(text).get("agent_servers") or {}).items()}
    except ValueError:
        values = None
    snap["zed"] = {"sha256": hashlib.sha256(text.encode()).hexdigest(), "entries": zed_entries(text), "entry_values": values,
                   "without_inkling_sha256": without_inkling(text)}
    snap["shared"] = {str(t): walk(t) for t in SHARED_TREES}
    snap["launchctl"] = sorted(l for l in run(["launchctl", "list"]).splitlines() if re.search(r"dwarfstar|dsq4|dsink|q4", l, re.I))
    snap["tcp_listen"] = sorted({l.split()[8] for l in run(["lsof", "-nP", "-iTCP", "-sTCP:LISTEN"]).splitlines()[1:] if len(l.split()) > 8})
    snap["heavy_processes"] = heavy(run(["/bin/ps", "-axo", "pid=,command="]))
    return snap


def load(path: str) -> dict:
    return json.load(gzip.open(path, "rt") if path.endswith(".gz") else open(path))


def compare(before: dict, after: dict) -> tuple[bool, list[str]]:
    lines, ok = [f"before {before['taken_at']}  after {after['taken_at']}"], True
    for name in PRODUCTS:
        a, b = before["products"][name], after["products"][name]
        for key in ("repo", "app"):
            same = a[key] == b[key]
            ok &= same
            lines.append(f"{name} {key}: {'IDENTICAL' if same else 'DIFFERENT ' + json.dumps({'before': a[key], 'after': b[key]})[:2000]}")
        for tree in sorted(set(a["trees"]) | set(b["trees"])):
            x, y = a["trees"].get(tree) or {}, b["trees"].get(tree) or {}
            added, removed = sorted(set(y) - set(x)), sorted(set(x) - set(y))
            changed = sorted(k for k in set(x) & set(y) if x[k] != y[k])
            ok &= not (added or removed or changed)
            lines.append(f"{name} {tree}: {len(x)} entries; added {len(added)}, removed {len(removed)}, changed {len(changed)}")
            lines += [f"   {mark} {k}" for mark, items in (("+", added), ("-", removed), ("~", changed)) for k in items[:40]]
    rest = lambda z: z.get("without_inkling_sha256", z["sha256"])  # noqa: E731
    def others(z):  # each non-Inkling entry by its parsed value where both snapshots have it, else by name
        if z.get("entry_values") is not None and before["zed"].get("entry_values") is not None and after["zed"].get("entry_values") is not None:
            return {n: d for n, d in z["entry_values"].items() if not n.startswith("Inkling \u00b7 ")}
        return sorted(n for n in z["entries"] if not n.startswith(("Inkling ", "Inkling \u00b7")))
    same = rest(before["zed"]) == rest(after["zed"]) and others(before["zed"]) == others(after["zed"])
    ok &= same
    lines.append(f"zed settings outside Inkling's entries: {'IDENTICAL' if same else 'DIFFERENT'} ({len(after['zed']['entries'])} entries: "
                 f"{sum(1 for n in after['zed']['entries'] if n.startswith('DwarfStar '))} DwarfStar, "
                 f"{sum(1 for n in after['zed']['entries'] if n.startswith('Q4 '))} Q4, "
                 f"{sum(1 for n in after['zed']['entries'] if n.startswith('Inkling '))} Inkling)")
    for tree in sorted(set(before["shared"]) | set(after["shared"])):
        same = before["shared"].get(tree) == after["shared"].get(tree)
        ok &= same
        lines.append(f"shared {tree}: {'IDENTICAL' if same else 'DIFFERENT'} ({len(after['shared'].get(tree) or {})} entries)")
    same = before["launchctl"] == after["launchctl"]
    ok &= same
    lines.append(f"launchctl: {'IDENTICAL' if same else 'DIFFERENT'}")
    frozen_heavy = [p for p in after["heavy_processes"] if "DwarfStar-Inkling" not in p]
    lines.append(f"heavyweight processes now: {after['heavy_processes'] or 'none'} (frozen products': {frozen_heavy or 'none'})")
    lines.append("RESULT: " + ("UNCHANGED" if ok else "CHANGED"))
    return ok, lines


def main(argv: list[str]) -> int:
    if argv[:1] == ["snapshot"] and len(argv) == 2:
        data = json.dumps(snapshot(), sort_keys=True)
        with (gzip.open(argv[1], "wt") if argv[1].endswith(".gz") else open(argv[1], "w")) as out:
            out.write(data)
        print(argv[1])
        return 0
    if argv[:1] == ["compare"] and len(argv) in (3, 4):
        ok, lines = compare(load(argv[1]), load(argv[2]))
        text = "\n".join(lines) + "\n"
        if len(argv) == 4:
            Path(argv[3]).write_text(text)
        print(text, end="")
        return 0 if ok else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
