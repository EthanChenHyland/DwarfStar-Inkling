"""Explicit, verified, Inkling-only acquisition of the model, its draft and the Splash runtime (docs/ACQUISITION.md).

    dsink runtime acquire [--yes]          the pinned Splash 1.7.7-m1 release tarball → <assets>/Runtimes/<runtime id>
    dsink model acquire [--model ID] [--yes]   each catalog model's (or one model's) target and draft directories → <assets>/Models/...
    dsink model verify [--model ID] [--full]   every installed file against the catalog (--full re-hashes everything)

Without --yes each command prints its plan (files, sizes, hashes, destination, free space, the disk gate) and changes
nothing. Downloads never happen in `dsink setup`.

Rules:
* Every URL is pinned: a Hugging Face `resolve/<full commit>/<file>` URL or the GitHub release asset of the pinned tag.
* Every destination is under Inkling's roots (`require_isolated`); nothing touches production DwarfStar, a Hugging Face
  cache, ~/.cache, a global Splash, or a global installer. Plain HTTPS through urllib: no credentials, no Hub library.
* Each file is written to `<file>.partial` with `<file>.partial.json` beside it, resumed with HTTP Range after an
  interruption, verified (size, then SHA-256 for LFS files and the runtime tarball, git blob SHA-1 for small Hub files)
  and only then renamed into place. A file that fails verification is moved aside as `<file>.rejected`.
* A per-target lock stops two acquisitions. A directory is complete only when its `DSINK-COMPLETE.json` marker exists,
  written last, listing every file and its hashes.
* The runtime tarball is unpacked into `<runtime>.partial`, its engine and metallib checked against the published
  hashes, and only then renamed into place. A runtime whose published hashes do not match is never promoted or run.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dsink import catalog, paths
from dsink.identity import require_isolated

GIB = 1 << 30
USER_AGENT = "dsink-acquire/1"
COMPLETE = catalog.COMPLETE
CHUNK = 8 << 20
SSD_CACHE_CEILING_GIB = 32  # Splash's --max-cache-disk auto ceiling, kept free beside the downloads
MARGIN = 0.10
# M1's hard limits: never more than this much new download across every pinned asset and the runtime, and never fewer
# than FREE_FLOOR_GIB free on the volume once the remaining downloads have landed.
DOWNLOAD_CEILING_GIB = 25
FREE_FLOOR_GIB = 50


class AcquisitionError(RuntimeError):
    pass


# ------------------------------------------------------------------ hashing


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_blob_sha1(path: Path) -> str:
    digest = hashlib.sha1(f"blob {path.stat().st_size}\0".encode())
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_file(path: Path, spec: dict) -> dict:
    """Size, then the pinned hash. Returns the identity recorded in the completion marker."""
    size = path.stat().st_size
    if size != spec["bytes"]:
        raise AcquisitionError(f"{path.name}: {size} bytes, expected {spec['bytes']}")
    identity = {"name": spec["name"], "bytes": size, "sha256": sha256_file(path)}
    if spec.get("sha256") and identity["sha256"] != spec["sha256"]:
        raise AcquisitionError(f"{path.name}: SHA-256 {identity['sha256']} differs from the pinned {spec['sha256']}")
    if spec.get("git_blob_sha1"):
        blob = git_blob_sha1(path)
        if blob != spec["git_blob_sha1"]:
            raise AcquisitionError(f"{path.name}: git blob {blob} differs from the pinned {spec['git_blob_sha1']}")
        identity["git_blob_sha1"] = blob
    if not spec.get("sha256") and not spec.get("git_blob_sha1"):
        raise AcquisitionError(f"{spec['name']}: no pinned hash; refusing an unverifiable file")
    return identity


# ------------------------------------------------------------------ download


class Progress:
    def __init__(self, total: int, label: str, stream=sys.stderr, every: float = 10.0):
        self.total, self.label, self.stream, self.every = total, label, stream, every
        self.done, self.start, self.lock = 0, time.monotonic(), threading.Lock()
        self.last = self.start

    def add(self, count: int) -> None:
        with self.lock:
            self.done += count
            now = time.monotonic()
            if now - self.last >= self.every:
                self.last = now
                rate = self.done / max(now - self.start, 1e-6)
                print(f"{self.label}: {self.done / GIB:.2f} of {self.total / GIB:.2f} GiB this run · {rate / (1 << 20):.1f} MiB/s",
                      file=self.stream, flush=True)


def _open(url: str, offset: int, timeout: float):
    headers = {"User-Agent": USER_AGENT}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout)


def download(url: str, destination: Path, spec: dict, progress: Progress | None = None, attempts: int = 5,
             timeout: float = 60.0) -> dict:
    """One pinned file into place, verified; resumable. Returns its identity."""
    destination = require_isolated(destination, "A download destination")
    if destination.is_file():
        return verify_file(destination, spec)  # already promoted: verify, never fetch again
    partial = destination.with_name(destination.name + ".partial")
    sidecar = destination.with_name(destination.name + ".partial.json")
    destination.parent.mkdir(parents=True, exist_ok=True)
    sidecar.write_text(json.dumps({"url": url, "bytes": spec["bytes"], "sha256": spec.get("sha256"),
                                   "git_blob_sha1": spec.get("git_blob_sha1"), "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}) + "\n")
    error = None
    for attempt in range(1, attempts + 1):
        offset = partial.stat().st_size if partial.exists() else 0
        if offset > spec["bytes"]:
            partial.unlink()
            offset = 0
        if offset == spec["bytes"]:
            break
        try:
            with _open(url, offset, timeout) as response:
                status = getattr(response, "status", 200)
                if offset and status != 206:
                    offset = 0  # the server ignored Range: start over
                with partial.open("r+b" if offset else "wb") as stream:
                    stream.seek(offset)
                    stream.truncate()
                    for chunk in iter(lambda: response.read(CHUNK), b""):
                        stream.write(chunk)
                        if progress:
                            progress.add(len(chunk))
            if partial.stat().st_size == spec["bytes"]:
                break
            error = AcquisitionError(f"{destination.name}: connection ended at {partial.stat().st_size} of {spec['bytes']} bytes")
        except (urllib.error.URLError, OSError, TimeoutError) as caught:
            error = caught
        time.sleep(min(2 ** attempt, 30))
    else:
        raise AcquisitionError(f"{destination.name}: not complete after {attempts} attempts ({error}); the .partial is kept for a resume")
    try:
        identity = verify_file(partial, spec)
    except AcquisitionError:
        rejected = destination.with_name(destination.name + ".rejected")
        partial.replace(rejected)
        sidecar.unlink(missing_ok=True)
        raise
    partial.replace(destination)  # atomic promotion
    sidecar.unlink(missing_ok=True)
    return identity


class Lock:
    def __init__(self, path: Path):
        self.path = require_isolated(path, "An acquisition lock")

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.stream = self.path.open("a")
        try:
            fcntl.flock(self.stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.stream.close()
            raise AcquisitionError(f"another acquisition holds {self.path}") from None
        return self

    def __exit__(self, *exc):
        fcntl.flock(self.stream, fcntl.LOCK_UN)
        self.stream.close()


def free_bytes(path: Path) -> int:
    probe = path
    while not probe.exists():
        probe = probe.parent
    return shutil.disk_usage(probe).free


def disk_gate(remaining: int, where: Path, ceiling_gib: float = SSD_CACHE_CEILING_GIB, free: int | None = None) -> dict:
    """Whether ``remaining`` more bytes may land on the volume of ``where``: room for them plus 10% and the SSD-cache
    ceiling, and at least FREE_FLOOR_GIB left free afterwards."""
    need = int(remaining * (1 + MARGIN) + ceiling_gib * GIB)
    free = free_bytes(where) if free is None else free
    after = free - remaining
    return {"remaining_bytes": remaining, "required_free_bytes": need, "free_bytes": free, "free_after_bytes": after,
            "free_floor_bytes": FREE_FLOOR_GIB * GIB, "ok": free >= need and after >= FREE_FLOOR_GIB * GIB}


def download_budget(remaining_by_item: dict[str, int] | None = None, ceiling_gib: float = DOWNLOAD_CEILING_GIB) -> dict:
    """The whole acquisition's remaining bytes (every model asset and the runtime tarball) against the hard ceiling.
    Pure when ``remaining_by_item`` is given (tests)."""
    if remaining_by_item is None:
        remaining_by_item = {}
        for model_id in catalog.load().get("models", {}):
            remaining_by_item[f"model {model_id}"] = sum(r["bytes"] - r["have"] for r in plan_model(model_id)["files"])
        for runtime_id in catalog.load().get("runtimes", {}).get("runtimes", {}):
            plan = plan_runtime(runtime_id)
            r = runtime_paths(runtime_id)
            have = plan["bytes"] if (plan["installed"] or r["tarball"].is_file()) else (
                r["tarball"].with_name(r["tarball"].name + ".partial").stat().st_size if r["tarball"].with_name(r["tarball"].name + ".partial").is_file() else 0)
            remaining_by_item[f"runtime {runtime_id}"] = plan["bytes"] - have
    total = sum(remaining_by_item.values())
    return {"items": remaining_by_item, "remaining_bytes": total, "ceiling_bytes": int(ceiling_gib * GIB), "ok": total <= ceiling_gib * GIB}


def require_budget(budget: dict | None = None) -> dict:
    budget = budget or download_budget()
    if not budget["ok"]:
        raise AcquisitionError(f"download ceiling: {budget['remaining_bytes'] / GIB:.2f} GiB remaining exceeds the "
                               f"{budget['ceiling_bytes'] / GIB:.0f} GiB limit; nothing was downloaded")
    return budget


# ------------------------------------------------------------------ models


def hub_url(repository: str, revision: str, name: str) -> str:
    if len(revision) != 40 or any(c not in "0123456789abcdef" for c in revision):
        raise AcquisitionError(f"{repository}: revision {revision!r} is not a full commit; acquisition never follows a branch")
    return f"https://huggingface.co/{repository}/resolve/{revision}/{name}"


def directory_assets(model_id: str) -> dict[str, dict]:
    return {role: asset for role, asset in catalog.model(model_id)["assets"].items() if asset.get("kind") == "directory"}


def complete(directory: Path) -> dict | None:
    try:
        return json.loads((directory / COMPLETE).read_text())
    except (OSError, ValueError):
        return None


def donors(asset: dict, directory: Path) -> list[Path]:
    """Completed directories of the same repository at another revision: Inkling's own earlier pins of this asset."""
    prefix = asset["repository"].replace("/", "--") + "@"
    root = directory.parent
    return sorted(p for p in root.glob(prefix + "*") if p != directory and p.is_dir() and complete(p)) if root.is_dir() else []


