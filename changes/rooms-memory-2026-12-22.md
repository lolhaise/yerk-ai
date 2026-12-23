### rooms-memory-2026-12-22 (a room's heavy commands slow or stop that room alone, never yerkd or another room)

- Each room's Claude Code, its add-ons and all its shell starts now share a memory group of the room's own, apart from yerkd's.
  They all shared one with yerkd before, under one `MemoryHigh`: a room whose tests took it to that line slowed everything in
  it, yerkd too, and after 30 s with no beat systemd stopped yerkd and cut every turn that ran.
- Past 3 GB a room is slowed, and past 4 GB and 1 GB of swap it loses its own largest process. `[rooms]` in yerkd.toml sets other
  numbers (`memory_high`, `memory_max`, `swap_max`). An open room at rest holds about 0.5 GB, so only a heavy run meets them.
- A room that lost a process so is told once, at its next message: how many were stopped, and to run fewer at a time. Its shell
  says only `Killed`, and a room told nothing more started the same run again.
- One process killed for memory no longer stops yerkd with every room: the unit says `OOMPolicy=continue`.
- `yerk deploy` finds yerkd's unit in the new layout and in the old one.
- A yerkd that is handed no group (started by hand, a systemd before 254, a container) starts its rooms as before, and
  `yerk doctor` says so in one line.

**Upgrading:** deploy this version first, then change your copy of units/yerkd.service: under `[Service]` take `MemoryHigh=` out
and put `Delegate=memory`, `DelegateSubgroup=daemon` and `OOMPolicy=continue` in, then `systemctl --user daemon-reload` and
`systemctl --user restart yerkd`. A MemoryHigh set with `systemctl --user set-property` wins over the file: `systemctl --user show
yerkd -p MemoryHigh` says `infinity` once none is left. Until then the rooms run as before and `yerk doctor` says so each day. A
version older than this one does not find the unit in the new layout: going back to one, name it in yerkd.toml, `[deploy] unit`.
