# DwarfStar Inkling

A local workstation for **Inkling 2 Mini** (Thinking Machines; Apache-2.0) on Apple Silicon. It is a sibling of
DwarfStar Q4 and production DwarfStar, not part of either. Both are frozen; Inkling never writes to them.

**Status: M1, product skeleton and first fixed-3-pass bring-up.** Only what [docs/M1-BRINGUP.md](docs/M1-BRINGUP.md)
records as validated is ready. The agent, Zed, Workstation chats, vision, telemetry, backup/restore and long contexts are
not validated yet. `bin/dsink doctor` reports each item.

| | |
|---|---|
| Model | `thinkingmachines/Inkling-2-Mini` @ `fcd43a4241eb71e9f56f5f4d4bb125438cc613d9`, the official release checkpoint (mixed NVFP4/MXFP8/BF16, 19.53 GB), unconverted |
| Loop | layers 6-17 run **exactly 3 passes** per token (48 layer applications), shared weights; no variable or adaptive looping |
| Runtime | Inkling's own copy of stock Splash-m1 1.7.7-m1 (packaged release, published hashes verified); no private patch |
| Draft | `incoai/Inkling-2-Mini-DFlash2` @ `4f9088e` (Apache-2.0), required by Splash, trained against the 3-pass target |
| Ports | model 8230, Workstation service 8238, telemetry 8239 (loopback only); 8231 reserved for a later research lane, never bound |
| Roots | `~/Developer/DwarfStar-Inkling`, `~/AI/DwarfStar-Inkling`, `~/Library/{Application Support,Caches,Logs}/DwarfStar-Inkling`, `~/Applications/DwarfStar Inkling.app` |
| Names | package and CLI `dsink` (`bin/dsink`), environment `DSINK_*`, bundle `local.dwarfstar-inkling.workstation`, executable `DwarfStarInkling`, Zed prefix `Inkling · ` (reserved; nothing written) |
| Approval | a fresh installation's agent approval mode is **Ask** |

## Commands

```bash
bin/dsink doctor                       # what is ready, pending or deferred
bin/dsink runtime acquire [--yes]      # Inkling's own Splash 1.7.7-m1 (plan first; --yes downloads)
bin/dsink model acquire [--yes]        # the pinned target and draft (plan first; --yes downloads)
bin/dsink model verify --full          # re-hash every installed file
bin/dsink runtime start | status | stop
scripts/validate/check.sh              # model-free tests on temporary roots
```

## Documents

* [PROVENANCE.md](PROVENANCE.md): the clean snapshot of DwarfStar Q4 v0.2.1 this repository started from.
* [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): what Inkling kept from Q4 and what is Inkling's own.
* [docs/ISOLATION.md](docs/ISOLATION.md): roots, ports, names, and the asymmetric cross-product exclusion.
* Milestone records: [M1](docs/M1-BRINGUP.md), [M2](docs/M2-AGENT.md), [M3](docs/M3-VISION.md), [M4](docs/M4-ZED.md).
* [docs/ACQUISITION.md](docs/ACQUISITION.md): how downloads are planned, resumed and verified.
