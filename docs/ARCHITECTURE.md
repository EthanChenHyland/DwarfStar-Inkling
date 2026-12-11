# Architecture

DwarfStar Inkling started as a verbatim copy of DwarfStar Q4 v0.2.1's tracked files ([PROVENANCE.md](../PROVENANCE.md)).
M1 kept Q4's generic infrastructure:

* catalog, generated runtime configuration
* lifecycle controller, admission and memory plan
* acquisition and verification
* doctor, seal and release tooling
* chats, Workstation shell
* backup format
* agent tooling and policies
* isolation helpers

Each was renamed into Inkling's namespace (`dsink`, `DSINK_*`, ports 82xx). Q4's model-specific parts were removed or
replaced: the Qwen4 and Abliterated models, the RadixArk draft, Qwen4 profiles and reasoning switches, memory values,
vision formulas, its milestone documents and validators, and every inherited validation status.

## One model, one fixed loop

`config/models/inkling2-mini.json` is the only model:

* Target: the official `thinkingmachines/Inkling-2-Mini` checkpoint at a pinned commit, every file listed with its size
  and hash.
* Draft: the Inkling-specific DFlash2 draft.
* Loop: the `loop` section fixes the configuration. `catalog.loop_problem` refuses anything but 3 passes over layers
  6-17, variable looping, or a draft pinned for another loop count.
* At every start, `instance.loop_check` also reads the installed checkpoint's own `config.json`
  (`text_config.loop_config`) and refuses to launch if it disagrees.

Splash has no pass-count option, and Inkling exposes none: the loop count is not a profile or user setting.

## Loop count in every identity

The production checkpoint keeps a separate KV and convolution cache for each pass. In M0's toy test, a cache built
under one pass count was consumed under another without any error, and the output silently changed. So the loop count
is part of every identity that owns reusable state:

* `catalog.instance_identity(model)` includes the exact target and draft, runtime, format, context, vision mode,
  `loop_count` and `loop_core`.
* `catalog.instance_key(model)` (`inkling2-mini.l3.<hash>`) names Splash's `SPLASH_DATA_DIR` (prepared model), `HOME`
  (locks and serve records) and `TMPDIR` (SSD KV spill), so they never mix across pass counts.
* `catalog.cache_key(model, namespace)` gives the same guarantee to any cache entry Inkling keeps.
* The generated `runtime.json` records `instance_key`, `instance_identity` and `loop`. A start refuses a `runtime.json`
  generated for another identity.
* Agent session namespaces include the count (`inkling2-mini-l3-<effort>`).

## Reasoning profiles

A profile is the model plus one of Inkling 2's template efforts:

| Effort | Value |
|---|---|
| none | 0.0 |
| minimal | 0.1 |
| low | 0.2 |
| medium | 0.7 |
| high | 0.9 (default, the template's own) |
| xhigh | 0.99 |

`max` equals `xhigh`. None of them is validated yet.

## Runtime

* Inkling's own unpacked copy of the packaged Splash 1.7.7-m1 release, under `~/AI/DwarfStar-Inkling/Runtimes/`. Its
  engine, metallib and adapter hashes are checked before every start.
* It serves on `127.0.0.1:8230`, text only (`--language-only`), with `--verify-rows all`.
* It is never DwarfStar Q4's runtime or a link to it, never the global installer, and never production DwarfStar's
  runtime.
* No `DSQ4_*`, `DWARFSTAR_*`, `SPLASH_*` or `HF_*` variable is passed through. Inkling sets each runtime variable
  explicitly.

## Isolation

See [ISOLATION.md](ISOLATION.md).
