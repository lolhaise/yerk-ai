### workers-scratch-2-2026-12-22 (the workers' disk looks after itself: the sweep runs early as it fills, the doctor says when it is gone or low)

- With under a quarter of the disk `[workers] scratch` names free, the retention sweep no longer waits for its days there. What
  ended workers left goes until 40 percent is free, what nobody reads again first: their `.trash` folders, caches,
  environments and pytest trees; the big folders of those that ended clean, from any room; their whole folders; and last those
  of workers that were cut. In each the one that ended first goes first. Folders holding a file named KEEP are in the worker's
  record before anything of it goes, a running worker loses nothing, and every record stays its 30 days.
- yerkd starts that sweep by day too: a worker's start looks at the disk, and under a quarter free it starts the install's own
  `yerk-retention.service`, once in ten minutes at most. No start waits for it.
- A folder there whose worker's record is gone is deleted a day after its last change. No other name on that disk is touched.
- `yerk doctor` says in red when that disk is not mounted, and in orange how much is free while it is under a quarter.
  `yerk retention --dry-run` ends with how full it is and whether more than its days take would go.
- A worker of a room with people works on that disk too, in a folder of its own, the only one there its unit shows it. Its login,
  its memory token and its add-ons' sockets stay in its record.
- No `delete` a room is given the word for takes a worker's folder there.

**Upgrading**: nothing to do. An install that does not set `[workers] scratch` runs as before.
