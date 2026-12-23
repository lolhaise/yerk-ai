### rooms-memory-2-2026-12-22 (a room that runs out of memory loses one command, not its Claude Code or yerkd, and reads so in the same turn)

- A room reads that the system stopped processes of its own beside the result of its next tool call, in the turn that ran them. It
  was told only at its next message, so inside one long turn it could start the same run again and again and see only `Killed`.
  When no call comes after, the next message still says it; no kill is told twice.
- One of the room's shell commands goes first now, then its Claude Code or an add-on, and yerkd last. All stood level before and
  the kernel took the largest: a room's Claude Code, and the turn with it, or at the unit's own ceiling yerkd, and every room with
  it. The order weighs a tenth of the group's memory a step, half a GB in a room of 4 GB and 1 GB of swap: a Claude Code larger than
  every command by more than that would still go first (one holds 0.2 to 0.33 GB).
- No room is slowed before that by default. Past the old line at 3 GB a room all but stood still: its tests failed on their own
  clocks, a call whose gate took over 8 s was refused, and nothing said why. `[rooms] memory_high` in yerkd.toml still sets such a
  line for an install that would rather have a heavy run end late than lose a process of it.
- Line numbers in a room's shell errors are one higher than before: Claude Code runs one line of Yerk AI's own ahead of each command.

**Upgrading:** in your copy of units/yerkd.service put `OOMScoreAdjust=100` under `[Service]`, then `systemctl --user daemon-reload`
and `systemctl --user restart yerkd`; `systemctl --user show yerkd -p OOMScoreAdjust` says 100. Until then a room's commands go first
all the same, and yerkd stands level with the rooms' Claude Codes. To keep the slow line of the version before this one, set
`memory_high = "3G"` under `[rooms]` in yerkd.toml.
