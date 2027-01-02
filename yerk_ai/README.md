# yerk_ai

The program itself: the Python package behind the `yerk`, `yerkd`, `yerk-index` and `yerk-relay` commands. Each file opens with what it is for; this page groups them by job. [docs/HOW-IT-WORKS.md](../docs/HOW-IT-WORKS.md) says how the parts work together.

## Starting and running the rooms

- `__init__.py`: Marks the folder as the yerk_ai Python package and holds its version number.
- `accounts.py`: Loads the Claude Code accounts from accounts.toml, rests one that fails and picks the next.
- `beat.py`: Tells systemd the daemon is alive while its event loop answers, and records when the loop is held up.
- `cgroups.py`: Gives each room's processes a group of their own, with its lines on memory and processes, and settles which is killed first when it is full.
- `cli.py`: The `yerk` command: every subcommand and its flags.
- `command.sh`: The one line Claude Code runs ahead of each shell command of a room, so that command is killed for memory first.
- `config.py`: Where Yerk AI keeps things and how it reads them: its own tables, the private folder, the state folder.
- `daemon.py`: yerkd, the background service that runs every room, its tools and its hooks.
- `engine.py`: Runs each room's long-lived Claude Code process and talks to it in Claude Code's headless protocol.
- `hooks.py`: Connects Claude Code's hooks to the daemon and says what is done on each hook event.
- `mechanics.md`: The working notes every room is handed at session start: its clock and place lines, how to reply, records.
- `runaway.py`: Ends a command that keeps starting copies of itself, in a room, a worker or a job, and nothing else.
- `room.py`: A room at run time: its Claude Code process, messages that come mid-turn, idle close, failed turns run again.
- `words.py`: Every word a card, notice or status line shows, kept in one place so all rooms read alike (see STYLE.md).
- `workers.py`: Workers: runs a heavy job as a separate Claude Code run with its own card, and reports back when it ends.

## What a room is shown, and what it shows you

- `card.py`: Builds the live progress card a room shows while it works, from Claude Code's stream events.
- `context.py`: Builds what a room's model is shown: one file at its session's start, and small parts with each message.
- `evidence.py`: Records what each turn read, and after each reply checks its claims against those reads.

## Memory

