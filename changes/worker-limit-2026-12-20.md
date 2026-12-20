### worker-limit-2026-12-20 (a room's worker that dies on a usage limit in its first seconds starts again on another account)

- A worker a room started that dies on its account's usage limit in its first seconds (20 at most, with no tool call made)
  starts once more, once only, where a start would go now: another account that still has its model, else the room's
  rooms.toml model when every account is out of it. Its room gets one line naming the limit, when it resets and where the
  worker went (or that it could not go anywhere before a time), in place of a relay turn about a dead worker; a room that is
  not an owner's hears neither the account nor the model.
- Any worker's limit death now rests that account for the model until the limit's reset, by the same code a need's worker's
  death has used since needs-limit-2026-12-18, so the next worker for that model skips it; a weekly limit (`seven_day`) rests
  the account for every model.
- A worker started by hand (`yerk worker start`), on an account its caller named or under `[workers] account`, a job's
  worker, one that ran past its first seconds or made a tool call, and a worker already started again this way are never
  moved: their account rests and their end is told as before. A need's worker is handled as before.
