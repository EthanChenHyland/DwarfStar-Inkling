"""M1, model-free: DwarfStar Inkling's identity and its isolation from both frozen products (production DwarfStar and
DwarfStar Q4), the heavyweight-runtime guard, the fixed 3-pass loop, the loop count in every instance and cache
identity, the Ask default and the doctor's classifications. Nothing here loads a model or touches the network."""
import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("DSINK_MODEL", "inkling2-mini")

from dsink import acquire, approval_policy, backup, catalog, diagnostics, identity, instance, paths, runtime_control, zed  # noqa: E402
from dsink.identity import FROZEN_PRODUCTS, Production, Q4  # noqa: E402

HOME = identity.real_home()
RUNTIME = paths.RUNTIMES / "splash-m1-1.7.7-m1"


def model(**loop):
    m = copy.deepcopy(catalog.model("inkling2-mini"))
    m["loop"].update(loop)
    return m


class Identity(unittest.TestCase):
    def test_names(self):
        self.assertEqual((identity.PRODUCT, identity.PRODUCT_ID), ("DwarfStar Inkling", "dwarfstar-inkling"))
        self.assertEqual((identity.APP_BUNDLE, identity.BUNDLE_ID, identity.EXECUTABLE),
                         ("DwarfStar Inkling.app", "local.dwarfstar-inkling.workstation", "DwarfStarInkling"))
        self.assertEqual(identity.ENV_PREFIX, "DSINK_")
        self.assertEqual(identity.ZED_PREFIX, "Inkling · ")
        self.assertEqual((identity.MODEL_PORT, identity.RESEARCH_PORT, identity.SERVICE_PORT, identity.TELEMETRY_PORT), (8230, 8231, 8238, 8239))
        self.assertEqual(identity.SERVED_MODEL_ID, "inkling-2-mini")

    def test_default_roots(self):
        roots = identity.default_roots(HOME)
        self.assertEqual(roots["code"], HOME / "Developer/DwarfStar-Inkling")
        self.assertEqual(roots["assets"], HOME / "AI/DwarfStar-Inkling")
        self.assertEqual(roots["data"], HOME / "Library/Application Support/DwarfStar-Inkling")
        self.assertEqual(roots["cache"], HOME / "Library/Caches/DwarfStar-Inkling")
        self.assertEqual(roots["logs"], HOME / "Library/Logs/DwarfStar-Inkling")
        self.assertEqual(roots["app"], HOME / "Applications/DwarfStar Inkling.app")

    def test_every_name_differs_from_both_frozen_products(self):
        for product in FROZEN_PRODUCTS:
            for ours, theirs in ((identity.BUNDLE_ID, product.BUNDLE_ID), (identity.APP_BUNDLE, product.APP_BUNDLE),
                                 (identity.EXECUTABLE, product.EXECUTABLE), (identity.WINDOW_AUTOSAVE, product.WINDOW_AUTOSAVE),
                                 (identity.ENV_PREFIX, product.ENV_PREFIX), (identity.AGENT_STATE_GLOB, product.AGENT_STATE_GLOB),
                                 (identity.WORKSPACE_STATE_PREFIX, product.WORKSPACE_STATE_PREFIX),
                                 (identity.BACKUP_KIND, product.BACKUP_KIND), (identity.BACKUP_PREFIX, product.BACKUP_PREFIX)):
                self.assertNotEqual(ours.lower(), theirs.lower(), product)
            self.assertFalse(identity.ENV_PREFIX.startswith(product.ENV_PREFIX) or product.ENV_PREFIX.startswith(identity.ENV_PREFIX))
            self.assertFalse(set(identity.PORTS) & set(product.PORTS))
            self.assertNotIn(identity.SERVED_MODEL_ID, product.SERVED_MODEL_IDS)

    def test_q4_facts_are_recorded_for_refusal(self):
        self.assertEqual(Q4.ENV_PREFIX, "DSQ4_")
        self.assertEqual(Q4.ZED_PREFIX, "Q4 · ")
        self.assertEqual(set(Q4.PORTS), {8130, 8131, 8138, 8139})
        self.assertEqual(Q4.roots(HOME)["assets"], HOME / "AI/DwarfStar-Q4")
        self.assertEqual(Q4.BUNDLE_ID, "local.dwarfstar-q4.workstation")


