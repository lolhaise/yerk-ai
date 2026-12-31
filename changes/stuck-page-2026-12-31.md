### stuck-page-2026-12-31 (after a browser call that ran into its time limit, no later one of its message waits as long)

- A page that stops answering holds every call that asks something of it. A room sent four calls to one in a single message, and Claude
  Code ran them one after another, each to its whole limit of two minutes; the tab list in the next message waited too, since it asks
  each page its title. Now the first call that ran into its time limit stops the rest of its message on that browser: each is refused
  in one line, which names that call and says to list the tabs or open a page in the next message.
- It is any call of a room's own browser, a look, a script, a wait, the tabs and a close among them, and any of the owner's browser
  plug-in. A limit in one of the two stops nothing in the other, nothing else is touched, and the next message starts clean.
- Only Claude Code's own words for a limit count (`MCP server "browser" tool "browser_tabs" timed out after 120s`). A look or a script that
  failed for another reason stops nothing, as before, and a step that acts and failed still stops the acts after it alone.
- Each refused call is a `gates` row with the rule `after-time-limit`; `yerk replay` leaves those out as it does the failed step's.
