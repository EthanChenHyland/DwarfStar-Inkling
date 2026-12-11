# M1: product skeleton and first fixed-3-pass bring-up

Date: 2026-12-11. Machine: Apple M1 Max (24-core GPU), 64 GiB, macOS 26.5.2. Evidence lives in
`~/AI/DwarfStar-Inkling/Manifests/evidence/m1/` and is never part of Git.

## Repository

* Commit 1 is the tracked tree of DwarfStar Q4 v0.2.1 (tag `a32d274`, commit `2ac6793`, tree `7cf23a6`, verified by
  `git write-tree` before committing) plus `PROVENANCE.md`. No Q4 history, `.git`, models, runtimes, agent tree,
  caches, user state, backups, evidence or local configuration was copied.
* Later commits are Inkling's own: identity, isolation, model catalog, gates and bring-up. There is no remote and
  nothing was pushed.

## Pre-download gates

`scripts/validate/predownload.py`, run 2026-12-11 09:18 before any weight was fetched (`predownload.json`). All passed.

| # | Gate | Result |
|---|---|---|
| 1-5, 10 | Model-free suite on temporary roots: identity, product-root isolation, path boundaries, ports, heavyweight-runtime guard, catalog, loop/cache identity (`scripts/validate/check.sh`: 313 tests, syntax, lint, generated configuration, hygiene, doc links) | pass |
| 6 | Disk and download ceiling: 20,519,445,548 bytes still to fetch (the runtime was already installed), at most 25 GiB; 483.6 GiB would stay free (floor 50 GiB) | pass |
| 7 | Catalog validation on the real roots: one model `inkling2-mini`, loop 3, instance key `inkling2-mini.l3.0386c7e421d8`, generated configuration current | pass |
| 8 | Parameter recount from the pinned revision's safetensors header (HTTP Range, 148,408 header bytes, 1,244 tensors): **26,388,641,280** total, **+1,091,576,832** active per extra pass, both identical to M0 | pass |
| 9 | Tokenizer and chat-template round trip from the hash-verified small metadata, under Inkling's own Splash Python (tokenizers 0.22.2, jinja2 3.1.6, transformers 5.15.1): 200,058 tokens; every special token is one id; EOS 200006 and pad 199999 agree with the configs; text round trips exactly; the template renders tools, reasoning, a tool call and a tool result in order and decodes back exactly; all six efforts map to their values; string tool arguments, an unknown effort and audio are refused; `loop_config` is 3 passes over 6-17 | pass |
| 11 | No Inkling root, asset, runtime directory, admission lock, scratch root or runtime variable overlaps production DwarfStar or DwarfStar Q4; no `DSQ4_*`/`DWARFSTAR_*` variable and no frozen path in the runtime's argv | pass |
| 12 | `scripts/validate/frozen_integrity.py`: production DwarfStar and DwarfStar Q4 (repos, apps, every file under their roots), Zed's settings (15 entries: 7 `DwarfStar `, 8 `Q4 · `), the global Bun/Oh My Pi install (24,757 entries) and launchd unchanged since the baseline; no heavyweight model running | pass |

The parameter counts are consistent with the publisher's:

| | Published | Inkling's count (M0 method) |
|---|---|---|
| Total parameters | 26.4B | 26.389B |
| Active at one pass | 3.4B | 3.43B (8 of 128 experts plus every non-expert weight, embeddings and vision included) |
| Added per extra pass | "about 1.0B" | 1.09B |
| Active at 3 passes | 5.4B | 5.61B |

The publisher's 5.4B is the same method with the per-pass increment rounded to 1.0B. Both figures stand, and neither
is wrong.

Gate 9 needs a Python with `tokenizers` and `jinja2`. Inkling's Splash runtime bundles one, so the runtime (one
131,607,815-byte tarball) was acquired before the gates. The model weights came only after all twelve passed.

## Acquisition

| | Planned | Actual |
|---|---:|---:|
| Splash 1.7.7-m1 tarball (`81d82add…04f2`) | 131,607,815 | 131,607,815 |
| Target small metadata (gate 9; reused by acquisition) | 26,379,815 | 26,379,815 |
| Target weights and remaining files, `thinkingmachines/Inkling-2-Mini@fcd43a4` (13 files) | 19,529,462,380 | 19,529,462,380 |
| DFlash2 draft, `incoai/Inkling-2-Mini-DFlash2@4f9088e` (4 files) | 989,983,168 | 989,983,168 |
| **Total new downloads** | **20,677,433,178 (19.26 GiB)** | **20,677,433,178 (19.26 GiB)**; ceiling 25 GiB |

* Free disk: 503.4 GiB before, 483.6 GiB after (floor 50 GiB).
* Each file went to `<file>.partial`, was verified (SHA-256 for LFS files, git blob SHA-1 for small ones) and renamed into
  place. Each directory's `DSINK-COMPLETE.json` marker was written last.
