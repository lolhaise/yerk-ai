### deploy-ends-2026-12-29 (seven quiet faults of a restart, a deploy and the nightly sweep, mended)

- **No restart onto a settings file that yerkd cannot start from.** While yerkd.toml, rooms.toml or accounts.toml does not parse, a `yerk setup` change,
  a new room and a room's own `config` restart begin no restart, and whoever asked reads which file it is and at which line, never a word of it. A file
  that breaks while a restart waits ends that restart, and yerkd runs on. Before, a restart came on a broken rooms.toml or accounts.toml all the same,
  and yerkd did not come up again; on a broken yerkd.toml, which takes yerkd's status away too, it hung for an hour and gave up with no word of the file.
- **The log of a room that is at work every night is packed too.** A room's stream log is made a part of its own (`NAME.jsonl.1`, `.2`) as the room's
  next Claude Code starts on a later day, or once it is past 64 MB, and the nightly sweep packs the parts whatever the room is doing. Its old sessions
  go after their days too. Before, both waited for a night on which the room was at rest, and the busiest room's log grew to 2 GB in six days.
  `yerk room erase` takes every part, and `yerk bench latency` now counts what is in the later ones.
- **A restart that waits is taken for what it is.** A message whose reply is cut by four restarts its own room asked for is ended. While such a restart
  waited, a deploy's counted as one of the four; now only the restart itself does. And one that still waited as the machine went down is closed at the
  next start, which has read what it was for, and the room that asked is told so. Before, its record stood for good, and every new room was told that it
  needed a restart.
- **A deploy by hand that fails holds no need.** A need whose own deploy waits for its hour was held, and the line of needs paused, by any deploy
  somebody ran meanwhile that failed. Each deploy now writes down the unit it ran in, and what fails a need is its own unit's end alone, read once that
  unit is over. A deploy by hand that is proven and holds the need's change still makes it live.
- **A deploy asked right after another waits for the memory index.** yerk-index loads for some twenty seconds after a restart, and the deploy's recall
  check read that as facts the memory had lost. The check now asks again every two seconds, two and a half minutes at most. An index that never comes up
  still refuses the deploy, and the card says that the index was not running.
- **A live need's branch goes when its worker's folder is gone.** git keeps a worktree on record after the sweep took its folder, and refused to delete
  the branch for it. The record of that worktree goes first now. A locked one stays, and so does every other branch's.
- **`yerk rehearse REF -- yerk retention` shows the whole sweep** where a folder that goes has no write permission, as a module cache has. It ended on
  the first of them, with half the sweep shown.
- **Upgrading:** nothing to set. As each room first starts after this, a log last written on an earlier day, or past 64 MB, is renamed: that takes no
  time and copies nothing. The first sweep then packs it. A log of 2 GB took 2 minutes 20 seconds, to a third of its size, and the sweep has 15 minutes.
  The original waits a week in the state folder's trash, like every log's, so that much of the disk is free only then.
