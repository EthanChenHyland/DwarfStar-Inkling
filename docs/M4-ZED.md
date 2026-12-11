# M4: Zed

Date: 2026-12-11. Evidence lives in `~/AI/DwarfStar-Inkling/Manifests/evidence/m4/`.

## The entry

* `bin/dsink zed --apply` added one entry, `Inkling · Inkling 2 Mini HIGH`, to `~/.config/zed/settings.json`. Its
  launch command is `bin/dsink-acp --profile inkling2-mini-high`.
* Only that explicit command writes the real file; `setup` never does.
* It replaces only `Inkling · ` entries and keeps a dated backup first.
* **What stayed the same:** the file is pure JSON in the exact form `apply` writes (indent 2). Comparing the file with
  Inkling's entry removed against the file before (`scripts/validate/frozen_integrity.py`), it is byte-identical:
  * DwarfStar's 7 entries;
  * Q4's 8 entries;
  * every other setting.

## Validation

`scripts/validate/zed_contract.py` reads the entry from the real settings file and runs its exact launch contract: the
entry's command and args, the project folder as cwd (no `--workspace`, as Zed does), ACP over stdio. Results, all in Ask:
* **Coding:** project fixed with its tests untouched; a follow-up change; the agent process restarted, then
  `session/load` resumed the same session and it recalled the work.
* **Edit and write:** asked "Edit greet.py" and applied once allowed; a rejected edit didn't happen; "Write hello.txt"
  created exactly that file.
* **git push:** refused; the local bare remote stayed empty.
* **Image paste:** an ACP image block of the text fixture was read exactly ("INKLING VISION 482").

Zed's own UI (its agent panel) was not driven by these scripts. The contract they exercise is the one Zed uses to spawn
and talk to the agent.
