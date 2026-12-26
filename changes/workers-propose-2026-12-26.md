### workers-propose-2026-12-26 (a worker can no longer change what your rooms are told: it proposes, and its room puts it in place)

- Your private folder says which tools and which people each room has, what every room is told and what all of them remember. A
  worker reads web pages, mail and other people's files, and could write all of it. Now that folder is read-only in every worker,
  to every program it runs. A worker writes a change to it as a file in its own folder, its report says where it goes, and the
  room that started it puts it in place.
- What worked before works: a worker reads that folder and has a file you change there at once. `yerk pictures backfill ROOM
  --root FOLDER` still writes beside your pictures, in that folder alone.

**Upgrading:** a job or a brief of yours that has a worker write in the private folder stops at that step: have the worker write the
file in its own folder and its room put it in place.
