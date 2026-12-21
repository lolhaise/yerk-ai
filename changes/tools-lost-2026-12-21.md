### tools-lost-2026-12-21 (a room whose add-on did not connect at its start says so, and yerk status stops listing a stop's cut as a failed turn)

- Claude Code's `system` `init` event lists each add-on (MCP server) of the process with its status. Yerk AI never read it,
  so a room whose add-on failed at its start answered without that add-on's tools all session and nobody was told.
- Claude Code 2.1.347 sends its `init` at the start of every turn, after the turn's first line is written and before its
  replay, never before the process's first line, and each turn's `init` repeats the statuses of the first (read in the
  rooms' stream logs: as many `init` events as lines in most processes, and no process whose later `init` differed).
  So an add-on is named once a process start, kept on the process, never once a turn.
- An add-on whose status is `failed` or `needs-auth` is named; one still `pending` can connect yet and is never named.
- A room that answers the owner alone: one line on the turn's card, under its head, held to phone width: "NAME didn't
  connect at the start, so its tools are missing for now". Nothing goes to the machine room for it.
- A room with people: never on its card. The machine room gets one line for each add-on, by the jobs' alert route (the
  owner's alone, as a settings restore's line goes): "ROOM: NAME didn't connect at the start, so its tools are missing for
  now".
- In both, the turn that named it has it in its row's note, after the room's own note and how the process ended, before a
  settings restore line: "tools lost at start: NAME failed" (several joined with ", ", each with its status).
- A process's `/fast on`, which has no row and no card, names nothing; the next turn's own `init` says it again. A copy's
  compaction off to the side names its add-ons in a room with people (it has a row there); in a room that answers the owner
  alone it names none, having no card, so the turn the room runs on it after it is taken names them on its card.
- `yerk status --json` no longer lists a turn yerkd's own stop cut (outcome `cut`) among `failed_turns`, as a compacted or
  dropped one is not listed. A turn whose process ended by itself (`exited`) is still listed with its class.
- Reconnecting an add-on that failed is not done here; the add-ons Yerk AI configures are unchanged.
