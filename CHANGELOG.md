# Changelog

## 0.2.0: the abliterated build

* **A second model, opt-in, never the default:** `inkling2-mini-abliterated` (profile `inkling2-mini-abliterated-high`,
  port 8232, Zed entry `Inkling · Inkling 2 Mini Abliterated HIGH`). It is yanauto's Heretic build of Inkling 2 Mini:
  the release with only its 24 BF16 attention output projections rewritten. Same format, same fixed 3 loop passes, same
  DFlash2 draft ([M8](docs/M8-ABLITERATED.md)).
* **Delta acquisition:** a derivative pinned against an installed base is rebuilt from it. Only the differing byte ranges
  are fetched (340 MB instead of 19.5 GB), and the result is accepted only if its whole SHA-256 matches the
  publisher's.
* **Fixed: the agent extension bound only the official model to Inkling's guarded transport.** Any other profile's
  requests would have bypassed the repetition guard, bounded recovery and telemetry receipts.
* **Validators** take the model under test from `DSINK_MODEL` (`scripts/validate/target.py`).

## 0.1.0: first release

* **M1, skeleton and bring-up.**
  * Product skeleton from a clean snapshot of DwarfStar Q4 v0.2.1, with no history ([PROVENANCE.md](PROVENANCE.md)).
  * Inkling's own identity: `dsink`, `DSINK_*`, ports 8230/8238/8239 (8231 reserved), and
    `local.dwarfstar-inkling.workstation`.
  * Isolation from both frozen products, with an asymmetric heavyweight-runtime guard.
  * One model, `inkling2-mini`, at a fixed 3 loop passes; the loop count is part of every instance and cache identity.
  * Bring-up on Inkling's own stock Splash 1.7.7-m1 with the DFlash2 draft ([M1](docs/M1-BRINGUP.md)).
* **M2, agent and Workstation chats.**
  * Memory accounting reconciled.
  * Inkling's own Oh My Pi 18.4.5, with the approval patch re-audited: edits and writes now ask in Ask mode.
  * Inkling 2's own tool-call format verified through Splash's parser.
  * Agent caps re-measured; one profile (`inkling2-mini-high`).
  * Workstation text chats validated ([M2](docs/M2-AGENT.md)).
* **M3, vision.** The release's BF16 vision tower is loaded; images work through the API, the agent and Workstation
  chats ([M3](docs/M3-VISION.md)).
* **M4, Zed.** One `Inkling · ` entry, written only by `dsink zed --apply`; DwarfStar's and Q4's entries are kept byte
  for byte ([M4](docs/M4-ZED.md)).
* **M5, telemetry.** Privacy-safe inference telemetry from stock Splash, numbers only ([M5](docs/M5-TELEMETRY.md)).
* **M6, backup and restore.** Validated with a live chat that continues after it is restored ([M6](docs/M6-BACKUP.md)).
* **M7, long contexts and reliability.** Validated to 126K tokens ([M7](docs/M7-CONTEXT.md)).
* The variable-loop research lane was not run, with the reasons recorded ([docs/LOOP-RESEARCH.md](docs/LOOP-RESEARCH.md)).
