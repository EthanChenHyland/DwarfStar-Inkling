"""`dsink setup`: bring this Mac's DwarfStar Inkling installation to the checkout's state, then say whether it is ready.

    dsink setup              do what is needed (each step is skipped when already done)
    dsink setup --dry-run    report what would be done; change nothing
    dsink setup --rebuild-app   rebuild the Workstation app even when the installed one is current

Steps, in order: create Inkling's own roots and asset folders and the generated configuration (shared, once per Mac);
apply Inkling's approval patch to Inkling's own agent copy (<assets>/Tools/omp) if it is there and not patched; verify this
checkout's own links (acp/vendor/omp, agent-tools/state, agent-tools/cache) on every run, creating or repairing them
(a real file in a link's place is refused, never replaced); build and install
~/Applications/DwarfStar Inkling.app if it is missing, from another checkout or another version; then run the doctor.

What it never does: touch production DwarfStar (its checkout, roots, app, runtime, data or the global agent install
it patched); write the real Zed settings (only `dsink zed --apply` does); download a model, a runtime, the agent or
anything else (each has its own explicit, verified `acquire` command); run Splash's global installer. A missing model or runtime is reported as expected and not installed.
Every path it writes is an Inkling path, checked against production's roots. Running it twice changes nothing the second time.
"""
from __future__ import annotations

import json
import plistlib
import subprocess
import sys
from pathlib import Path

from dsink import __version__, catalog, diagnostics, paths
from dsink.identity import BUNDLE_ID, require_isolated

APP = paths.workstation_app()  # ~/Applications/DwarfStar Inkling.app; refused if it overlaps production's app


def app_status(app: Path = APP) -> dict:
    """Whether the installed Workstation app belongs to this checkout and this version."""
    try:
        info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    except (OSError, plistlib.InvalidFileException):
        return {"installed": False, "current": False, "why": "not installed"}
    reasons = []
    if info.get("CFBundleShortVersionString") != __version__:
        reasons.append(f"version {info.get('CFBundleShortVersionString')}, this checkout is {__version__}")
    if info.get("CFBundleIdentifier") != BUNDLE_ID:
        reasons.append(f"bundle identifier {info.get('CFBundleIdentifier')!r}, expected {BUNDLE_ID}")
    if Path(info.get("DwarfStarInklingHome", "")).resolve() != paths.CODE.resolve():
        reasons.append("built from another checkout")
    if not info.get("CFBundleIconFile"):
        reasons.append("built before the app icon")
    return {"installed": True, "current": not reasons, "why": "; ".join(reasons) or "current",
            "version": info.get("CFBundleShortVersionString"), "revision": info.get("DwarfStarInklingRevision")}


def _run(argv: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True, cwd=paths.CODE)


