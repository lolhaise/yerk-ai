### pipeline-loop-2026-12-26 (Yerk no longer stands still every two minutes)

- With `[needs] at_once` above 1 and some months of needs on file, the daemon stood still every two minutes, for a third of a
  second to nearly a whole one and now and then for three: nothing you sent was heard meanwhile and no card moved. It counted
  the needs under way once for every need on file, and read the whole file for each count. With 172 needs it now stands still
  for 0.02 s at the most. What it decides, starts and says is as it was.
- **Upgrading:** nothing to do.
