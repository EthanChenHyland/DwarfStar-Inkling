# Releasing DwarfStar Inkling

How an Inkling release is defined, checked, sealed and tagged; what is committed and what is acquired; what a user backup
holds. Inkling has not been released; this procedure is inherited from DwarfStar Q4 and will be revisited at Inkling's first release.

## Versions and tags

* Inkling's version lives in `pyproject.toml` and `src/dsink/__init__.py` (they must match; everything else reads it). It is
  independent of DwarfStar's and never compared with it.
* A release is an **annotated** tag `v<version>` on `main`. A tag is never moved or recreated: a fix after a release is
  a new patch version.
* `dwarfstar-v1.1.1` is the provenance tag (the ancestor commit), not an Inkling release.
* Inkling has no remote yet: tags are local. Publishing (a remote, a hosted release page) is an operator decision made
  outside the agent; Inkling's agent refuses `git push` in every approval mode, including for Inkling's own repository, and the
  release never weakens that.

## Procedure

1. Every change committed; `scripts/validate/check.sh` passes.
2. `bin/dsink release-manifest --write` if a pin, profile, identity or schema changed; commit `release/manifest.json`.
3. `bin/dsink setup` (verifies this checkout's own links on every run; rebuilds the app when it is not current for this
   checkout; `--rebuild-app` forces it so the app's recorded revision is the release commit).
4. Live smoke tests on the release candidate (Workstation, profiles, Zed, vision, telemetry, backup and restore).
5. Stop the model and the service; scratch holds nothing new.
6. `bin/dsink seal` on the release commit, then `bin/dsink release-check --full` (every check `ok`; the tag row warns
   until the tag exists).
7. `git tag -a v<version>` with a summary; `bin/dsink release-check` again (now the tag row is `ok`).
8. A post-release user-data backup (`bin/dsink backup`), kept apart from the release manifest and seal.

## Shared installation and checkout-local state

Shared, once per Mac: models, the runtime, Inkling's agent copy, the data, cache and log roots, manifests, the seal and the
app. Per checkout, git-ignored and derived: `acp/vendor/omp` (Inkling's agent sources), `agent-tools/state` and
`agent-tools/cache` (links into the data and cache roots), and the optional `config/local.json`. Setup prepares
shared state when it is missing or has drifted, and verifies the checkout's links on every run, so any number of
checkouts can share one installation (M15). Runs with overridden roots (`DSINK_DATA`, `DSINK_CACHE`: tests, scratch)
never create or re-point a checkout's links. The installed app and Zed's `Inkling · ` entries belong to one checkout at a
time: the one that last ran `setup` (app) or `zed --apply` (Zed); doctor in another checkout names it.

## Artifact policy

| Committed (the tag reproduces it) | Acquired after install, verified against committed pins | Never committed |
|---|---|---|
| Code, app sources, configuration, catalog (`config/`), the agent lockfile and pin (`acp/omp-lock/`), Inkling's agent patch (`acp/omp-patch.json`), the release manifest, docs, tests | Model and draft (`bin/dsink model acquire`: every file's size and SHA-256 or git blob), Splash runtime (`bin/dsink runtime acquire`: tarball and published hashes), Inkling's agent copy (`bin/dsink agent-runtime acquire`: lockfile integrity, then the pinned tree), the Workstation app (built by setup from the checkout) | Weights, runtimes, the agent's `node_modules`, the built app, evidence and benchmark captures, user data (chats, sessions, settings), seals |

`scripts/validate/repo_hygiene.py` (run by `check.sh` and `release-check`) refuses large files, weights, secrets, home
paths and chats in the tree.

## Release manifest

`release/manifest.json` is the release's content: the version and tag; provenance (DwarfStar v1.1.1,
`7645db7d36692ff119c4e077fab3e3f8944735ba`); the model's upstream and the target and draft repositories, revisions and
every file's size and hash; Splash's source, tarball and installed hashes; the agent's package, version, lockfile and
tree digests and its stock and patched bundle hashes; the app's bundle identifier, executable and version; ports,
environment prefix and namespaces; profiles and the default; the SHA-256 of each catalog file; and every schema version
(data, backup, seal, telemetry, inference). It is serialized deterministically (sorted keys, no timestamps, no absolute
paths), so rebuilding it from the same checkout gives the same bytes.

It cannot contain its own commit (it is part of that commit): the annotated tag names the commit, and the seal records
the commit and the manifest's SHA-256.