def reusable(asset: dict, directory: Path, spec: dict) -> Path | None:
    """A file of an earlier completed revision whose recorded identity (size and pinned hash) equals this pin's. It is
    only a candidate: `adopt` re-hashes the clone against the new pin before it is used."""
    for donor in donors(asset, directory):
        row = {f["name"]: f for f in complete(donor)["files"]}.get(spec["name"])
        path = donor / spec["name"]
        if not row or not path.is_file() or row.get("bytes") != spec["bytes"] or path.stat().st_size != spec["bytes"]:
            continue
        if (spec.get("sha256") and row.get("sha256") == spec["sha256"]) or \
                (not spec.get("sha256") and spec.get("git_blob_sha1") and row.get("git_blob_sha1") == spec["git_blob_sha1"]):
            return path
    return None


def adopt(source: Path, target: Path, spec: dict) -> dict:
    """Place a reusable file without downloading it: an APFS clone (copy-on-write: no copy, no extra space) to a staging
    name, verified against the new pin (size and every pinned hash), then renamed into place. A clone that does not
    verify is removed and the file is downloaded as usual."""
    target = require_isolated(target, "A reused model file")
    staged = target.with_name(target.name + ".reuse")
    staged.unlink(missing_ok=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["/bin/cp", "-c", "-p", str(source), str(staged)], check=True)
    try:
        identity = verify_file(staged, spec)
    except AcquisitionError:
        staged.unlink(missing_ok=True)
        raise
    staged.replace(target)
    return identity


