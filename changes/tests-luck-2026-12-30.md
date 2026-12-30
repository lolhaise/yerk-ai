### tests-luck-2026-12-30 (Yerk AI's own tests no longer go red because the machine was busy)

- **A test that loses a race is mended by its kind.** In eight days some 20 whole runs of the tests went red with nothing wrong in the change they ran on,
  almost always on one test of 8,000, and each cost another whole run. `tests/squeeze.py` finds such tests ahead of time: it runs the files it is given in
  four processes on one core with a busy loop beside them, again and again, and names each test that went red with how often.
- What it and a look over every test file found is mended at the cause. A test that reads a room's row or line waits for that row or line. A stand-in program
  that has to outlast the test's next steps runs until the test ends it. The time a program is given is counted from the moment it is up. A slash command
  that takes its second on a slow machine is still answered in one piece in a test. And a made-up process has a number no real one is ever given: one test
  ran for ever, and took all the memory there was, whenever its own process happened to be number 10.
- CONTRIBUTING.md says so in one place for whoever writes the next test.
- **Upgrading:** nothing to do.
