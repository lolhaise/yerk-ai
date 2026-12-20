### free-reads-2026-12-20 (a room's web tools can be held to free reads only, by `--free` in its own web-ladder table)

- `--free` in a room's own web-ladder args, beside its `--room` in rooms.toml, puts that room's web tools on free reads
  only. It is off unless it is written there: every other room, and every owner room, runs as before.
- With it, `web_fetch` and `web_image` run their steps on this machine as before and never start a Browserbase step, on
  any path (the ladder, a remembered step, `bbFetchAfterLocal`, the hopeless rule, a document, an off-site landing,
  `l3FirstHosts`). A page only Browserbase could read comes back as the wall this machine's steps met, the usual
  `fetch-plus could not read this page.` line, and one line more: the room reads the web from this machine only, so the
  page was not opened another way. It names no missing key and, in a room with people, no figure and no word of price.
  Where no step on this machine ran, the wall is `local_skipped`, saying why (off, resting from the site, at the
  per-minute cap, or the site is in `l3FirstHosts`).
- `web_search` asks the keyless engines alone (You.com's, Parallel's keyless search, Firecrawl keyless, DuckDuckGo), never
  Exa or Parallel's paid Search API, whose keys it does not read; when none answers, the refusal is one line.
  `web_research` and `web_research_result` refuse in one line that names `web_search`.
- A worker started from the room reads the switch from the room's own table, and a room made like a room with it (the
  `new_room` tool, `yerk room add --like`) gets it with the rest of that room's table.

**Upgrading**: nothing changes until a room's web-ladder table holds `"--free"` at the end of its args; a room gets it at
its next start, as any change to its table.