class PathIsolation(unittest.TestCase):
    def test_no_inkling_root_points_into_a_frozen_product(self):
        for name, root in {**identity.default_roots(HOME), **paths.roots()}.items():
            self.assertIsNone(identity.overlaps_frozen(root), name)

    def test_boundaries_are_path_components_not_string_prefixes(self):
        # Each Inkling root is a string extension of a frozen root's name, and none of them is inside it.
        self.assertTrue(str(HOME / "AI/DwarfStar-Inkling").startswith(str(HOME / "AI/DwarfStar")))
        for sibling in ("AI/DwarfStar-Inkling", "AI/DwarfStar-Inkling/Models", "Developer/DwarfStar-Inkling",
                        "Library/Caches/DwarfStar-Inkling", "Library/Application Support/DwarfStar-Inkling", "AI/DwarfStarX"):
            self.assertIsNone(identity.overlaps_frozen(HOME / sibling), sibling)

    def test_inside_or_above_a_frozen_root_is_refused(self):
        for path, owner in (("AI/DwarfStar/Models", "production DwarfStar"), ("AI/DwarfStar-Q4/Runtimes", "DwarfStar Q4"),
                            ("Developer/DwarfStar-Q4/src", "DwarfStar Q4"), ("Library/Caches/DwarfStar-Q4", "DwarfStar Q4"),
                            ("Library/Caches/local.dwarfstar-q4.workstation", "DwarfStar Q4"), ("Applications/DwarfStar Q4.app", "DwarfStar Q4"),
                            (".bun/install/global/node_modules", "production DwarfStar")):
            with self.assertRaises(identity.IsolationError) as caught:
                identity.require_isolated(HOME / path, "A test path")
            self.assertIn(owner, str(caught.exception), path)
        for ancestor in ("AI", "Developer", "Library", "Library/Caches", ""):
            with self.assertRaises(identity.IsolationError):
                identity.require_isolated(HOME / ancestor, "An ancestor")

    def test_a_symlink_into_q4_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            link = Path(folder) / "looks-harmless"
            link.symlink_to(Q4.roots(HOME)["assets"])
            with self.assertRaises(identity.IsolationError):
                identity.require_isolated(link / "Models", "A linked path")

    def test_frozen_ports_are_refused_as_inkling_ports(self):
        for port in identity.FROZEN_PORTS:
            with self.assertRaises(identity.IsolationError):
                identity.require_inkling_port(port)
        self.assertEqual(identity.require_inkling_port(8230), 8230)

    def test_frozen_remotes_are_recognised(self):
        for url in ("git@github.com:EthanChenHyland/DwarfStar-Q4.git", "https://github.com/EthanChenHyland/DwarfStar",
                    str(HOME / "Developer/DwarfStar-Q4"), "file://" + str(HOME / "Developer/DwarfStar")):
            self.assertTrue(identity.is_frozen_remote(url), url)
        self.assertFalse(identity.is_frozen_remote(str(HOME / "Developer/DwarfStar-Inkling")))

    def test_frozen_environment_is_scrubbed(self):
        env = {"DSQ4_DATA": "x", "DWARFSTAR_DATA": "y", "DSINK_DATA": "z", "PATH": "/bin"}
        self.assertEqual(paths.scrub_production_environment(env), ["DSQ4_DATA", "DWARFSTAR_DATA"])
        self.assertEqual(env, {"DSINK_DATA": "z", "PATH": "/bin"})


