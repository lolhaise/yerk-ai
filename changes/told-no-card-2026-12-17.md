### told-no-card-2026-12-17 (a turn nobody typed for, with nothing to say, leaves nothing in the room)

- When a room is told something by Yerk AI itself (a watch's finding, a due note, a worker's report, an answer that came back) and
  its turn ends with nothing to say, the room now shows nothing. Until now each left its card there, reading "read it, nothing to
  add": a room with a watch that polls all day filled up with them, and nobody had asked anything.
- A message somebody typed keeps that card when the room has nothing to say back, so it never looks unread. So do a turn that took
  in such a message as it ran, a turn that failed, and the one line a room is owed when a job's words are held from it.
- A job can ask for its card back: `card = true` in jobs.toml, or `yerk schedule add ... --card`, on a note or a watch. `card = false`
  and `--no-card` are still read, and say what is now the default.
- **Upgrading:** nothing to do. No job changes or asks again, and the cards already in a room stay as they are.
