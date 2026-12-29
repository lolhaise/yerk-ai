# tests

The automated tests for Yerk AI. They run the program's pieces with stand-ins in place of Claude Code, Discord, systemd and GitHub, so they need no login; the one exception, `test_live.py`, is skipped unless `YERK_LIVE=1` and `YERK_LIVE_CONFIG_DIR` are set.

## Run them

From the top folder of the repository, after `uv sync`:

```sh
uv run pytest                        # every test
uv run python tests/suite.py         # every test, in parts side by side
uv run pytest tests/test_backup.py   # one file
```

## How the files are named

pytest runs every `test_*.py` file. Each is named after what it checks: a module (`test_backup.py` checks `yerk_ai/backup.py`), a tool a room is handed (`test_emails.py`) or a behaviour (`test_fold.py`). Files on one subject share a start, as `test_recall_*.py`, `test_texting_*.py` and `test_evidence_*.py` do.

## The groups

- **Rooms and Discord**: how a message becomes a turn and a reply, with its progress card. For example `test_room.py`, `test_discord.py`, `test_fold.py`. `test_relay.py` and `test_relay_limits.py`: the shared bot's relay (`yerk_ai/relay/`): one person's events and calls never reach another's server, nothing of a message is kept or logged, and no one install can get the shared bot banned or keep another's Yerk waiting.
- **Memory**: the day logs, the search index, recall, the cards and the rules files. For example `test_memory.py`, `test_recall.py`, `test_curate.py`.
- **Tools a room is handed**: email, texts, deletes, files, pictures and voice notes. For example `test_emails.py`, `test_deletes.py`, `test_texting_sender.py`. `test_send_says.py`: what each says became of a send, with another connection holding the ledger's file from the moment it went, and which file counts as in the room already.
- **Gates, walls and checks**: what blocks or holds a risky command, what each room may read, and the checks run on a reply. For example `test_gates.py`, `test_person_wall.py`, `test_evidence_sheet.py`, and `test_audience.py`: a room whose privacy or people change starts a new session that carries nothing of the earlier one; `test_hidden.py`: text from outside reaches the model without the characters a screen does not show, and every tool of `yerk_ai/mcp_server.py` answers through the one helper that takes them out, read from the file's syntax tree. `test_hidden_roads.py`: the same on every road: every tool's result to a room through the daemon's PostToolUse hook and to a worker through its own, a message as it is made, edited, written to the process and filed, a live text and a thread from the bridge, and a tool of Yerk's own that raises. `test_slipped_key.py`: the approval word with a slipped key at its end (a backslash, a bracket, a quote) is still the word in a room's turn, a reply to a text's card and a naming card's answer, and a question mark, a mark before the word or another word releases nothing.
- **Workers, jobs and upkeep**: background workers, scheduled jobs, the pipeline that builds a missing ability, deploys, backups and the daily check. For example `test_workers.py`, `test_needs_pipeline.py`, `test_deploy.py`. `test_deploy_hold.py`: the rooms and the hours an install has its deploys wait for, on a clock of its own. `test_worker_problem.py`: the one Yerk AI tool every worker has, from its own server's write to the machine room's one post, the count on it, the ledger and the doctor; `test_worker_clock.py`: the line that tells a worker how much of its cap has gone, and that nothing wrong with it costs the hook its cleaning.
- **Setup and the menu**: `yerk setup` and abilities.toml's `[menu]`: every built ability in one entry (`test_menu.py`), the check, list, on and off with the restart (`test_setup.py`), and /setup's card, its form and the `setup` tool (`test_setup_card.py`).
- **Guards on the repository itself**: sizes against `budgets.toml` and the ceiling on the code, docs written from the code, no personal data or secrets, and the wording rules in `STYLE.md`. For example `test_budget.py`, `test_owndocs.py`, `test_scrub.py`. `test_past_bugs.py`: the mistakes made here before, each a check by the shape of the code (`past_bugs.py`), run over the whole package, with the faults they found when they were written.

## The other files

- `clean_install.sh`: the clean-install proof, for a throwaway Ubuntu 24.04 container or user only (it installs system packages): `tests/clean_install.sh URL REF` clones and installs Yerk AI as README.md's Install says, then says a labelled line per step: the browser before any setup, `yerk setup on browser` and `yerk setup check`, a page opened and the wall's refusal, then `yerk setup list`, research turned on with a made-up key and off again, and rooms.toml's sha256 as before on (no `yerk abilities` line: it says room-browser on main too, where the browser cannot start); pytest does not run it.
- `conftest.py`: setup pytest applies to every test, so that none touches the real machine's timers, network address, screen or sandbox, and none starts the real Claude Code: a test that reaches for it and names no stand-in in `YERK_CLAUDE` gets a program that starts nothing, and fails by its name (`test_no_claude.py`).
- `contract/`: the contract probes in `probes.py`, short runs of the real Claude Code that you start by hand before an upgrade, to see it still behaves as Yerk AI expects. pytest does not collect them; `test_contract.py` runs one against the fake.
- `fake_channel.py`, `fake_claude.py`, `fake_worker_claude.py`: stand-ins for a chat channel, for Claude Code in a room and for Claude Code in a worker. The worker's does what its brief's FAKE line says; with `clock=1` it runs the hook its settings name after a tool call, and with `problem="..."` it files that text through the worker's own server, each answer kept in its `fake-record.json`.
- `fake_discord.py`: a stand-in for Discord itself on 127.0.0.1, its gateway and the part of its REST the relay may call, which writes down every call it gets; the relay's tests run against it.
- `fixtures/`: the data the tests read, so it has no README of its own: Claude Code event streams that `fake_claude.py` plays back (`overloaded.jsonl`, `rate_limit_rejected.jsonl`), a private folder with a file over its size budget (`over-budget/`), rule files that each fail one count of the rule-shape check (`shape/`), small sets of placeholder data (`location.jsonl`, `taste.jsonl`), and abilities.toml's menu lists as they stood before each was written one name a line (`menu.json`).
- `helpers.py`: what the tests alone do with the package: a text asked of a room's process and its turn waited for, a hand-off run to its answer, a transcripts run's folder made.
- `minute_burst.py`: plays the top of one minute, 32 checks starting in the same second, against a daemon and a made-up ledger of its own, and prints how long the daemon stood still and the CPU it took (`uv run python tests/minute_burst.py --scratch DIR`). pytest does not collect it: it measures the box as well as the code, so read it beside another checkout's.
- `past_bugs.py`: the checks past bugs left behind, a function each, which reads one file's syntax and gives the lines where the mistake is made again and what to write instead; `test_past_bugs.py` runs them.
- `suite.py`: the whole suite as several pytest processes side by side (`uv run python tests/suite.py`; four unless `--parts N` or `YERK_SUITE_PARTS` says otherwise, and one is plain pytest), each part with a temp folder and a state folder of its own, closing on one line in pytest's own form that ends `, N parts`. One whole run at a time in a temp folder: a second exits 75 with nothing started. `--slow OUTPUT` names each test a change adds that took 2 s or more. pytest does not collect it; `test_suite.py` runs it on made-up trees.
- `verify_daemon.py`: runs the whole daemon once, offline, on a scratch copy of the example private folder; `test_verify_daemon.py` starts it.
- `weaker.py`: which tests of main a change checks less (`python tests/weaker.py REPO --tree`): a test or an assertion gone, a skip, a looser assertion, a case dropped or a helper loosened, read off the two trees' test files by their syntax with nothing of either run. pytest does not collect it; `test_weaker.py` runs it on a made-up repository.
