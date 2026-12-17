### lessons-index-1 (one room can start on the lessons' short index while the others start on every lesson whole)

- An uncapped install starts every room that is not sealed on every shared lesson whole. A room whose rooms.toml table says
  `lessons_index = true` starts on each lesson's index line instead, its summary and its file, under one sentence that says how
  a lesson is opened: `read_memory`, by the path on its line. Every other part of its start is as it was.
- A compaction hands such a room its recall pack alone, as on a capped install: a lesson comes whole again in a message that names its
  words. Every lesson its start left out would otherwise come back with the first compaction.
- Nothing moves for a room without the key, for a sealed room, which is sent no shared lesson, or on a capped install, whose
  rooms start on the index already.
- `yerk map ROOM` counts the part as that room is sent it, and its line on the topic rules says where such a room's lessons come
  whole: in a message that names their words.
- **Upgrading:** nothing to do. The key is off until a room's table sets it; a room takes it at its first new session after yerkd's
  restart, since a session that is resumed keeps the start it began with.
