# DwarfStar Inkling

A local workstation for **Inkling 2 Mini** (Thinking Machines; Apache-2.0) on Apple Silicon. It offers:
* a coding agent;
* text and image chats in the Workstation app;
* an editor entry for Zed.

It is a sibling of DwarfStar Q4 and production DwarfStar, not part of either. Both are frozen; Inkling never writes to
them.

**Status: 0.2.0.** The official model is the default; 0.2.0 adds an opt-in abliterated build ([M8](docs/M8-ABLITERATED.md)). What is validated, and how, is in the milestone records below. `bin/dsink doctor`
reports each capability, and [docs/known-limitations.json](docs/known-limitations.json) lists what is not covered.

| | |
|---|---|
| Model | `thinkingmachines/Inkling-2-Mini` @ `fcd43a4241eb71e9f56f5f4d4bb125438cc613d9`, the official release checkpoint (mixed NVFP4/MXFP8/BF16 with its BF16 vision tower, 19.56 GB), unconverted |
| Loop | layers 6-17 run **exactly 3 passes** per token (48 layer applications). Weights are shared, and each pass keeps its own KV. The loop count is part of every instance and cache identity. No variable or adaptive looping ([why](docs/LOOP-RESEARCH.md)) |
| Runtime | Inkling's own copy of stock Splash-m1 1.7.7-m1 (packaged release, published hashes verified); no private patch |
| Draft | `incoai/Inkling-2-Mini-DFlash2` @ `4f9088e` (Apache-2.0), required by Splash, trained against the 3-pass target |
| Agent | Inkling's own Oh My Pi 18.4.5 (`<assets>/Tools/omp`; stock tree pinned, scoped approval patch `dsink-omp-permission-v2`), never the global install |
| Profiles | `inkling2-mini-high` (default) and `inkling2-mini-abliterated-high`: effort high, 131,072-token context, text and images, 16,384-token agent output cap |
| Abliterated build | `yanauto/Inkling-2-Mini-heretic` @ `498defb` (Apache-2.0): the release with only its 24 BF16 attention output projections rewritten (Heretic 2.1); port 8232, Zed entry `Inkling · Inkling 2 Mini Abliterated HIGH`. It does not refuse reliably |
| Ports | models 8230 and 8232, Workstation service 8238, telemetry 8239 (loopback only); 8231 reserved, never bound |
| Roots | `~/Developer/DwarfStar-Inkling`, `~/AI/DwarfStar-Inkling`, `~/Library/{Application Support,Caches,Logs}/DwarfStar-Inkling`, `~/Applications/DwarfStar Inkling.app` |
| Names | package and CLI `dsink` (`bin/dsink`), environment `DSINK_*`, bundle `local.dwarfstar-inkling.workstation`, executable `DwarfStarInkling`, Zed entry `Inkling · Inkling 2 Mini HIGH` |
| Approval | a fresh installation's agent approval mode is **Ask**; git push is refused in every mode |

## Install

```bash
git clone https://github.com/EthanChenHyland/DwarfStar-Inkling.git ~/Developer/DwarfStar-Inkling && cd ~/Developer/DwarfStar-Inkling
bin/dsink setup --dry-run              # what setup would do; it never downloads
bin/dsink runtime acquire --yes        # Inkling's own Splash 1.7.7-m1 (packaged release, 0.4 GB installed)
bin/dsink model acquire --yes          # the pinned target and draft (20.5 GB; resumable, hash-verified)
bin/dsink model acquire --model inkling2-mini-abliterated --yes   # optional: rebuilt from the official shard (0.37 GB fetched)
bin/dsink agent-runtime acquire --yes  # Inkling's own Oh My Pi 18.4.5 from acp/omp-lock (bun install into its own root)
bin/dsink agent-patch --apply          # the scoped approval patch, digest-checked
bin/dsink setup                        # configuration, the Workstation app, the seal
bin/dsink doctor
```

Downloads go only to Inkling's assets root. They are refused above 25 GiB, or if they would leave less than 50 GiB of
free disk.

## Use

```bash
bin/dsink runtime start                # about 22 s; Metal memory about 20-26 GiB depending on context
open ~/Applications/"DwarfStar Inkling.app"
bin/dsink zed --apply                  # adds the 'Inkling · ' entries; other entries are kept byte for byte
bin/dsink switch inkling2-mini-abliterated-high   # or from the Workstation's Run view
bin/dsink backup                       # chats, images, agent sessions and settings to a zip
bin/dsink runtime stop
```

## Documents

* Milestone records:
  * [M1](docs/M1-BRINGUP.md): bring-up;
  * [M2](docs/M2-AGENT.md): agent and chats;
  * [M3](docs/M3-VISION.md): vision;
  * [M4](docs/M4-ZED.md): Zed;
  * [M5](docs/M5-TELEMETRY.md): telemetry;
  * [M6](docs/M6-BACKUP.md): backup;
  * [M7](docs/M7-CONTEXT.md): long contexts and reliability;
  * [M8](docs/M8-ABLITERATED.md): the abliterated build.
* [RELEASE-NOTES.md](RELEASE-NOTES.md) and [CHANGELOG.md](CHANGELOG.md).
* [PROVENANCE.md](PROVENANCE.md): the clean snapshot of DwarfStar Q4 v0.2.1 this repository started from, and
  [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
* [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): what Inkling kept from Q4 and what is Inkling's own.
* [docs/ISOLATION.md](docs/ISOLATION.md): roots, ports, names, and the asymmetric cross-product exclusion.
* [docs/ACQUISITION.md](docs/ACQUISITION.md): how downloads are planned, resumed and verified.