# ------------------------------------------------------------------ delta: a derivative built from its installed base
#
# A pinned file may carry "delta": {"base_model", "base_role", "base_name", "base_sha256", "ranges": [[start, end], ...]}:
# the derivative differs from the named file of another installed model (Inkling M8: an abliterated build whose main
# shard is the official shard with a few BF16 tensors rewritten) only inside those byte ranges, which come from the
# derivative's own pinned URL. Acquisition clones the base (APFS copy-on-write), writes the fetched ranges, and accepts
# the result only if its full SHA-256 equals the derivative's own pin; otherwise the file is downloaded whole.


def delta_base(spec: dict) -> Path | None:
    """The installed, verified base file a delta pin names, or None (then the file is downloaded whole)."""
    delta = spec.get("delta")
    if not delta:
        return None
    try:
        asset = catalog.model(delta["base_model"])["assets"][delta["base_role"]]
    except (KeyError, catalog.CatalogError):
        return None
    directory = paths.ASSETS / asset["path"]
    record = complete(directory)
    row = {f["name"]: f for f in (record or {}).get("files", [])}.get(delta["base_name"])
    path = directory / delta["base_name"]
    if not row or row.get("sha256") != delta["base_sha256"] or not path.is_file() or path.stat().st_size != spec["bytes"]:
        return None
    return path


