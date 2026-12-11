"""M2, model-free: Inkling's own agent (pin, patch, refusal of foreign copies), its Ask launch policy, output caps,
frozen-product denial, git-push refusal and Inkling 2's tool-call format. No model is loaded."""
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("DSINK_MODEL", "inkling2-mini")

from dsink import agent, agent_patch, agent_runtime, catalog, diagnostics, identity, instance  # noqa: E402
from dsink.identity import Production, Q4  # noqa: E402

CODE = Path(__file__).resolve().parents[1]

ROOT = Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT / "acp/omp-patch.json").read_text())
CALLS = json.loads((ROOT / "tests/fixtures/inkling-tool-calls.json").read_text())


class AgentPin(unittest.TestCase):
    def test_the_lockfile_is_the_pinned_one(self):
        pin = agent_runtime.pin()
        self.assertEqual((pin["package"], pin["version"]), ("@oh-my-pi/pi-coding-agent", "18.4.5"))
        for name, key in (("bun.lock", "lockfile_sha256"), ("package.json", "package_json_sha256")):
            self.assertEqual(hashlib.sha256((ROOT / "acp/omp-lock" / name).read_bytes()).hexdigest(), pin[key], name)

    def test_the_patch_is_inklings_own(self):
        self.assertEqual(SPEC["stock_sha256"], "63fc92a4e33fd7febc4f5703868a618cb60c26a0cb625f6cabb530b32b8f6f96")
        self.assertEqual(SPEC["patched_sha256"], "310f5f2a1bd3c1f019de1a02f310c831e04589b08bf5ee7e9facc97e427c1ca6")
        self.assertNotEqual(SPEC["patched_sha256"], "26d9892d510b7a1b80d40fd53d946672bd67a4c1238a25a8593cc79156ac3974")  # Q4's
        self.assertEqual([p["id"] for p in SPEC["patches"]], [f"p{i}" for i in range(8)])
        for p in SPEC["patches"]:
            self.assertNotIn("DSQ4", p["new"])
            self.assertIn("DSINK_", p["new"], p["id"])
            self.assertNotEqual(p["old"], p["new"])

    def test_the_edits_apply_once_and_reverse_exactly(self):
        # A synthetic bundle holding every anchor once, in order, between unrelated text.
        stock = "head;" + ";mid;".join(p["old"] for p in SPEC["patches"]) + ";tail"
        patched = agent_patch.patched_text(stock, SPEC)
        for p in SPEC["patches"]:
            self.assertEqual(patched.count(p["new"]), 1, p["id"])
        self.assertEqual(agent_patch.stock_text(patched, SPEC), stock)
        self.assertEqual(agent_patch.patched_text(patched, SPEC), patched)  # idempotent

    def test_ask_edits_and_writes_reach_the_client(self):
        joined = " ".join(p["new"] for p in SPEC["patches"])
        self.assertIn("write:!0", joined)                       # p4: write is eligible for an ACP request
        self.assertIn("`Edit ${w}`", joined)                   # p5: a content edit asks "Edit <path>"
        self.assertIn("`Write ${w}`", joined)                  # p6: a write asks "Write <path>"
        self.assertIn("JSON.stringify(d)===JSON.stringify(o.acpApprovedArgs)", joined)  # p7: the approved call runs
        for p in SPEC["patches"][4:]:
            self.assertIn('DSINK_PERMISSION_POLICY==="workspace-safe-v1"', p["new"], p["id"])  # Inkling sessions only


class ForeignAgents(unittest.TestCase):
    def test_another_products_agent_is_never_imported(self):
        for source in (identity.real_home() / ".bun/install/global", Q4.roots()["assets"] / "Tools/omp",
                       Production.roots()["assets"] / "Tools"):
            self.assertIsNotNone(agent_runtime.foreign_source(source), source)
            with self.assertRaises(ValueError):
                agent_runtime.import_from(source)
        with self.assertRaises(ValueError):
            agent_runtime.import_from(None)
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(agent_runtime.foreign_source(Path(folder)))


