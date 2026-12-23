### long-turn-hands-over-2026-12-23 (a long turn nobody waits for makes room before it starts, and hands over before it fills the room)

- In a room whose single turns grow very long, one turn could take the session past the point where a copy is compacted off to the
  side, and the room's own session was then compacted with the room held, a message waiting behind it. Two settings close that, both
  off by default and both about turns nobody waits for: Yerk AI's own, a note, a watch's finding or a worker's report.
- `copy_first_at`, a share of the session's window: such a turn, next in a session that holds that much, starts only once a copy of the
  session was compacted and taken, so it runs on the small session. The turns behind it wait too, in their order. A message
  somebody sends runs at once, as before, and the turn that waits comes after it. It waits for one copy, five minutes at most.
- `handover_at`, a larger share: a long turn is asked once, between two of its steps, to finish the step it is on and end, saying what is
  done and what is left. The rest goes on by itself as the room's next turn, on the small session, also after a restart. Its card
  says so while it ends, and its ledger row notes the size it was asked at. A turn that somebody's message started is never asked.
- `/stop` now also stops what a long turn left while that waits to start, and says so.
- A turn taken up again after a restart never waits for a copy: it goes on at once on its own session, and is asked to hand over like
  any other.
- **Upgrading:** nothing to do: with neither key set, every room runs as it did.
