"""M1 pre-download gates: everything that must pass before the ~19.5 GB model weights are fetched.

    bin/dsink-python scripts/validate/predownload.py BASELINE.json.gz EVIDENCE_DIR

(or `PYTHONPATH=src python3 -B scripts/validate/predownload.py ...`). Gates:

 1-5, 7, 10. the model-free test suite (identity, product-root isolation, path boundaries, ports, heavyweight-runtime guard,
    catalog, loop/cache identity) through scripts/validate/check.sh on temporary roots
 6. disk space and the 25 GiB download ceiling on the real roots
 7. catalog validation and generated configuration on the real roots
 8. parameter recount from the pinned revision's safetensors header (HTTP Range only) against M0
 9. tokenizer and chat-template round trip from the small metadata files (fetched and hash-verified into the target
    directory, where acquisition reuses them), under Inkling's own Splash Python
 11. no Inkling root, generated path or runtime variable points into production DwarfStar or DwarfStar Q4
 12. production DwarfStar and DwarfStar Q4 unchanged since BASELINE (scripts/validate/frozen_integrity.py)

Writes EVIDENCE_DIR/predownload.json; exit status 0 only if every gate passes.
"""
from __future__ import annotations

import json
import os
import re
import struct
import subprocess
import sys
import time
import urllib.request
from math import prod
from pathlib import Path

CODE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE / "src"))
os.environ.setdefault("DSINK_MODEL", "inkling2-mini")

from dsink import acquire, catalog, identity, instance, paths  # noqa: E402

M0_TOTAL_PARAMS = 26_388_641_280
M0_PER_PASS = 1_091_576_832
SMALL = ("config.json", "generation_config.json", "special_tokens_map.json", "tokenizer_config.json", "tokenizer.json",
         "chat_template.jinja", "processor_config.json", "hf_quant_config.json", "model.safetensors.index.json")


def gate(results: dict, number: str, name: str, fn) -> None:
    started = time.monotonic()
    try:
        ok, detail = fn()
    except Exception as error:  # noqa: BLE001 - a gate reports, never raises
        ok, detail = False, f"{type(error).__name__}: {error}"
    results[number] = {"name": name, "ok": bool(ok), "detail": detail, "seconds": round(time.monotonic() - started, 1)}
    print(f"[{'PASS' if ok else 'FAIL'}] {number:>6} {name}")


def suite():
    out = subprocess.run([str(CODE / "scripts/validate/check.sh")], capture_output=True, text=True, timeout=1800)
    tail = out.stdout.strip().splitlines()[-12:]
    ran = next((l for l in out.stdout.splitlines() + out.stderr.splitlines() if l.startswith("Ran ")), "")
    return out.returncode == 0 and "ALL CHECKS PASSED" in out.stdout, {"returncode": out.returncode, "tests": ran, "tail": tail}


def disk():
    budget = acquire.download_budget()
    gate_ = acquire.disk_gate(budget["remaining_bytes"], paths.MODELS)
    return budget["ok"] and gate_["ok"], {"budget": budget, "disk_gate": gate_}


def catalog_gate():
    catalog.load.cache_clear()
    loaded = catalog.load()
    drift = instance.check("inkling2-mini")
    model = loaded["models"]["inkling2-mini"]
    return (list(loaded["models"]) == ["inkling2-mini"] and not drift and catalog.loop_problem(model) is None,
            {"models": list(loaded["models"]), "drift": drift, "instance_key": catalog.instance_key(model),
             "loop": model["loop"]["count"], "default_profile": loaded["profile_file"]["default"]})


def header_recount():
    asset = catalog.model("inkling2-mini")["assets"]["target"]
    url = acquire.hub_url(asset["repository"], asset["revision"], "model-00001-of-00001.safetensors")

    def ranged(start, end):
        request = urllib.request.Request(url, headers={"Range": f"bytes={start}-{end}", "User-Agent": acquire.USER_AGENT})
        with urllib.request.urlopen(request, timeout=60) as response:
            if response.status != 206:
                raise RuntimeError(f"server ignored Range (HTTP {response.status}); refusing to download the weights")
            return response.read()

    length = struct.unpack("<Q", ranged(0, 7))[0]
    header = json.loads(ranged(8, 8 + length - 1))
    total, core, k, e = 0, range(6, 18), 8, 128
    loop_dense = loop_experts = 0
    for name, spec in header.items():
        if name == "__metadata__" or re.search(r"_scale$|_amax$|_outer_scale_denominator$", name):
            continue
        n = prod(spec["shape"])
        if name.endswith(("w13_weight", "w2_weight")):
            n = n * 2 if spec["dtype"] == "U8" else n
            if int(name.split(".")[3]) in core:
                loop_experts += n
        elif name.startswith("model.llm.layers.") and ".controllers." not in name and int(name.split(".")[3]) in core:
            loop_dense += n  # M0's method: the loop controllers run once per later pass set, not per pass
        total += n
    per_pass = loop_dense + loop_experts * k // e
    ok = total == M0_TOTAL_PARAMS and per_pass == M0_PER_PASS
    return ok, {"header_bytes": length, "tensors": len(header) - ("__metadata__" in header), "total_params": total,
                "per_extra_pass_active": per_pass, "m0": {"total_params": M0_TOTAL_PARAMS, "per_extra_pass_active": M0_PER_PASS}}