class LaunchPolicy(unittest.TestCase):
    def plan(self):
        from dsink import profiles
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(profiles, "registry", lambda: instance.agent_profiles("inkling2-mini")):
            return agent.launch_plan("inkling2-mini-high", Path(folder).resolve(), create=False)

    def test_ask_is_always_ask_with_bash_never_approved_always(self):
        plan = self.plan()
        self.assertEqual(plan["mode"], "ask")
        self.assertIn("always-ask", plan["cmd"])
        self.assertEqual(plan["env"]["DSINK_PERMISSION_POLICY"], "workspace-safe-v1")  # p0-p2 and p4-p7 active
        self.assertEqual(plan["env"]["V7_SEATBELT_ACTIVE"], "1")
        self.assertFalse([k for k in plan["env"] if k.startswith(identity.FROZEN_ENV_PREFIXES)])

    def test_the_sandbox_denies_every_frozen_root(self):
        rules = self.plan()["rules"]
        for root in identity.frozen_roots():
            self.assertIn(f'(deny file-read* file-write* (subpath {json.dumps(str(root))}))', rules)
        for port in identity.FROZEN_PORTS:
            self.assertIn(f'(deny network-outbound (remote tcp "localhost:{port}"))', rules)

    def test_the_agent_is_inklings_own_copy(self):
        command = self.plan()["cmd"]
        self.assertTrue(command[2].endswith("pi-coding-agent/dist/cli.js"))
        self.assertIsNone(identity.overlaps_frozen(Path(command[2])))
        self.assertNotIn(".bun/install/global", command[2])

    def test_git_push_is_refused_in_every_mode(self):
        self.assertEqual(diagnostics.git_push_policy(), [])


class OutputCaps(unittest.TestCase):
    def test_caps_are_inklings_measured_ones(self):
        out = catalog.model("inkling2-mini")["agent"]["output"]
        self.assertEqual((out["max_tokens"], out["thinking_token_budget"]), (16384, 12288))
        self.assertIsNone(catalog.agent_output_problem(catalog.model("inkling2-mini")))
        self.assertIn("maxTokens: 16384", instance.provider_yaml("inkling2-mini-high"))
        self.assertIn("thinking_token_budget: 12288", instance.provider_yaml("inkling2-mini-high"))

    def test_the_repetition_guard_is_on_and_conservative(self):
        guard = catalog.model("inkling2-mini")["agent"]["repetition_guard"]
        self.assertTrue(guard["enabled"])
        self.assertLessEqual(guard["reasoning"]["max_distinct_ratio"], 0.5)


class ToolCallFormat(unittest.TestCase):
    def test_splash_writes_inkling2_calls_as_one_json_message(self):
        for name, case in CALLS["cases"].items():
            written = case["written"]
            self.assertTrue(written.startswith("<|message_model|>" + case["function"] + "<|content_invoke_tool_json|>"), name)
            self.assertTrue(written.endswith("<|end_message|>"), name)
            payload = json.loads(written.split("<|content_invoke_tool_json|>", 1)[1][:-len("<|end_message|>")])
            self.assertEqual(set(payload), {"name", "args"}, name)
            self.assertEqual(payload["name"], case["function"], name)
            self.assertNotIn("<|", json.dumps(payload), name)

    def test_the_provider_speaks_openai_tool_calls_not_qwen(self):
        text = instance.provider_yaml("inkling2-mini-high")
        self.assertIn("api: openai-completions", text)
        self.assertNotIn("qwen", text.lower())
        self.assertIn("reasoningContentField: reasoning_content", text)


if __name__ == "__main__":
    unittest.main()


class GuardBindingTests(unittest.TestCase):
    """Inkling M8: the agent extension rebinds each session to the guarded transport by the profile's own served model.
    A fixed 'inkling-2-mini' left the abliterated profile's requests on Oh My Pi's unguarded built-in API (no repetition
    guard, recovery or receipts) while everything else still worked."""

    def test_the_binding_names_no_fixed_model(self):
        source = (CODE / "acp/infrastructure.ts").read_text()
        self.assertIn("modelRegistry.find('dsink-local',source.models[0].id)", source)
        self.assertNotIn("find('dsink-local','inkling-2-mini')", source)

    def test_each_profile_provider_declares_exactly_its_models_served_id(self):
        from dsink import catalog, instance

        for profile in catalog.profiles():
            text = instance.provider_yaml(profile["id"])
            ids = [line.split(":", 1)[1].strip() for line in text.splitlines() if line.strip().startswith("- id:")]
            self.assertEqual(ids, [catalog.model(profile["model"])["served_model_id"]], profile["id"])
