### small-mends-2026-12-29 (a room's browser answers half a second sooner, and a setting's restart, a slow memory search and a replay that ran out are said as what they are)

- **A browser call ends about half a second sooner.** After nearly every answer of a room's browser Yerk AI looks once for a robot check's box. The
  look takes a few milliseconds, but the browser's server then rested half a second, and the room waited with it. The look now answers in a way that
  server does not rest after. Nothing else about it changes: a box is found, scrolled to and ticked as before, with the same lines. The one thing
  a room may see more of is the server's own news of the page: what happened in the half second after an answer, a new title say, is told with
  its next call, where the look used to take it.
- **A restart for a changed setting waits as a deploy's does.** A `yerk setup` change and a room's own `config` restart now go by the same two
  settings, `[deploy] wait_rooms` and `not_between`, with the same longest wait (`wait_most`). Whoever asks is told at once whether the restart
  waits for a run or for the hours, and by when it comes at the latest, never whose run it is. After it, the same place says how long it
  waited and whether it cut a run still going. A deploy that restarts Yerk AI as that wait ends is its restart too, so there is no second one.
- One of those settings that does not read now stops a setting's restart too, with a line that says which: the change stays written, and is live
  from the next start.
- **A slow memory search no longer reads as a missing memory.** Before it goes live a deploy asks the memory a few questions it must know. One whose
  search by meaning ran out of time is now asked again, twice as long each time, inside the check's three minutes. If it never gets an
  answer the deploy still stops, but the card says `no answer in time`, that the box was too busy to tell, and that the same deploy may be asked
  again. A memory that is really gone reads as before.
- **A deploy says when nothing was replayed.** Before it goes live a deploy asks last week's real calls of the old version and the new one. That now has
  15 minutes in place of 5. When they run out the card says `not replayed`, how many calls were asked of how many, and that the deploy went
  on; it never stops one, as before. How long it took is kept on the deploy's row in the ledger.
- **Upgrading:** nothing to do. With neither `wait_rooms` nor `not_between` set, a restart is as it was; with one of them set, a setting changed
  inside those hours or in such a run is live once they are over.
