# M5: telemetry

Date: 2026-12-11. Evidence: `~/AI/DwarfStar-Inkling/Manifests/evidence/m5/telemetry-check.json`.

Layer A only: stock Splash 1.7.7-m1's own `/status` and each response's `timings`/`usage`, with no engine patch.

* **Snapshots:** `dsink.inference/1` snapshots, 5 Hz, read only while a Workstation window is subscribed and a model
  runs. They carry:
  * decode and prefill rates and TTFT;
  * prefix reuse;
  * DFlash2 drafted/accepted;
  * Metal and process memory and KV;
  * vision encodes.
* **Receipts:** one numbers-only receipt per agent request (UDP 127.0.0.1:8239, `DSINK_TELEMETRY=1`).
* **Nothing is written to disk:** the hub keeps a bounded in-memory window.
* **Never present:** prompt, response, reasoning, tool arguments, file paths, file contents and images.
  * `scripts/validate/telemetry_check.py` checks this live with a canary word. The canary was placed in the prompt, as
    a file name and as file content, then searched for in every event: 113 snapshots, 2 receipts, 2 agent and 2 tool
    events. It was not found, and neither were the workspace path or the response text.
* **Removed fields:** Q4's PLE (streamed-table) fields don't exist for Inkling and are reported as `none`.
* **Not available without an engine patch:** expert routing, shared-expert and per-stage timing. Per-loop-pass timing
  is also not available.

## Exception: the opt-in wire dump

`DSINK_WIRE_DUMP_DIR` is a validation aid, used by `scripts/validate/m2_agent.py`. When that environment variable names
a folder, the agent transport writes each complete request body and its response stream there, with mode 0600. Those
files contain prompts, replies and tool arguments.

It is off unless set. Setup, the Workstation and the Zed entry never set it (the Zed entry's `env` is empty). Delete the
folder after use.