def template_roundtrip():
    asset = catalog.model("inkling2-mini")["assets"]["target"]
    target = identity.require_isolated(paths.ASSETS / asset["path"], "The target directory")
    fetched = {}
    for spec in asset["files"]:
        if spec["name"] in SMALL:
            path = target / spec["name"]
            if not path.is_file():
                acquire.download(acquire.hub_url(asset["repository"], asset["revision"], spec["name"]), path, spec)
            fetched[spec["name"]] = acquire.verify_file(path, spec)
    python = paths.ASSETS / catalog.runtime_pin("inkling2-mini")["directory"] / "python/bin/python3"
    out = subprocess.run([str(python), "-I", "-B", str(CODE / "scripts/validate/template_roundtrip.py"), str(target)],
                         capture_output=True, text=True, timeout=600, env={"PATH": "/usr/bin:/bin", "HOME": str(paths.CACHE / "predownload-home")})
    report = json.loads(out.stdout) if out.stdout.strip().startswith("{") else {"ok": False, "stderr": out.stderr[-2000:]}
    return out.returncode == 0 and report.get("ok"), {"files_verified": sorted(fetched), "python": str(python), **report}


def no_frozen_paths():
    model_paths = [paths.ASSETS / a["path"] for a in catalog.model("inkling2-mini")["assets"].values()]
    config = instance.runtime_config("inkling2-mini")
    candidates = {**{f"root {k}": v for k, v in paths.roots().items()}, **{f"asset {p.name}": p for p in model_paths},
                  **{f"runtime env {k}": Path(v) for k, v in config["environment"].items() if v.startswith("/")},
                  "runtime": instance.runtime_directory("inkling2-mini"), "admission lock": paths.admission_lock(),
                  "scratch": paths.scratch_root()}
    overlaps = {name: str(identity.overlaps_frozen(path)) for name, path in candidates.items() if identity.overlaps_frozen(path)}
    env_leaks = [k for k in config["environment"] if k.startswith(identity.FROZEN_ENV_PREFIXES)]
    argv_leaks = [a for a in config["argv"] if "DwarfStar-Q4" in a or "/AI/DwarfStar/" in a]
    return not overlaps and not env_leaks and not argv_leaks, {"checked": len(candidates), "overlaps": overlaps,
                                                                 "env_leaks": env_leaks, "argv_leaks": argv_leaks}


def integrity(baseline: Path, evidence: Path):
    script = CODE / "scripts/validate/frozen_integrity.py"
    now = evidence / "frozen-predownload.json.gz"
    subprocess.run([sys.executable, "-I", "-B", str(script), "snapshot", str(now)], check=True, capture_output=True, timeout=1800)
    out = subprocess.run([sys.executable, "-I", "-B", str(script), "compare", str(baseline), str(now), str(evidence / "frozen-predownload-diff.txt")],
                         capture_output=True, text=True, timeout=600)
    return out.returncode == 0, out.stdout.strip().splitlines()[-8:]


def main(argv: list[str]) -> int:
    baseline, evidence = Path(argv[0]), Path(argv[1])
    evidence.mkdir(parents=True, exist_ok=True)
    results = {}
    gate(results, "1-5,10", "model-free suite: identity, isolation, paths, ports, runtime guard, catalog, loop/cache identity", suite)
    gate(results, "6", "disk space and download ceiling", disk)
    gate(results, "7", "catalog validation and generated configuration (real roots)", catalog_gate)
    gate(results, "8", "parameter/header recount against M0", header_recount)
    gate(results, "9", "tokenizer and chat-template round trip (small metadata)", template_roundtrip)
    gate(results, "11", "no production/Q4 writable path", no_frozen_paths)
    gate(results, "12", "production DwarfStar and DwarfStar Q4 unchanged since the baseline", lambda: integrity(baseline, evidence))
    ok = all(r["ok"] for r in results.values())
    (evidence / "predownload.json").write_text(json.dumps({"ok": ok, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "gates": results}, indent=1) + "\n")
    print("ALL PRE-DOWNLOAD GATES PASSED" if ok else "PRE-DOWNLOAD GATES FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