class Backups(unittest.TestCase):
    def test_backup_identities_are_mutually_incompatible(self):
        good = {"format": backup.FORMAT, "kind": identity.BACKUP_KIND, "product": identity.BACKUP_PRODUCT}
        backup._require_inkling_identity(good)
        for foreign in ({"format": 1, "kind": Q4.BACKUP_KIND, "product": Q4.BACKUP_PRODUCT},
                        {"format": 1, "kind": identity.BACKUP_KIND, "product": Q4.BACKUP_PRODUCT},
                        {"format": 1, "kind": Q4.BACKUP_KIND, "product": identity.BACKUP_PRODUCT},
                        {"format": 1, "kind": Production.BACKUP_KIND, "product": "dwarfstar"},
                        {"format": 1, "kind": identity.BACKUP_KIND, "product": identity.BACKUP_PRODUCT, "dwarfstar_version": "1.1.1"}):
            with self.assertRaises(ValueError, msg=str(foreign)):
                backup._require_inkling_identity(foreign)
        self.assertFalse(identity.BACKUP_PREFIX.startswith(identity.FROZEN_BACKUP_PREFIXES))


class ProcessMatching(unittest.TestCase):
    def table(self, *commands):
        return "\n".join(f"{1000 + i} {c}" for i, c in enumerate(commands))

    def test_each_products_runtime_is_classified_by_its_own_root(self):
        q4 = Q4.roots(HOME)["assets"] / "Runtimes/splash-m1-1.7.7-m1"
        prod = Production.roots(HOME)["assets"] / "Runtimes/splash-m1-1.6.1-ds3"
        cases = {
            f"{q4}/python/bin/python3 -u -P -m server.server --port 8130": "dwarfstar-q4",
            f"{q4}/engine/splash serve-native": "dwarfstar-q4",
            f"{prod}/python/bin/python3 -u -P -m server.server --port 8030": "production-dwarfstar",
            f"{RUNTIME}/python/bin/python3 -u -P -m server.server --port 8230": "dsink",
            f"{RUNTIME}/engine/splash serve-native": "dsink",
            "/opt/homebrew/bin/llama-server -m x.gguf": "other",
            "/usr/bin/python3 -m mlx_vlm.server --port 8080": "other",
            "/opt/homebrew/bin/ollama serve": "other",
            "/Applications/DwarfStar Inkling.app/Contents/MacOS/DwarfStarInkling": None,
            "/Applications/DwarfStar Q4.app/Contents/MacOS/DwarfStarQ4": None,
            "/usr/bin/python3 -m http.server": None,
        }
        for command, kind in cases.items():
            self.assertEqual(runtime_control.classify_process(command), kind, command)

    def test_production_prefix_never_captures_inklings_runtime(self):
        # ~/AI/DwarfStar is a string prefix of ~/AI/DwarfStar-Inkling: Inkling's server must still be Inkling's.
        command = f"{HOME}/AI/DwarfStar-Inkling/Runtimes/splash-m1-1.7.7-m1/python/bin/python3 -m server.server"
        with mock.patch.object(runtime_control.paths, "RUNTIMES", HOME / "AI/DwarfStar-Inkling/Runtimes"):
            self.assertEqual(runtime_control.classify_process(command), "dsink")

    def test_only_inklings_own_server_command_can_be_signalled(self):
        self.assertTrue(runtime_control.is_server_command(f"{runtime_control.SERVER} -u -P -m server.server --port 8230"))
        for foreign in (f"{Q4.roots(HOME)['assets']}/Runtimes/splash-m1-1.7.7-m1/python/bin/python3 -u -P -m server.server",
                        f"{Production.roots(HOME)['assets']}/Runtimes/splash-m1-1.6.1-ds3/python/bin/python3 -u -P -m server.server",
                        f"{runtime_control.SERVER}x -m server.server"):
            self.assertFalse(runtime_control.is_server_command(foreign), foreign)

    def test_owned_refuses_a_ledger_whose_process_is_not_inklings_server(self):
        row = {"pid": 4242, "birth": "b", "argv_sha256": "a"}
        current = {"pid": 4242, "birth": "b", "argv_sha256": "a",
                   "command": f"{Q4.roots(HOME)['assets']}/Runtimes/splash-m1-1.7.7-m1/python/bin/python3 -m server.server"}
        with mock.patch.object(runtime_control, "read", return_value=row), mock.patch.object(runtime_control, "identity", return_value=current):
            with self.assertRaises(RuntimeError):
                runtime_control.owned()


