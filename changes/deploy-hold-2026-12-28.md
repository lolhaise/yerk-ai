### deploy-hold-2026-12-28 (a deploy can wait for a room's running turn, and stay out of hours you name)

- A deploy still restarts Yerk at once, whatever any room is in the middle of, unless you name what it should wait for. That is for
  a room whose long turn must not be cut, one that fills in forms for somebody every morning, say. Two settings in yerkd.toml's
  `[deploy]`, both empty unless you set them:
- `wait_rooms`, a list of room names or patterns (`guest-*`): a deploy's restart waits while one of these rooms has a turn
  running, `wait_most` seconds of that at most (7200 unless set). Past that it goes, and the card names each room whose turn it cut.
- `not_between`, a list of spans of the clock (`["08:00-10:00"]`, one over midnight as `"22:00-06:00"`), read in `[memory]
  timezone`: no deploy's restart starts inside one. It waits to the span's end, then for `wait_rooms`.
- This holds for a deploy typed by hand and for one the needs pipeline starts. The checks run at once as before and only the restart
  waits. The machine room gets one line as a wait begins (`deploy 1a2b3c4 waits for guest-01`), and the deploy's card says how
  long it was. Ctrl-C in the wait stops nothing. A rollback waits for neither, nor does a `yerk setup` change or a room's own restart.
- The wait for a memory index rebuild (`cap_minutes`) is as before, on a count of its own.
- Of two deploys that one turn's end lets go, one restarts Yerk and the other gives up and says so; a need whose deploy gave up
  is deployed again by itself.
- A setting that does not read, a span written `8.00-10.00` or a bare name where a list belongs, refuses the deploy before anything
  runs: the card says which and how to write it, and `yerk doctor` names it every day. The doctor also names an entry of
  `wait_rooms` that no room in rooms.toml has, since nothing would wait for it.
- **Upgrading:** nothing to do. With neither setting a deploy is as it was.
