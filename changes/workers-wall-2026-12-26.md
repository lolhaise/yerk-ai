### workers-wall-2026-12-26 (no program a worker runs can change which tools and which people your rooms have)

- `yerkd.toml`, `rooms.toml` and `accounts.toml` say which tools, people and accounts each room has, and yerkd reads them at its
  next start. Yerk refused a worker's shell line that writes one of them, but no program that writes by itself: `scp`,
  `curl -o`, `tar`, `unzip`, `git checkout`, a script. Now the system itself refuses every program in every worker: the three
  are read-only there, and the folder they are in cannot be moved away and another put in its place. One that is not there yet
  is made, empty, so none can be slipped in. When you or Yerk AI change one of the three, a worker that runs has the new one
  read-only too, about a tenth of a second later. The rest of the folder stays as writable as it was, `jobs.toml` included.
- In a private folder kept in git a worker commits the rest as before. A `git checkout` of a branch with another `rooms.toml`
  switches, says "unable to unlink old 'rooms.toml'" and leaves that file as it was. A plain `git stash` while one of the three
  has an edit of yours stops half way, with the other changes in the stash; `git stash push -- FILE` takes a file of its own.
- What a room keeps of its own (the people you had it answer by asking, its sites, your standing words, its model) stands in one
  file, and a file that could not be read counted as an empty one: the next `/effort` wrote it over with the effort alone. Now
  such a change is refused, in words, and nothing is written over it. Yerk goes on with `rooms.toml` alone meanwhile, so no one
  you took out of a room comes back.
- A room runs four short checks with no card at once. Several started together while another worker waited for its account all
  ran, however many; now the fifth is refused.
- After a restart asked for in a room, a line kept there while another was being posted was lost. It is said too now.
- `yerk room compact` failed on a room whose Claude Code had ended by itself, and such a room near its window was not compacted
  while it was idle. Both work.

**Upgrading:** nothing to do.