class HeavyweightGuard(unittest.TestCase):
    def refuse(self, table=None, port=None):
        with self.assertRaises(RuntimeError) as caught:
            runtime_control.exclude_other_models(table=table or "", occupied_port=lambda p: p == port)
        return str(caught.exception)

    def test_refuses_production_q4_another_inkling_and_any_other_runtime(self):
        q4 = Q4.roots(HOME)["assets"] / "Runtimes/splash-m1-1.7.7-m1/python/bin/python3 -u -P -m server.server"
        prod = Production.roots(HOME)["assets"] / "Runtimes/x/python/bin/python3 -m server.server"
        self.assertIn("DwarfStar Q4 has a model loaded", self.refuse(f"77 {q4}"))
        self.assertIn("Production DwarfStar has a model loaded", self.refuse(f"78 {prod}"))
        self.assertIn("Another DwarfStar Inkling runtime", self.refuse(f"79 {RUNTIME}/python/bin/python3 -m server.server"))
        self.assertIn("Another heavyweight runtime", self.refuse("80 /usr/bin/python3 -m mlx_lm.server"))

    def test_refuses_conflicting_ports_naming_their_owner(self):
        self.assertIn("(DwarfStar Q4)", self.refuse(port=8130))
        self.assertIn("(production DwarfStar)", self.refuse(port=8030))
        self.assertIn("8230", self.refuse(port=8230))
        self.assertIn("8231", self.refuse(port=8231))  # the reserved research port is guarded, never used

    def test_an_idle_machine_passes(self):
        runtime_control.exclude_other_models(table="1 /usr/bin/login\n2 /bin/zsh", occupied_port=lambda p: False)

    def test_the_guard_runs_before_every_launch(self):
        source = Path(runtime_control.__file__).read_text()
        serve = source[source.index("def serve_owned"):source.index("def rotate_server_logs")]
        self.assertLess(serve.index("exclude_other_models()"), serve.index("os.execve"))
        self.assertLess(serve.index("pinned()"), serve.index("os.execve"))


class FixedLoop(unittest.TestCase):
    def test_the_production_catalog_is_three_passes_over_layers_6_to_17(self):
        loop = catalog.model("inkling2-mini")["loop"]
        self.assertEqual((loop["count"], loop["core_start"], loop["core_end"], loop["variable"]), (3, 6, 18, "unsupported"))
        self.assertIsNone(catalog.loop_problem(catalog.model("inkling2-mini")))

    def test_any_other_loop_configuration_is_refused(self):
        for change in ({"count": 2}, {"count": 4}, {"count": 1}, {"count": "3"}, {"count": 3.0}, {"core_start": 5},
                       {"core_end": 24}, {"variable": "supported"}):
            bad = model(**change)
            self.assertIsNotNone(catalog.loop_problem(bad), change)
            raw = {**catalog.load(), "models": {"inkling2-mini": bad}}
            with self.assertRaises(catalog.CatalogError, msg=str(change)):
                catalog._validate(raw)
        no_loop = copy.deepcopy(catalog.model("inkling2-mini")); del no_loop["loop"]
        self.assertIsNotNone(catalog.loop_problem(no_loop))

    def test_the_draft_must_be_pinned_for_the_same_loop_count(self):
        bad = copy.deepcopy(catalog.model("inkling2-mini"))
        bad["assets"]["draft"]["loop_count"] = 2
        self.assertIn("draft", catalog.loop_problem(bad))

    def test_the_installed_targets_own_config_is_checked(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)

            def write(**loop):
                base = {"core_start": 6, "core_end": 18, "num_passes": 3, "gate_rank": 64, "is_varloop": False}
                (target / "config.json").write_text(json.dumps({"text_config": {"loop_config": {**base, **loop}}}))
                return instance.loop_check("inkling2-mini", target)

            self.assertTrue(write()["ok"])
            self.assertFalse(write(num_passes=2)["ok"])
            self.assertFalse(write(is_varloop=True)["ok"])  # the research checkpoint is refused
            self.assertFalse(write(core_end=12)["ok"])
            (target / "config.json").unlink()
            self.assertFalse(instance.loop_check("inkling2-mini", target)["ok"])

    def test_loop_count_is_not_a_user_setting(self):
        for row in catalog.load()["profile_file"]["profiles"]:
            self.assertEqual(set(row) - {"id", "model", "reasoning_effort", "policy"}, set())
        argv, env = instance.server_command("inkling2-mini")
        self.assertFalse([a for a in argv if "loop" in a.lower() or "pass" in a.lower()])
        self.assertFalse([k for k in env if "LOOP" in k or "PASS" in k])