def delta_bytes(spec: dict) -> int:
    return sum(end - start for start, end in spec["delta"]["ranges"])


def _fetch_range(url: str, start: int, end: int, attempts: int = 8, timeout: float = 60.0) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Range": f"bytes={start}-{end - 1}"})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                data = response.read()
            if getattr(response, "status", 206) != 206 or len(data) != end - start:
                raise AcquisitionError(f"range {start}-{end}: the server returned {len(data)} bytes (status {getattr(response, 'status', '?')})")
            return data
        except urllib.error.HTTPError as error:
            if attempt == attempts - 1:
                raise AcquisitionError(f"range {start}-{end}: {error}") from error
            time.sleep(float(error.headers.get("Retry-After") or 0) or min(60, 2 ** attempt))
        except (urllib.error.URLError, OSError, TimeoutError) as error:
            if attempt == attempts - 1:
                raise AcquisitionError(f"range {start}-{end}: {error}") from error
            time.sleep(min(30, 2 ** attempt))
    raise AcquisitionError(f"range {start}-{end}: not fetched")


def rebuild(base: Path, target: Path, spec: dict, url: str, progress: Progress | None = None) -> dict:
    """The derivative file from its base and its pinned ranges, verified against its own pin, then renamed into place."""
    target = require_isolated(target, "A rebuilt model file")
    staged = target.with_name(target.name + ".delta")
    staged.unlink(missing_ok=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["/bin/cp", "-c", str(base), str(staged)], check=True)
    try:
        os.chmod(staged, 0o644)
        with staged.open("r+b") as stream:
            for start, end in spec["delta"]["ranges"]:
                data = _fetch_range(url, start, end)
                stream.seek(start)
                stream.write(data)
                if progress:
                    progress.add(len(data))
        identity = verify_file(staged, spec)
    except BaseException:
        staged.unlink(missing_ok=True)
        raise
    staged.replace(target)
    return identity


def plan_model(model_id: str) -> dict:
    rows, remaining = [], 0
    for role, asset in directory_assets(model_id).items():
        directory = paths.ASSETS / asset["path"]
        done = complete(directory) is not None
        for spec in asset["files"]:
            target = directory / spec["name"]
            partial = target.with_name(target.name + ".partial")
            donor = None if done or target.is_file() else reusable(asset, directory, spec)
            base = None if done or target.is_file() or donor else delta_base(spec)
            # A delta whose base is not installed yet: the base model must be acquired first (acquire_model refuses
            # otherwise), so the plan and the budget count only the ranges this file will fetch.
            after = None if done or target.is_file() or donor or base or not spec.get("delta") else spec["delta"]["base_model"]
            have = spec["bytes"] if done or target.is_file() or donor else (partial.stat().st_size if partial.is_file() else 0)
            if base or after:
                have = spec["bytes"] - delta_bytes(spec)  # only the differing ranges are fetched
            remaining += spec["bytes"] - have
            rows.append({"role": role, "file": spec["name"], "bytes": spec["bytes"], "have": have,
                         "hash": spec.get("sha256") or ("git:" + spec.get("git_blob_sha1", "")),
                         **({"reuse_from": donor.parent.name} if donor else {}),
                         **({"delta_from": base.parent.name, "delta_bytes": delta_bytes(spec)} if base else {}),
                         **({"delta_after": after, "delta_bytes": delta_bytes(spec)} if after else {})})
    gate = disk_gate(remaining, paths.MODELS)
    return {"model": model_id, "roles": {role: {"repository": a["repository"], "revision": a["revision"], "path": str(paths.ASSETS / a["path"]),
                                                "license": a.get("license"), "bytes": a["bytes"], "complete": complete(paths.ASSETS / a["path"]) is not None}
                                         for role, a in directory_assets(model_id).items()},
            "files": rows, "disk_gate": gate}


