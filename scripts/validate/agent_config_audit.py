"""Audit the Inkling agent's effective configuration from the launcher's own plan (dsink.agent.launch_plan), writing nothing.

    DSINK_MODEL=inkling2-mini PYTHONPATH=src python3 -B scripts/validate/agent_config_audit.py WORKSPACE [OUT.json]

Checks that the agent the launcher would start talks only to Inkling's endpoint and model, keeps its state in Inkling's
namespaces, runs Inkling's own Oh My Pi copy (never the global install), is sandboxed away from production DwarfStar's
folders and ports, and advertises text input only while Splash serves text only. Exit status 0 only if every check holds.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
os.environ.setdefault("DSINK_MODEL", "inkling2-mini")

from dsink import agent, catalog, identity, instance, paths  # noqa: E402
from dsink.identity import FROZEN_ENV_PREFIXES, FROZEN_PORTS, FROZEN_SERVED_MODEL_IDS, frozen_roots  # noqa: E402


def audit(workspace: Path) -> dict:
    profile_id = catalog.default_profile()["id"]
    plan = agent.launch_plan(profile_id, workspace, create=False)
    env, cmd, rules = plan["env"], plan["cmd"], plan["rules"]
    provider = instance.provider_yaml(profile_id)
    model = catalog.model("inkling2-mini")
    production_roots = [str(p) for p in frozen_roots()]
    checks = {
        "endpoint_is_inkling": f"baseUrl: http://127.0.0.1:{identity.MODEL_PORT}/v1" in provider,
        "no_production_endpoint": not any(f":{p}/" in provider for p in FROZEN_PORTS),
        "model_identity_is_inkling": f"- id: {identity.SERVED_MODEL_ID}" in provider and f"{identity.AGENT_PROVIDER}/{identity.SERVED_MODEL_ID}" in cmd,
        "no_production_model_id": not any(m in provider + " ".join(cmd) for m in FROZEN_SERVED_MODEL_IDS),
        "context_128k": "contextWindow: 131072" in provider,
        "reasoning_is_inkling": plan["effort"] in catalog.EFFORTS and f"reasoning_effort: {plan['effort']}" in provider,
        "image_input_only_when_validated": ("input: [text, image]" in provider) == catalog.image_input("inkling2-mini")
                                           and ("input: [text, image]" not in provider or not model.get("serve", {}).get("language_only", True)),
        "session_namespace_inkling": Path(env["PI_CODING_AGENT_DIR"]).name.startswith(identity.AGENT_STATE_PREFIX)
                                and Path(env["PI_CODING_AGENT_DIR"]).parent == workspace,
        "temp_namespace_inkling": Path(env["TMPDIR"]).name.startswith(identity.WORKSPACE_STATE_PREFIX),
        "inkling_omp_copy": Path(cmd[2]).resolve().is_relative_to(paths.AGENT_RUNTIME.resolve()),
        "not_global_omp": identity.overlaps_frozen(Path(cmd[2])) is None and ".bun/install/global" not in cmd[2],
        "inkling_permission_module": env["DSINK_PERMISSION_MODULE"].startswith(str(paths.CODE)),
        "approval_mode": plan["mode"],
        "sandboxed": plan["mode"] != "full_auto",
        "workspace_guard_extension": any(str(e).endswith("acp/workspace-guard.ts") for e in plan["extensions"]) == (plan["mode"] != "full_auto"),
        "inkling_state_and_logs": all(not identity.overlaps_frozen(Path(env[k])) for k in ("DSINK_DATA", "DSINK_CACHE", "DSINK_LOGS", "DSINK_ASSETS")),
        "inkling_permission_journal_and_metrics": all(Path(env[k]).is_relative_to(paths.DATA) for k in ("DSINK_PERMISSION_JOURNAL", "DSINK_LATENCY_FILE", "DSINK_REQUEST_FILE")),
        "no_production_variables": not [k for k in env if k.startswith(FROZEN_ENV_PREFIXES)],
        "production_roots_denied": all(f'(deny file-read* file-write* (subpath {json.dumps(r)}))' in rules for r in production_roots),
        "production_ports_denied": all(f'(deny network-outbound (remote tcp "localhost:{p}"))' in rules for p in FROZEN_PORTS),
        "inkling_service_port_denied_to_agent": f'(deny network-outbound (remote tcp "localhost:{identity.SERVICE_PORT}"))' in rules,
        "tools": cmd[cmd.index("--tools") + 1],
    }
    effective = {"profile": profile_id, "endpoint": f"http://127.0.0.1:{identity.MODEL_PORT}/v1", "model": cmd[cmd.index("--model") + 1],
                 "thinking": cmd[cmd.index("--thinking") + 1], "agent_dir": env["PI_CODING_AGENT_DIR"], "temp": env["TMPDIR"],
                 "omp": cmd[2], "approval_mode": plan["mode"], "approval_flag": cmd[cmd.index("--approval-mode") + 1],
                 "permission_policy": env["DSINK_PERMISSION_POLICY"], "extensions": [str(e) for e in plan["extensions"]],
                 "data": env["DSINK_DATA"], "logs": env["DSINK_LOGS"], "telemetry_port": env["DSINK_TELEMETRY_PORT"]}
    ok = all(v is True for k, v in checks.items() if k not in ("approval_mode", "tools"))
    return {"ok": ok, "checks": checks, "effective": effective}


if __name__ == "__main__":
    result = audit(Path(sys.argv[1]).resolve())
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))
    sys.exit(0 if result["ok"] else 1)
