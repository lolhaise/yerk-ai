# Contributing

How to report a bug, ask a question or offer a change to Yerk AI. It is a personal tool with one maintainer, built in the open, so the rules are short:

- Issues are welcome: a bug, a question, a page of the docs that reads wrong. Say what you ran, on which commit, and what you saw.
- Pull requests are by invitation for now. Open an issue first; if a change is wanted, the maintainer says so there.
- A security problem goes through SECURITY.md, never an issue.

A change follows STYLE.md for every word a user sees, adds its record as a file of its own under changes/ (changes/README.md has its shape), and leaves `uv run pytest` green.

A test waits for the very thing it reads next (a row, a file's line, an event or a timer it holds itself) and never for a time in which that should have come; what code costs is read as the work of its own thread (`time.thread_time()`), never off the clock on the wall; and what a test starts is over before the test is.

The mistakes made here before are checks now (`tests/past_bugs.py`, run with the tests over the whole package). A state file that is written back is read with `config.json_to_change` and written with `config.write_private`, never where it stands and never through one temporary name for every writer; a guard round a Discord call names the dropped connection (`LOST`) beside Discord's own errors; a yes-or-no setting is read with `config.flag`; what was read from `self` before an await is not put back whole after it; and what is written into a room's own `work` or `inbox` goes through `nolink`. A failure says which of them to use. A mistake made twice, or once at a cost, gets a check there in the change that mends it.
