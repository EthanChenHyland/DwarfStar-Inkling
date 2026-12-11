# Isolation from production DwarfStar and DwarfStar Q4

Three products share this Mac: production DwarfStar 1.1.1, DwarfStar Q4 and DwarfStar Inkling. Inkling treats both
older products as **frozen**: it reads their published facts only to refuse collisions (`src/dsink/identity.py`,
classes `Production` and `Q4`, `FROZEN_PRODUCTS`). It never writes, executes, deletes or shares anything they own.

| | Production DwarfStar | DwarfStar Q4 | DwarfStar Inkling |
|---|---|---|---|
| Code | `~/Developer/DwarfStar` | `~/Developer/DwarfStar-Q4` | `~/Developer/DwarfStar-Inkling` |
| Assets | `~/AI/DwarfStar` | `~/AI/DwarfStar-Q4` | `~/AI/DwarfStar-Inkling` |
| Data, caches, logs | `~/Library/*/DwarfStar` | `~/Library/*/DwarfStar-Q4` | `~/Library/*/DwarfStar-Inkling` |
| App, bundle, process | `DwarfStar Workstation.app`, `local.dwarfstar.Workstation`, `DwarfStarWorkstation` | `DwarfStar Q4.app`, `local.dwarfstar-q4.workstation`, `DwarfStarQ4` | `DwarfStar Inkling.app`, `local.dwarfstar-inkling.workstation`, `DwarfStarInkling` |
| Ports | 8030-8032, 8038, 8039 | 8130, 8131, 8138, 8139 | 8230, 8232 (8231 reserved), 8238, 8239 |
| Environment | `DWARFSTAR_*` | `DSQ4_*` | `DSINK_*` |
| Zed prefix | `DwarfStar ` | `Q4 · ` | `Inkling · ` (only `dsink zed --apply` writes them) |
| Backups | `DwarfStar-Backup-*`, kind "DwarfStar backup" | `DwarfStarQ4-Backup-*`, "DwarfStar Q4 backup" | `DwarfStarInkling-Backup-*`, "DwarfStar Inkling backup" |
| Agent state | `.omp-dwarfstar-*-agent` | `.omp-dsq4-*-agent` | `.omp-dsink-*-agent` |

## The rules

* **Paths are compared by components, never by string prefix.** `~/AI/DwarfStar-Inkling` begins with the string
  `~/AI/DwarfStar` and is still not inside it. `identity.overlaps_frozen` resolves symlinks and refuses any path inside
  a frozen root, or above one (such as `~/AI` or `~/Library`).
* **Processes are never signalled by name.** Inkling stops only the exact PID its own ledger recorded, after checking
  the process birth time, the argv hash and that it is Inkling's own Splash server (`runtime_control.owned`).
* **Backups are refused across products** by kind and product id: a Q4 or production backup is never restored.
* **Inkling's Zed entries** start with `Inkling · `. That prefix never matches `DwarfStar ` or `Q4 · `, and Inkling
  never treats another product's entries as its own. Only the explicit `dsink zed --apply` writes Zed's settings. It
  replaces only `Inkling · ` entries, keeps every other entry and setting byte for byte, and keeps a dated backup
  first ([M4](M4-ZED.md)). The frozen-integrity check compares the file with Inkling's entries removed.

## Cross-product exclusion is asymmetric

Only one heavyweight model may be loaded at a time. Before Inkling loads its model, `runtime_control.exclude_other_models`
refuses if any of these is true:

* production DwarfStar's runtime is running (a server under `~/AI/DwarfStar/Runtimes`);
* DwarfStar Q4's runtime is running (under `~/AI/DwarfStar-Q4/Runtimes`);
* another Inkling runtime is running;
* any other known heavyweight runtime is running (`llama-server`, `llama serve`, MLX servers, Ollama, ...);
* any of these ports is occupied: the frozen products' ports, the common local-runtime ports, Inkling's own, or the
  reserved 8231.

**The other direction is not guaranteed.** Production DwarfStar and DwarfStar Q4 are frozen and were not changed.
They refuse to load next to Inkling only because their own scans happen to recognise Splash's
`python -m server.server` process, which Inkling's runtime is. A runtime those scans do not know would not stop them.
That is one reason Inkling runs Splash and not, say, `mlx_vlm.server`.