* `dsink model verify --full` then re-hashed all 17 files.
* Not acquired: `mtp.safetensors` (the bundled DSpark draft; Splash uses DFlash2), `.eval_results`, any varloop weights,
  llama.cpp.

### DFlash2 draft

| Field | Value |
|---|---|
| Repository | `incoai/Inkling-2-Mini-DFlash2` |
| Revision | `4f9088ea66c21f2b99ed657d1941c306b03e84d2` |
| Licence | Apache-2.0 (card metadata; the repository has no LICENSE file) |
| Weights | `model.safetensors` 989,975,616 bytes, SHA-256 `217980ab…54ee` |
| Architecture | `DFlash2DraftModel`, 5 sliding-attention layers, block 8, `mask_token_id` 200056 |

Primary evidence that this draft is for Inkling 2 Mini at 3 passes:
* Its card names `base_model: thinkingmachines/Inkling-2-Mini`.
* Its config states `num_target_layers: 48` and `target_layer_ids [5, 23, 41, 48]`, which index the 3-pass model's 48
  layer applications.
* Splash 1.7.7-m1's family table names exactly this repository as the Inkling-2-Mini draft.

Because of the 48-application indexing, the catalog pins it with `loop_count: 3`.

## Runtime and generated configuration

* **Runtime:** Inkling's own unpacked copy at `~/AI/DwarfStar-Inkling/Runtimes/splash-m1-1.7.7-m1`, with no private
  patch. Every file hash matches the published value:

  | File | SHA-256 |
  |---|---|
  | Engine | `2828572a…358f` |
  | `splash.metallib` | `ace0a764…4224` |
  | `host-step.metallib` | `dc7d6916…967d` |
  | `install/gguf.py` adapter | `23c3f575…a406` |

  It is not a link to DwarfStar Q4's runtime, and Q4's runtime was never executed.
* **Generated `runtime.json`:**
  * `127.0.0.1:8230`, `--max-context 131072`, `--language-only`, `--verify-rows all`.
  * Target and draft directories under Inkling's assets root.
  * `loop {count 3, core 6-18, variable unsupported}`, instance key `inkling2-mini.l3.0386c7e421d8`.
  * Environment: `HOME`, `SPLASH_DATA_DIR`, `TMPDIR` and `HF_HOME` under that key, with the Hub offline.
  * No `DSQ4_*` or `DWARFSTAR_*` variables, and no loop or pass option.

## First model bring-up

`scripts/validate/bringup.py`; evidence in `bringup-run1.json` (cold) and `bringup.json` (warm, plus a 2,119-token
probe). Before each start, the script's own preflight found:
* no production DwarfStar, DwarfStar Q4, Inkling or other heavyweight runtime;
* every guarded port free;
* both directories complete and verified;
* catalog and installed `config.json` agreeing on 3 passes over 6-17;
* the plan fitting Metal's 51.84 GiB working set.

`dsink runtime start` then applied Inkling's own guard, the pin and loop checks, and admission.

| | Cold (run 1) | Warm (run 2) |
|---|---:|---:|
| Start to ready (wall) | 26.3 s | 11.0 s |
| Lifecycle `load_seconds` | 26.1 s | 10.8 s |
| Metal memory, current / peak (Splash `memory_actual`) | 19.56 / 19.77 GiB | 19.76 / 19.77 GiB |
| Host resident memory of the runtime's processes, peak | 2.32 GiB | 2.33 GiB |
| Stop | 0.6 s; ports 8230/8231/8238/8239 closed | same |

Splash's own `/status` plan at 131,072 tokens:

| | Value |
|---|---|
| Target weights | 19,557,188,096 bytes (18.21 GiB) |
| Draft weights | 428,015,616 bytes (0.40 GiB) |
| Vision | 0 (not loaded) |
| Reserved buffers in the fixed runtime (shared prefill 600,965,120, shared decode 230,588,416, pipeline 268,435,456, runtime overhead 536,870,912, state staging 4,571,136) | 1,641,431,040 bytes (1.53 GiB) |
| Fixed runtime = target + draft + reserved buffers, exactly | 21,626,634,752 bytes (20.14 GiB) |
| Outside the fixed runtime, per lane: lane state 48,431,104; page and window tables 6,307,840 | 54,738,944 bytes |
| KV | INT8, float32 scales, 540,672-byte pages of 32 tokens = **16,896 bytes per token** (2.06 GiB at 128K) |
| KV capacity left in the 50.8 GiB budget | 32.7 GB |
| `attention_layers` | **48**: the 24 weight layers with the 12 loop layers applied three times |
| Served context | 131,072 |
| Activations | bf16 |

