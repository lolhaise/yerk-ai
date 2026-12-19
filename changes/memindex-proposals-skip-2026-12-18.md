### memindex-proposals-skip-2026-12-18 (the memory index never walks the folder of rule proposals, so no recall hands one back as known)

- The memory index now skips `<memory>/rules-proposals/`, the folder where `yerk curate --rules` and a filed need write the
  day's rule proposals, and where the conversion keeps its own proposals file and reads `reasons.tsv` and `findings.tsv`. A
  proposal is never applied until the owner applies it, yet until now a room's recall could hand one back as if it were
  something the room knows. The folder is skipped by its exact name, at any depth under any root of the memory, the way the
  index already skips `node_modules`, `__pycache__` and `overwrite-backups`.
- Nothing else moves. curate keeps writing the folder, a need keeps its place on the day's page, and the conversion keeps
  reading and writing its files there by their paths; none of them reads the folder through the index. Every other folder
  of the memory is indexed as before, the rule store beside it (`rules.md` and its `rules/` folder) included.
- The index's list of skipped folders is shared, so two other walks follow it as they follow the rest of the list: a scan of
  a listed folder for pictures with no sidecar yet passes over `rules-proposals/`, and the plan of an OpenClaw import skips a
  file under a `rules-proposals/` folder as "a folder the index skips".
- **Upgrading:** nothing to do. An index built before this drops the folder's chunks by itself at its next pass, which
  forgets every file it holds that the walk no longer finds; the index service runs a pass as it starts, and another within
  about a minute when no change in the memory wakes it sooner. Until that pass the index's own check reads stale, the folder's pages counted as gone. No file is
  chunked again.
