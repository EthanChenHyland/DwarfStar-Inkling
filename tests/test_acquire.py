"""Acquisition: pinned, resumable, verified, atomic, Inkling-only. Runs against a local HTTP server; nothing leaves the Mac."""
import hashlib
import http.server
import io
import json
import tarfile
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from dsink import acquire, identity
from dsink.identity import Production

PAYLOAD = bytes(range(256)) * 4096  # 1 MiB


class RangeHandler(http.server.BaseHTTPRequestHandler):
    files: dict = {}
    honour_range = True
    cut_after: int | None = None  # bytes served before the connection drops (simulated interruption)
    requests: list = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        body = self.files.get(self.path)
        if body is None:
            self.send_error(404)
            return
        start = 0
        header = self.headers.get("Range")
        self.requests.append((self.path, header))
        end = len(body)
        if header and self.honour_range:
            first, _, last = header.split("=")[1].partition("-")
            start, end = int(first), (int(last) + 1 if last else len(body))
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end - 1}/{len(body)}")
        else:
            self.send_response(200)
        chunk = body[start:end]
        if self.cut_after is not None:
            chunk = chunk[: self.cut_after]
            type(self).cut_after = None
        self.send_header("Content-Length", str(end - start))
        self.end_headers()
        try:
            self.wfile.write(chunk)
        except BrokenPipeError:
            pass


class Server:
    def __enter__(self):
        RangeHandler.honour_range, RangeHandler.cut_after, RangeHandler.requests = True, None, []
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), RangeHandler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_port}"
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


