"""M8: survey abliterated Inkling 2 Mini builds against the official checkpoint's exact format, without downloading
weights. For each Hugging Face repository: licence, gating, revision, files and sizes; whether config.json,
hf_quant_config.json, the chat template and the tokenizer files equal the official release's; and, from each
safetensors header (fetched with HTTP range requests), every tensor's name, dtype and shape against the official header.

    python3 -B scripts/validate/abliterated/survey.py OFFICIAL_DIR OUT.json REPO [REPO ...]
"""
import hashlib
import json
import struct
import sys
import urllib.request
from pathlib import Path

API = "https://huggingface.co/api/models/"
COMPARED = ("config.json", "hf_quant_config.json", "chat_template.jinja", "tokenizer.json", "tokenizer_config.json",
            "special_tokens_map.json", "generation_config.json", "processor_config.json")


def get(url, headers=None, limit=None):
    request = urllib.request.Request(url, headers={"User-Agent": "dsink-survey", **(headers or {})})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read(limit) if limit else response.read()


def remote_header(repo, sha, name):
    url = f"https://huggingface.co/{repo}/resolve/{sha}/{name}"
    size = struct.unpack("<Q", get(url, {"Range": "bytes=0-7"}))[0]
    header = json.loads(get(url, {"Range": f"bytes=8-{8 + size - 1}"}))
    header.pop("__metadata__", None)
    return header


def local_header(path):
    with open(path, "rb") as f:
        size = struct.unpack("<Q", f.read(8))[0]
        header = json.loads(f.read(size))
    header.pop("__metadata__", None)
    return header


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main(official, out, *repos):
    official = Path(official)
    ref = local_header(official / "model-00001-of-00001.safetensors")
    ref_files = {n: sha((official / n).read_bytes()) for n in COMPARED if (official / n).is_file()}
    report = {}
    for repo in repos:
        row = {}
        try:
            info = json.loads(get(API + repo + "?blobs=true"))
            card = info.get("cardData") or {}
            row.update(revision=info["sha"], license=card.get("license"), gated=info.get("gated"), base_model=card.get("base_model"),
                       files={s["rfilename"]: s.get("size") for s in info.get("siblings", [])})
            row["bytes"] = sum(v or 0 for v in row["files"].values())
            row["same_files"], row["different_files"], row["missing_files"] = [], [], []
            for name, digest in ref_files.items():
                if name not in row["files"]:
                    row["missing_files"].append(name)
                    continue
                (row["same_files"] if sha(get(f"https://huggingface.co/{repo}/resolve/{info['sha']}/{name}")) == digest else row["different_files"]).append(name)
            header = {}
            for name in sorted(n for n in row["files"] if n.endswith(".safetensors")):
                header.update(remote_header(repo, info["sha"], name))
            added = sorted(set(header) - set(ref))
            missing = sorted(set(ref) - set(header))
            changed = sorted(k for k in set(ref) & set(header) if (ref[k]["dtype"], ref[k]["shape"]) != (header[k]["dtype"], header[k]["shape"]))
            row.update(tensors=len(header), added=added[:40], added_count=len(added), missing=missing[:40], missing_count=len(missing),
                       dtype_or_shape_changed=[(k, ref[k]["dtype"], header[k]["dtype"], ref[k]["shape"], header[k]["shape"]) for k in changed[:40]],
                       changed_count=len(changed), exact_layout=not added and not missing and not changed)
        except Exception as error:  # recorded per repository; the survey goes on
            row["error"] = repr(error)[:300]
        report[repo] = row
        print(repo, "| layout", row.get("exact_layout"), "| +%s -%s ~%s" % (row.get("added_count"), row.get("missing_count"), row.get("changed_count")),
              "| files differ", row.get("different_files"), "| GB", round(row.get("bytes", 0) / 1e9, 2), "|", row.get("license"), row.get("gated"), row.get("error", ""), flush=True)
    Path(out).write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