* M0 estimated 32 KiB per token at BF16 KV, which is 16 KiB at INT8: Splash's 16.5 KiB includes the scales.
* The catalog's memory plan now uses these measured values.
* **Correction (M2):** M1 first wrote "buffers 1.69 GiB" here, which does not add up to the 20.14 GiB fixed runtime.
  * "1.69" was a decimal-GB figure (1,696,169,984 bytes = 1.58 GiB) for a wider bucket. That bucket also included lane
    state and the page/window tables, which Splash keeps outside the fixed runtime.
  * The reconciled split is above: 18.21 + 0.40 + 1.53 = 20.14 GiB.
  * `runtime_control.fixed_runtime_breakdown` and `tests/test_memory_accounting.py` now check this against the recorded
    plan.
* Measured Metal memory (19.56-19.77 GiB) is below the 20.14 GiB fixed figure: the pipeline and runtime-overhead
  reserves (0.75 GiB) are budget, not allocations. That is an inference from Splash's field names, not documented
  behaviour.

### Text readiness

Greedy decoding (`temperature 0`), `reasoning_effort: low`, one request at a time, streamed through the OpenAI API, with
the DFlash2 draft active. Readiness only, not a quality benchmark. The first three rows are the cold run's; the warm run repeated them
within 1% on TTFT and added the 2,119-token probe.

| Prompt | Prompt tokens | Output tokens (reasoning) | TTFT | Prefill (Splash) | Decode (Splash) | Draft accepted | Result |
|---|---:|---:|---:|---:|---:|---:|---|
| Arithmetic (17 × 23) | 29 | 45 (37) | 0.24 s | 183 tok/s | 75.8 tok/s | 36/56 | "391" ✓ |
| Factual (capital of France) | 27 | 33 (25) | 0.23 s | 177 tok/s | 61.5 tok/s | 25/49 | "Paris" ✓ |
| Short code (`is_prime`) | 44 | 174 (70) | 0.33 s | 170 tok/s | 79.9 tok/s | 144/203 | one `python` block; `is_prime` correct on 16 values ✓ |
| 2,119-token lookup | 2,119 | 84 | 4.84 s | **446 tok/s** | 65.6 tok/s | 67/112 | "80" ✓ |

* **Speeds:** the short prompts' prefill rates are dominated by fixed per-request cost; the 2,119-token probe is the
  meaningful prefill figure.
* **Draft acceptance over each run:** 66.6% (205/308) and 64.8% (272/420). Server-side decode across the run was
  74.5 tok/s.
* **Output health:**
  * reasoning arrived in `reasoning_content`, answers in `content`;
  * no special token leaked into either;
  * the distinct 8-word-shingle ratio was 1.0 in both channels (no repetition);
  * every request finished with `stop`;
  * there were no crashes, capacity failures or Metal failures.

## Doctor after M1

`bin/dsink doctor`: 31 ready, 23 pending or deferred, 1 optional missing (the agent's browser), 0 blocking.
* **Ready:**
  * identity, roots, ports, app identity and remotes;
  * the pinned runtime, target and draft (verified);
  * the fixed loop configuration and the instance identity;
  * model load, basic text inference and DFlash2 (each ready only because its validation is recorded *and* its files
    are installed here);
  * the generated configuration and the Workstation app.
* **Pending or deferred:**
  * tools, coding agent, Workstation chats, Zed entries, telemetry, backup and restore, long-context validation and loop
    research;
  * vision (not loaded);
  * reasoning profiles;
  * the agent's inherited configuration rows (well-formed, unvalidated, agent deferred).

## Integrity of the frozen products

Neither frozen product was touched, by either comparison:
* the session-start snapshot (08:52, before the repository existed) against 09:38 (`integrity-diff.txt`);
* `frozen_integrity.py`'s pre-download baseline (09:11) against 09:37 (`frozen-final-diff.txt`).

| Checked | Result |
|---|---|
| Production DwarfStar and DwarfStar Q4: git HEAD, branch, status and tags | identical |
| Both installed apps (Info.plist and executable hashes) | identical |
| Every file under both products' assets, data, cache and log roots (388,190 files) | 0 added, removed or changed |
| Zed's settings file (15 entries: 7 `DwarfStar `, 8 `Q4 · `, no Inkling entry) | identical |
| The global Bun/Oh My Pi install (24,757 entries) and `~/.bun/bin` | identical |
| launchd | identical |

* At no point during M1 did a DwarfStar or Q4 heavyweight runtime run, so none was stopped or restarted.
* At the end no Inkling runtime was running and ports 8230, 8231, 8238 and 8239 were closed.

## Deferred (not M1)

| Item | Reason |
|---|---|
| The coding agent (Inkling's own Oh My Pi copy) and tool calls | not installed or validated |
| Zed entries | `Inkling · ` reserved, real settings never written |
| Workstation chat validation | not done |
| Vision | in the checkpoint, not loaded |
| Reasoning profiles | not compared |
| Telemetry | Q4's runtime cards are not validated for Inkling |
| Backup/restore validation | not done |
| Long-context study | 128K configured, quality untested; 1M not tried |
| Loop research | separate checkpoint and runtime lane; port 8231 reserved |
| Release, public repository | not done |