class LoopIdentity(unittest.TestCase):
    def test_loop_3_identity_is_not_loop_2_identity(self):
        three, two = catalog.instance_identity(model(count=3)), catalog.instance_identity(model(count=2))
        self.assertNotEqual(three, two)
        self.assertEqual({k for k in three if three[k] != two[k]}, {"loop_count"})  # only the loop count changed
        self.assertNotEqual(catalog.instance_key(model(count=3)), catalog.instance_key(model(count=2)))
        self.assertTrue(catalog.instance_key(model(count=3)).startswith("inkling2-mini.l3."))
        self.assertTrue(catalog.instance_key(model(count=2)).startswith("inkling2-mini.l2."))

    def test_changing_only_the_loop_count_changes_every_cache_key(self):
        for namespace in ("prefix:abc", "prepared-model", "ssd-kv"):
            self.assertNotEqual(catalog.cache_key(model(count=3), namespace), catalog.cache_key(model(count=2), namespace))
        self.assertEqual(catalog.cache_key(model(count=3), "x"), catalog.cache_key(model(count=3), "x"))  # stable
        self.assertNotEqual(catalog.instance_key(model(core_start=0)), catalog.instance_key(model()))

    def test_runtime_state_and_config_are_keyed_by_the_instance(self):
        key = instance.instance_key("inkling2-mini")
        self.assertIn(".l3.", key)
        env = instance.splash_environment("inkling2-mini")
        for name in ("HOME", "SPLASH_DATA_DIR", "TMPDIR"):
            self.assertIn(key, env[name], name)
        config = instance.runtime_config("inkling2-mini")
        self.assertEqual(config["instance_key"], key)
        self.assertEqual(config["loop"], {"count": 3, "core_start": 6, "core_end": 18, "variable": "unsupported"})
        self.assertEqual(config["instance_identity"]["loop_count"], 3)
        with mock.patch.object(catalog, "model", return_value=model(count=2)):
            self.assertNotEqual(instance.splash_environment("inkling2-mini")["SPLASH_DATA_DIR"], env["SPLASH_DATA_DIR"])

    def test_agent_session_namespaces_carry_the_loop_count(self):
        for profile in catalog.profiles("inkling2-mini"):
            self.assertIn("-l3-", profile["state_namespace"])


class ApprovalDefault(unittest.TestCase):
    def test_a_fresh_installation_asks(self):
        self.assertEqual(approval_policy.DEFAULT_MODE, "ask")
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(approval_policy, "CONFIG", Path(folder) / "approval.json"), \
                mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DSINK_APPROVAL_MODE", None)
            self.assertEqual(approval_policy.mode(), "ask")
        self.assertEqual(catalog.policy()["model_defaults"]["agent"]["approval_default"], "ask")


class Zed(unittest.TestCase):
    def test_inkling_entries_are_never_production_or_q4_state(self):
        for name in ("Inkling · Inkling 2 Mini HIGH", "Inkling · anything"):
            self.assertTrue(zed.ours(name))
            self.assertFalse(name.startswith(Production.ZED_PREFIX))
            self.assertFalse(name.startswith(Q4.ZED_PREFIX))
        for name in ("DwarfStar Cyber LOW", "Q4 · Qwen4-35B-A3B HIGH", "Q4 · Qwen4-35B-A3B Abliterated XHIGH", "Other"):
            self.assertFalse(zed.ours(name), name)

    def test_apply_keeps_every_other_entry_and_setting_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = Path(folder) / "settings.json"
            others = {"theme": "x", "agent_servers": {"DwarfStar Cyber LOW": {"command": "p"}, "Q4 \u00b7 Qwen4-35B-A3B HIGH": {"command": "q"}}}
            settings.write_text(json.dumps(others, indent=2) + "\n")
            before = settings.read_text()
            zed.apply(settings, backups=Path(folder) / "b")
            after = json.loads(settings.read_text())
            self.assertEqual([k for k in after["agent_servers"] if not zed.ours(k)], list(others["agent_servers"]))
            stripped = {**after, "agent_servers": {k: v for k, v in after["agent_servers"].items() if not zed.ours(k)}}
            self.assertEqual(json.dumps(stripped, indent=2) + "\n", before)


