### deploy-bench-when-moved-2026-12-17 (a deploy is about four minutes shorter when the memory's code did not move)

- `yerk deploy` asks the recall bench's questions, the fixed set that scores the memory's search, only where something their answer
  rests on moved: the code that searches, the lock file, the memory's settings, the question files, or the numbers a run is held to
  (`[recall]` in budgets.toml). Before, every deploy asked them all, about four minutes on a large index, whatever it changed.
- Each `yerk recall-bench` run writes what it rested on in its row (`runs`). A deploy goes by the newest row when that says the same as
  the code to be deployed, is eight days old at most, missed no control question and is no drop. In every other case, and where it
  cannot tell, the deploy asks the questions as before.
- A row from before this change does not say what it rested on, so the first run after the upgrade, the weekly timer's or one by hand,
  is the first a deploy can go by.
- A deploy that moved the memory's code adds no row, as before, so the deploys after it ask again until the next run. One
  `yerk recall-bench` by hand brings that sooner.
- **Upgrading:** nothing to set.
