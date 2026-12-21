### config-restore-2026-12-21 (a damaged Claude Code settings file is put back from its backup instead of stopping every room on that account, and the machine room is told)

- Every room, worker and side run on an account shares that account's one `.claude.json` in its config folder. From Claude
  Code 2.1.348, a `claude -p` start whose `.claude.json` is damaged exits 1, and Yerk AI classes an exit with no matched text
  as fatal with the action stop: one damaged file would stop every room on that account, one after another, with an empty
  note on each row.
- Every Claude Code process Yerk AI starts now has `CLAUDE_CODE_RESTORE_CONFIG_FROM_BACKUP=1` beside the five variables it
  already set (`accounts.account_env`), so such a start puts back the file's newest good backup and runs. Claude Code reads
  the variable from the process environment alone, never a settings file's `env` block, and a Claude Code before 2.1.348
  ignores it, so it lands before or after the move to a newer Claude Code with no harm. What changed in the file since that
  backup is lost; that is Claude Code's own.
- A restore is never silent. Claude Code writes one line on stderr when it put the file back ("Restored <path> from
  <backup>") or could not and runs on a backup ("Claude Code couldn't restore <path>, so this run uses a backup"). The
  first turn of that process with a ledger row reads its stderr, whatever the turn's outcome (stderr was read only for a
  failed turn), and gets the line in Yerk AI's words as its row's note, after the room's own note when it has one: "Claude
  Code put back account NAME's settings file from a backup" or "Claude Code couldn't put back account NAME's settings file
  and ran on a backup". The same words go to the machine room as one line, by the jobs' alert route (the machine room, else
  `[jobs] ops_room`, else the room), the owner's alone and never a room with people. Each restore is its own line, none
  folded into another; the process's later turns read only what it wrote after.
- The room card's compaction count still counts a turn Claude Code compacted inside when its note also carries a restore.
- The account's name is said, never the file's path.
