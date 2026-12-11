"""Inkling 2 reasoning profiles, model-free: definitions, effort mappings, that profiles differ in nothing but their
effort, Zed entries (generated, never written in M1), Workstation labels, the default and the doctor's honesty.
"""
import copy
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("DSINK_MODEL", "inkling2-mini")

from dsink import agent, catalog, diagnostics, instance, zed  # noqa: E402
from dsink.identity import AGENT_STATE_PREFIX, FROZEN_ZED_PREFIXES, ZED_PREFIX  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
EFFORTS = ["none", "minimal", "low", "medium", "high", "xhigh"]


class Definitions(unittest.TestCase):
    def test_exactly_the_efforts_inkling2s_template_distinguishes(self):
        self.assertEqual(catalog.model("inkling2-mini")["reasoning_efforts"], EFFORTS)
        self.assertEqual([(p["id"], p["reasoning_effort"]) for p in catalog.profiles("inkling2-mini")], [(f"inkling2-mini-{e}", e) for e in EFFORTS])
        self.assertNotIn("max", catalog.EFFORTS)  # the template maps max to the same 0.99 as xhigh
        self.assertNotIn("off", catalog.EFFORTS)  # Qwen4's word; Inkling's is none

    def test_labels_and_namespaces_carry_the_loop_count(self):
        for effort in EFFORTS:
            profile = catalog.profile(f"inkling2-mini-{effort}")
            self.assertEqual(profile["label"], f"Inkling 2 Mini {effort.upper()}")
            self.assertEqual(profile["state_namespace"], f"inkling2-mini-l3-{effort}")
        self.assertEqual(len({catalog.profile(f"inkling2-mini-{e}")["state_namespace"] for e in EFFORTS}), len(EFFORTS))

    def test_same_model_context_and_port_everywhere(self):
        rows = catalog.profiles("inkling2-mini")
        self.assertEqual({(p["model"], p["context"], p["max_output"], p["port"]) for p in rows}, {("inkling2-mini", 131072, 65536, 8230)})

    def test_default_is_the_templates_own_default(self):
        self.assertEqual(catalog.default_profile()["id"], "inkling2-mini-high")
        self.assertEqual([p["id"] for p in catalog.profiles() if p["default"]], ["inkling2-mini-high"])

    def test_a_profile_cannot_change_anything_but_the_effort(self):
        for change in ({"context": 262144}, {"loop_count": 2}, {"passes": 2}):
            raw = copy.deepcopy(catalog.load())
            raw["profile_file"]["profiles"][0].update(change)
            with self.assertRaises(catalog.CatalogError, msg=str(change)):
                catalog._validate(raw)


class ProviderMappings(unittest.TestCase):
    def test_each_provider_pins_its_effort(self):
        none = instance.provider_yaml("inkling2-mini-none")
        for line in ("reasoning: false", "reasoning_effort: none", "chat_template_kwargs: {reasoning_effort: none}"):
            self.assertIn(line, none)
        for effort in EFFORTS[1:]:
            text = instance.provider_yaml(f"inkling2-mini-{effort}")
            self.assertIn(f"efforts: [{effort}]", text)
            self.assertIn(f"defaultLevel: {effort}", text)
            self.assertIn(f"chat_template_kwargs: {{reasoning_effort: {effort}}}", text)
            self.assertNotIn("reasoning: false", text)
            self.assertNotIn("enable_thinking", text)  # Qwen's switch; Inkling 2's template has none
            self.assertNotIn("qwen", text.lower())

    def test_profiles_differ_only_in_their_effort(self):
        self.assertEqual(instance.profile_problems("inkling2-mini"), [])
        texts = {e: [l for l in instance.provider_yaml(f"inkling2-mini-{e}").splitlines() if not instance.EFFORT_LINE.search(l)] for e in EFFORTS}
        self.assertEqual(len({tuple(t) for t in texts.values()}), 1)
        for needle in ("baseUrl: http://127.0.0.1:8230/v1", "- id: inkling-2-mini", "contextWindow: 131072", "input: [text]"):
            self.assertTrue(all(needle in "\n".join(t) for t in texts.values()), needle)

    def test_a_drifting_profile_is_reported(self):
        real = instance.provider_yaml

        def drifting(profile_id):
            text = real(profile_id)
            return text.replace("contextWindow: 131072", "contextWindow: 65536") if profile_id == "inkling2-mini-xhigh" else text
        with mock.patch.object(instance, "provider_yaml", drifting):
            self.assertIn("profiles differ in more than their reasoning effort", instance.profile_problems("inkling2-mini"))

    def test_launch_plans_keep_profiles_apart(self):
        from dsink import profiles
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(profiles, "registry", lambda: instance.agent_profiles("inkling2-mini")):
            workspace = Path(folder).resolve()
            dirs = set()
            for effort in EFFORTS:
                plan = agent.launch_plan(f"inkling2-mini-{effort}", workspace, create=False)
                agent_dir = Path(plan["env"]["PI_CODING_AGENT_DIR"])
                self.assertEqual(agent_dir.name, f"{AGENT_STATE_PREFIX}inkling2-mini-l3-{effort}-agent")
                dirs.add(agent_dir)
            self.assertEqual(len(dirs), len(EFFORTS))
            self.assertEqual(list(workspace.iterdir()), [])