def run(dry_run: bool = False, rebuild_app: bool = False) -> dict:
    steps = []

    def step(name: str, needed: bool, action, detail: str) -> None:
        if not needed:
            steps.append({"step": name, "result": "already done", "detail": detail})
            return
        if dry_run:
            steps.append({"step": name, "result": "would run", "detail": detail})
            return
        try:
            outcome = action()
            steps.append({"step": name, "result": "done", "detail": outcome or detail})
        except Exception as error:  # reported, and setup goes on to the checks that explain it
            steps.append({"step": name, "result": "failed", "detail": str(error)})

    # 1. roots and generated configuration (idempotent: rewrites only what differs)
    from dsink import instance

    folders = [paths.DATA, paths.CACHE, paths.LOGS, paths.ASSETS, paths.MODELS, paths.RUNTIMES, paths.SPLASH_SOURCES,
               paths.TOOLS, paths.MANIFESTS, paths.BACKUP_ROOT]
    missing_roots = [str(r) for r in folders if not r.is_dir()]
    drift = {m: instance.check(m) for m in catalog.models()}

    def generate():
        for root in folders:
            require_isolated(root, "A setup folder").mkdir(parents=True, exist_ok=True)
        for model_id in catalog.models():
            instance.generate(model_id)
        return "roots and per-model configuration written"

    step("Configuration", bool(missing_roots) or any(drift.values()), generate,
         "roots exist; generated configuration matches the catalog")

    # 1b. the start gate's record of the verified model files (assets.json in the data root). Acquisition writes it; a new
    # data root pointed at files already acquired (a second checkout, a restored Mac) has none, and the model would not start.
    for model_id in catalog.models():
        # Complete = acquisition's own completion marker in every asset directory (setup never imports acquisition).
        complete = all((Path(p) / catalog.COMPLETE).is_file() for p in catalog.asset_paths(model_id).values())
        if not complete:
            continue
        try:
            instance.assets_current(model_id)
            stale = False
        except (OSError, RuntimeError):
            stale = True

        def verify(model_id=model_id):
            record = instance.verify_assets(model_id)
            if not record["verified"]:
                raise RuntimeError("; ".join(record["errors"]))
            return f"{len(record['files'])} files verified against the catalog"

        step(f"Model files ({model_id})", stale, verify, "verified; the start check's record matches the installed files")

    # 2. the agent's approval scoping
    from dsink import agent_patch

    patch = agent_patch.report()
    if patch["state"] == "missing":
        steps.append({"step": "Agent runtime", "result": "not imported",
                      "detail": "Inkling's own agent copy is missing; run `bin/dsink agent-runtime acquire --yes` (setup never copies or installs it)"})
    else:
        step("Agent approval patch", not patch["ok"] and patch["state"] in ("stock", "dwarfstar-patched", "patched"),
             lambda: f"applied to Inkling's copy ({agent_patch.apply()['after']})", f"Inkling agent {patch['state']}; permission record {patch.get('runtime_record')}")

    # 3. this checkout's own links: verified on every run, whatever the shared state says (M15)
    if instance.temporary_roots():
        steps.append({"step": "Checkout links", "result": "skipped (temporary roots)",
                      "detail": "roots overridden in the environment: this checkout's links belong to its configured roots"})
    else:
        links = instance.ensure_checkout_links(apply=False)
        # Until Inkling's own agent copy is installed (the agent milestone), the vendor link has nothing to point at:
        # that is deferred, not a failure, and the other links are still made.
        deferred = [r for r in links if r["link"] == instance.VENDOR_LINK and r["action"] == "unavailable"
                    and not paths.omp().exists()]
        links = [r for r in links if r not in deferred]
        if deferred:
            steps.append({"step": "Agent sources link", "result": "deferred",
                          "detail": f"{instance.VENDOR_LINK}: Inkling's own agent copy is not installed (agent milestone)"})
        blocked = [r for r in links if r["action"] in ("refused", "unavailable")]
        if blocked:
            steps.append({"step": "Checkout links", "result": "failed",
                          "detail": "; ".join(f"{r['link']}: {r['detail']}" for r in blocked)})
        else:
            def link():
                done = [r for r in instance.link_agent_tool_data() if r["action"] in ("created", "repaired")]
                return ", ".join(f"{r['link']} {r['action']}" for r in done) or "already correct"

            step("Checkout links", any(r["action"] != "none" for r in links), link,
                 f"{', '.join(r['link'] for r in links)} point at this Mac's Inkling roots and agent")

    # 4. Zed's agent entries
    from dsink import zed

    zed_cli = paths.zed_cli()
    try:
        entries = zed.check() if zed_cli.exists() else None
    except (OSError, ValueError):
        entries = None
    steps.append({"step": "Zed entries", "result": "skipped (explicit)",
                  "detail": "setup never writes the Zed settings" + ("" if not zed_cli.exists() else
                            "; Inkling entries present" if entries and entries["ok"] else
                            f"; Inkling entries present, bound to the Inkling checkout at {diagnostics.safe_path(Path(entries['bound_to']))}" if entries and entries.get("bound_to") else
                            "; run `bin/dsink zed --apply` to add the 'Inkling · ' entries")})

    # 5. the Workstation app
    app = app_status()
    swiftc = Path("/usr/bin/swiftc").exists()

    def build_app():
        result = _run([sys.executable, str(paths.CODE / "app" / "workstation" / "build.py"), "--install", str(require_isolated(APP, "The app"))])
        if result.returncode:
            raise RuntimeError((result.stderr or result.stdout).strip().splitlines()[-1])
        built = json.loads(result.stdout[result.stdout.index("{"):])
        return f"installed {built['version']} ({built['revision']})" + (f"; previous bundle kept at {diagnostics.safe_path(built['rollback'])}" if built.get("rollback") else "")

    step("Workstation app", swiftc and (rebuild_app or not app["current"]), build_app,
         f"{app.get('version')} ({app.get('revision')}) is current" if app["current"] else ("needs the Xcode command-line tools" if not swiftc else app["why"]))

    # 6. the checks
    rows = diagnostics.checks()
    return {"version": __version__, "revision": diagnostics.version_info()["revision"], "dry_run": dry_run, "steps": steps,
            "checks": rows, "summary": diagnostics.summary(rows), "app": app_status()}