def spec(name, data):
    return {"name": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        RangeHandler.files = {"/a.bin": PAYLOAD}
        sleep = mock.patch.object(acquire.time, "sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def test_fresh_download_is_verified_then_promoted(self):
        with Server() as s:
            identity_ = acquire.download(s.base + "/a.bin", self.root / "a.bin", spec("a.bin", PAYLOAD))
        self.assertEqual(identity_["sha256"], hashlib.sha256(PAYLOAD).hexdigest())
        self.assertEqual((self.root / "a.bin").read_bytes(), PAYLOAD)
        self.assertFalse((self.root / "a.bin.partial").exists())
        self.assertFalse((self.root / "a.bin.partial.json").exists())

    def test_an_interrupted_download_resumes_with_range(self):
        with Server() as s:
            RangeHandler.cut_after = 300_000
            acquire.download(s.base + "/a.bin", self.root / "a.bin", spec("a.bin", PAYLOAD))
            ranges = [h for _, h in RangeHandler.requests]
        self.assertEqual(ranges[0], None)
        self.assertEqual(ranges[1], "bytes=300000-")
        self.assertEqual((self.root / "a.bin").read_bytes(), PAYLOAD)

    def test_a_partial_from_an_earlier_run_is_resumed(self):
        (self.root / "a.bin.partial").write_bytes(PAYLOAD[:12345])
        with Server() as s:
            acquire.download(s.base + "/a.bin", self.root / "a.bin", spec("a.bin", PAYLOAD))
            self.assertEqual(RangeHandler.requests[0][1], "bytes=12345-")
        self.assertEqual((self.root / "a.bin").read_bytes(), PAYLOAD)

    def test_a_server_that_ignores_range_restarts_from_zero(self):
        (self.root / "a.bin.partial").write_bytes(b"garbage" * 10)
        with Server() as s:
            RangeHandler.honour_range = False
            acquire.download(s.base + "/a.bin", self.root / "a.bin", spec("a.bin", PAYLOAD))
        self.assertEqual((self.root / "a.bin").read_bytes(), PAYLOAD)

    def test_a_hash_mismatch_is_rejected_and_never_promoted(self):
        wrong = {**spec("a.bin", PAYLOAD), "sha256": "0" * 64}
        with Server() as s, self.assertRaises(acquire.AcquisitionError):
            acquire.download(s.base + "/a.bin", self.root / "a.bin", wrong)
        self.assertFalse((self.root / "a.bin").exists())
        self.assertTrue((self.root / "a.bin.rejected").exists())

    def test_small_hub_files_are_checked_by_git_blob(self):
        data = b'{"x": 1}\n'
        RangeHandler.files["/c.json"] = data
        blob = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
        with Server() as s:
            got = acquire.download(s.base + "/c.json", self.root / "c.json", {"name": "c.json", "bytes": len(data), "git_blob_sha1": blob})
        self.assertEqual(got["git_blob_sha1"], blob)
        with Server() as s, self.assertRaises(acquire.AcquisitionError):
            acquire.download(s.base + "/c.json", self.root / "d.json", {"name": "d.json", "bytes": len(data), "git_blob_sha1": "f" * 40})

    def test_a_promoted_file_is_verified_not_downloaded_again(self):
        (self.root / "a.bin").write_bytes(PAYLOAD)
        with Server() as s:
            acquire.download(s.base + "/a.bin", self.root / "a.bin", spec("a.bin", PAYLOAD))
            self.assertEqual(RangeHandler.requests, [])

    def test_production_destinations_and_branch_revisions_are_refused(self):
        with self.assertRaises(identity.IsolationError):
            acquire.download("http://127.0.0.1:1/x", Production.roots()["assets"] / "Models/x.bin", spec("x.bin", b"x"))
        with self.assertRaises(acquire.AcquisitionError):
            acquire.hub_url("mlx-community/Inkling 2 Mini-4bit", "main", "config.json")
        self.assertEqual(acquire.hub_url("r/m", "a" * 40, "f.json"), "https://huggingface.co/r/m/resolve/" + "a" * 40 + "/f.json")

    def test_the_disk_gate_reserves_margin_and_the_cache_ceiling(self):
        with mock.patch.object(acquire, "free_bytes", return_value=70 * acquire.GIB):
            self.assertFalse(acquire.disk_gate(40 * acquire.GIB, self.root)["ok"])  # 44 + 32 > 70
            self.assertTrue(acquire.disk_gate(10 * acquire.GIB, self.root, ceiling_gib=0)["ok"])  # leaves 60 >= 50

    def test_the_disk_gate_keeps_fifty_gib_free_after_the_download(self):
        gate = acquire.disk_gate(10 * acquire.GIB, self.root, ceiling_gib=0, free=59 * acquire.GIB)
        self.assertFalse(gate["ok"])  # room for the bytes, but only 49 GiB would be left
        self.assertEqual(gate["free_after_bytes"], 49 * acquire.GIB)
        self.assertTrue(acquire.disk_gate(10 * acquire.GIB, self.root, ceiling_gib=0, free=60 * acquire.GIB)["ok"])
        self.assertEqual(acquire.FREE_FLOOR_GIB, 50)

    def test_the_download_ceiling_is_25_gib_and_refuses_before_any_byte(self):
        self.assertEqual(acquire.DOWNLOAD_CEILING_GIB, 25)
        under = acquire.download_budget({"model": 20 * acquire.GIB, "runtime": 1 * acquire.GIB})
        over = acquire.download_budget({"model": 24 * acquire.GIB, "runtime": 2 * acquire.GIB})
        self.assertTrue(under["ok"])
        self.assertFalse(over["ok"])
        with self.assertRaises(acquire.AcquisitionError):
            acquire.require_budget(over)
        with mock.patch.object(acquire, "download_budget", return_value=over), mock.patch.object(acquire, "download") as fetch:
            with self.assertRaises(acquire.AcquisitionError):
                acquire.acquire_model("inkling2-mini")
            fetch.assert_not_called()

    def test_the_real_plan_fits_the_ceiling(self):
        budget = acquire.download_budget()  # temporary roots: everything still to download
        self.assertTrue(budget["ok"], budget)
        self.assertLess(budget["remaining_bytes"], 25 * acquire.GIB)
        self.assertGreater(budget["remaining_bytes"], 20 * 10**9)

    def test_a_second_acquisition_is_locked_out(self):
        with acquire.Lock(self.root / ".lock"), self.assertRaises(acquire.AcquisitionError):
            with acquire.Lock(self.root / ".lock"):
                pass


class ModelAcquisitionTests(unittest.TestCase):
    def test_a_directory_completes_with_a_marker_written_last(self):
        files = {"model.safetensors": PAYLOAD, "config.json": b'{"a": 1}\n'}
        RangeHandler.files = {f"/r/m/resolve/{'b' * 40}/{n}": d for n, d in files.items()}
        listing = [spec("config.json", files["config.json"]), spec("model.safetensors", files["model.safetensors"])]
        asset = {"kind": "directory", "path": "Models/T/r--m@" + "b" * 40, "repository": "r/m", "revision": "b" * 40,
                 "files": listing, "bytes": sum(s["bytes"] for s in listing), "license": "test"}
        with tempfile.TemporaryDirectory() as folder, Server() as s, \
                mock.patch.object(acquire.paths, "ASSETS", Path(folder)), \
                mock.patch.object(acquire.paths, "MODELS", Path(folder) / "Models"), \
                mock.patch.object(acquire.paths, "MANIFESTS", Path(folder) / "Manifests"), \
                mock.patch.object(acquire, "directory_assets", return_value={"target": asset}), \
                mock.patch.object(acquire, "hub_url", side_effect=lambda r, v, n: f"{s.base}/{r}/resolve/{v}/{n}"), \
                mock.patch.object(acquire, "free_bytes", return_value=1 << 50), \
                mock.patch("dsink.instance.verify_assets", return_value={"verified": True, "errors": []}):
            result = acquire.acquire_model("inkling2-mini")
            directory = Path(folder) / asset["path"]
            marker = json.loads((directory / acquire.COMPLETE).read_text())
            self.assertEqual(result["roles"]["target"]["state"], "acquired")
            self.assertEqual(marker["revision"], "b" * 40)
            self.assertEqual({f["name"] for f in marker["files"]}, set(files))
            self.assertTrue((Path(folder) / "Manifests/models/inkling2-mini-target.json").is_file())
            self.assertTrue(acquire.verify_model("inkling2-mini", full=True)["ok"])
            self.assertEqual(acquire.acquire_model("inkling2-mini")["roles"]["target"]["state"], "already complete")
            (directory / "model.safetensors").write_bytes(PAYLOAD[:-1] + b"\x00")
            self.assertFalse(acquire.verify_model("inkling2-mini", full=True)["ok"])


class RuntimeAcquisitionTests(unittest.TestCase):
    def tarball(self, engine: bytes) -> bytes:
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
            for name, data in (("splash-x/engine/splash", engine), ("splash-x/engine/splash.metallib", b"lib"),
                               ("splash-x/install/gguf.py", b"# adapter\n"), ("splash-x/release.json", b'{"version": "x"}')):
                info = tarfile.TarInfo(name); info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
        return buffer.getvalue()

    def run_acquire(self, engine: bytes, published_engine: bytes):
        data = self.tarball(engine)
        RangeHandler.files = {"/t.tar.gz": data}
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        pin = {"release": "x", "release_tarball": "t.tar.gz", "tarball_directory": "Sources/rel", "directory": "Runtimes/splash-x",
               "release_artifacts": {"t.tar.gz": {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "url": None}},
               "published_hashes": {"engine/splash": hashlib.sha256(published_engine).hexdigest(),
                                    "engine/splash.metallib": hashlib.sha256(b"lib").hexdigest()}}
        server = Server().__enter__()
        self.addCleanup(server.__exit__)
        pin["release_artifacts"]["t.tar.gz"]["url"] = server.base + "/t.tar.gz"
        with mock.patch.object(acquire.paths, "ASSETS", root), \
                mock.patch.object(acquire.catalog, "load", return_value={"runtimes": {"runtimes": {"splash-x": pin}}}):
            try:
                return acquire.acquire_runtime("splash-x"), root
            except acquire.AcquisitionError as error:
                return error, root

    def test_a_runtime_is_promoted_only_when_the_published_hashes_match(self):
        result, root = self.run_acquire(b"engine", b"engine")
        self.assertEqual(result["state"], "installed")
        self.assertTrue((root / "Runtimes/splash-x/engine/splash").is_file())
        self.assertTrue((root / "Runtimes/splash-x/dsink-runtime.json").is_file())
        self.assertFalse((root / "Runtimes/splash-x.partial").exists())

    def test_a_published_hash_mismatch_is_never_promoted(self):
        result, root = self.run_acquire(b"tampered", b"engine")
        self.assertIsInstance(result, acquire.AcquisitionError)
        self.assertFalse((root / "Runtimes/splash-x").exists())
        self.assertTrue((root / "Runtimes/splash-x.partial/engine/splash").is_file())  # kept for inspection, never run

    def test_unsafe_tar_paths_are_refused(self):
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
            info = tarfile.TarInfo("../escape"); info.size = 1
            archive.addfile(info, io.BytesIO(b"x"))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.tar.gz"
            path.write_bytes(buffer.getvalue())
            with self.assertRaises(acquire.AcquisitionError):
                acquire._safe_extract(path, Path(folder) / "out")


class NotInSetupTests(unittest.TestCase):
    def test_setup_never_acquires(self):
        """Setup may name the explicit acquire commands in its advice, but never imports or calls one."""
        import ast

        tree = ast.parse((Path(__file__).resolve().parents[1] / "src/dsink/setup.py").read_text())
        imported = {alias.name for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom)) for alias in node.names}
        self.assertNotIn("acquire", imported)
        called = {node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
                  for node in ast.walk(tree) if isinstance(node, ast.Call)}
        self.assertFalse({name for name in called if "acquire" in name or name in ("download", "import_from")}, called)