- `cards.py`: `yerk cards`: merges two fact cards (memory files of facts on one subject) by hand, lists like-named ones.
- `conversion.py`: `yerk curate --lessons`: rewrites the rules files as lesson files, each a summary line, a reason, examples.
- `curate.md`: The instructions `yerk curate` gives a model, one section per step.
- `curate.py`: `yerk curate`: each night tidies the fact cards and adds new facts to them from the day's notes.
- `docs.py`: `yerk docs`: keeps local copies of the Claude documentation pages, as files every room can search.
- `due.py`: What is due: the notes filed with a date, and which of them are still open.
- `embeddings.py`: Search by meaning beside the keyword search: turns memory into vectors and finds the nearest notes.
- `files.py`: Writes the text of a spreadsheet or PDF sent to your own room beside it, so a room can search it.
- `lessons.py`: Keeps the rules a room is given as lessons, one small file each, and the index a room loads at session start.
- `location.py`: Says which of your named places you are at, from a phone's location fixes, for your rooms and the day log.
- `memindex.py`: yerk-index, the memory search program: a keyword index of the memory folder, and a meaning index with a key.
- `memory.py`: Reads and writes the memory folder: the day log, exact reads of its files, recall of earlier notes.
- `mentions.py`: When a message names one of your people, places or things, puts the matching fact-file lines before the model.
- `move.py`: `yerk room add`: turns a Discord chat into a room, history included, or makes a new one (the road an owner room's `new_room` tool takes); `yerk import` copies history only.
- `sources.py`: `yerk import imessage` and `yerk import gmail`: copy your texts and mail into the private folder as files.
- `taste.py`: Your ratings of a room's replies, kept as rows and shown to your own rooms beside what the room had said.

## Tools a room can use, and the checks on them

- `abilities.py`: Reads abilities.toml and answers what Yerk AI can do or could build, what each needs, and its state here.
- `addons.py`: `yerk add` and `yerk remove`: installs and removes add-ons, abilities kept in repositories of their own.
- `captions.py`: Takes a video's own captions as its transcript, for free, before any paid transcription of its sound.
- `deletes.py`: The delete tool: on your approval, deletes paths outside a room's work folder, for good.
- `emails.py`: The email tool: sends one email in your name from your own Gmail, once you approve it.
- `gates.py`: The gates: rules in code that check each tool call before it runs and hold, rewrite or refuse risky ones.
- `offer.py`: Compares a text or an email a room just showed you with the call that sends it, so your "send it" needs no second yes.
- `handoff.py`: Hands an owner room's ask to the other assistant on the box by the box's own command, when the room watches no channel.
- `inbox.py`: Keeps a copy of your recent texts from your Mac, so a room can answer about them while the Mac sleeps, and copies a voice message, a picture or another file in one into the room when it is asked for.
- `logins.py`: Saves a site login you hand over with /login as a secret file (a person's, in their own room, as that room's own), and one a room makes for a new account with the logins tool, so no room ever sees the password.
- `motion.py`: What moves in a video, for the watch tool: with your switch on, Gemini reads its picture and sound together.
- `paycards.py`: Saves a card you approve for buying with /card as a secret file, so no room ever sees its number.
- `mcp_server.py`: Yerk AI's own MCP server: the 38 tools every room gets beyond Claude Code's own (setup, new_room, usage, ask, config and turn_down the owner rooms' alone), on this machine only; picture only in a room whose pictures switch is on.
- `mailcodes.py`: The codes tool: the codes and links a site mails a room's person, forwarded by their own filter to the room's own address on a mailbox kept for the codes, so no room reads anyone's inbox.
- `pictures.py`: Makes pictures sent to a room findable later (their words and what they show), zooms in on part of one, and lends the box's own image tool (OpenClaw) to make or edit one.
- `programs.py`: Runs a program in a process group of its own, so at its time limit everything it started ends with it.
- `render.py`: The render tool: turns a document in a room's folders into a PDF beside it and counts its pages.
- `scope.py`: Starts a worker, a job's script and a room's Claude Code so that a signal from them reaches only what they started.
- `science.py`: The rooms' data-science Python: one environment yerkd builds with uv at the versions `science.txt` pins, first on every shell room's PATH and every script job's.
- `science.txt`: Those pins: numpy, pandas, SciPy, scikit-learn, matplotlib and what they need, one version each.
- `texts.py`: Sends one text (iMessage, else SMS) in your name from your Mac, once you have approved it.
- `transcribe.py`: The transcribe tool: turns a voice note or recording into text with a time per segment, saved beside it.
- `transcripts.py`: The transcripts tool: every video on a profile as text in one run, one file a video and one of them all.
- `signin.py`: Reads a site for transcripts signed in, with a spare account's cookies you save, paced so the account is not flagged.
- `unwrap.py`: Works out which commands a shell line would really run and what a delete would touch, for the safety gate.
- `voice_note.py`: The voice_note tool: turns a script a room writes into a spoken voice note it can post to Discord.
- `watch.py`: The watch tool: fetches a linked video's still frames and transcript, so a room answers off the video itself.

## Building its own upgrades

- `changelog.py`: `yerk changelog`: prints what each change did, the newest from their files under changes/, and gathers those into CHANGELOG.md.
- `deploy.py`: `yerk deploy`: moves the running daemon onto a new commit and proves it is up, else rolls back.
- `git_askpass.py`: Answers git's login prompt for github.com with a token from a file, so the token stays off command lines.
- `github.py`: Talks to GitHub: finds, reads and merges the self-upgrade loop's pull requests, and looks one up for you.
- `needs.py`: Missing abilities: a room files what it could not do, and one worker builds that ability for every room.
- `pipeline.py`: Takes a filed need through build, checks, a fresh review, merge and deploy, one at a time; sensitive ones wait.
- `replay.py`: `yerk replay`: asks the running version and a new one what each would answer on last week's real tool calls, and lists what differs.
- `shape.py`: The rule-shape check: scores each rule file a room loads against Anthropic's prompting guide, by exact counts.
- `taste-rubric.md`: The instructions given to the taste judge: decide whether you would complain about one reply, and why.
- `taste_eval.py`: `yerk eval taste`: measures how well the taste judge agrees with the replies you complained about or accepted.

## Looking after the install

- `backup.py`: `yerk backup` and `yerk restore`: saves what one failed disk would lose in one archive, and puts it back.
- `doctor.py`: `yerk doctor`: checks the install once a day and repairs files a crash or a power cut damaged.
- `health.py`: Checks once a day that each Claude account works, with one tiny model call, and is still the same login.
- `jobs.py`: Scheduled jobs: turns jobs.toml into systemd timers and runs each job when it is due.
- `latency.py`: `yerk bench latency`: how fast the rooms answered over the last days, from what is already recorded.
- `ledger.py`: The ledger: one SQLite database of each message in and out, each turn, worker and approval.
- `meters.py`: Each Claude account's 5-hour and weekly usage and reset times, read from what Claude Code prints.
- `morning.py`: `yerk morning`: a daily report on how the install ran and what changed, posted to the machine room at 06:30.
- `owndocs.py`: `yerk docs own`: writes the reference pages in docs/ from the code, so a test fails a stale page.
- `retention.py`: `yerk retention`: the daily sweep that moves old logs, transcripts and scratch to a trash, deleted days later.
- `status.py`: What is running now (rooms mid-turn, workers, jobs, account usage, memory, CPU), for `yerk status`.
- `usage.py`: Reads each account's usage meters live by running Claude Code's own /usage, for `yerk status`, and answers the usage tool: how much of the accounts one room used over a day or a week.

## Sub-folders

- `channels/`: the ways messages reach a room and its answers come back: Discord, and the live page, a room you open as a browser tab.
- `lifted/`: small pieces of code taken from other projects, each file saying where it came from; the NOTICE file at the root lists them.
- `relay/`: the shared Yerk bot's relay, `yerk-relay`, a program of its own that whoever runs that bot runs: it hands each server's messages to the one Yerk paired with it and keeps none. It imports nothing else of this package, and no Yerk uses it yet.
- `texting/`: texting as you: reading your Messages threads through your Mac, deciding and checking a reply, and sending it once it is released.
