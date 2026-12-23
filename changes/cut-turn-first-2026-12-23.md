### cut-turn-first-2026-12-23 (after a restart the turn it cut goes on first, and the others wait for the small session)

- After a restart, a room with `copy_first_at` or `handover_at` set goes on with the turn the restart cut before anything else Yerk AI
  has for it (a note, a watch's finding, a worker's report, what a long turn left), wherever that turn stands in line: at once, on its own
  session. Several keep their order. The others wait for the copy of the session, whatever stands behind them.
- Until now nothing waited for a copy while such a turn stood anywhere in the line. The turns ahead of it ran on the big session, each was
  asked to end at its first step, posted, and left a turn that did the same, and the one that was cut went last.
- A turn that starts at `handover_at` or past it, because no copy came (it failed, or took over five minutes), is asked to hand over only
  once it has grown by a tenth of the session's window, so a room whose copies fail does not end a turn, and post, at every step. One
  that a restart cut is asked at its first step past the level, as before.
- **Upgrading:** nothing to do: a room with neither setting runs as it did.
