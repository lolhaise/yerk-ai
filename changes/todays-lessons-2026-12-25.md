### todays-lessons-2026-12-25 (every room works on today's lessons, also one that has been talking for weeks)

- A room keeps the start its session began with, and what changed since rides its messages. A message holds 10,000 characters: a
  room three weeks into its session was owed 260,000, was given 9,000 of them, and the rest was marked as told. After each
  compaction the whole pile was owed again and cut again, so a correction could miss the very room it was given in for weeks.
- A room owed more changed lessons than one message carries (4,000 characters, `[hook] news` in budgets.toml, measured) now goes
  on, on the start built that day, at the first compaction that comes anyway. The conversation is the one that compaction
  leaves, with its summary, last exchange, what was said meanwhile, commitments and account; only the start is new. Nothing is
  compacted for it, no message waits, nobody is asked. With 255 lessons and 170 of them changed a room held 94 after a
  compaction and holds 255 now; its first answer after one begins about a second later.
- Nothing owed is cut and forgotten: on an uncapped install a message tells whole lines, the newest correction first, and the
  rest come with the next ones; a lesson changed in place is told in its new words alone; a compaction marks as told only the
  lessons it had room for; one inside the session owes what changed since its start again.
- `yerk room freshen ROOM` moves any room that way by hand and says how many changed lessons it is owed. It no longer starts a
  new session with the summary pasted into its first message, so nothing a compaction keeps can be left behind. `--back` works
  after both kinds, and a room that went back keeps its old start until it is asked again or /new.
- `freshen = false` in a room's block keeps that room out of it: its move waits for your word.
- `yerk doctor` names, in one line, each room owed more than a message carries, how many lessons that is, and which rooms wait.

**Upgrading:** to keep a room on its start until you say so, put `freshen = false` in its block before the deploy; every other
room owed more than a message carries goes on, on that day's start, at its next compaction. A move asked for and not yet made is
made the new way; one whose new session has not answered yet (`seed.json` in its folder) stays on its old session, so let it
answer first. A move made before keeps its way back.