def acquire_model(model_id: str, parallel: int = 3) -> dict:
    require_budget()
    plan = plan_model(model_id)
    first = sorted({r["delta_after"] for r in plan["files"] if r.get("delta_after")})
    if first:
        raise AcquisitionError(f"{model_id} is rebuilt from {', '.join(first)} (only the differing tensors are fetched): "
                               f"run `bin/dsink model acquire --model {first[0]} --yes` first; nothing was downloaded")
    if not plan["disk_gate"]["ok"]:
        g = plan["disk_gate"]
        raise AcquisitionError(f"disk gate: {g['free_bytes'] / GIB:.1f} GiB free, {g['required_free_bytes'] / GIB:.1f} GiB required "
                               f"(remaining download + 10% + the SSD-cache ceiling) and {FREE_FLOOR_GIB} GiB must stay free "
                               f"(would leave {g['free_after_bytes'] / GIB:.1f}); nothing was downloaded or deleted")
    results = {}
    for role, asset in directory_assets(model_id).items():
        directory = require_isolated(paths.ASSETS / asset["path"], f"The {role} directory")
        if complete(directory):
            results[role] = {"state": "already complete", "path": str(directory)}
            continue
        with Lock(catalog.acquisition_lock(directory)):
            reused = {}
            for spec in asset["files"]:  # identical bytes already on this Mac under an earlier pin: cloned and re-verified
                target = directory / spec["name"]
                source = None if target.is_file() else reusable(asset, directory, spec)
                if source:
                    try:
                        adopt(source, target, spec)
                        reused[spec["name"]] = source.parent.name
                    except AcquisitionError:
                        pass  # downloaded below like any missing file
            rebuilt = {}
            for spec in asset["files"]:  # a derivative of an installed base: only its differing ranges are fetched
                target = directory / spec["name"]
                base = None if target.is_file() else delta_base(spec)
                if base:
                    try:
                        rebuild(base, target, spec, hub_url(asset["repository"], asset["revision"], spec["name"]),
                                Progress(delta_bytes(spec), f"{role} {spec['name']} (delta)"))
                        rebuilt[spec["name"]] = {"base": base.parent.name, "fetched_bytes": delta_bytes(spec)}
                    except AcquisitionError as error:  # downloaded whole below
                        print(f"{spec['name']}: delta rebuild failed ({error}); downloading the whole file", file=sys.stderr)
            todo = [s for s in asset["files"] if not (directory / s["name"]).is_file()]
            progress = Progress(sum(s["bytes"] for s in todo), f"{role} {asset['repository']}")
            with ThreadPoolExecutor(max_workers=parallel) as pool:
                futures = {s["name"]: pool.submit(download, hub_url(asset["repository"], asset["revision"], s["name"]),
                                                  directory / s["name"], s, progress) for s in asset["files"]}
                identities = [futures[s["name"]].result() for s in asset["files"]]
            extra = sorted(p.name for p in directory.iterdir() if p.is_file() and p.name not in {s["name"] for s in asset["files"]}
                           and not p.name.startswith("."))
            marker = {"schema": 1, "product": "dwarfstar-inkling", "role": role, "repository": asset["repository"], "revision": asset["revision"],
                      "license": asset.get("license"), "completed_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                      "bytes": sum(i["bytes"] for i in identities), "files": identities, "unexpected_files": extra,
                      **({"reused_from": reused} if reused else {}), **({"rebuilt_from": rebuilt} if rebuilt else {})}
            temporary = directory / (COMPLETE + ".tmp")
            temporary.write_text(json.dumps(marker, indent=1) + "\n")
            temporary.replace(directory / COMPLETE)
            manifest = require_isolated(paths.MANIFESTS / "models" / f"{model_id}-{role}.json", "A model manifest")
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text(json.dumps(marker, indent=1) + "\n")
            results[role] = {"state": "acquired", "path": str(directory), "bytes": marker["bytes"], "files": len(identities),
                             "reused": reused, "rebuilt": rebuilt, "downloaded_bytes": sum(s["bytes"] for s in todo)}
    from dsink import instance  # the record the model start checks (paths, sizes, hashes): kept in step with the pin

    try:
        record = instance.verify_assets(model_id)
    except OSError as error:
        record = {"verified": False, "errors": [str(error)]}
    return {"ok": bool(record.get("verified")), "model": model_id, "roles": results,
            "verified_record": {"verified": record.get("verified"), "errors": record.get("errors")}}


