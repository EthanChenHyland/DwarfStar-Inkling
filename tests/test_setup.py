"""First-run setup: when the wizard opens on its own, and that a missing model's remedy names every expected file."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from dsink import catalog, chats, diagnostics, paths, service


class SetupDocumentTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        data = Path(self.folder.name)
        patches = [mock.patch.object(chats, "ROOT", data / "chats"), mock.patch.object(service, "STATE_FILE", data / "state" / "workstation.json"),
                   mock.patch.object(diagnostics, "checks", return_value=[])]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_a_new_installation_opens_setup_once(self):
        self.assertTrue(service.setup_document()["first_run"])
        service._write_state(setup_completed=1.0)
        document = service.setup_document()
        self.assertEqual((document["first_run"], document["completed"]), (False, 1.0))

    def test_an_installation_in_use_is_not_interrupted(self):
        chats._write(chats.new_record("inkling2-mini-high"))
        self.assertFalse(service.setup_document()["first_run"])


class MissingModelRemedyTests(unittest.TestCase):
    def rows(self, folder):
        with mock.patch.object(paths, "ASSETS", Path(folder)):
            return [r for r in diagnostics._installation() if r["group"] == "Models"]

    def test_a_missing_model_names_the_explicit_acquisition_and_never_downloads(self):
        installed = {**catalog.models()["inkling2-mini"], "install_state": "installed"}
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(catalog, "models", return_value={"inkling2-mini": installed}):
            rows = {r["name"]: r for r in self.rows(folder)}
        target = rows["Inkling 2 Mini target"]
        self.assertEqual(target["level"], "error")  # the catalog says installed; missing files are a real fault
        self.assertIn("bin/dsink model acquire", target["remedy"])
        self.assertIn("fcd43a4241eb71e9f56f5f4d4bb125438cc613d9", target["remedy"])
        self.assertIn("never downloads", target["remedy"])
        for layer in ("vision (model)", "vision in Workstation chats", "vision in the agent", "vision in Zed"):
            self.assertEqual(rows[f"Inkling-2-Mini {layer}"]["level"], "pending")  # nothing is ready while the model is missing

    def test_a_model_planned_but_not_installed_is_pending(self):
        planned = {**catalog.models()["inkling2-mini"], "install_state": "not_installed"}
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(catalog, "models", return_value={"inkling2-mini": planned}):
            rows = {r["name"]: r for r in self.rows(folder)}
        self.assertEqual(rows["Inkling 2 Mini target"]["level"], "pending")
        self.assertEqual(rows["Inkling 2 Mini draft"]["level"], "pending")


if __name__ == "__main__":
    unittest.main()


class AgentToolLinkTests(unittest.TestCase):
    """A temporary instance must not re-point the checkout's agent-tools links at its own roots."""

    def test_environment_roots_never_repoint_existing_links(self):
        import os

        from dsink import instance

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            code, production, scratch = root / "code", root / "production", root / "scratch"
            (code / "agent-tools").mkdir(parents=True)
            (production / "state").mkdir(parents=True)
            (code / "agent-tools" / "state").symlink_to(production / "state")
            with mock.patch.object(instance, "CODE", code), mock.patch.object(instance, "STATE", scratch / "state"), \
                    mock.patch.object(instance, "CACHE", scratch / "cache"), \
                    mock.patch.dict(os.environ, {"DSINK_DATA": str(scratch)}), \
                    mock.patch("dsink.paths.omp_packages", return_value=root / "none"):
                instance.link_agent_tool_data()
            self.assertEqual(Path(os.readlink(code / "agent-tools" / "state")), production / "state")


class AppStatusTests(unittest.TestCase):
    def bundle(self, folder: Path, **info) -> Path:
        import plistlib

        app = folder / "DwarfStar Inkling.app"
        (app / "Contents").mkdir(parents=True)
        (app / "Contents" / "Info.plist").write_bytes(plistlib.dumps(info))
        return app

    def test_current_stale_and_missing(self):
        from dsink import __version__, paths, setup

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertFalse(setup.app_status(root / "absent.app")["installed"])
            good = self.bundle(root / "a", CFBundleShortVersionString=__version__, DwarfStarInklingHome=str(paths.CODE), CFBundleIconFile="DwarfStar Inkling",
                               CFBundleIdentifier="local.dwarfstar-inkling.workstation")
            self.assertTrue(setup.app_status(good)["current"])
            old = self.bundle(root / "b", CFBundleShortVersionString="3.0", DwarfStarInklingHome="/elsewhere")
            status = setup.app_status(old)
            self.assertFalse(status["current"])
            for reason in ("version 3.0", "another checkout", "icon", "bundle identifier"):
                self.assertIn(reason, status["why"])


class StartRecordTests(unittest.TestCase):
    """A data root that never verified the model files (a second checkout, a restored Mac) could not start the model:
    setup writes the start check's record from the files acquisition completed, and never downloads to do it."""

    def run_setup(self, folder: Path, current: bool):
        from dsink import instance, setup

        target, draft = folder / "target", folder / "draft"
        for d in (target, draft):
            d.mkdir()
            (d / catalog.COMPLETE).write_text("{}")
        gate = mock.Mock(return_value=None) if current else mock.Mock(side_effect=RuntimeError("Model files are not verified yet."))
        with mock.patch.object(catalog, "asset_paths", return_value={"target": target, "draft": draft}), \
                mock.patch.object(instance, "assets_current", gate), \
                mock.patch.object(diagnostics, "checks", return_value=[]):
            return {s["step"]: s["result"] for s in setup.run(dry_run=True)["steps"]}

    def test_an_unverified_data_root_gets_the_record(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(self.run_setup(Path(folder), current=False)["Model files (inkling2-mini)"], "would run")

    def test_a_verified_data_root_is_left_alone(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(self.run_setup(Path(folder), current=True)["Model files (inkling2-mini)"], "already done")

    def test_the_doctor_blocks_a_start_it_knows_would_fail(self):
        from dsink import instance

        with mock.patch.object(instance, "assets_current", side_effect=RuntimeError("Model files are not verified yet.")):
            row = diagnostics.start_record_row("inkling2-mini", "Inkling-2-Mini")
        self.assertEqual((row["level"], row["detail"]), ("error", "Model files are not verified yet."))
        with mock.patch.object(instance, "assets_current", return_value=None):
            self.assertEqual(diagnostics.start_record_row("inkling2-mini", "Inkling-2-Mini")["level"], "ok")
