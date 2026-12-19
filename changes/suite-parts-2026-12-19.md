### suite-parts-2026-12-19 (a need's worker runs the whole suite in parts side by side, and answers the weaker lines)

- `uv run python tests/suite.py` runs the whole suite as several pytest processes side by side, four unless `--parts N` or
  `YERK_SUITE_PARTS` says otherwise (one is plain pytest), each with a temp folder and a state folder of its own, and closes on one
  line in pytest's own form ending `, N parts`. It exits 0 only when every part ran and passed: a part that ended with no closing
  line, or ran no test, is an `ERROR part-N` line. One whole run at a time in a temp folder (a second says so and exits 75 with
  nothing started), its parts at a niceness of 10 or more; `--slow OUTPUT` names each test a change adds that took 2 s or more.
- `python tests/weaker.py REPO --tree` says which tests of main a change checks less (a test or an assertion gone, a skip, a looser
  assertion, a case dropped, a helper loosened), read off the two trees' test files by their syntax with nothing of either run.
- A need's builder and fix worker are told to run the suite as `uv run python tests/suite.py` (plain `uv run pytest -q` only on a
  tree cut before it), one run at a time, a part killed for memory once more with `--parts 2`; with a pr-check set, every need
  worker answers each `NOTE weaker:` line it prints in one sentence in its report.
