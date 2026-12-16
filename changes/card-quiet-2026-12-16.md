### card-quiet-2026-12-16 (no "read it, nothing to add" over an answer the room already posted)

- A room that posted its answer partway through a turn, with `send` (a message, a file or a voice note), and then ended quiet
  left its card standing above that answer, reading "read it, nothing to add". The card goes now and the answer is what
  stays; the message is on record as answered by it.
- The card still stays where it is true: a turn that posted nothing, posted only in another room, or took back what it had
  posted. What another room, or the owner's command line, posts in the room meanwhile is not the turn's answer, and a
  verdict owed on a watched message is still said to be missing.
- A job can ask for no card: `card = false` in its table, or `yerk schedule add ... --no-card`, for a note or a watch (a
  script job with `deliver = "tell"`). When the turn its room is told in ends with nothing to say, nothing is left in the
  room, and the run still reads delivered. `yerk jobs list` says which jobs ask for it. A turn that took in a message of the
  owner's as it ran keeps its card, and so does one told only that the job's words are held from the room.
- **Upgrading:** nothing to do. Every job keeps its card until it asks for none.
