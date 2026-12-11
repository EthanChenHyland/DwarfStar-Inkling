# Changelog

## Unreleased (M1)

* Product skeleton from a clean snapshot of DwarfStar Q4 v0.2.1 (no history; [PROVENANCE.md](PROVENANCE.md)).
* Inkling identity: `dsink`, `DSINK_*`, ports 8230/8238/8239 (8231 reserved), `local.dwarfstar-inkling.workstation`,
  `Inkling · ` reserved.
* Isolation from both frozen products; Inkling-side heavyweight-runtime guard (asymmetric; [docs/ISOLATION.md](docs/ISOLATION.md)).
* One model, `inkling2-mini`, fixed 3 loop passes; the loop count is part of every instance and cache identity.
* Approval default Ask.
* Bring-up of Inkling 2 Mini on Inkling's own Splash 1.7.7-m1: [docs/M1-BRINGUP.md](docs/M1-BRINGUP.md).
