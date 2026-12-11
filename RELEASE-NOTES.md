# DwarfStar Inkling 0.1.0

The first release of DwarfStar Inkling, a local workstation for Thinking Machines' **Inkling 2 Mini** on Apple Silicon.
It is a separate product from DwarfStar and DwarfStar Q4 and shares no mutable state with either.

## What it does

* **Model and runtime:** Inkling 2 Mini, the official release checkpoint (Apache-2.0), at a **fixed 3 loop passes**
  over layers 6-17. It runs on Inkling's own copy of stock Splash 1.7.7-m1 with the DFlash2 draft and a 131,072-token
  context, and reads text and images.
* **Coding agent:** Inkling's own pinned Oh My Pi 18.4.5. It runs in Ask mode by default: every shell command, edit
  and write is asked first. It has a sandbox and workspace guard, resumes sessions, and refuses git push in every mode.
* **Workstation app:** chats with attachments and paste, approvals answered in the chat, restart and resume, a trash,
  live inference telemetry, setup and doctor.
* **Zed:** one `Inkling · Inkling 2 Mini HIGH` entry, written only by `bin/dsink zed --apply`. Every other entry is
  kept byte for byte.
* **Operations:** backup and restore, storage report, setup, doctor, seal, release manifest and release check.

## Measured (Apple M1 Max, 64 GiB)

| | |
|---|---|
| Start | 22 s with the vision tower (cold text-only 26 s, warm 11-14 s) |
| Memory | Metal 20.1 GiB at load; rises as prefix cache to about 28-31 GiB after 124K-token documents; Splash's governor bounds it at 50.8 GiB |
| Prefill | 435 tok/s at 8K, 369 at 32K, 316 at 64K, 270 at 124K |
| Decode | 51-56 tok/s at short contexts (62-80 on the bring-up prompts), 43 tok/s at 124K; DFlash2 acceptance 65-67% on the bring-up prompts, 52% across a session of agent and long-context work |
| Prefix reuse | a follow-up on a 124K-token document in 27 s instead of about 7.5 minutes |
| Images | `ceil(W/40) x ceil(H/40) + 3` tokens each (99 for 480x320, 2,031 for 2048x1536) |

## Pins

| | |
|---|---|
| Model | `thinkingmachines/Inkling-2-Mini@fcd43a4241eb71e9f56f5f4d4bb125438cc613d9` (Apache-2.0) |
| Draft | `incoai/Inkling-2-Mini-DFlash2@4f9088ea66c21f2b99ed657d1941c306b03e84d2` (Apache-2.0) |
| Runtime | Splash-m1 1.7.7-m1, packaged release, hashes in `config/runtimes.json` |
| Agent | Oh My Pi 18.4.5 from `acp/omp-lock`; approval patch `dsink-omp-permission-v2` (stock `63fc92a4…`, patched `310f5f2a…`) |

Weights, the runtime and the agent are not included. `bin/dsink runtime acquire`, `model acquire` and
`agent-runtime acquire` fetch each from its pin and verify it.

## Limitations

See [docs/known-limitations.json](docs/known-limitations.json). The main ones:
* One profile, effort high. Splash does not enforce Inkling's reasoning budget, so the 16,384-token output cap and the
  repetition guard bound it.
* Ask mode is validated; Workspace Auto and Full Auto are not.
* If the model stops or crashes mid-reply, the chat shows an error within about a minute. The agent retries once,
  inside Oh My Pi's own fixed inner retries. Start the model again and re-send.
* Validated on one machine class, and readiness checks are not quality benchmarks.
* Variable looping is not supported ([docs/LOOP-RESEARCH.md](docs/LOOP-RESEARCH.md)).
