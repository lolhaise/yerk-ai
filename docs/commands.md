# Commands

The commands pyproject.toml installs, each command and flag with the help its parser gives it.

Written by `yerk docs own` from the parsers in yerk_ai/cli.py, yerk_ai/daemon.py, yerk_ai/memindex.py, yerk_ai/relay/__main__.py; change those and run it again, never this page.

## yerk

Yerk AI: chat rooms as long-lived Claude Code sessions.

- `--version`: show program's version number and exit

### yerk map ROOM

print a room's context part by part against budgets.toml

- `ROOM`
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--wire`: also the sizes as sent, from the room's session transcript, and each part its kept start holds at another size than the map builds now
- `--state STATE`: state folder for the parts as sent and their age, the kept start, the daemon's recall pack, --wire and the example layer's rules (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk setup-room ROOM

find or make a Discord room's test webhook (URL to a 0600 file)

- `ROOM`
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE)
- `--channel CHANNEL`: the channel id, when rooms.toml has none yet
- `--webhook WEBHOOK`: default yerk-test-sender

### yerk room ACTION ROOM

act on a running yerkd's room (close, compact; stop: its running turn ends now and for good, as /stop; new: its next message starts a fresh session, as /new; freshen: its next compaction puts it on today's start, saying how many changed lessons it is owed, --back undoes it), add one (a Discord chat moved in), print the address of its live page (page), or erase the person in a sealed room (erase: everything Yerk keeps of them, the room left standing as new; a dry run that prints counts until --go names the room again)

- `ACTION`: one of close, compact, stop, new, freshen, add, page, erase
- `ROOM`: the room; add: NAME, for a room NAME-on-yerk
- `--from SOURCE`: add: discord:<channel or thread id>, the chat that moves in (none: a new room, a channel of its own and no history)
- `--person PERSON`: add: a person room, for this Discord user id, behind the wall
- `--voice VOICE`: add: the voice file copied in (default: a one-line placeholder)
- `--since SINCE`: add: the history from this day on, YYYY-MM-DD (default: all of it)
- `--like LIKE`: add: the room it is made like (default: the last of its kind in rooms.toml)
- `--dry-run`: add: read and print; write and send nothing
- `--here`: page: the box's own 127.0.0.1 address, where [page] listen or address names the host other screens reach
- `--go ROOM`: erase: the room's name a second time, which does it; without it a dry run
- `--back`: freshen: back to the session the room was moved from
- `--if-unanswered`: freshen --back: refused when the room answered any turn since the move
- `--private PRIVATE`: add, erase: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk import SOURCE

a chat's whole history into the day logs, no room made: discord:<channel or thread id>, or discord-guild:<guild id> for every chat on the server no room covers (--dry-run: the inventory)

- `SOURCE`: discord:<channel or thread id>, discord-guild:<guild id>, imessage:<a Messages chat.db> (texts into imports/texts), gmail (All Mail into imports/mail, by yerkd.toml [gmail]) or openclaw:<an OpenClaw workspace's folder> (its notes copied into openclaw/<its name>, the lines that read them printed)
- `--contacts CONTACTS`: imessage: a Contacts database, for the names its numbers and addresses have
- `--since SINCE`: the history from this day on, YYYY-MM-DD (default: all of it; openclaw: the files changed since)
- `--files`: save attachments up to 25 MB too (default: each named with its size, none downloaded)
- `--dry-run`: read and count, write nothing; on one chat, also print every line it would file
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk accounts [ACTION] [NAME] [MINUTES]

tokens, rests and health per account; cool, clear, token, mint, health

- `[ACTION]`: one of list, cool, clear, token, mint, health; default list
- `[NAME]`: cool, clear, token, mint: the account
- `[MINUTES]`: cool: minutes to rest; default 30.0
- `--kind KIND`: cool: the rest's kind (default manual)
- `--issued ISSUED`: token: the issue date, YYYY-MM-DD (default today)
- `--model MODEL`: health: the model for the one tiny turn; default haiku
- `--names [NAMES ...]`: health: only these accounts
- `--json`
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk status

the card: the daemon and its rooms; a yerkd.toml that does not read and its line; each account's 5-hour and weekly meters and the one the next turn tries; each room's running turn and what waits; the channel a room watches; the rooms put on an account; the version and commit; the add-ons; texting's mode, its bridge up or down since when, the last text in and out, how many held and unseen; the running workers (from the ledger, checked against the unit list); the jobs due within the hour; each unit's memory and CPU; today's median first line and turn; the spend on an uncapped install; the newest backup's age; today's stalls

- `--full`: the developer detail: pid, unit names, reading ages
- `--json`: one JSON document for a monitoring tool: rooms, accounts, last turn per room, the last day's failures, the index, the backup's age
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk morning

the morning diff (payload changes, yesterday's waits, stalls, shadow flags, memory and CPU, meters) to the room with role = "machine", else a file under the state folder

- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk worker ACTION [ID]

workers: start (needs a running yerkd), list, stop, report

- `ACTION`: one of start, list, stop, report
- `[ID]`: stop, report: the worker's id
- `--brief BRIEF`: start: the brief file; a run whose last message ends on a line of exactly NO_REPLY settles its card quiet, with no relay
- `--room ROOM`: start: the room for its card and relay (default: the only room, else required)
- `--task TASK`: start: a TASKS.md row (repeat for each); repeat for each
- `--cap CAP`: start: minutes before it is stopped (default [workers], 65)
- `--account ACCOUNT`: start: the account to run on (default [workers], else the first not resting)
- `--model MODEL`: start: the model (default [workers], else the room's)
- `--effort EFFORT`: start: the thinking level, one of low, medium, high, xhigh, max (default [workers], else the room's)
- `--addon ADDON`: start: one of the room's own add-on tools it gets too, a tool or a server's name (repeat for each), beside the room's worker_addons; repeat for each
- `--now`: start: a run you ask for now never waits: past the PC's hold ([workers] hold) and past its account's line, on another account, else on the one with the fewest running
- `--stay`: start: it must have its account: never moved to another when that one is busy, it waits in its line
- `--limit LIMIT`: list: how many; default 20
- `--json`
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk pictures ACTION ROOM

backfill: every picture in an owner room's inbox with no NAME.seen.txt gets one, read by Yerk workers on the room's own account and model unless it names others, 20 a batch, a line to the machine room per batch (needs a running yerkd)

- `ACTION`: one of backfill
- `ROOM`: the owner room
- `--limit LIMIT`: at most this many pictures, oldest first (default: all)
- `--dry-run`: list each sidecar it would write; start nothing
- `--root ROOT`: a folder the room lists in rooms.toml (read or also): its pictures in place of the inbox's
- `--account NAME`: the account its workers run on (default: the one the room would use for the model)
- `--model MODEL`: the model its workers run on, an alias or full id on the install's list (default: the room's own)
- `--effort LEVEL`: the thinking level its workers run at, one of low, medium, high, xhigh, max (default [workers], else the machine room's)
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk files ACTION ROOM

backfill: every workbook and PDF in an owner room's inbox with no text beside it (NAME.sheet.txt, NAME.pdf.txt), or an older one, gets it now, by code in this process, no model and no yerkd

- `ACTION`: one of backfill
- `ROOM`: the owner room
- `--dry-run`: list each text file it would write; write nothing
- `--root ROOT`: a folder the room lists in rooms.toml (read or also): its files in place of the inbox's
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk needs ACTION [DAY] [N] [PR]

what the rooms could not do and filed with `need`: list (each one's state), build DAY N (a builder worker on [needs] account, its card in the machine room; needs a running yerkd), done DAY N PR, resume (the land line a failed deploy paused merges again), decline DAY N (turned down, never built again, its worker stopped; needs a running yerkd; build takes it back)

- `ACTION`: one of list, build, done, resume, decline
- `[DAY]`: build, done, decline: the day it was filed (YYYY-MM-DD), as list shows it
- `[N]`: build, done, decline: its number that day
- `[PR]`: done: the pull request that merged it
- `--why WHY`: decline: a few words on why, which list shows
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk calls ACTION ID SOURCE NOTE

fix ID PATH:LINE NOTE: a call (as the morning diff numbers it) that stood on a wrong line gets the correction filed beside that line the way remember files one, never into a persona or a rule

- `ACTION`: one of fix
- `ID`
- `SOURCE`: the wrong line, as path:line (a cite the diff shows)
- `NOTE`: what is true instead
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk jobs ACTION [NAME]

scheduled jobs from the private jobs.toml: sync (one systemd user timer and service per job, the diff, then every next fire time read back), list (the read-back), stop NAME (its run in progress ends; the timer and the next fire stay) or look (a room's repeating jobs that may have outlived what they were booked for, laid out for the room's own session, which asks the owner; it is booked once for each room of the owner's: yerk schedule add jobs-look-ROOM --room ROOM --kind script --deliver tell --when "Mon 10:00" --what "yerk jobs look")

- `ACTION`: one of sync, list, stop, look
- `[NAME]`: stop: the job's name
- `--room ROOM`: look: the room whose jobs are looked over (default $YERK_ROOM, which a job's run has)
- `--show`: look: print by hand what a look would tell the room now, and keep nothing of it
- `--json`
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk schedule ACTION [NAME]

add a one-shot or a recurring job, remove one, or list them (the room's `schedule` tool, from the command line)

- `ACTION`: one of add, remove, list
- `[NAME]`: the job's name: lowercase letters, digits, hyphens
- `--when WHEN`: add: a date and time ("2026-03-09 09:00", a one-shot) or a systemd calendar line ("Mon..Fri 09:00", recurring)
- `--what WHAT`: add: the worker's brief (kind agent), the shell line (kind script) or the text the room is told (kind note)
- `--kind KIND`: one of agent, script, note; default agent
- `--tz TZ`: add: an IANA zone (default: the room's timezone, else [memory] timezone)
- `--room ROOM`: add: the room it lands in (default: the only room)
- `--deliver DELIVER`: add: "tell", a script job only (a watch): its output, when there is any, is told to the room's own session; one of announce, silent, tell; default announce
- `--wakes WAKES`: add: a watch, the most turns it wakes its room in any hour, 1 to 60 (default 6)
- `--card, --no-card`: add: a note or a watch, the turn the room is told in keeps its card when it ends with nothing to say (by default it leaves nothing: nobody typed for it)
- `--cap CAP`: add: minutes before the run is stopped
- `--account ACCOUNT`: add: agent jobs, the account to run on
- `--week-under PERCENT`: add: agent jobs, a run starts only while the week of the account it would run on reads under this percent, 1 to 99; else it is held and the machine room told
- `--now`: add: agent jobs, each run's worker starts the moment the job fires, as `yerk worker start --now` starts one: past the PC's hold and its account's line (a run with a deadline); notes, one due while a turn runs in its room is written into that turn, where another waits for its end
- `--model MODEL`: add: agent jobs, the worker's model, an alias or a full id on the install's list (default [workers], else the room's)
- `--effort EFFORT`: add: agent jobs, the worker's thinking level, one of low, medium, high, xhigh, max (default [workers], else the room's)
- `--addon ADDON`: add: agent jobs, one of the room's own add-on tools the worker gets too, a tool or a server's name (repeat for each), beside the room's worker_addons; repeat for each
- `--why WHY`: add: why the job is made, one line of 200 characters at most, for whoever looks the jobs over (yerk jobs look)
- `--ends ENDS`: add: what ends it, one line the same way: a date, or the thing it waits for
- `--json`
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk sites ACTION

the keeper for outside sites (one per site family on this connection): ask, done, tell, inflight, grant, refuse, lift, pending, state; one JSON line, exit 0 go, 75 wait, 1 no, 69 the keeper cannot be read or written; off with no [sites] in yerkd.toml or with <state>/sites/keeper.off

- `ACTION`: the action and its flags, --state and --private after it (with neither --private nor $YERK_PRIVATE every action refuses); --help for more

### yerk web-watch QUESTION

a watch's line: one yes or no question asked of the web by the web plug-in's watch.mjs under node, one paid search a run and no model, nothing printed until the answer is yes at or above its line, one line then and no search after (exit 6 with no node on the PATH or no such file)

- `QUESTION`: the question in quotes, then any of --query TEXT, --site HOST (repeat for each), --days N (a page with no publish date is left out), --line P (above 0.5 and below 1, default 0.9) and --show (the reading once, by hand, nothing kept), each handed on untouched; --help for more

### yerk mail-watch ARGS

a watch's line: the headers of the owner's new mail read with no model, nothing printed until an email answers one this room sent (or matches a --from or a --subject), one line then that says where the mail is and never a word its sender wrote, each mail told once (exit 2 an argument, 3 the ledger unread, 4 the third failed read in a row, 5 no Gmail login, a refused one or a yerkd.toml that does not read)

- `ARGS`: any of --from ADDRESS or @DOMAIN, --subject WORDS (3 to 80 characters), each repeated as needed, --answers (answers too, beside them), --days N (1 to 60, default 14: how long a sent email waits for its answer), --room NAME (default $YERK_ROOM) and --show (the last two days, by hand, nothing kept)

### yerk recall-bench

the fixed question set against the memory index: top six and top one hit rates (exit 5 when a control misses or the meaning search stayed away, 2 no question set, 1 failure, 3 timeout, 4 a drop budgets.toml [recall] does not name)

- `--questions QUESTIONS`: the recall kind's question file (default: [memory] bench, else <private>/evals/recall-questions.json); the episodic and self kinds are episodic-questions.json and self-questions.json beside it
- `-k K`: results per question (default 6, the recall tool's default)
- `--json`: the run as JSON, per-question ranks included
- `--controls`: the controls alone, as `yerk deploy` holds them: one JSON line, nothing written (exit 2 when one misses, or had no answer in time)
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk due

what is due: the open items filed with a date that a room may recall (no room: an owner room's view), overdue first, then lines at an hour or marked an event on a day now past under a head of their own, then within --days, each with its cite; read-only (exit 2 with no such room or no list)

- `--room ROOM`: what this room may read (default: an owner room's view)
- `--days DAYS`: how many days ahead (default 7)
- `--all`: every open one, whatever its date
- `--json`
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk cards ACTION [NAMES ...]

the fact cards by hand: merge A B (A's live lines onto B's end, A left moved to B; the plan unless --go) or near (each group of live cards whose names share a first word; read-only)

- `ACTION`: one of merge, near
- `[NAMES ...]`: merge: A then B, each a card's file stem, own name or path
- `--go`: merge: write it, the copies first (default: print the plan, write nothing)
- `--json`: near: the groups as data
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk bench WHAT

latency: the first visible line, the turn, the hooks, Yerk's tools and the cache hit rate per room, from the ledger (read only) and the logs; the table, and <state>/bench/latency-<day>.json to diff

- `WHAT`: one of latency
- `--days DAYS`: the window, days back from now (default 7)
- `--out OUT`: the file written instead of <state>/bench/latency-<day>.json
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk waits

the timed waits of the rooms' browsers, per room and in all: how many, the minutes asked, the minutes each would give back if it ended once its page had changed and come to rest (0.5, 0.7 and 1 s of it), and how many would have run full; from the lines a browser table with settle = "log" leaves, no wait ended

- `--days DAYS`: the window, days back from now (default 7)
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk eval WHAT

taste: the taste judge replayed over the owner's complaints and the replies they accepted, with what each turn read; precision, recall, false alarms per verdict, phase 1 beside (the bar printed, not enforced)

- `WHAT`: one of taste
- `--cases CASES`: the complaints (default: <private>/evals/taste/cases.jsonl)
- `--controls CONTROLS`: the accepted replies (default: <private>/evals/taste/controls.jsonl)
- `--rubric RUBRIC`: the judge's system prompt (default: <private>/evals/taste/rubric.md, else the package's)
- `--ledger LEDGER`: where each turn's reads come from, read only (default: <state>/ledger.sqlite)
- `--out OUT`: every row and the numbers as JSON (default: scores-taste.json beside the cases)
- `--model MODEL`: the judge's model (default: the claude binary's own)
- `--effort EFFORT`: the judge's effort (default: medium)
- `--jobs JOBS`: judge calls in flight at once; default 4
- `--cap CAP`: seconds a judge call may take (default 20)
- `--sample SAMPLE`: a stratified N cases (by verdict) and N controls (by room), not all
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk texting ACTION [KEY]

sheets --check: the reply list and each person's sheet read, nothing written; one line, with its file, for each that does not load, a sheet missing and a file no one names; exit 1 then. replay --since DAY: past threads through the writer and the check as of each cut, the plan only without --run; counts printed, each cut beside what went in one private file, nothing sent

- `ACTION`: one of sheets, replay, discord-add
- `[KEY]`: discord-add: the conversation's key on the Discord list (new or not); its id on stdin
- `--first FIRST`: discord-add: their first name, for a key new to the Discord list
- `--check`: sheets: needed
- `--since SINCE`: replay: the first day a cut may fall on, YYYY-MM-DD (needed)
- `--person PERSON`: replay: one person's key on the reply list, not everyone with a sheet
- `--limit LIMIT`: replay: cuts a person, newest first (default 10)
- `--old-log OLD_LOG`: replay: the old agent's log; an answer it quotes is marked auto, not the owner's
- `--run`: replay: make the calls; without it the plan only, nothing called
- `--model MODEL`: replay: the model its calls run on (default: the report room's, as the live writer)
- `--sender`: replay: no model call: every burst since the day through the live sender, its early, middle and late send time and its read of the thread at each; counts printed, one private file
- `--of OF`: replay --sender: only the cuts this finished run's file marks released by the check
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk abilities

every ability and its state on this install, one line each

- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk setup ACTION [WHAT] [URL]

an install checked (check: a line a part, ok or missing with the step that fixes it), everything Yerk can do listed with its state (list: abilities.toml's [menu]), the sites on the web settings' own-browser list by name (own-browser), one turned on or off (on NAME, off NAME: off puts every file back as it was), and the browser tried on a page

- `ACTION`: one of check, list, own-browser, on, off, probe
- `[WHAT]`: on, off: an entry of yerk setup list, such as browser; probe: browser
- `[URL]`: probe: the page it opens, a public http or https address
- `--dry-run`: on, off: say each step it would take, write and run nothing
- `--room ROOM`: on: the room a job of the entry posts in (default: the first owner room)
- `--no-restart`: on, off: no restart of yerkd; the last line says to restart it by hand (a key is read at its next call either way)
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk add SOURCE

an add-on into this install (a folder, a git URL, or an ability whose entry names its repo): fetched, checked against its own size, its package, server, tables and units in, its tests run

- `SOURCE`
- `--dry-run`: say each step it would take, change nothing
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk remove NAME

an installed add-on out again, each step of yerk add undone

- `NAME`
- `--dry-run`: say each step it would take, change nothing
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk explain ABILITY

one ability (what it does, needs and costs, its free path, its state here) or one setting

- `ABILITY`
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk location ACTION [DATE]

day: the day's places (yerkd.toml [location]) as one line in its day log, place by place with the first and last fix at each, an earlier run's line replaced; the nightly script job

- `ACTION`: one of day
- `[DATE]`: the day, YYYY-MM-DD (default: today in [memory] timezone)
- `--dry-run`: print the line, write nothing
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk retention

the daily sweep: logs, transcripts, timing rows, finished workers and rooms' scratch past their days ([retention] in yerkd.toml) into the trash, never a work folder holding a file named KEEP, each swept room told in its work/RETENTION.md, a finished worker's built and pytest folders deleted where they stand, the big folders a clean-ended worker of the machine room left beside its report too, and the trash past its days deleted

- `--dry-run`: say what would move or be deleted and how much, change nothing
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk backup

one dated archive with a manifest, read back off the disk before an older one goes: the private folder, the state's ledger, sessions and index metadata, the units; into [backup] path (yerkd.toml), the last [backup] keep (7) kept; each run said in <state>/backup.json

- `--to TO`: the folder for it (default: [backup] path, else yerk-backups beside the private folder)
- `--with-index`: the index's vector store too (else yerk-index rebuilds it)
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk restore ARCHIVE

an archive back, read whole against its manifest first: into an empty folder, or over the layer with --force after a backup of it

- `ARCHIVE`
- `--to TO`: an empty folder to restore into, as DIR/private, DIR/state and DIR/units
- `--dry-run`: verify and say each step, write nothing
- `--force`: over the layer after a backup of it, and under a running yerkd
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk stop PID

in a room's shell: end a process an earlier start of this room left running, which the shell's own kill no longer reaches; only one in the room's own group gets the signal, and it says stopped once the process is gone, which it looks for five seconds

- `PID`: the process's number
- `--kill`: KILL in place of TERM

### yerk doctor

the daily check (the private folder's layout, rooms.toml keys, memory classes, tokens, the index, hooks, disk growth, the rule files' shape) and the crash repair of NUL lines, each file backed up first; once a day it also fetches the Claude docs from the web ([docs] fetch = false in yerkd.toml turns that off)

- `--dry-run`: say what would be mended or scrubbed, change nothing
- `--scrub`: only the scrub: each secret-shaped line's value, and each saved login's password, swapped for [scrubbed], every line kept, each file copied first into <private>/backups/scrub-<day>/
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk docs ACTION [NAME]

the Claude docs kept as a memory root every room recalls (refresh, list, show NAME), shape: every room's rule files scored against the prompting guide, and own: Yerk AI's own docs written into docs/ from the code

- `ACTION`: one of refresh, list, show, shape, own
- `[NAME]`: show: the page's slug; shape: one room (default: every room)
- `--rules`: shape: print each count's exact rule
- `--dry-run`: own: name each page that differs from the code, write nothing
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk changelog

what each change to Yerk AI changed, newest first, as one page: each file under changes/ under the day main took it, then CHANGELOG.md

- `--gather`: write that page into CHANGELOG.md and remove the files it holds then, to be committed as a change of its own; a file not on main yet stays
- `--dry-run`: say what --gather would move, write nothing

### yerk curate

the night's card curation: the sweep (repeats, superseded and past-date lines, cite drift), then the day's facts proposed, knocked down, checked and landed only if the bench holds

- `--since SINCE`: each day from this date (YYYY-MM-DD) to yesterday, for a backfill (default: from the day after the last one a finished run read, the newest seven at most)
- `--dry-run`: say what it would change and propose, change nothing
- `--rules`: the rule files alone: merges, cuts, condensations, moves to the topic rules, promotions and gates (a code check named, never built) proposed into <memory>/rules-proposals/<day>.md, never applied; on a converted store the rulebooks as before and each lesson for a gate alone, never the index
- `--apply DAY N`: the owner's word: proposals N[,N...] of DAY written, backed up and fitted to each file's line, or `undo`: the last apply put back; never a converted store's index or a lesson
- `--lessons`: the conversion's dry run: the rule store as lesson files and an index, proposed into <memory>/rules-proposals/lessons-<day>.md, nothing else written
- `--lessons-apply FILE`: that exact proposals file applied, the originals copied first
- `--lessons-undo DAY`: the originals of DAY's conversion put back
- `--from FILE`: with --lessons: each rule that passed in that earlier proposals file kept word for word, with no model call; every other rule proposed again
- `--redo CITE`: with --from: the rule of that cite (memory/rules.md:N) asked again by name, never kept, even one dropped again with its findings shown; repeat for each
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk config ACTION [KEY] [NAME]

the settings Yerk AI describes, with their values here and plain words

- `ACTION`: one of get
- `[KEY]`: a setting or section (presentation, memory, room); all when left out
- `[NAME]`: room: the room's name
- `--json`
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: room: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk deploy [REF]

a commit onto the running yerkd: fast-forward only, fast tests, the restart at once (or after what [deploy] wait_rooms and not_between name), the proof card to the machine room, else the rollback

- `[REF]`: the commit (default: the daemon's tree's HEAD)
- `--no-tests`: skip the fast tests, the recall check (the card says so) and the replay
- `--unit`: also move a systemd-run daemon onto units/yerkd.service
- `--timers`: only install and turn on each timer in units/ not installed yet
- `--check`: only the fast tests, each add-on's and the recall controls, as a deploy runs them, on the checkout as it stands: nothing moved, restarted or ledgered; 0 when all held
- `--ledger-back`: put back the ledger copy a deploy that changed its layout kept, with the commit before it, the newer ledger set aside: refused with rows written since unless --force
- `--dry-run`: with --ledger-back: say what it would do, change nothing
- `--force`: with --ledger-back: put the copy back over rows written since it
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the running yerkd's own, from its unit)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk replay [REF]

would a commit's gate answer the last days' real tool calls as the running one's does: both are asked, nothing is run, and each call they answer differently is listed, in kinds, under a mark. Exit 0: all the same and the replay believed, or --read with its mark; 3: something differs, or the replay is not to be believed, and nobody read it; 1: it could not run; 2: usage, or a settings file that does not read

- `[REF]`: the commit to ask beside the running one (default: the checkout's branch on its remote, as last fetched)
- `--days DAYS`: how many days of calls (default 7)
- `--settings SETTINGS`: a folder with the rooms.toml and yerkd.toml REF will read; one it does not hold is the install's own
- `--text`: the list keeps the input of a call from a room with people too
- `--read MARK`: the mark of the list you have read: exit 0 when this replay's is the same
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the running yerkd's own, from its unit)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

### yerk rehearse REF -- COMMAND

a commit's code runs a command over this install as it stands, every write in a layer thrown away after it: the command's output, exit code and time, then the files it made, changed and took away by folder, the ledger's rows by table and what it asked of systemd. No network, no systemd, no model, and each secret an empty file. Exit: the command's own; 125 and one line when nothing ran (no bwrap 0.11, no room on the disk)

- `REF`: the commit whose code runs
- `-- COMMAND`: the command and its arguments: yerk room erase ROOM
- `--index`: give the run a copy of the memory index to write (default: the live one, read only)
- `--read PATH`: a file or folder outside the install it may read too, such as a script it runs; repeat for each
- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the running yerkd's own, from its unit)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)

## yerkd

The Yerk AI daemon.

- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)
- `--port PORT`: local port for /mcp and /hook (default: yerkd.toml, else free)
- `--idle-minutes IDLE_MINUTES`: close a room's process after this long idle; default 30.0
- `--config-dir CONFIG_DIR`: use only this account's Claude Code config folder (the contract probes' smoke)

## yerk-index

The memory index: FTS5 over the private memory tree, updated per changed chunk, in its own process.

- `--private PRIVATE`: private folder (default: $YERK_PRIVATE, else the fake example layer)
- `--state STATE`: state folder (default: $YERK_STATE, else ~/.local/state/yerk)
- `--interval INTERVAL`: the least seconds between passes (default: [memory] interval, else 2)
- `--once`: one pass, then exit
- `--rebuild`: drop the index and build it again (the only full reindex)
- `--check`: compare the index with the disk; exit 0 fresh or pending, 1 stale or scope changed, 2 failure, 3 timeout
- `--deadline DEADLINE`: --check: seconds before it reads as a timeout; default 10.0

## yerk-relay

The shared Yerk bot's relay, for whoever runs that bot: it hands each server's messages to the one Yerk paired with it and keeps none of them. Nobody needs it to run Yerk AI with a bot of their own.

### yerk-relay serve

run the relay until it is stopped; it exits with 2 when starting it again would not help

- `--state DIR`: the folder for servers.json, the one file it writes; made private to this user
- `--token-file FILE`: the file that holds the bot's token, which no other user may read
- `--listen HOST:PORT`: where installs reach it, behind a web server that adds TLS
- `--public-url URL`: the address installs are given for it, like https://relay.example
- `--memory MIB`: how much it may hold of what is on its way for everyone together, past which the server that holds most is let go; the program itself comes on top (default: %(default)s)
- `--discord-api URL`: another address for Discord's REST API, for a test; default https://discord.com/api/v10
- `--discord-gateway URL`: another address for Discord's gateway, for a test; default wss://gateway.discord.gg/
