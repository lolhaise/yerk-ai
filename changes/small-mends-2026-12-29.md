### small-mends-2026-12-29 (a room's browser answers half a second sooner)

- **A browser call ends about half a second sooner.** After nearly every answer of a room's browser Yerk AI looks once for a robot check's box. The
  look takes a few milliseconds, but the browser's server then rested half a second, and the room waited with it. The look now answers in a way that
  server does not rest after. Nothing else about it changes: a box is found, scrolled to and ticked as before, with the same lines. The one thing
  a room may see more of is the server's own news of the page: what happened in the half second after an answer, a new title say, is told with
  its next call, where the look used to take it.
- **Upgrading:** nothing to do.
