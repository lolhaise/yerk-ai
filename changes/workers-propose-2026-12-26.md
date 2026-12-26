### workers-propose-2026-12-26 (a worker can no longer change what your rooms are told or the code that runs: it proposes, and its room puts it in place)

- Your private folder says which tools and which people each room has, what every room is told and what all of them remember. A
  worker reads web pages, mail and other people's files, and could write all of it, and the code Yerk AI runs from too. Now both
  are read-only in every worker, to every program it runs, each add-on's own git checkout as well. A worker writes a change to
  either as a file in its own folder, its report says where it goes, and the room that started it puts it in place.
- What worked before works: a worker reads that folder, has a file you change there at once, and builds in a worktree of Yerk's
  checkout. `yerk pictures backfill ROOM --root FOLDER` still writes beside your pictures, in that folder alone. A branch a worker
  cuts from `origin/main` no longer follows it by itself, since that is kept in a file it cannot write now.
- `yerk schedule add` in a worker's shell says in one line that the room books the job.
- `yerk jobs sync`, and `yerk schedule add` or `remove`, on a second private folder took out every timer of the first install of the same
  user, and gave no word of it. Each now touches its own install's timers alone. A job with a name another install has is not scheduled,
  and says so.
- `yerk doctor` names a room whose own settings file, `override.json`, is there and does not read, and says what to do. Until now
  yerkd said it in its log alone.

**Upgrading:** a job or a brief of yours that has a worker write in the private folder, or in Yerk's checkout, stops at that step: have
the worker write the file in its own folder and its room put it in place.
