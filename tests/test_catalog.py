"""The catalog is the single source of truth: these tests pin its Inkling shape (one model, Inkling 2 Mini, fixed 3 passes)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from dsink import catalog, instance, zed
from dsink.identity import MODEL_PORT, ZED_PREFIX, Production


def instance_key_of(model_id):
    from dsink import instance
    return instance.instance_key(model_id)


class CatalogTests(unittest.TestCase):
    def test_two_models_one_profile_each_the_official_one_default(self):
        self.assertEqual(list(catalog.models()), ["inkling2-mini", "inkling2-mini-abliterated"])
        self.assertEqual([p["id"] for p in catalog.profiles()], ["inkling2-mini-high", "inkling2-mini-abliterated-high"])
        self.assertEqual(catalog.default_profile()["id"], "inkling2-mini-high")  # the abliterated build is never the default
        self.assertFalse(catalog.model("inkling2-mini-abliterated")["default"])

    def test_the_abliterated_build_is_the_release_with_only_attention_outputs_rewritten(self):
        official, derived = catalog.model("inkling2-mini"), catalog.model("inkling2-mini-abliterated")
        self.assertEqual((derived["loop"], derived["splash_model_name"], derived["serve"]), (official["loop"], official["splash_model_name"], official["serve"]))
        self.assertEqual(derived["assets"]["draft"], official["assets"]["draft"])
        self.assertEqual(derived["assets"]["target"]["repository"], "yanauto/Inkling-2-Mini-heretic")
        shard = next(f for f in derived["assets"]["target"]["files"] if f["name"] == "model-00001-of-00001.safetensors")
        base = next(f for f in official["assets"]["target"]["files"] if f["name"] == "model-00001-of-00001.safetensors")
        self.assertEqual((shard["bytes"], shard["delta"]["base_sha256"], shard["delta"]["base_model"]), (base["bytes"], base["sha256"], "inkling2-mini"))
        self.assertTrue(all(".attn.wo_ud." in n for n in shard["delta"]["tensors"]))
        self.assertEqual(len(shard["delta"]["tensors"]), 24)
        same = {f["name"]: f for f in official["assets"]["target"]["files"]}
        for f in derived["assets"]["target"]["files"]:  # every other file is the release's own, byte for byte
            if f["name"] not in ("model-00001-of-00001.safetensors", "README.md", "model.safetensors.index.json"):
                self.assertEqual(f, same[f["name"]], f["name"])
        self.assertNotEqual(derived["port"], official["port"])
        self.assertNotEqual(instance_key_of("inkling2-mini"), instance_key_of("inkling2-mini-abliterated"))

    def test_no_profile_or_label_mentions_a_context_size(self):
        for row in catalog.profiles():
            self.assertNotRegex(row["id"] + row["label"], r"\d+K")

    def test_the_model_is_the_pinned_official_release(self):
        model = catalog.model("inkling2-mini")
        self.assertEqual(model["source"]["repository"], "thinkingmachines/Inkling-2-Mini")
        self.assertEqual(model["source"]["revision"], "fcd43a4241eb71e9f56f5f4d4bb125438cc613d9")
        self.assertEqual(model["source"]["license"], "Apache-2.0")
        target = model["assets"]["target"]
        self.assertEqual((target["repository"], target["revision"]), (model["source"]["repository"], model["source"]["revision"]))
        weights = {s["name"]: s for s in target["files"]}["model-00001-of-00001.safetensors"]
        self.assertEqual(weights["bytes"], 19526019168)
        self.assertEqual(weights["sha256"], "65e60f51aa1284d4fb022584908c315270334d991828bb774af60584523539d1")
        self.assertNotIn("mtp.safetensors", {s["name"] for s in target["files"]})  # Splash uses DFlash2, not DSpark
        self.assertEqual(model["architecture"]["parameters_total"], 26388641280)
        self.assertEqual(model["served_model_id"], "inkling-2-mini")

    def test_the_draft_is_the_inkling_specific_dflash2_and_never_a_qwen_draft(self):
        draft = catalog.model("inkling2-mini")["assets"]["draft"]
        self.assertEqual((draft["repository"], draft["revision"]), ("incoai/Inkling-2-Mini-DFlash2", "4f9088ea66c21f2b99ed657d1941c306b03e84d2"))
        weights = {s["name"]: s for s in draft["files"]}["model.safetensors"]
        self.assertEqual(weights["sha256"], "217980ab00d116693fa5946df7bbfd967caf5fac1f529afd541fbd470ddb54ee")
        self.assertEqual(draft["loop_count"], 3)
        for foreign in ("RadixArk", "Qwen", "qwen"):
            self.assertNotIn(foreign, json.dumps(draft["repository"]) + draft["path"])

    def test_m1_downloads_fit_the_ceiling(self):
        model = catalog.model("inkling2-mini")
        tarball = catalog.load()["runtimes"]["runtimes"]["splash-m1-1.7.7-m1"]
        total = catalog.disk_bytes("inkling2-mini") + tarball["release_artifacts"][tarball["release_tarball"]]["bytes"]
        self.assertLess(total, 25 * 2**30)
        self.assertEqual(sum(a["bytes"] for a in model["assets"].values()), catalog.disk_bytes("inkling2-mini"))

    def test_assets_are_inkling_relative_paths_never_production(self):
        for model in catalog.models().values():
            for asset in model["assets"].values():
                self.assertFalse(asset["path"].startswith(("/", "~")), "asset paths are relative to Inkling's assets root")
                self.assertTrue(asset["path"].startswith("Models/Inkling-2-Mini/"))
                self.assertTrue(asset["path"].endswith("@" + asset["revision"]))
                for production in ("Models/Scope", "Models/Swift", "Models/Cyber", "Models/Shared", "AI/DwarfStar/"):
                    self.assertNotIn(production, asset["path"])

    def test_tracked_config_has_no_machine_paths(self):
        for path in list((catalog.CONFIG / "models").glob("*.json")) + [catalog.CONFIG / "profiles.json", catalog.CONFIG / "runtimes.json",
                                                                         catalog.CONFIG / "runtime-policy.json"]:
            self.assertNotIn("/Users/", path.read_text(), path.name)

    def test_install_state_follows_the_completion_markers(self):
        state = catalog.install_state("inkling2-mini")  # temporary roots in tests: nothing installed there
        self.assertEqual(state["state"], "not_installed")
        self.assertEqual(set(state["assets"]), {"target", "draft"})

    def test_every_pinned_file_has_a_size_and_hash_and_a_full_commit(self):
        for role, asset in catalog.model("inkling2-mini")["assets"].items():
            self.assertEqual(len(asset["revision"]), 40, role)
            for spec in asset["files"]:
                self.assertTrue(spec.get("sha256") or spec.get("git_blob_sha1"), spec["name"])
                self.assertIsInstance(spec["bytes"], int)
            large = [s for s in asset["files"] if s["bytes"] > 50_000_000]
            self.assertTrue(all(s.get("sha256") for s in large), "large files are pinned by LFS SHA-256")

    def test_a_production_port_or_model_id_or_unpinned_asset_is_rejected(self):
        import copy

        base = catalog.model("inkling2-mini")
        bad_path = copy.deepcopy(base["assets"]); bad_path["target"]["path"] = str(Production.roots()["assets"] / "Models/Scope")
        branch = copy.deepcopy(base["assets"]); branch["target"]["revision"] = "main"
        unhashed = copy.deepcopy(base["assets"]); unhashed["draft"]["files"][0] = {"name": unhashed["draft"]["files"][0]["name"], "bytes": 1}
        for change in ({"port": 8030}, {"port": Production.SERVICE_PORT}, {"served_model_id": "qwen3.8-flash-next"},
                       {"assets": bad_path}, {"assets": branch}, {"assets": unhashed}):
            raw = {**catalog.load(), "models": {"inkling2-mini": {**copy.deepcopy(base), **change}}}
            with self.assertRaises(catalog.CatalogError, msg=str(change)[:80]):
                catalog._validate(raw)

class GeneratedFilesTests(unittest.TestCase):
    def test_provider_pins_the_effort(self):
        text = instance.provider_yaml("inkling2-mini-high")
        self.assertIn("efforts: [high]", text)
        self.assertIn("reasoning_effort: high", text)
        self.assertIn(f"baseUrl: http://127.0.0.1:{MODEL_PORT}/v1", text)
        self.assertIn("contextWindow: 131072", text)
        self.assertIn("inkling-2-mini", text)

    def test_agent_registry_lists_only_the_models_profiles(self):
        registry = instance.agent_profiles("inkling2-mini")
        self.assertEqual(registry["active_profiles"], ["inkling2-mini-high"])
        for profile_id, row in registry["profiles"].items():
            self.assertEqual(row["provider_config"], f"acp/providers/{profile_id}.yml")

    def test_server_command_serves_the_release_with_vision_and_its_draft_on_loopback(self):
        argv, env = instance.server_command("inkling2-mini")
        assets = catalog.asset_paths("inkling2-mini")
        self.assertEqual(argv[argv.index("--model") + 1], "thinkingmachines/Inkling-2-Mini")
        self.assertEqual(argv[argv.index("--model-dir") + 1], str(assets["target"]))
        self.assertEqual(argv[argv.index("--draft-model") + 1], str(assets["draft"]))
        self.assertNotIn("--language-only", argv)  # M3: the validated vision tower is loaded
        self.assertEqual(argv[argv.index("--host") + 1], "127.0.0.1")
        self.assertEqual(argv[argv.index("--port") + 1], "8230")
        self.assertEqual(argv[argv.index("--max-context") + 1], "131072")
        self.assertNotIn("8231", argv)
        self.assertFalse([a for a in argv if "loop" in a.lower() or "pass" in a.lower()])  # no loop option exists
        self.assertFalse([k for k in env if k.startswith(("DSQ4_", "DWARFSTAR_"))])
        for value in env.values():
            self.assertNotIn("DwarfStar-Q4", value)
            self.assertNotIn("/AI/DwarfStar/", value)


class EditorEntriesTests(unittest.TestCase):
    def test_one_entry_per_profile_with_the_inkling_prefix(self):
        entries = zed.entries()
        self.assertEqual(list(entries), [ZED_PREFIX + "Inkling 2 Mini HIGH", ZED_PREFIX + "Inkling 2 Mini Abliterated HIGH"])
        for profile, value in zip(("inkling2-mini-high", "inkling2-mini-abliterated-high"), entries.values()):
            self.assertTrue(value["command"].endswith("bin/dsink-acp"))
            self.assertEqual(value["args"], ["--profile", profile])

    def test_only_the_explicit_apply_writes_the_real_zed_settings(self):
        self.assertTrue(zed.REAL_SETTINGS_WRITES_ENABLED)  # M4: enabled for `dsink zed --apply` only
        from dsink import setup
        self.assertNotIn("zed.apply", Path(setup.__file__).read_text())

    def test_apply_replaces_only_inkling_entries(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = Path(folder) / "settings.json"
            settings.write_text(json.dumps({"theme": "x", "agent_servers": {
                "Other Agent": {"command": "other"}, ZED_PREFIX + "Old": {"command": "old"},
                "DwarfStar Scope Vanilla LOW": {"command": "production"}, "Q4 \u00b7 Qwen4-35B-A3B HIGH": {"command": "q4"}}}))
            result = zed.apply(settings, backups=Path(folder) / "backups")
            document = json.loads(settings.read_text())
            self.assertEqual(document["theme"], "x")
            self.assertEqual(document["agent_servers"]["Other Agent"], {"command": "other"})
            self.assertEqual(document["agent_servers"]["DwarfStar Scope Vanilla LOW"], {"command": "production"})
            self.assertEqual(document["agent_servers"]["Q4 \u00b7 Qwen4-35B-A3B HIGH"], {"command": "q4"})
            self.assertEqual(result["removed"], [ZED_PREFIX + "Old"])
            self.assertTrue(zed.check(settings)["ok"])


class PolicyTests(unittest.TestCase):
    def test_only_the_abliterated_build_overrides_and_only_its_capability_status(self):
        self.assertEqual({m: sorted(model["overrides"]) for m, model in catalog.models().items()},
                         {"inkling2-mini": [], "inkling2-mini-abliterated": ["capability_status"]})

    def test_no_capability_is_inherited_as_validated(self):
        status = catalog.model("inkling2-mini")["capability_status"]
        for key, text in status.items():
            self.assertFalse(text.startswith("validated (M") and not text.startswith("validated (Inkling"), f"{key}: {text}")
            for inherited in ("(M3)", "(M4)", "(M5)", "(M13)", "Qwen4", "RadixArk"):
                self.assertNotIn(inherited, text, key)
        self.assertTrue(status["variable_loops"].startswith("unsupported"))
        self.assertTrue(status["telemetry"].startswith("validated (Inkling M5)"))
        for key, text in status.items():  # 0.1.0: every capability is validated on Inkling, except the loop research
            if key != "variable_loops":
                self.assertTrue(text.startswith("validated (Inkling M"), f"{key}: {text[:60]}")

    def test_the_policy_is_inklings(self):
        policy = catalog.policy()["model_defaults"]
        self.assertEqual(policy["runtime"], "splash-m1-1.7.7-m1")
        self.assertEqual(policy["sampling"], {"temperature": 1.0, "top_p": 1.0, "top_k": 0, "min_p": 0.0})
        self.assertEqual(policy["capabilities"], [])
        self.assertIn("loop count", policy["cache"]["identity"])
        self.assertEqual(policy["agent"]["approval_default"], "ask")

    def test_an_override_without_a_reason_is_rejected(self):
        defaults = catalog.policy()["model_defaults"]
        with self.assertRaises(catalog.CatalogError):
            catalog._apply_policy({"id": "x", "max_output": 1024}, defaults)
        with self.assertRaises(catalog.CatalogError):
            catalog._apply_policy({"id": "x", "context": defaults["context"]}, defaults)
        with self.assertRaises(catalog.CatalogError):
            catalog._apply_policy({"id": "x", "override_reasons": {"context": "because"}}, defaults)

    def test_one_memory_formula(self):
        reserve = catalog.policy()["memory"]["system_reserve_gib"]
        with mock.patch("dsink.paths.metal_info", return_value={}):
            for model_id, model in catalog.models().items():
                plan = catalog.memory_plan(model_id)
                memory = model["memory"]
                expected = memory["resident_model_gib"] + memory.get("draft_gib", 0) + memory["kv_gib"] + memory["buffers_gib"] + memory["projector_gib"]
                self.assertAlmostEqual(plan["planned_gib"], expected, places=2)
                self.assertAlmostEqual(plan["required_gib"], expected + reserve, places=2)
                self.assertGreater(plan["metal_headroom_gib"], 0)


class RuntimeTests(unittest.TestCase):
    def test_the_runtime_is_the_pinned_packaged_splash_177(self):
        runtimes = catalog.load()["runtimes"]
        self.assertEqual(set(runtimes["runtimes"]), {"splash-m1-1.7.7-m1"})
        self.assertEqual(runtimes["source"]["commit"], "cfffd2a35c9794ef33eab85664c33eb8f177c944")
        self.assertEqual(runtimes["source"]["tag"], "1.7.7-m1")
        pin = runtimes["runtimes"]["splash-m1-1.7.7-m1"]
        self.assertEqual(pin["binary_sha256"], "2828572a72224143b3b9e64023895649a23b54fdcb1b0d5877547baea7d8358f")
        self.assertEqual(pin["binary_sha256"], pin["published_hashes"]["engine/splash"])
        self.assertEqual(pin["shader_sha256"]["splash.metallib"], pin["published_hashes"]["engine/splash.metallib"])
        self.assertEqual(pin["release_artifacts"][pin["release_tarball"]]["sha256"],
                         "81d82add18263a8cbe487519361edafbec955fb1344f58cb7a0fcbe5152704f2")
        self.assertTrue(pin["directory"].startswith("Runtimes/"))
        self.assertNotIn("source_directory", pin)  # Inkling never builds from or links to anyone's Splash sources
        self.assertEqual(pin["release_artifacts"]["install-m1.sh"]["use"], "forbidden: global installer")
        self.assertIn("incoai/Inkling-2-Mini-DFlash2", pin["requires_draft"])
        model = catalog.model("inkling2-mini")
        self.assertEqual(model["backend"]["telemetry"]["inference"], "status")  # validated in M5


if __name__ == "__main__":
    unittest.main()