`bin/dsink release-manifest --verify [--full]` checks, without downloading or writing anything, that the committed
manifest equals the checkout's pins and that the installation matches it: model and draft files (sizes, or every hash
with `--full`), the Splash files, Inkling's agent copy (pinned tree, patched bundle), the app's identity.

## Seal

`bin/dsink seal` writes `<assets>/Manifests/seal/DSINK-SEAL.json` and its baseline (outside the repository). Schema 3
binds the git tree and the product files' hashes, the catalog and profiles, launchers, the model and runtime pins and
generated configuration, the data schemas, the Workstation executable and its bundle identity, the agent runtime state,
the product identity and the release manifest's SHA-256; the commit, branch and tag are metadata. No absolute personal
path is recorded (the executable is written relative to `~`). `bin/dsink seal --verify` fails when a product file, a
pin, the app, the agent copy or an installed runtime file differs; documentation and test changes are notes. Chats,
sessions, settings, telemetry, logs, caches and scratch are not part of the seal and never invalidate it.

## Release check

`bin/dsink release-check [--full] [--json]` (no model is loaded, nothing is written): clean tree; annotated tag at HEAD;
version consistency; runtime pin; model and draft files; release manifest; agent runtime; profiles and default; no
experimental identifier wired into a profile, model or the agent; doctor; isolation (no heavyweight runtime of either
product); Zed's Inkling entries; storage (canonical assets referenced, nothing unexpected or offered for cleanup); no
partial download; listeners (nothing on Inkling's ports in the release state, nothing non-loopback); repository hygiene;
documentation links; data migrations; the seal; canonical roots.

## Backup contract

`bin/dsink backup` writes `DwarfStarInkling-Backup-<UTC>.zip` (mode 0600) to `<assets>/Backups` or `--out`:

| In a backup | Not in a backup |
|---|---|
| Every chat record (`chats/<id>/chat.json`); deleted chats only with `--include-trash` | Model weights, the draft, runtimes, the agent copy, the app |
| The images attached to its messages (`chats/<id>/images/`, byte-identical) | |
| The agent's session transcripts (`.omp-dsink-*-agent/sessions/**`, the canonical record of a chat's agent session) | Agent scratch, caches and databases (`.dsink-*-tmp`, `.dsink-*-root`, `agent.db`, locks), `node_modules` |
| Visible files the agent wrote in each chat workspace | Caches, logs, telemetry sessions, the prefix cache |
| `config/approval.json`, `state/workstation.json`, `chats/folders.json` | `permission-runtime.json` (machine-specific; `bin/dsink agent-patch --apply` recreates it) |
| The checkout's `config/local.json` | Production DwarfStar data of any kind |
| `catalog/`: the catalog files and the model files' names, sizes and hashes (provenance, never restored) | Seals, manifests, evidence |
| `manifest.json`: format, kind and product, version, commit, schemas, every file's size and SHA-256 | |

`bin/dsink restore BACKUP` is a dry run; `--apply` restores:

* the archive is refused unless it names this product (kind **and** product), its format is known, its schemas are not
  newer, every file matches the manifest's size and SHA-256, every name is relative without `..`, and every name is
  something an Inkling backup holds (a chat record or workspace file, the state and folder files, `code/config/local.json`,
  `catalog/*`); anything else, such as another file under `code/`, refuses the whole archive;
* the current state is backed up first (`<data>/backups/pre-restore/`);
* every file is staged and checked, then moved into place all-or-nothing: if any move fails, the files already moved
  are put back and added files removed before the error is reported;
* nothing absent from the backup is deleted; folders merge by id; an existing `config/local.json` is never
  overwritten; restored chats are migrated and must load;
* it refuses while the Workstation is answering a chat;
* a missing data root is created (recovery after the data was lost).

Agent continuity: Oh My Pi keys a chat's session folder by its workspace path relative to the home folder, so a restore
into the default data root (on this Mac or another, any user name) resumes each chat's agent session. A restore into a
non-default `DSINK_DATA` restores every record, image and file, but the agent starts a new session for an old chat.

### Recovery

After the data root was lost or on a new Mac with the release installed:

```bash
bin/dsink restore <backup.zip> --apply   # creates the data root if needed
bin/dsink setup                          # per-model configuration and the agent's permission record (machine-specific)
bin/dsink assets --model inkling2-mini         # records the model files as verified for this data root (the model start asks for it)
bin/dsink doctor
```

Then open the Workstation: restored chats continue their agent sessions.
