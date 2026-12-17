### memory-measured-2026-12-17 (your facts come up first more often, one thing said in three places takes one, and a missed night is made up)

- A line of a fact card, a file in the memory's own `facts/`, counts one and a half times a note's on the same ranks, so what a card
  says comes up before the days that only mention it. A folder of that name anywhere else is notes, as before.
- One thing said in three places takes one place. Among a search's first six hits, one that shares 60 percent of the shorter one's
  words with a hit above it gives its place to the next (the time, room, author and marks every day-log line has are left out of the
  count); a room that asks for twelve finds it below the six. The first hit of each of
  the two searches, by words and by meaning, always stays, and nothing is dropped when there is no next one. A search by words alone
  (no yerk-index, or no key) ranks its copies as before: the rule was measured with both.
- `yerk curate`, the memory's nightly upkeep, skips no night. It reads each day after the last one a finished run read, the newest
  seven at most, where it read yesterday alone; older days are named in its report with the command that reads them. A night that
  never ran, or died, is made up by the next.
- An account with a worker running is waited for, a look a minute, for up to `[curate] wait_minutes` minutes in all (default 60; 0
  gives up at once, as before). One line in the log says the wait began.
- `yerk recall-bench` prints a whole search's number or says it is blind. While the meaning search is away (a restart of yerk-index)
  it asks again every 2 seconds, 90 seconds in all; questions still left on keywords alone are named, the run exits 5 as for a
  missed control, and no row of it is kept for later runs to be held to. Before, such a run was scored on half a search and looked
  like a memory that had got worse. An install with no yerk-index, or no key, is scored on keywords as before.
- The upkeep is held to the same bench: a night whose meaning search stayed away files nothing, its report says so, and the next
  night takes its days.
- A search that ran on keywords alone because yerk-index was gone is in the log, once a restart; before, it was in none.
- **Upgrading:** the upkeep's unit has an hour more, for the wait: copy `units/yerk-curate.service` to `~/.config/systemd/user/`
  again and run `systemctl --user daemon-reload`. Until then a night that waits has that much less of its two hours to work in.
