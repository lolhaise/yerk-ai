### stop-after-fail-2026-12-28 (when a step on a browser's page fails, the later steps of that message do not run)

- A room that fills in a form sends several browser steps in one message, and Claude Code runs them one after another whatever
  became of the one before. A file's upload could fail and the same message's click on the send run all the same. Now the first
  step that fails, or that a gate refuses, stops the rest: each later step of that message that acts on the page is refused in
  one line, which names the step that failed and tells the room to look at the page first.
- Only what acts is stopped: a click, typing, a form's fields, a choice, a key, an upload, a drag and a press of the pointer in
  a room's own browser, and the owner's browser plug-in's click, type, set, upload and pay. Looks, finds, scripts, waits, navigates,
  the tabs and a close run on, and so does every other tool. A failure in one of the two browsers stops nothing in the other,
  and the next message acts as ever. Yerk never runs a refused step again by itself.
- It is asked ahead of every other gate, so a step that would have waited for the owner's word posts no card once an earlier one
  failed. Each refused step is a `gates` row with the rule `after-failed-step`.
- `yerk replay` leaves those rows out of the answers it checks itself against, since it asks about each call alone.
