"""DwarfStar Inkling's own pinned Oh My Pi agent runtime, in <assets>/Tools/omp.

Production DwarfStar runs the agent from the global Bun install (~/.bun/install/global), which it patched and whose
bundle hash it pins; touching it would stop production's agent. Inkling therefore keeps a separate copy and never resolves
the agent from the global install or from $PATH (dsink.paths.omp, dsink.paths.omp_packages).

    dsink agent-runtime                  report: location, version, provenance, Inkling patch state, integrity
    dsink agent-runtime acquire [--yes]  a new Mac's path: install the pinned tree from acp/omp-lock (bun install
                                        --frozen-lockfile into Inkling's cache, Inkling-only Bun caches, no global install),
                                        check it against the pin, import it and apply Inkling's approval patch. Without
                                        --yes it prints the plan and changes nothing
    dsink agent-runtime import SOURCE   copy a known-good tree the user names (only read) into <assets>/Tools/omp;
                                        refuses if the copy exists, and refuses any source inside production DwarfStar
                                        (the global install it patched) or DwarfStar Q4 (its own copy). Writes PROVENANCE.json with
                                        the source path and the SHA-256 of every file, before and after the copy
    dsink agent-runtime verify           re-hash the copy: every file must match the import except dist/cli.js,
                                        which must match Inkling's own patch record and the pinned patched hash
                                        (acp/omp-patch.json); and the imported tree must be the pinned one
                                        (acp/omp-lock/pin.json)

The copy is an APFS clone (cp -c), so it is independent of the source: Inkling's later edits to its copy never reach it.
The pin is the tree Inkling was validated with (M0-M13), excluding dist/cli.js, whose stock and patched hashes
acp/omp-patch.json pins; so a tree imported from the global install and one acquired from the lockfile verify alike.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from dsink import paths

PROVENANCE = "PROVENANCE.json"
PACKAGE = "@oh-my-pi/pi-coding-agent"
VERSION = "18.4.5"
CLI = Path("node_modules") / PACKAGE / "dist/cli.js"


LOCK = paths.CODE / "acp" / "omp-lock"


def pin() -> dict:
    return json.loads((LOCK / "pin.json").read_text())


def tree_without_cli(manifest: dict[str, str]) -> tuple[str, int]:
    """The pinned identity of a tree: digest and count of every file except PROVENANCE.json and dist/cli.js."""
    rest = {k: v for k, v in manifest.items() if k not in (str(CLI), PROVENANCE)}
    return manifest_digest(rest), len(rest)


def pin_state(manifest: dict[str, str]) -> str:
    digest, count = tree_without_cli(manifest)
    expected = pin()
    return "matches" if (digest, count) == (expected["tree_sha256_without_cli"], expected["files_without_cli"]) else \
        f"differs ({count} files, {digest[:12]}; pinned {expected['files_without_cli']}, {expected['tree_sha256_without_cli'][:12]})"


def foreign_source(source: Path) -> str | None:
    """Why ``source`` may not be imported, if it may not: anything inside a frozen product (the global install production
    DwarfStar patched, DwarfStar Q4's own copy under ~/AI/DwarfStar-Q4/Tools/omp) is never Inkling's to copy. Inkling's
    agent comes only from its own lockfile (`acquire`) or from a tree the user names outside both products."""
    from dsink.identity import overlaps_frozen, owner_of

    found = overlaps_frozen(source)
    if found is not None:
        return f"{source} is inside {owner_of(found)} ({found}); DwarfStar Inkling never copies another product's agent"
    return None


def tree_manifest(root: Path) -> dict[str, str]:
    """relative path -> SHA-256 for every regular file (symbolic links recorded by their target)."""
    manifest = {}
    for directory, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            path = Path(directory) / name
            relative = str(path.relative_to(root))
            if path.is_symlink():
                manifest[relative] = "link:" + os.readlink(path)
                continue
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1 << 20), b""):
                    digest.update(chunk)
            manifest[relative] = digest.hexdigest()
    return manifest


def manifest_digest(manifest: dict[str, str]) -> str:
    return hashlib.sha256("".join(f"{k}\t{v}\n" for k, v in sorted(manifest.items())).encode()).hexdigest()


def import_from(source: Path, target: Path | None = None) -> dict:
    if source is None:
        raise ValueError("name the tree to import; Inkling's own agent normally comes from `bin/dsink agent-runtime acquire --yes`")
    source = Path(source)
    refused = foreign_source(source)
    if refused:
        raise ValueError(refused)
    target = paths.require_isolated(Path(target or paths.AGENT_RUNTIME), "The agent runtime target")
    if target.exists():
        raise FileExistsError(f"{target} exists; DwarfStar Inkling never overwrites its agent runtime (move it away to re-import)")
    package = json.loads((source / "node_modules" / PACKAGE / "package.json").read_text())
    if package.get("version") != VERSION:
        raise ValueError(f"the source holds {PACKAGE} {package.get('version')}; DwarfStar Inkling pins {VERSION}")
    before = tree_manifest(source)
    state = pin_state(before)
    if state != "matches":  # fail closed: a tree with anyone's edits outside dist/cli.js is never imported (M15)
        raise ValueError(f"the source tree {state} (acp/omp-lock/pin.json); nothing was copied. "
                         "`bin/dsink agent-runtime acquire --yes` installs the pinned tree")
    partial = target.with_name(target.name + ".partial")
    if partial.exists():
        raise FileExistsError(f"{partial} exists from an interrupted import; remove it first")
    partial.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["/bin/cp", "-c", "-R", "-p", str(source), str(partial)], check=True)  # APFS clone; reads the source only
    copied = tree_manifest(partial)
    after = tree_manifest(source)
    if before != after:
        raise RuntimeError("the source changed during the import; the partial copy is left for inspection")
    if copied != before:
        raise RuntimeError("the copy differs from the source; the partial copy is left for inspection")
    copied.pop(PROVENANCE, None)  # a source that is itself an Inkling copy carries its own record; this import writes a new one
    record = {
        "schema": 1, "product": "dwarfstar-inkling", "package": PACKAGE, "version": VERSION,
        "source": str(source), "imported_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "files": len(copied), "tree_sha256": manifest_digest(copied),
        "source_cli_sha256": copied[str(CLI)], "pin": pin_state(copied),
        "note": "Copied (APFS clone) from the source, which was only read. If the source is the global install production "
                "DwarfStar patched, its dist/cli.js carries production's edits; `dsink agent-patch --apply` reverts them in "
                "Inkling's copy (to the exact stock bundle) and applies Inkling's own. Every other file must stay byte-identical to "
                "this manifest and to the pin (acp/omp-lock/pin.json).",
        "manifest": copied,
    }
    (partial / PROVENANCE).write_text(json.dumps(record, indent=1) + "\n")
    partial.rename(target)
    return {k: v for k, v in record.items() if k != "manifest"} | {"target": str(target)}


def provenance(target: Path | None = None) -> dict | None:
    try:
        return json.loads((Path(target or paths.AGENT_RUNTIME) / PROVENANCE).read_text())
    except (OSError, ValueError):
        return None


def verify(target: Path | None = None) -> dict:
    """Every imported file unchanged except dist/cli.js; that one must be Inkling's patched bundle as recorded."""
    from dsink import agent_patch

    target = Path(target or paths.AGENT_RUNTIME)
    record = provenance(target)
    if record is None:
        return {"ok": False, "state": "missing", "target": str(target), "remedy": "bin/dsink agent-runtime import"}
    current = tree_manifest(target)
    current.pop(PROVENANCE, None)
    expected = dict(record["manifest"])
    changed = sorted(k for k in set(current) | set(expected) if current.get(k) != expected.get(k) and k != str(CLI))
    cli = target / CLI
    try:
        runtime = json.loads((paths.SHARED_CONFIG / agent_patch.RUNTIME_RECORD).read_text())
    except (OSError, ValueError):
        runtime = None
    cli_sha = current.get(str(CLI))
    cli_state = agent_patch.state(cli.read_text(encoding="utf-8")) if cli.is_file() else "missing"
    recorded = bool(runtime) and runtime.get("cli_sha256") == cli_sha and Path(runtime.get("cli", "")) == Path(os.path.realpath(cli))
    pinned = pin_state(expected)
    cli_pin = "matches" if cli_sha == agent_patch.spec()["patched_sha256"] else "differs"  # the exact pinned patched bundle
    return {"ok": not changed and cli_state == "patched" and recorded and pinned == "matches" and cli_pin == "matches",
            "target": str(target), "version": record["version"], "files": len(expected), "changed_files": changed[:20],
            "pin": pinned, "cli_pin": cli_pin, "cli_state": cli_state,
            "cli_sha256": cli_sha, "inkling_record": "matches" if recorded else ("stale" if runtime else "missing"),
            "source": record["source"], "source_cli_sha256": record["source_cli_sha256"]}


def report() -> dict:
    record = provenance()
    if record is None:
        return {"ok": False, "state": "not imported", "target": str(paths.AGENT_RUNTIME),
                "remedy": "bin/dsink agent-runtime import, then bin/dsink agent-patch --apply"}
    from dsink import agent_patch

    cli = paths.AGENT_RUNTIME / CLI
    state = agent_patch.state(cli.read_text(encoding="utf-8")) if cli.is_file() else "missing"
    return {"ok": state == "patched", "state": state, "target": str(paths.AGENT_RUNTIME), "version": record["version"],
            "imported_utc": record["imported_utc"], "source": record["source"], "files": record["files"]}


def acquire(yes: bool = False, target: Path | None = None, bun: Path | None = None) -> dict:
    """Reproduce the pinned tree on a Mac that has no usable source: `bun install --frozen-lockfile` of acp/omp-lock in
    an Inkling cache folder, with Bun's install cache and HOME inside Inkling's cache too (never ~/.bun/install/*), then check the
    result against the pin before importing it. Nothing is imported unless it matches; an existing copy is never
    replaced. The work folder is recreatable and is removed after a successful import."""
    target = paths.require_isolated(Path(target or paths.AGENT_RUNTIME), "The agent runtime target")
    bun = Path(bun or paths.bun())
    expected = pin()
    work = paths.require_isolated(paths.CACHE / "agent-runtime-acquire", "The agent runtime work folder")
    plan = {"package": expected["package"], "version": expected["version"], "lockfile_sha256": expected["lockfile_sha256"],
            "files": expected["files_without_cli"] + 1, "target": str(target), "work": str(work), "bun": str(bun),
            "network": "the npm registry (packages named and integrity-pinned by bun.lock)"}
    if target.exists():
        return {"ok": True, "result": "already present", **plan, "verify": "bin/dsink agent-runtime verify"}
    for name, key in (("bun.lock", "lockfile_sha256"), ("package.json", "package_json_sha256")):
        if hashlib.sha256((LOCK / name).read_bytes()).hexdigest() != expected[key]:
            raise ValueError(f"acp/omp-lock/{name} does not match its pin")
    if not yes:
        return {"ok": True, "result": "plan (nothing changed; add --yes)", **plan}
    if not bun.is_file():
        raise FileNotFoundError(f"Bun is required ({bun}); install it, then run this again")
    import shutil

    if work.exists():  # a previous attempt's folder: Inkling's own recreatable cache, never an asset
        shutil.rmtree(work)
    source, home = work / "omp", work / "home"
    source.mkdir(parents=True)
    home.mkdir()
    for name in ("package.json", "bun.lock"):
        shutil.copy2(LOCK / name, source / name)
    env = {"PATH": f"{bun.parent}:/usr/bin:/bin", "HOME": str(home), "BUN_INSTALL": str(home / ".bun"),
           "BUN_INSTALL_CACHE_DIR": str(paths.CACHE / "bun-install-cache"), "NO_COLOR": "1"}
    result = subprocess.run([str(bun), "install", "--frozen-lockfile", "--no-progress"], cwd=source, env=env,
                            capture_output=True, text=True, timeout=1800)
    if result.returncode:
        raise RuntimeError(f"bun install failed ({result.returncode}): {(result.stderr or result.stdout).strip()[-400:]}; "
                           f"the work folder {work} is left for inspection")
    state = pin_state(tree_manifest(source))
    if state != "matches":
        raise RuntimeError(f"the installed tree {state}; nothing was imported and {work} is left for inspection")
    imported = import_from(source, target)
    from dsink import agent_patch

    patched = agent_patch.apply()
    shutil.rmtree(work, ignore_errors=True)
    return {"ok": True, "result": "acquired", **plan, "imported": {k: imported[k] for k in ("files", "tree_sha256", "pin")},
            "patch": patched}


def main(argv: list[str]) -> int:
    try:
        if argv[:1] == ["acquire"]:
            result = acquire(yes="--yes" in argv)
        elif argv[:1] == ["import"]:
            result = {"ok": True, **import_from(Path(argv[1]) if len(argv) > 1 else None)}  # refuses a missing or frozen source
        elif argv[:1] == ["verify"]:
            result = verify()
        else:
            result = report()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(json.dumps({"ok": False, "error": str(error)}, indent=1))
        return 1
    print(json.dumps(result, indent=1))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
