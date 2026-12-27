### kept-sites-2026-12-27 (one plain read no longer stops everybody's work on a site)

- A site family the keeper keeps (`per_night` set in its `[sites.FAMILY]` table) is never read by `web_fetch` from this
  machine's own rungs any more, paused or not. A Browserbase rung reads it where the room has one; a room on free reads only
  is told to open the page in its own browser.
- Why: a robot check met by any read pauses the whole family, for three days when the last pause is under a week old. In one
  week three plain page reads by rooms did that to a family whose own reader, a real browser at one request every 15
  seconds, had met no check in 2,000 requests.
- A watched family (no `per_night`), and every site while the keeper is off, is read as before.

**Upgrading:** nothing to set. A room's web tools take it at the room's next process.
