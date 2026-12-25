### example-layer-no-account-2026-12-25 (`yerk status` with no private folder named no longer starts Claude Code on your own login)

- With no `--private` and no `YERK_PRIVATE`, a command answers on the example layer, whose account `one` is `~/.claude`: a
  real login on most machines. When no daemon answered it, `yerk status` then asked that login for its meters, and `yerk
  accounts health` would have made a model call on it. Now the example layer nobody named has no account, so neither
  starts anything. Named outright (`--private examples/private`), it is asked as before.
