# M6: backup and restore

Date: 2026-12-11. Evidence: `~/AI/DwarfStar-Inkling/Manifests/evidence/m6/backup-roundtrip.json`
(`scripts/validate/backup_roundtrip.py`). All in Inkling's own data root, with the live model.

1. A Workstation chat with an attached image and a code word, answered by the model.
2. `dsink backup` kept these files, and only these:
   * the chat record;
   * the image, stored by hash;
   * the agent's session file;
   * the catalog and local configuration.

   Agent caches, logs and temporary files are excluded by design.
3. Restored into an empty temporary root: byte-identical to the kept files.
4. Refused before anything was written:
   * a copy with one byte of the chat changed (checksum mismatch);
   * a copy whose manifest names another product (DwarfStar Q4).
5. The chat was deleted and emptied from the trash. Then `dsink restore --apply` brought it back, byte-identical, after
   first backing up the current state.
6. A follow-up turn in the restored chat recalled the code word and the circle's colour. The agent session itself was
   restored, not just the transcript.

The synthetic chat and the validation's safety backups were removed afterwards. A backup never includes model weights,
runtimes or Inkling's agent copy, which are re-acquired from their pins.