class DownloadPlan(unittest.TestCase):
    def test_the_m1_plan_names_exact_revisions_and_hashes_under_the_ceiling(self):
        m = catalog.model("inkling2-mini")
        for role, asset in m["assets"].items():
            self.assertEqual(len(asset["revision"]), 40)
            self.assertTrue(asset["path"].startswith("Models/Inkling-2-Mini/"))
            for spec in asset["files"]:
                self.assertTrue(acquire.hub_url(asset["repository"], asset["revision"], spec["name"]).startswith(
                    f"https://huggingface.co/{asset['repository']}/resolve/{asset['revision']}/"))
        budget = acquire.download_budget()
        self.assertTrue(budget["ok"])
        self.assertLess(budget["remaining_bytes"], acquire.DOWNLOAD_CEILING_GIB * acquire.GIB)


class DoctorClassification(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = {r["name"]: r for r in diagnostics.checks()}

    def level(self, suffix):
        return next(r["level"] for name, r in self.rows.items() if name.endswith(suffix))

    def test_identity_and_isolation_rows_are_ready(self):
        for name in ("Filesystem roots", "Ports", "App identity", "Editor and session names", "Git remotes"):
            self.assertEqual(self.rows[name]["level"], "ok", self.rows[name])
        self.assertEqual(self.level("instance identity"), "ok")

    def test_unvalidated_and_deferred_items_are_pending_never_ready(self):
        for suffix in ("tool calls", "coding agent", "Ask approvals", "session resume",
                       "Workstation text chats", "inference telemetry", "backup and restore", "long-context validation", "loop research"):
            self.assertEqual(self.level(suffix), "pending", suffix)

    def test_the_deferred_agent_is_pending_not_an_error(self):
        if paths.omp().exists():
            self.skipTest("an agent copy is installed under these roots")
        for name in ("Oh My Pi agent (Inkling's own copy)", "Agent approval scoping"):
            self.assertEqual(self.rows[name]["level"], "pending", name)
        self.assertNotEqual(self.rows["Agent sources link"]["level"], "error")  # the checkout's link may already exist
        for suffix in ("agent output ceiling", "agent edit tool", "agent history"):
            self.assertNotEqual(self.level(suffix), "ok", suffix)  # never ready while the agent is deferred

    def test_model_load_and_text_are_ready_only_when_validated_and_installed(self):
        status = catalog.model("inkling2-mini")["capability_status"]
        self.assertTrue(status["model_load"].startswith("validated (Inkling M1)"))  # recorded by the M1 bring-up
        # These temporary roots hold no model: the validation is recorded, but nothing is ready here.
        self.assertEqual(self.level("model load"), "pending")
        installed = {"ok": True, "model": "inkling2-mini", "roles": {"target": {"problems": []}, "draft": {"problems": []}}}
        with mock.patch("dsink.acquire.verify_model", return_value=installed), \
                mock.patch.object(instance, "loop_check", return_value={"ok": True, "detail": "3 passes over layers 6-17"}):
            rows = {r["name"]: r for r in diagnostics.checks()}
        for suffix in ("model load", "basic text inference", "DFlash2 speculative decoding", "fixed loop configuration"):
            self.assertEqual(next(r["level"] for n, r in rows.items() if n.endswith(suffix)), "ok", suffix)
        real = catalog.models

        def unvalidated():
            value = copy.deepcopy(real())
            value["inkling2-mini"]["capability_status"]["model_load"] = "pending"
            return value
        with mock.patch("dsink.acquire.verify_model", return_value=installed), mock.patch.object(catalog, "models", unvalidated):
            rows = {r["name"]: r for r in diagnostics.checks()}
        self.assertEqual(next(r["level"] for n, r in rows.items() if n.endswith("model load")), "pending")


if __name__ == "__main__":
    unittest.main()
