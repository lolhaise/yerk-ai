### needs-limit-2026-12-18 (a need worker that dies on its account's limit rests that account, spends no try, and the next start takes an account with room or waits)

- A need's worker (its builder, a cold read, a fix or a fold) that dies on its account's usage limit is no longer a verdict on
  the need. Its stream is read with the failure table a room's chat uses, and the account rests until the limit's own reset,
  or for failures.toml's `[cooldown]` when the limit names none.
- A builder's need is queued again with no try spent; a cold read's, a fix's or a fold's goes back to its PR with its fix count
  as it was. Until now each such death spent one of the need's two tries, and every worker started on that account after it
  died within seconds, so a need could go stuck with nothing wrong in it.
- At `[needs] at_once` 1, the default, a need's worker now starts only on an account that does not rest and stands under
  `[needs] week_stop`: the least week first, then accounts.toml's order. A pinned account (`[needs] account`, else
  `[curate] account`) stays the only one, and while it rests the need waits for it. When no account fits, the start waits,
  said once in the machine room, and goes by itself on the first tick after a rest ends; a new need is queued meanwhile.
- The machine room hears one line for such a death: the account, when its limit resets, and whether the need starts again on
  another account or waits until when.
- Every other death counts as before, and a room's chat, the curate and every other worker pick their account as before.
- **Upgrading:** nothing to do. At `[needs] at_once` 1 with neither `[needs] account` nor `[curate] account` set, a need's
  worker no longer follows `[workers] account`: set `[needs] account` to keep need workers on one account.
