### sites-example-layer-2026-12-18 (`yerk sites` with no private folder refuses, so settings that are not the install's never turn its keeper off)

- `yerk sites` now refuses every action when it has no private folder, neither `--private` nor `$YERK_PRIVATE`, which is
  when the private folder falls back to the fake example layer shipped with the repository. It answers one line,
  `{"answer": "no", "why": "no private folder: pass --private or set $YERK_PRIVATE"}`, before anything is read or written:
  the state folder is not even named, so no keeper's database, `now.json` or folder is opened or made.
- Before, such a call read the example layer's settings, which have no `[sites]` table, took the keeper as off, and could
  write that into the install's real state folder, where every reader of the keeper then saw it off until the next call
  with the right settings rewrote `now.json`. A `--private` that names the example layer itself is refused the same way,
  as `yerk add` and `yerk remove` already are.
- Every action refuses, the ones that only read included (`state`, and `pending`, which marks the notices it prints): an
  answer built on another install's settings is wrong for any caller. `tell` and `inflight` give the same line with exit
  0, as their usage errors do, so no caller of theirs fails; every other action exits 69, the keeper's "cannot be read".
- A call with a private folder, by `--private` or by `$YERK_PRIVATE`, answers as before.
- **Upgrading:** nothing to do for a caller that passes `--private` or runs with `$YERK_PRIVATE` set. A script of your
  own that runs `yerk sites` with neither now gets the refusal: give it one of them.
