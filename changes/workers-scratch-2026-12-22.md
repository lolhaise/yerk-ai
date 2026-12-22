### workers-scratch-2026-12-22 (workers can do their throwaway work on a disk of its own, one setting: `[workers] scratch`)

- Nearly all a worker writes is copies, worktrees and test runs nobody reads again, and it wrote them beside the state
  folder. With `[workers] scratch` in yerkd.toml, a folder on a disk of its own, each new worker stands and writes in a
  folder of its own there (its ground), while its record stays where it was: the report, the tasks, the brief, the card,
  the stream and the ledger's row are in the state folder, at the paths they have now. Without the setting nothing changes.
- A worker edits its report and its tasks in its ground any way it likes, and they are copied to its record as it writes
  them, each minute, at a restart, when it ends, and by its unit's own last step, so they are there with yerkd down too. A
  report written straight to the record, the disk full, is never overwritten by an older one.
- No worker is stopped by that disk. While it is not mounted, or under 15 percent of it is free, a new worker works in the
  state folder as before, and that is said once in the machine room, each further one counted on it. A worker whose disk
  goes while it waits in line does not start, and its card says so.
- A folder of its own holding a file named KEEP is copied to a worker's record when it ends.
- A worker's delete there is moved into its ground's own `.trash`, on that disk, never to your Trash. No worker writes
  another's ground, one with a hidden home sees none but its own and its need's, and no trusted room's shell reaches the
  disk. An owner room's Read, Grep and Glob reach a worker's ground as they reach its folder, a sealed room's its worktrees.
- `yerk worker report` names the ground beside the folder. The nightly sweep keeps the days it has: what a run built and the
  ground's `.trash` after a day, a clean machine-room worker's big folders after three, and at 30 days the ground is deleted
  where it stands (`ground`, a kind of its own in the sweep's lines) before its record goes to the trash.
- A worker of a room with people works in the state folder as before.

**Upgrading**: nothing to do. To use it, put an absolute path on another disk in `[workers] scratch`, outside the state folder,
and restart yerkd. Taken out again, the workers already there are still followed, read and swept.
