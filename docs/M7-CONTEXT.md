# M7: long contexts and reliability

Date: 2026-12-11. Evidence lives in `~/AI/DwarfStar-Inkling/Manifests/evidence/m7/`. Measured on one Apple M1 Max
(64 GiB) with the vision tower loaded and the 131,072-token context configured (INT8 KV, 16,896 B/token at 3 passes).

## Context ladder (`scripts/validate/context_ladder.py`)

Each document is synthetic, deterministic and non-repeating, with three facts planted at 10%, 50% and 90%. Two requests
were sent, both greedy at effort high:
* one asking for all three facts;
* a second question on the same document, to measure prefix reuse.

| Prompt tokens | Prefill | Prefill rate | Decode rate | Facts found | Second question: reused / time | Metal after |
|---:|---:|---:|---:|:-:|---:|---:|
| 7,956 | 18.3 s | 435 tok/s | 50.9 tok/s | 3/3 | 4,096 / 11.7 s | 23.5 GiB |
| 32,142 | 87.1 s | 369 tok/s | 51.6 tok/s | 3/3 | 28,672 / 13.5 s | 24.2 GiB |
| 64,356 | 203.8 s | 316 tok/s | 46.9 tok/s | 3/3 | 61,440 / 13.9 s | 25.5 GiB |
| 123,850 | 447.0 s | 270 tok/s | 42.9 tok/s | 3/3 | 118,784 / 27.4 s | 27.7 GiB |

* **Retrieval:** every rung found all three facts, and every second question was answered correctly. Every request
  ended with `stop`.
* **Prefix reuse:** Splash reuses the shared prefix in 4,096-token blocks. A follow-up on a 124K document takes about
  27 s instead of about 7.5 minutes.
* **Memory:** Splash's Metal memory grows with the longest context served, from 20.1 GiB at load to 27.7 GiB at 124K.
  That is well under the 51.84 GiB Metal working set and the measured safe limit.
* **Scope:** this is a retrieval and stability check, not a long-context quality benchmark.

## Reliability

* **Start:**
  * cold 26.1 s and warm 10.8-14 s text-only (M1);
  * 22.0 s with the vision tower (M3).
* **Restart and resume:** an agent restart followed by `session/load` (M2 and M4), a Workstation service restart (M2),
  and a chat restored from backup (M6) all resumed the same agent session.
* **Malformed tool calls:** recovery after a malformed call, and Splash rejecting none of 7 live calls (M2).
* **Agent endurance** (`scripts/validate/agent_endurance.py`): one Ask session of eight consecutive turns built and
  changed a small project, and asked for 18-19 approvals. The work covered:
  * a class;
  * tests;
  * error handling;
  * a JSON round trip;
  * a rename across code and tests;
  * a README.

  All eight turns ended normally, in 3.1-3.3 minutes, with conversations up to 65K tokens. The 20 tests passed and no
  agent process was left.

## Memory pressure (`scripts/validate/memory_pressure.py`)

A ballast process held incompressible memory, pushing the Mac into critical pressure and heavy swap.
* **Start gate:** with 23.0 GiB available against the 24.4 GiB the model needs at 128K, `runtime start` refused, naming
  both figures, and started nothing (port 8230 stayed closed). Once the ballast was released, it started in 14.4 s.
* **Serving under pressure:** the ballast held 71 GiB, the pressure level was critical and 2.8M pages were swapped out.
  * A 32K-token retrieval was still answered correctly at 397 tok/s prefill and 54 tok/s decode, the same as without
    pressure: Splash's model memory is wired GPU memory and is not swapped.
  * A short request took 1.6 s.
  * Splash's governor stopped growing its cache rather than compete for memory (`growth_allowed: false`, 56 reservations
    denied).
  * The model was healthy after the ballast was released, and the Mac returned to normal pressure.
* **Cost:** the other applications' memory was swapped out, and about 5.5 GB was still in swap afterwards.

## Memory over a session

Splash keeps finished requests' KV pages as prefix cache. They sit in a pool its memory governor bounds (`memory_governor`
in `/status`). Splash's Metal memory therefore rises with the context served and is returned only when the model stops.
* **Measured:** 20.1 GiB at load; 27.7 GiB after the 124K rung; 29.0 → 30.6 GiB across the endurance session.
* **The governor at the end:** 31.3 GiB charged of its 50.8 GiB limit, with 19.5 GiB of headroom and 0 reservations
  denied. The limit sits below the 51.84 GiB Metal working set.
* **The host:** 45% of memory free and 0 swapouts.

The first endurance run's check required growth under 1 GiB. It failed at 1.27 GiB, and that check was wrong for a
prefix-caching pool. The check is now the governor's bound, which held in both runs. Inkling sets no `--max-memory`,
like Q4 before it. Running other memory-heavy work alongside a long session competes with that pool.

## Workstation settings and error handling (`scripts/validate/workstation_settings.py`)

The validator uses its own service child, the real data root and the live model, and restores everything at the end.
* **Survived a service restart:**
  * the approval mode (Full Auto is refused without its confirmation);
  * the selected profile;
  * a folder;
  * a chat's title, pin, star, tags, folder and archive state.
* **Refused with a clear 400/404, the service still answering:**
  * an unknown profile, endpoint or chat;
  * a fake image ("does not match its type") and an oversized one (8 MB limit);
  * a second message while a reply runs;
  * a delete without its confirmation;
  * a foreign `Host` header.
* **Model stopped:** a message is refused ("Start it from the Run view to continue"), and the Workstation restarts the
  model.
* **Splash killed mid-reply (`kill -9`)**, found and fixed in this milestone.
  * Before the fix, the turn stayed silent for over ten minutes. Oh My Pi's default automatic retries (10, waits up to
    300 s) wrapped its own fixed inner retries, about 32 s per attempt.
  * Inkling's agent configuration now sets `retry.maxRetries: 1` and `retry.maxDelayMs: 10000`.
  * The chat now records an error with the remedy within about a minute, keeps its history, and continues once the
    model is restarted.
* **Service stopped mid-reply**, also found and fixed.
  * Before the fix, the service had no SIGTERM handler, so the agent, which runs in its own process session, outlived
    it.
  * SIGTERM now runs the normal shutdown, which stops each answering agent's whole process group. No agent process is
    left, and on restart the chat says the reply was interrupted.

## Clean install

A fresh clone was given its own empty data, cache and log roots and its own app location (`config/local.json`). It shared
only the pinned, already-acquired model, runtime and agent files. Then:
* `bin/dsink setup` wrote the configuration, recorded the verified model files, recorded the agent patch and built the
  app. A second run changed nothing, and the doctor reported 0 blocking items.
* The model started from that install (22.1 s), and the full Workstation chat validator passed there, 11 of 11.
* This found one gap, now fixed: a new data root pointed at files already acquired had no record of verified files.
  Setup did not create one, so the model would not start, yet the doctor reported nothing blocking. Setup now writes
  the record (still without importing or running acquisition), and the doctor blocks when it is missing.
