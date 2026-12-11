# Changelog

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