def verify_model(model_id: str, full: bool = False) -> dict:
    report, ok = {}, True
    for role, asset in directory_assets(model_id).items():
        directory = paths.ASSETS / asset["path"]
        marker = complete(directory)
        problems = []
        if marker is None:
            problems.append("not complete (no DSINK-COMPLETE.json)")
        else:
            if marker.get("revision") != asset["revision"]:
                problems.append(f"marker revision {marker.get('revision')} differs from the catalog {asset['revision']}")
            recorded = {f["name"]: f for f in marker["files"]}
            for spec in asset["files"]:
                path = directory / spec["name"]
                if not path.is_file():
                    problems.append(f"missing {spec['name']}")
                elif path.stat().st_size != spec["bytes"]:
                    problems.append(f"{spec['name']}: size differs")
                elif full:
                    try:
                        verify_file(path, spec)
                    except AcquisitionError as error:
                        problems.append(str(error))
                elif spec.get("sha256") and recorded.get(spec["name"], {}).get("sha256") != spec["sha256"]:
                    problems.append(f"{spec['name']}: marker hash differs from the catalog")
        ok &= not problems
        report[role] = {"path": str(directory), "complete": marker is not None, "problems": problems, "full_hash": full}
    return {"ok": ok, "model": model_id, "roles": report}


# ------------------------------------------------------------------ runtime


def runtime_paths(runtime_id: str) -> dict:
    pin = catalog.load()["runtimes"]["runtimes"][runtime_id]
    artifact = pin["release_artifacts"][pin["release_tarball"]]
    return {"pin": pin, "artifact": artifact, "tarball": paths.ASSETS / pin["tarball_directory"] / pin["release_tarball"],
            "runtime": paths.ASSETS / pin["directory"]}


def plan_runtime(runtime_id: str) -> dict:
    r = runtime_paths(runtime_id)
    installed = (r["runtime"] / "dsink-runtime.json").is_file()
    tarball = r["tarball"]
    have = r["artifact"]["bytes"] if tarball.is_file() else (tarball.with_name(tarball.name + ".partial").stat().st_size
                                                             if tarball.with_name(tarball.name + ".partial").is_file() else 0)
    return {"runtime": runtime_id, "url": r["artifact"]["url"], "sha256": r["artifact"]["sha256"], "bytes": r["artifact"]["bytes"],
            "tarball": str(tarball), "destination": str(r["runtime"]), "installed": installed,
            "published": r["pin"]["published_hashes"], "disk_gate": disk_gate(r["artifact"]["bytes"] - have + 2 * r["artifact"]["bytes"], r["runtime"], 0)}


def _safe_extract(tarball: Path, into: Path) -> None:
    with tarfile.open(tarball, "r:gz") as archive:
        for member in archive.getmembers():
            name = Path(member.name)
            if name.is_absolute() or ".." in name.parts:
                raise AcquisitionError(f"unsafe path in the runtime tarball: {member.name}")
        archive.extractall(into, filter="data")


