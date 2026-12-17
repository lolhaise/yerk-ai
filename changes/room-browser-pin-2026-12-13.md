### room-browser-pin-2026-12-13 (a room with people: its browser's folder is held in place by the room's own wall)

- The form browser of a room with people, and of a worker such a room starts, runs outside the room's wall on a profile inside
  the room's work folder, and opens it by its path. The wall kept the room's commands from writing that profile, but nothing in
  it asked that the `browser` folder above stay where it is. Claude Code holds that folder in place by itself today; without
  that, a command could move it aside while a worker starts, so that the worker reaches the profile, and back again after, with
  a link in it that the browser then follows to a file of yours.
- Each room with people's wall now names `work/browser` as a write path of its own. Claude Code gives a write path a mount of
  its own, and a mount is never renamed, so no command of the room moves the folder or puts another at its name. The room still
  puts files there for a form; the profile with its sign-ins, and the `KEEP` beside it, stay read-only to its commands.
- One thing differs for a command in such a room: `mv` and `cp` between `work/browser` and the rest of `work` do as before, but
  a script that moves a file across with a bare rename is refused ("Invalid cross-device link"), as between two disks.
- An owner room's wall and a worker's are as they were.
- **Upgrading:** nothing to do. Each room with people's next start writes its wall with its browser folder as a write path of its
  own; no folder moves and no sign-in is touched.
