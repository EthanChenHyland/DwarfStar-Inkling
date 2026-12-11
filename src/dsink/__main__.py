"""DwarfStar Inkling command-line entry point.

    dsink models                       list models and profiles
    dsink generate [--model ID]        write per-model runtime configuration from the catalog
    dsink assets [--model ID] [--hash] verify model files against the catalog
    dsink runtime --model ID ACTION    start | stop | restart | status | health | logs | requirement
    dsink runtime acquire [--yes]      the pinned packaged Splash runtime into <assets>/Runtimes (explicit; never in setup)
    dsink model acquire [--model ID] [--yes]   the pinned models and their draft into <assets>/Models (explicit; never in setup)
    dsink model verify [--model ID] [--full]   installed model files against the catalog
    dsink acp --profile ID [--cwd DIR] run the ACP agent for a profile (what an editor launches)
    dsink zed [--check|--apply] [--settings PATH]  print, check or apply Inkling's Zed entries (only 'Inkling · ' entries change)
    dsink serve                        Workstation service: API, telemetry hub and user interface
    dsink switch PROFILE               check the profile's model, then stop any other and start it
    dsink seal [--verify]              write or check the installation seal
    dsink setup [--dry-run] [--rebuild-app]   bring this Mac's installation to the checkout's state; idempotent
    dsink release-check [--json] [--full]   is this checkout fit to tag and release (no model is loaded)
    dsink release-manifest [--write|--verify [--full]]   the release's pins; check the installation against them
    dsink backup [--out DIR]           chats, settings and provenance to DwarfStarInkling-Backup-<UTC>.zip
    dsink restore BACKUP [--apply]     validate and restore a backup (dry run without --apply)
    dsink migrate [--apply]            bring persistent data to the current schema (dry run without --apply)
    dsink agent-runtime [acquire|import|verify]   Inkling's own pinned Oh My Pi copy in <assets>/Tools/omp
    dsink agent-patch [--apply|--revert]  scoped approval edits to Inkling's own agent copy (from acp/omp-patch.json)
    dsink doctor                       installation and health checks with remedies
    dsink storage [--json]            disk use by category, unreferenced large files (--empty-chat-trash [--apply])
    dsink cache status | clean        recreatable cache; clean is a dry run unless --apply (--browsers to include them)
"""
from __future__ import annotations

import json
import os
import sys


def _bind_model(model_id: str) -> None:
    os.environ["DSINK_MODEL"] = model_id


def _option(argv: list[str], *names: str) -> str | None:
    for index, word in enumerate(argv):
        for name in names:
            if word == name and index + 1 < len(argv):
                return argv[index + 1]
            if word.startswith(name + "="):
                return word.split("=", 1)[1]
    return None


def _strip(argv: list[str], *names: str) -> list[str]:
    result, skip = [], False
    for word in argv:
        if skip:
            skip = False
        elif word in names:
            skip = True
        elif not any(word.startswith(name + "=") for name in names):
            result.append(word)
    return result


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__.strip())
        return 0
    command, rest = argv[0], argv[1:]
    from dsink import catalog

    if command == "models":
        print(json.dumps(catalog.summary(), indent=2))
        return 0

    if command in ("generate", "assets"):
        from dsink import instance

        selected = _option(rest, "--model")
        results = []
        if command == "generate":
            # A fresh install has none of the per-user roots yet; create them so doctor does not block on a mkdir.
            from dsink import paths

            for root in (paths.DATA, paths.CACHE, paths.LOGS):
                root.mkdir(parents=True, exist_ok=True)
        for model_id in [selected] if selected else list(catalog.models()):
            if command == "generate":
                results.append(instance.generate(model_id))
            else:
                results.append(instance.verify_assets(model_id, full_hash="--hash" in rest))
        print(json.dumps(results, indent=2))
        return 0 if all(r.get("verified", True) for r in results) else 1

    if command == "runtime" and argv[1:2] == ["acquire"]:
        from dsink import acquire

        return acquire.runtime_main(argv[2:])
    if command == "model" and argv[1:2] in (["acquire"], ["verify"]):
        from dsink import acquire

        return acquire.model_main(argv[1:])
    if command == "runtime":
        model_id = _option(rest, "--model")
        if not model_id:
            profile_id = _option(rest, "--profile", "--kind")
            model_id = catalog.profile(profile_id)["model"] if profile_id else None
        if not model_id:
            print(json.dumps({"ok": False, "error": "dsink runtime needs --model"}))
            return 2
        catalog.model(model_id)
        _bind_model(model_id)
        from dsink import runtime_control

        runtime_control.cli(_strip(rest, "--model"))
        return 0

    if command == "acp":
        profile_id = _option(rest, "--profile", "--kind")
        if not profile_id:
            print("dsink acp needs --profile", file=sys.stderr)
            return 2
        _bind_model(catalog.profile(profile_id)["model"])
        from dsink import agent

        agent.main(rest)
        return 0

    if command == "zed":
        from dsink import zed

        return zed.main(rest)

    if command in ("serve", "switch", "stop-all", "state"):
        from dsink import service

        return service.main([command, *rest])

    if command == "setup":
        from dsink import setup

        return setup.main(rest)

    if command == "release-check":
        from dsink import release_check

        return release_check.main(rest)

    if command == "seal":
        from dsink import seal

        return seal.main(rest)

    if command == "doctor":
        from dsink import diagnostics

        return diagnostics.main(rest)

    if command in ("backup", "restore"):
        from dsink import backup

        return backup.main([command, *rest] if command == "restore" else rest)
    if command == "migrate":
        from dsink import migrations

        return migrations.main(rest)
    if command == "agent-patch":
        from dsink import agent_patch

        return agent_patch.main(rest)
    if command == "agent-runtime":
        from dsink import agent_runtime

        return agent_runtime.main(rest)
    if command == "release-manifest":
        from dsink import release_manifest

        return release_manifest.main(rest)
    if command in ("storage", "cache"):
        from dsink import storage

        return storage.main(rest if command == "storage" else ["cache", *rest])

    print(f"Unknown command {command!r}\n\n{__doc__.strip()}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