class ZedEntries(unittest.TestCase):
    def test_one_generated_entry_per_profile_never_a_frozen_prefix(self):
        entries = zed.entries()
        self.assertEqual(list(entries), [f"{ZED_PREFIX}Inkling 2 Mini {e.upper()}" for e in EFFORTS])
        for effort, value in zip(EFFORTS, entries.values()):
            self.assertEqual(value["args"], ["--profile", f"inkling2-mini-{effort}"])
            self.assertTrue(value["command"].endswith("bin/dsink-acp"))
        self.assertFalse(any(name.startswith(FROZEN_ZED_PREFIXES) for name in entries))

    def test_apply_to_a_copy_keeps_production_and_q4_entries(self):
        others = {"DwarfStar Cyber OFF": {"type": "custom", "command": "/p/bin/dwarfstar-acp", "args": ["--profile", "cyber-off"]},
                  "Q4 \u00b7 Qwen4-35B-A3B HIGH": {"type": "custom", "command": "/q/bin/dsq4-acp", "args": ["--profile", "qwen4-high"]}}
        old = {f"{ZED_PREFIX}Retired": {"command": "x"}}
        with tempfile.TemporaryDirectory() as folder:
            settings = Path(folder) / "settings.json"
            settings.write_text(json.dumps({"agent_servers": {**others, **old}}))
            result = zed.apply(settings, backups=Path(folder) / "b")
            servers = json.loads(settings.read_text())["agent_servers"]
        self.assertEqual(result["removed"], [f"{ZED_PREFIX}Retired"])
        self.assertEqual([k for k in servers if zed.ours(k)], list(zed.entries()))
        self.assertEqual({k: v for k, v in servers.items() if not zed.ours(k)}, others)


class Workstation(unittest.TestCase):
    def test_every_level_has_one_line_of_guidance(self):
        source = (ROOT / "app/workstation/web/app.js").read_text()
        block = re.search(r"const LEVELS = \{(.*?)\n\};", source, re.S).group(1)
        self.assertEqual(re.findall(r"^\s*(\w+):", block, re.M), EFFORTS)
        self.assertIn("p.default", source)  # the default is read from the catalog, not hard-coded

    def test_catalog_summary_gives_the_ui_labels_and_default(self):
        profiles = catalog.summary()["profiles"]
        self.assertEqual([(p["label"], p["default"]) for p in profiles if p["model"] == "inkling2-mini"],
                         [(f"Inkling 2 Mini {e.upper()}", e == "high") for e in EFFORTS])


class DoctorHonesty(unittest.TestCase):
    def row(self):
        return next(r for r in diagnostics.checks() if r["name"].endswith("reasoning profiles"))

    def test_ready_only_with_validation_recorded(self):
        self.assertEqual(self.row()["level"], "pending")  # nothing about Inkling's reasoning is validated
        real = catalog.models

        def validated():
            value = copy.deepcopy(real())
            for model in value.values():
                model.setdefault("capability_status", {})["reasoning"] = "validated (Inkling test): example"
            return value
        with mock.patch.object(catalog, "models", validated):
            self.assertEqual(self.row()["level"], "ok")

    def test_broken_profiles_are_an_error_even_when_validated(self):
        with mock.patch.object(instance, "profile_problems", return_value=["inkling2-mini-low: its provider does not pin reasoning effort low"]):
            row = self.row()
        self.assertEqual(row["level"], "error")
        self.assertIn("does not pin", row["detail"])


if __name__ == "__main__":
    unittest.main()
