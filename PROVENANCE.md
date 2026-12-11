# Provenance

DwarfStar Inkling was derived **once** from a clean tracked-file snapshot of DwarfStar Q4. It is an independent
product from that point on. Q4's Git history was deliberately not copied.

| | |
|---|---|
| Source product | DwarfStar Q4 (public: `https://github.com/EthanChenHyland/DwarfStar-Q4`; local checkout `~/Developer/DwarfStar-Q4`) |
| Source tag | `v0.2.1` (annotated tag object `a32d274c59429b9ddb3fd93010f36bbbc9d06176`) |
| Source commit | `2ac67938b5aadb57bccc290b016cb8035e840f37` |
| Source tree | `7cf23a6901e1637f39ca025888a66509e5dc2060` (265 tracked files) |
| Method | `git -C ~/Developer/DwarfStar-Q4 archive v0.2.1 \| tar -x` into an empty directory, then `git init`. No `.git`, untracked files, models, runtimes, agent tree, caches, user state, backups, evidence or local config were copied. |
| Derived | 2026-12-11 |
| Ancestry | DwarfStar 1.1.1 (`7645db7`) → DwarfStar Q4 v0.2.1 (`2ac6793`) → DwarfStar Inkling. See `docs/PROVENANCE.md` (Q4's own record of its derivation from DwarfStar, carried over verbatim in the first commit). |

## Verifying the import

The first commit of this repository is the Q4 v0.2.1 tree plus this file. To check it:

```bash
git -C ~/Developer/DwarfStar-Inkling ls-tree -r --name-only $(git -C ~/Developer/DwarfStar-Inkling rev-list --max-parents=0 HEAD) | grep -vx PROVENANCE.md | wc -l   # 265
```

Or rebuild the tree without this file and compare it with `7cf23a6901e1637f39ca025888a66509e5dc2060`.

## Independence

* Neither DwarfStar nor DwarfStar Q4 is an upstream of Inkling. There is no remote, no fetch and no merge
  from either. A fix Inkling wants from them is re-implemented here deliberately.
* Nothing from Inkling is ever pushed to DwarfStar or to Q4.
* Production DwarfStar and DwarfStar Q4 are frozen and read-only to Inkling. Inkling never writes, executes,
  deletes or shares anything in their checkouts, roots, apps, runtimes, agent installs or Zed entries.
* Every change after the first commit is Inkling's own.
