### no-real-claude-in-tests-2026-12-27 (running Yerk AI's own tests never starts Claude Code on your login)

- A test that named no stand-in for Claude Code ran the one on your PATH. Twelve tests of a worker's limit asked for a room's turn that way: in
  the checks, which have no login, nobody saw it, and run by hand in a plain shell they held twelve whole sessions on the first account.
- Now such a test gets a program that starts nothing and says so, whatever the shell holds, and so does every child it starts, a scheduled
  job's script too. It fails by its name, so the next one is seen the day it is written. Those twelve name the suite's own stand-in.
- A test marked `live` still runs the real one, and only under `YERK_LIVE=1`.

**Upgrading:** nothing to do.
