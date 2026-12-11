"""M8: the catalog pin (assets.target) for a derivative whose files are the official release's file set with a rewritten
main shard. Every file's size and hash come from the derivative's own Hugging Face tree at a full revision (git blob
SHA-1, or the LFS SHA-256 for the shard). The shard also gets a delta block: its header plus every tensor of each group
the sampled comparison found changed (or the groups named on the command line, as the derivative's card states them),
as absolute byte ranges, so acquisition can rebuild it from the installed
official shard and accept it only if the whole file's SHA-256 matches.

    python3 -B scripts/validate/abliterated/make_pin.py OFFICIAL_MODEL_JSON SAMPLED_DIFF_JSON|group,group REPO@REVISION > pin.json
"""
import json
import struct
import sys
import urllib.request

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from sampled_diff import fetch, group  # noqa: E402

SHARD = "model-00001-of-00001.safetensors"


def main(official_json, diff_json, target):
    repo, _, revision = target.partition("@")
    assert len(revision) == 40, "a full revision"
    official = json.load(open(official_json))["assets"]["target"]
    wanted = [f["name"] for f in official["files"]]
    tree = json.loads(urllib.request.urlopen(urllib.request.Request(
        f"https://huggingface.co/api/models/{repo}/tree/{revision}?recursive=1", headers={"User-Agent": "dsink-survey"}), timeout=60).read())
    by_name = {t["path"]: t for t in tree if t["type"] == "file"}
    files, omitted = [], []
    for name in wanted:
        t = by_name.get(name)
        if t is None:  # e.g. tiktoken/tokenizer.model: Splash serves from tokenizer.json and never reads it
            omitted.append(name)
            continue
        lfs = t.get("lfs")
        files.append({"name": name, "bytes": t["size"], **({"sha256": lfs["oid"]} if lfs else {"git_blob_sha1": t["oid"]})})
    shard = next(f for f in files if f["name"] == SHARD)
    url = f"https://huggingface.co/{repo}/resolve/{revision}/{SHARD}"
    size = struct.unpack("<Q", fetch(url, 0, 8))[0]
    header = json.loads(fetch(url, 8, 8 + size))
    header.pop("__metadata__", None)
    if diff_json.endswith(".json"):
        groups = {group(n) for n in json.load(open(diff_json))[target]["changed"]}
    else:  # the groups the derivative's card names; the rebuilt file's full SHA-256 is what proves them
        groups = set(diff_json.split(","))
    names = sorted(n for n in header if group(n) in groups)
    ranges = [[0, 8 + size]] + sorted([8 + size + header[n]["data_offsets"][0], 8 + size + header[n]["data_offsets"][1]] for n in names)
    official_shard = next(f for f in official["files"] if f["name"] == SHARD)
    shard["delta"] = {"base_model": "inkling2-mini", "base_role": "target", "base_name": SHARD, "base_sha256": official_shard["sha256"],
                      "tensors": names, "ranges": ranges}
    pin = {"kind": "directory", "path": f"Models/Inkling-2-Mini/{repo.replace('/', '--')}@{revision}", "repository": repo, "revision": revision,
           "bytes": sum(f["bytes"] for f in files), "files": files, **({"omitted_official_files": omitted} if omitted else {})}
    json.dump(pin, sys.stdout, indent=2)
    print(f"\n{repo}: {len(names)} tensors in {sorted(groups)}, {sum(b - a for a, b in ranges) / 1e6:.1f} MB to fetch", file=sys.stderr)


if __name__ == "__main__":
    main(*sys.argv[1:])