def status_lines(result: dict) -> list[str]:
    rows = {r["name"]: r for r in result["checks"]}
    level = lambda row: {"ok": "ready", "pending": "not yet validated or deferred", "warn": "optional", "error": "needs a fix"}[row["level"]] if row else "unknown"  # noqa: E731
    lines = [f"DwarfStar Inkling {result['version']}" + (f" ({result['revision']})" if result["revision"] else "")]
    isolation = [r for r in result["checks"] if r["group"] == "Isolation"]
    lines.append(f"  {'Isolation':<13} " + ("ready" if all(r["level"] == "ok" for r in isolation) else
                                           "PROBLEM: " + "; ".join(r["name"] for r in isolation if r["level"] != "ok")))
    runtime = next((r for r in result["checks"] if r["name"].startswith("Runtime ")), None)
    lines.append(f"  {'Runtime':<13} {level(runtime)}  {runtime['name'].removeprefix('Runtime ') if runtime else ''}")
    for model in catalog.models().values():
        row = rows.get(model["display_name"])
        lines.append(f"  {model['short_name']:<13} {level(row)}" + ("" if not row or row["level"] == "ok" else f"  {row['detail']}"))
    app = result["app"]
    lines.append(f"  {'Workstation':<13} " + (f"installed {app['version']} ({app['revision']})" if app["current"] else f"not current: {app['why']}"))
    zed_row = rows.get("Zed agent entries")
    lines.append(f"  {'Zed':<13} " + ("configured, Inkling entry" if zed_row and zed_row["level"] == "ok" else (zed_row["detail"] if zed_row else "not installed")))
    from dsink import chats

    try:
        tree = chats.folder_tree()
        count = sum(1 for _ in chats.ROOT.glob("c*/chat.json"))
        lines.append(f"  {'Chats':<13} preserved: {count} chat{'s' if count != 1 else ''}, {len(tree['folders'])} folder{'s' if len(tree['folders']) != 1 else ''}")
    except OSError:
        lines.append(f"  {'Chats':<13} none yet")
    summary = result["summary"]
    lines.append(f"  {'Doctor':<13} {summary['ok']}/{summary['ok'] + summary.get('pending', 0) + summary['warn'] + summary['error']} ready"
                 + (f", {summary.get('pending', 0)} not yet validated or deferred" if summary.get("pending") else "")
                 + (f", {summary['warn']} optional missing" if summary["warn"] else "") + (f", {summary['error']} blocking" if summary["error"] else ""))
    return lines


def main(argv: list[str]) -> int:
    result = run(dry_run="--dry-run" in argv, rebuild_app="--rebuild-app" in argv)
    if "--json" in argv:
        print(json.dumps(result, indent=1))
    else:
        for row in result["steps"]:
            print(f"{row['result']:<13} {row['step']:<22} {row['detail']}")
        print()
        print("\n".join(status_lines(result)))
        blocking = [r for r in result["checks"] if r["level"] == "error"]
        for row in blocking:
            print(f"\n✗ {row['name']}: {row['detail']}\n  → {row['remedy']}")
    return 1 if result["summary"]["error"] or any(s["result"] == "failed" for s in result["steps"]) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
