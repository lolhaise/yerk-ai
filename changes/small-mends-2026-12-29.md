### small-mends-2026-12-29 (a room's browser answers half a second sooner, and a setting's restart waits as a deploy's does)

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
- **Upgrading:** nothing to do. With neither `wait_rooms` nor `not_between` set, a restart is as it was; with one of them set, a setting changed
  inside those hours or in such a run is live once they are over.