if __name__ == "__main__":
    unittest.main()


class DeltaTests(unittest.TestCase):
    """Inkling M8: a derivative built from its installed base, fetching only the pinned differing ranges."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.base = self.root / "base" / "shard.safetensors"
        self.base.parent.mkdir()
        self.base.write_bytes(PAYLOAD)
        changed = bytearray(PAYLOAD)
        changed[1000:1100] = b"x" * 100
        changed[500000:500050] = b"y" * 50
        self.derived = bytes(changed)
        self.spec = {**spec("shard.safetensors", self.derived),
                     "delta": {"base_model": "m", "base_role": "target", "base_name": "shard.safetensors",
                               "base_sha256": hashlib.sha256(PAYLOAD).hexdigest(), "ranges": [[1000, 1100], [500000, 500050]]}}

    def test_rebuild_fetches_only_the_ranges_and_matches_the_pin(self):
        with Server() as server:
            RangeHandler.files = {"/derived": self.derived}
            target = self.root / "derived" / "shard.safetensors"
            identity_ = acquire.rebuild(self.base, target, self.spec, server.base + "/derived")
            self.assertEqual(target.read_bytes(), self.derived)
            self.assertEqual(identity_["sha256"], self.spec["sha256"])
            self.assertEqual(sorted(h for _, h in RangeHandler.requests), ["bytes=1000-1099", "bytes=500000-500049"])
            self.assertEqual(acquire.delta_bytes(self.spec), 150)
            self.assertEqual(self.base.read_bytes(), PAYLOAD)  # the base is cloned, never written

    def test_the_plan_counts_only_the_delta_and_the_base_comes_first(self):
        from dsink import catalog

        rows = [r for r in acquire.plan_model("inkling2-mini-abliterated")["files"] if r["file"] == "model-00001-of-00001.safetensors"]
        self.assertEqual(rows[0]["bytes"] - rows[0]["have"], rows[0]["delta_bytes"])  # ~340 MB, never the 19.5 GB shard
        self.assertLess(rows[0]["delta_bytes"], 400_000_000)
        if catalog.model("inkling2-mini")["assets"]["target"]["path"] and not acquire.delta_base(
                next(f for f in catalog.model("inkling2-mini-abliterated")["assets"]["target"]["files"] if f.get("delta"))):
            with self.assertRaisesRegex(acquire.AcquisitionError, "first"):
                acquire.acquire_model("inkling2-mini-abliterated")

    def test_a_wrong_range_is_rejected_and_leaves_nothing(self):
        wrong = {**self.spec, "delta": {**self.spec["delta"], "ranges": [[1000, 1100]]}}  # misses the second change
        with Server() as server:
            RangeHandler.files = {"/derived": self.derived}
            target = self.root / "derived" / "shard.safetensors"
            with self.assertRaises(acquire.AcquisitionError):
                acquire.rebuild(self.base, target, wrong, server.base + "/derived")
            self.assertFalse(target.exists())
            self.assertEqual(list(target.parent.iterdir()), [])

    def test_the_base_is_used_only_when_its_pinned_hash_was_recorded(self):
        record = {"files": [{"name": "shard.safetensors", "bytes": len(PAYLOAD), "sha256": hashlib.sha256(PAYLOAD).hexdigest()}]}
        model = {"assets": {"target": {"path": str(self.base.parent)}}}
        with mock.patch.object(acquire.catalog, "model", return_value=model), mock.patch.object(acquire.paths, "ASSETS", Path("/")), \
                mock.patch.object(acquire, "complete", return_value=record):
            self.assertEqual(acquire.delta_base(self.spec), self.base)
            other = {**self.spec, "delta": {**self.spec["delta"], "base_sha256": "0" * 64}}
            self.assertIsNone(acquire.delta_base(other))
        self.assertIsNone(acquire.delta_base(spec("plain", b"abc")))
