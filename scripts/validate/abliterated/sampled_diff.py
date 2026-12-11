"""M8: which tensors of a derivative's main shard differ from the official release, without downloading it. Both shards
have the same header layout and offsets (survey.py), so for every tensor this fetches the same byte windows from the
derivative (HTTP range requests) and from the official file on disk and compares them: the whole tensor when it is at
most 128 KiB, otherwise 64 KiB at its start, middle and end. A tensor reported unchanged could still differ elsewhere;
one reported changed certainly differs.

    python3 -B scripts/validate/abliterated/sampled_diff.py OFFICIAL_SHARD OUT.json REPO@REVISION [...]
"""
import json
import struct
import sys
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

WINDOW = 64 << 10


def header(f):
    size = struct.unpack("<Q", f.read(8))[0]
    h = json.loads(f.read(size))
    h.pop("__metadata__", None)
    return 8 + size, h


def windows(start, end):
    length = end - start
    if length <= 2 * WINDOW:
        return [(start, end)]
    middle = start + length // 2
    return [(start, start + WINDOW), (middle, middle + WINDOW), (end - WINDOW, end)]


def fetch(url, a, b):
    """One byte range; backs off politely when Hugging Face rate-limits (HTTP 429, honouring Retry-After)."""
    import time
    import urllib.error

    request = urllib.request.Request(url, headers={"Range": f"bytes={a}-{b - 1}", "User-Agent": "dsink-survey"})
    for attempt in range(8):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code != 429 or attempt == 7:
                raise
            time.sleep(float(error.headers.get("Retry-After") or 0) or min(60, 2 ** attempt))
        except Exception:
            if attempt == 7:
                raise
            time.sleep(2 ** attempt)


def group(name):
    for key in ("experts.w13", "experts.w2", "attn.wo_ud", "attn.wq", "attn.wk", "attn.wv", "attn.wr", "embed", "lm_head", "vision", "controllers", "norm", "router", "shared"):
        if key in name:
            return key
    return "other"


def main(official, out, *targets):
    with open(official, "rb") as f:
        base, ref = header(f)
    report = {}
    for target in targets:
        repo, _, revision = target.partition("@")
        url = f"https://huggingface.co/{repo}/resolve/{revision}/model-00001-of-00001.safetensors"
        size = struct.unpack("<Q", fetch(url, 0, 8))[0]
        remote = json.loads(fetch(url, 8, 8 + size))
        remote.pop("__metadata__", None)
        rbase = 8 + size

        def compare(name):
            a, b = ref[name]["data_offsets"]
            ra, rb = remote[name]["data_offsets"]
            assert (a, b) == (ra, rb), name
            with open(official, "rb") as f:
                for x, y in windows(a, b):
                    f.seek(base + x)
                    if f.read(y - x) != fetch(url, rbase + x, rbase + y):
                        return name, True
            return name, False

        with ThreadPoolExecutor(6) as pool:
            results = dict(pool.map(compare, sorted(ref)))
        changed = sorted(n for n, c in results.items() if c)
        report[target] = {"changed_count": len(changed), "changed_by_group": dict(Counter(group(n) for n in changed)),
                          "changed_dtypes": dict(Counter(ref[n]["dtype"] for n in changed)), "changed": changed}
        print(target, "| changed", len(changed), "| by group", report[target]["changed_by_group"], "| dtypes", report[target]["changed_dtypes"], flush=True)
        Path(out).write_text(json.dumps(report, indent=1))  # after each repository, so a later failure keeps the earlier ones


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
