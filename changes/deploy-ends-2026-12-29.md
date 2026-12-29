### deploy-ends-2026-12-29 (two quiet faults of a restart, a deploy and the nightly sweep, mended)

- **No restart onto a settings file that yerkd cannot start from.** While yerkd.toml, rooms.toml or accounts.toml does not parse, a `yerk setup` change,
  a new room and a room's own `config` restart begin no restart, and whoever asked reads which file it is and at which line, never a word of it. A file
  that breaks while a restart waits ends that restart, and yerkd runs on. Before, a broken yerkd.toml was read as an empty one: the restart came at
  once, over whatever was running, and yerkd did not come up again.
- **The log of a room that is at work every night is packed too.** A room's stream log is made a part of its own (`NAME.jsonl.1`, `.2`) as the room's
  next Claude Code starts on a later day, or once it is past 64 MB, and the nightly sweep packs the parts whatever the room is doing. Its old sessions
  go after their days too. Before, both waited for a night on which the room was at rest, and the busiest room's log grew to 2 GB in six days.
  `yerk room erase` takes every part, and `yerk bench latency` now counts what is in the later ones.
- **Upgrading:** nothing to set. As each room first starts after this, a log last written on an earlier day, or past 64 MB, is renamed: that takes no
  time and copies nothing. The first sweep then packs it. A log of 2 GB took 2 minutes 20 seconds, to a third of its size, and the sweep has 15 minutes.
  The original waits a week in the state folder's trash, like every log's, so that much of the disk is free only then.