def acquire_runtime(runtime_id: str) -> dict:
    r = runtime_paths(runtime_id)
    runtime = require_isolated(r["runtime"], "The runtime directory")
    if (runtime / "dsink-runtime.json").is_file():
        return {"ok": True, "state": "already installed", "runtime": str(runtime), **json.loads((runtime / "dsink-runtime.json").read_text())}
    spec = {"name": r["pin"]["release_tarball"], "bytes": r["artifact"]["bytes"], "sha256": r["artifact"]["sha256"]}
    require_budget()
    gate = plan_runtime(runtime_id)["disk_gate"]
    if not gate["ok"]:
        raise AcquisitionError(f"disk gate: {gate['free_bytes'] / GIB:.1f} GiB free; {FREE_FLOOR_GIB} GiB must stay free; nothing was downloaded")
    with Lock(catalog.acquisition_lock(runtime)):
        identity = download(r["artifact"]["url"], r["tarball"], spec, Progress(spec["bytes"], "runtime tarball"))
        staging = runtime.with_name(runtime.name + ".partial")
        if staging.exists():
            shutil.rmtree(staging)
        unpack = runtime.with_name(runtime.name + ".unpack")
        if unpack.exists():
            shutil.rmtree(unpack)
        unpack.mkdir(parents=True)
        _safe_extract(r["tarball"], unpack)
        tops = [p for p in unpack.iterdir() if not p.name.startswith(".")]
        top = tops[0] if len(tops) == 1 and tops[0].is_dir() else unpack
        top.rename(staging)
        if unpack.exists():
            shutil.rmtree(unpack)
        published = r["pin"]["published_hashes"]
        measured = {name: sha256_file(staging / name) for name in ("engine/splash", "engine/splash.metallib") if (staging / name).is_file()}
        mismatched = {name: measured.get(name) for name, digest in published.items() if name.startswith("engine/") and measured.get(name) != digest}
        if mismatched:
            raise AcquisitionError(f"published hashes do not match ({mismatched}); the unpacked runtime stays in {staging} and is never run")
        record = {"schema": 1, "product": "dwarfstar-inkling", "runtime": runtime_id, "release": r["pin"]["release"],
                  "tarball": identity, "installed_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  "engine_sha256": measured["engine/splash"], "metallib_sha256": measured["engine/splash.metallib"],
                  "shader_sha256": {p.name: sha256_file(p) for p in sorted((staging / "engine").glob("*.metallib"))},
                  "adapter_sha256": {"install/gguf.py": sha256_file(staging / "install/gguf.py")},
                  "release_json": json.loads((staging / "release.json").read_text()) if (staging / "release.json").is_file() else None,
                  "published_hashes_match": True}
        (staging / "dsink-runtime.json").write_text(json.dumps(record, indent=1) + "\n")
        staging.rename(runtime)  # atomic promotion
    return {"ok": True, "state": "installed", "runtime": str(runtime), **record}


# ------------------------------------------------------------------ CLI


def _print(value: dict) -> None:
    print(json.dumps(value, indent=1, default=str))


def runtime_main(argv: list[str]) -> int:
    runtime_id = next(iter(catalog.load()["runtimes"]["runtimes"]))
    try:
        if "--yes" not in argv:
            plan = plan_runtime(runtime_id)
            _print({"dry_run": True, **plan, "budget": download_budget(),
                    "to_download": "nothing: already installed (`bin/dsink release-check` verifies its hashes)" if plan.get("installed") else "rerun with --yes"})
            return 0
        _print(acquire_runtime(runtime_id))
        return 0
    except (AcquisitionError, OSError) as error:
        _print({"ok": False, "error": str(error)})
        return 1


def model_main(argv: list[str]) -> int:
    """`dsink model acquire|verify [--model ID]`: one model, or every model in the catalog (M17: there are two)."""
    chosen = argv[argv.index("--model") + 1] if "--model" in argv and argv.index("--model") + 1 < len(argv) else None
    model_ids = [catalog.model(chosen)["id"]] if chosen else list(catalog.models())
    try:
        if argv[:1] == ["verify"]:
            results = [verify_model(m, full="--full" in argv) for m in model_ids]
            _print(results[0] if len(results) == 1 else {"ok": all(r["ok"] for r in results), "models": results})
            return 0 if all(r["ok"] for r in results) else 1
        if argv[:1] != ["acquire"]:
            print(__doc__)
            return 2
        if "--yes" not in argv:
            plans = [{"dry_run": True, **plan, "budget": download_budget(),
                      "to_download": "nothing: every file present" if all(r.get("complete") for r in plan.get("roles", {}).values())
                      else "rerun with --yes"} for plan in (plan_model(m) for m in model_ids)]
            _print(plans[0] if len(plans) == 1 else {"dry_run": True, "models": plans})
            return 0
        results = [acquire_model(m) for m in model_ids]
        _print(results[0] if len(results) == 1 else {"ok": all(r["ok"] for r in results), "models": results})
        return 0 if all(r["ok"] for r in results) else 1
    except (AcquisitionError, OSError) as error:
        _print({"ok": False, "error": str(error)})
        return 1
