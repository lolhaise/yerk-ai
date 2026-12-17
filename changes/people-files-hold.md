### people-files-hold (your rooms can change a customer's or a friend's room's files: on your word, or at once in the room you run them from)

- A write into a room with people's own files from one of your rooms was refused flat since gates-per-room-2. It waits for your word
  now, as a send into that room does: the room is shown its exact text, and your `approve` lets that one call run once. The rule is
  `people-files`.
- An owner room whose `gates_off` names `people-files` writes them at once, and so do its workers: for the room you run customers'
  rooms from.
- As before: a room with people never writes another's files, whatever its own table says (refused, and never told whose they are);
  a worker of a room that keeps the rule is refused; a delete of their files is refused in every room; reading them is free; a send
  into a room with people waits for your word in every room.
- **Upgrading:** nothing to set. To let one of your rooms write them unasked, add `people-files` to that room's `gates_off` in
  rooms.toml; a room's own list replaces `[defaults] gates_off` whole, so repeat the names it keeps.
