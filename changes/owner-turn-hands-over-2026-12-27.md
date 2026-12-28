### owner-turn-hands-over-2026-12-27 (you hear in the middle of a long job, and it no longer fills the room)

- With `handover_at` set, a long turn of Yerk AI's own is asked to end before it fills the room, and the rest goes on by itself. A turn that your
  own message began never was: the longest ones ran on until Claude Code compacted the session inside them, or ended so near its line that the
  room was held for up to two minutes, a message of yours waiting behind it.
- `handover_owner = true` beside `handover_at` has such a turn asked too, once, between two of its steps: it finishes the step it is on and ends with
  its reply to you, the answer to what you wrote first, then what is done and what is left. The rest goes on by itself on the small session,
  and what you write meanwhile is answered at once. `/stop` ends all of it.
- A short ask is never cut short: each message of yours has a tenth of the session's window worked on before anything is asked, wherever the turn started
  and after a restart too. Only near the size where a turn's end would hold the room is it asked a little sooner.
- A turn that somebody else's message began is never asked, also when yours joined it.
- After a restart, what it cut of Yerk AI's own goes on first, at once. Where a long turn of yours has run since and was asked to end, that waits for the
  small session like the rest, told what was cut all the same. What an earlier long turn had left goes on in one turn with what yours left.
- What a restart cut is told how long ago that was as its turn starts. That was counted as it came back in line, so what waited there for hours was told
  a time hours too short. This holds in every room.
- **Upgrading:** nothing to do: with the key unset, every room runs as it did but for that count.
