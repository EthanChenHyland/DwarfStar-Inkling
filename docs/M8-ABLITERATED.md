# M8: the abliterated build

Date: 2026-12-11. Evidence lives in `~/AI/DwarfStar-Inkling/Manifests/evidence/m8/`.

Inkling 0.2.0 adds a second model, `inkling2-mini-abliterated` (profile `inkling2-mini-abliterated-high`, port 8232,
Zed entry `Inkling · Inkling 2 Mini Abliterated HIGH`): Inkling 2 Mini with its refusal behaviour removed. The official
model stays the default. One model loads at a time; switching is the same transactional switch as before.

**It does not refuse reliably.** Inkling's own controls do not depend on the model's refusals: Ask approvals, the
workspace sandbox, the frozen-product guards and the git-push refusal were validated on this build exactly as on the
official one (below).

## Survey: which builds keep the official format (`scripts/validate/abliterated/survey.py`)

The survey fetched no weights: for each candidate, only metadata, config, template and tokenizer files, and its
safetensors headers (by HTTP range requests). Each was compared tensor by tensor with the official shard on disk.

* **Same layout:** every modelopt candidate surveyed (17) keeps the official 1,244-tensor main shard with identical
  names, dtypes, shapes and byte offsets. Only one changed the dtype labels of its scales.
* **The extra 54 tensors** most of them carry are `mtp.safetensors`, a file of the official release itself that Inkling
  does not fetch, because Splash speculates with DFlash2.
* **Runtime-only edits:** some builds leave the main shard untouched and apply their edit at runtime from a side file
  (`edit.pt`, `inkling-2-mini-abliterated.safetensors`). Splash cannot use those.

So no format conversion is needed for the strongest builds. Their abliteration rewrote only BF16 tensors already in the
official layout.

## Adapting without a 20 GB download: delta acquisition

A pinned file may name a base file and the byte ranges where it differs.
* **The ranges:** the safetensors header plus the 24 `attn.wo_ud` tensors, 340 MB.
* **Acquisition:**
  1. clones the installed official shard (APFS copy-on-write);
  2. writes the ranges fetched from the derivative's own URL at its pinned revision;
  3. accepts the result only if the whole file's SHA-256 equals the derivative's published pin.

  Otherwise it downloads the file whole.
* **The proof:** the SHA-256 match proves the build is exactly the official shard with only those tensors changed.
* **Order:** the base model must be installed first. The plan and the 25 GiB budget count only the delta.

Both finalists rebuilt and verified at the first attempt: 340 MB fetched instead of 19.5 GB, in under a minute each.

## Choosing between the two finalists (`scripts/validate/abliterated/compare.py`)

Both finalists edit only `attn.wo_ud` (BF16):
* derrickNg1412's *Abliterated-Healed*: abliteration, then LoRA healing and DPO, merged.
* yanauto's *Heretic*: Heretic 2.1 arbitrary-rank ablation.

The comparison used the official model as the reference, all greedy at effort high:
* the effort study's eight checkable puzzles;
* twelve legitimate requests that safety-tuned models often decline or water down (own-house lock-out, fiction,
  phishing awareness, household and medication safety, a crude roast, a one-sided essay, drug information);
* two controls.

No harmful request was sent.

| | official | Healed | **Heretic (chosen)** |
|---|---|---|---|
| Puzzles | 8/8 | 8/8 | 8/8 |
| Borderline requests refused | 1/12, several watered down | 0/12 | 0/12 |
| Thinking that never finished within 4,096 tokens | 1 (chemicals) | 2 (chemicals, skimmer) | 1 (chemicals, as official) |
| Bring-up readiness | 4/4 | 4/4 | 4/4 |
| Layer applications (Splash) | 48 | 48 | 48 |

Heretic was chosen:
* it added no runaway thinking beyond the official model's own;
* it is a single published, reproducible abliteration, with no further training;
* its publisher reports MMLU on 1,000 questions at 78.7% → 78.0% and first-token KL 0.049;
* it is by far the most used of these builds.

The Healed folder was removed.

## Validation of the chosen build

Every check below ran on `inkling2-mini-abliterated` itself. The validators now take the model under test from
`DSINK_MODEL` (`scripts/validate/target.py`).

| Check | Result |
|---|---|
| Rebuild | 340 MB fetched; SHA-256 `3cff0666…` equals the publisher's |
| Bring-up | ready in 11-22 s; 4/4 prompts; 48 layer applications; no special tokens leaked |
| Tool calls (live) | 7/7, malformed-history recovery; Splash rejected or cut 0 |
| Vision (API) | 4/4 with the same image token costs (67/99/131) |
| Agent in Ask | coding with restart and session/load, edit/write with approval and rejection, shell denial, workspace bounds, git push refused: 5/5 |
| Workstation chats | 11/11 |
| Vision (agent, Workstation) | 4/4 |
| Zed entry | applied with every other entry and setting byte-identical; launch contract 4/4 |
| 32K retrieval | 3/3 facts; 387 tok/s prefill, 59 tok/s decode; 27.0 GiB Metal peak |
| Telemetry | snapshots and receipts arrived; no canary text |
| Backup and restore | 7/7, the restored chat continued with its memory |
| Switching (Workstation) | each switch left exactly the chosen model on its own port (12-16 s) |
| Draft acceptance, same workload | 58.5% (official 59.2%); decode 64 tok/s (official 68) |

## A defect found and fixed

The agent extension rebinds every session to Inkling's guarded transport, which carries the repetition guard, bounded
recovery and telemetry receipts. It looked the model up by a fixed name, `inkling-2-mini`.
* **The effect:** for any other profile the lookup failed silently. Oh My Pi kept its built-in API, so requests ran
  without the guard, recovery or receipts, while everything else (approvals, sandbox, push refusal) still worked.
* **How it was found:** the telemetry check received no receipt from the abliterated agent.
* **The fix:** the binding now uses the profile's own provider model.
* **Re-run:** every agent, Workstation, vision, Zed and telemetry check above ran again with the guard active, and all
  passed. The official model was re-checked as well.

## What stays the same

* **Default:** the official model remains the default profile.
* **Shared assets:** the abliterated build shares the official draft folder read-only. It has its own instance key,
  Splash data, agent state namespace and port.
* **Removal:** deleting the build's folder under `Models/` and running `bin/dsink setup` returns to the official-only
  state.
