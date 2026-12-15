# Changelog

One entry per merge to main, newest first: the date, the pull request, and what a person running Yerk AI notices.
If you run it, read down from the top to the last change you had. A change to a file your install keeps (rooms.toml,
yerkd.toml, budgets.toml, a unit) says so under **Upgrading**, with what to do. The ledger, the small database of
what ran, migrates itself at the next start (its schema is versioned, and a ledger newer than the code is refused
with one line, never changed); the memory search index (`yerk-index`) reads every file again when the way it cuts
files into pieces changes.

## 2026-12-15

### hidden-text-2026-12-09 (text from outside reaches the model without the characters a screen does not show)

- A page, a search result or a kept research answer the web add-on hands a room reaches it without Unicode TAG
  characters, which spell out words a person cannot see, and without the controls that make a line read one way on
  screen and another way to the model. A flag emoji like Scotland's and a joined emoji like a family stay whole.
- The room's own browser behind the web add-on's proxy (`hand-proxy.mjs`) answers the same way, every answer of its
  server cleaned before it reaches the room; an answer with nothing to take out goes on exactly as it came.
- Every answer of Yerk AI's own tools (texts, recall, read_memory and the rest) is cleaned the same way before it is
  sent, through one helper; a test reads the server's code and fails when a tool answers without it.
- `yerk import` writes a text's line, and a mail's sender, subject and body, without those characters.
- **Upgrading:** nothing to do.

### people-cost-2-2026-12-15 (no text a room with people is handed names a price)

- people-cost-2026-12-15, below, took what a call cost out of a room with people's answers. This takes the words of cost out
  of everything else such a room is handed, and one test now reads all of it, so a price in a new text is found by the
  build.
- Asked about an ability ("can you do deep research on this?"), a room with people gets its name and state, what it does,
  how, and what it needs, with no `Cost:`, no `Free path:` and nothing on why one is not built; one on its free path reads
  as on. An owner room's brief is as before, and `yerk explain NAME` says all of it.
- Twenty-two entries of `abilities.toml` said in their `what`, `how` or `needs` what something costs ("a paid cloud browser",
  "the Claude Code subscription") or used a word of price for something else ("the room stays free to talk"); each now
  says the same with none, for every room. `price`, `tier`, `free_path` and `why_not` are unchanged.
- The descriptions of `schedule`, `transcribe`, `picture`, `watch`, `transcripts` and `voice_note` and two lines of the
  mechanics name no price in any room: a long recording, video or note "comes back refused until the owner says yes".
  The gates, their amounts and an owner room's answers are unchanged.
- Nine of the daemon's own lines lost a "free" or a "paid" for every room: what `watch` and `transcripts` say of a
  video's own captions, three of `picture`'s refusals, and the note on an owner's message that came in mid-turn.
- The web add-on, in a room with people: an answer's first line names the engine or the rung alone, `web_fetch`,
  `web_search` and `web_image` describe the order they try things in with no word of cost, and the lines on a missing key
  and on a wall say what cannot run and what to do. A provider's own words on a failed request pass there only when they
  say nothing of money, else its HTTP status alone (a 402 always). An owner room's lines are as before, to the byte.
- **Upgrading:** nothing to set; a room reads the new texts from its next start after the upgrade. An add-on of your own
  keeps its words: what its entry says it does and needs is said in a room with people too, so name no price there.

### p4a-figures-2026-12-15 (a change that moves no bound writes no figure in budgets.toml or the tests)

- budgets.toml no longer writes `[session_start] total` or `[per_message] cap`: each is the sum of the lines under it,
  added when the file is read, so the start checks, `yerk map` and the morning's gap line read the same figures as
  before. docs/budgets.md still prints both where they stood, as the loader adds them.
- Three lines are bounds with headroom now, no longer records every change rewrites: `[code] lines` 65,000,
  `yerk_tools` 52,000 and `recall` 3,600. A change that stays under a bound writes no figure; a change that crosses one
  raises it in the same change, with one dated line of why. The code ceiling no longer has to equal the code's count.
- A new test measures Yerk AI's own tools, each entry as a room is handed it, against `yerk_tools` in every run; before,
  only a live deploy could see that line drift under them. The tests no longer pin `total`, `cap`, `recall` or
  `mechanics` as numbers: they hold each sum to its lines and each part under its line.
- README.md's "About 50,000 lines of Python" is the code's own count to the ten thousand, held by its test.
- A builder's brief and a fold's brief say the new rule for budgets.toml, so a fold no longer recounts anything.
- **Upgrading:** nothing to set. budgets.toml no longer writes `total` or `cap` (each is the sum of its lines);
  `[code] lines` is a ceiling of 65,000, `yerk_tools` a bound of 52,000 and `recall` one of 3,600, so a session start's
  total is 159,075 and a message's cap 7,250. An install with its own budgets.toml may keep writing the two sums: a
  number written there stands as written.

### post-roads-pins-2026-12-13 (six lines that keep a session's words out of a room that now answers someone else are each held by a test)

- Tests only: nothing you see changes. Six lines that post-roads-2026-12-13 wrote now each have a test that fails when
  the line is undone. A send from a session whose row keeps no audience, or keeps one written for another session, is
  refused where the room answers a person and posts where it answers the owner alone. A send whose comparison names no
  audience of its own keeps none on its rows, so it is never sent again after a restart where the room answers a person.
  The rest of a long post cut after its first part went out, and a turn's reply cut by a restart, are compared again as
  their rows keep it. A link at a folder on the way to a picture's sidecar is never followed when its batch ends.
- A test that waited without end for the work a transcripts call left running now stops at 20 seconds and says how many
  tasks were left.
- **Upgrading:** nothing to do. budgets.toml's `[code] lines` is unchanged: no line under yerk_ai/ changed.

### people-cost-2026-12-15 (a person in a room is never told what a call cost)

- What a call cost is the owner's to see. On an uncapped install every room's session start told it to say each paid
  call's cost, a room with people's too; now only a room that answers the owner alone is told so, and a room with
  people gets the mechanics with no word of cost.
- A paid tool's answer to a room with people carries no cost: transcribe's and voice_note's `usd`, the transcripts
  tool's `most_usd`, the dollars in its started line and in the turn it asks when its run ends are left out there. A
  call refused for what it would cost (transcribe's, voice_note's, watch's transcript, the transcripts tool's, a run
  stopped at the gate) says there that it was not made and waits for the owner's yes, with no amount. It never says
  "free" in a figure's place. An owner room's answers and words are as before.
- The web add-on tells a room with people no figure either. `web_research`'s two refusals (effort xhigh, the day's
  limit reached), the last line of a finished run, the file its answer is kept in, the list of kept answers and the
  descriptions of `web_research` and `web_research_result` say the same there with no price and no cost. Yerk hands
  each add-on its own answer, by the same one rule, in the add-on's environment (`YERK_TOLD_COST`, 1 for a room that
  answers the owner alone, else 0) at every start of a room and of its workers; the web add-on, told nothing it can
  read, answers as to a room with people.
- Every call is booked in the ledger as before: what `yerk usage`, `yerk status` and the morning diff show is unchanged.
- **Upgrading:** nothing to set. A room counts as answering the owner alone when its privacy is owner (or unset) and it
  answers no one else; any room with `people`, or whose privacy is family or shared, is told no cost. An answer such a
  room's `web_research` kept before this version still has its `Cost:` line, in the file under its `research` folder.

### needs-across-rooms-2026-12-13 (a need's words stay on their own side of the wall)

- A room's filing of a need folded into any open need of the same ability, whatever room filed first, and the room was
  handed that need's words, number, count and state at the filing and its words again when it went live: a room with
  people could read what one of the owner's rooms asked, two rooms with people each other's, and an owner's ask went
  into the brief of a need a person's room filed. Now each need is on one side of a wall: the owner's rooms are one
  side, each room with people a side of its own. A filing folds only into its own side's open need. Across the wall it
  rides the open one as a need of its own (state `riding`, its own number and words): it is never built by itself,
  it goes live with the need it rides, and its rooms are told then. One ability is still built once.
- Every room hears its own words: its answer names its own need, its own words and its own count, and a need's live
  line names what that room asked, or the need's number alone where its words are not its own. A room riding a need
  hears "filed", "live" or, when the owner turned that need down, "turned down by the owner", never the other need's
  number, words, pull request or why; a room with people never hears the owner's why for a need the owner turned down.
- A need whose rider's matched need is no longer on file is held for a person: `yerk needs build DAY N` builds it by
  itself. `yerk needs list` and the day's page show a rider as `riding need N of DAY`.
- A riding need the owner turns down and then takes back rides the need it rode again, never built by itself: it goes
  live with that need (on the pipeline's next tick, within two minutes, when that need is live already), and its room
  is told once. One whose need is no longer on file is queued, or filed for `yerk needs build`, as any need taken back.
- `yerk needs build DAY N` on a riding need the owner turned down takes it back the same way while the need it rode is
  on file: it rides that need again, no builder starts, and the command says so and why (one ability is built once).
  One whose need is no longer on file is built by itself, as before.
- A need's lines go to the machine room only while it is an owner's room, need workers start there only then (else in
  the owner's first room), and a builder's end posts its line in its room only while that room is the owner's. A refused
  filing names no path of the box to a room with people.
- **Upgrading:** needs on file from before carry no side on their filings; each such filing reads as an owner's room's.
  An owner's room still folds into an old need; a room with people that files the same ability rides it instead; when
  an old need goes live, a room with people whose filing is in it is told it is live in Yerk's words alone. needs.json
  is not rewritten; nothing to set. A need's state `riding` is new.

### live-rule-2026-12-14 (a need released by hand is live only on a deploy that holds its own merge)

- `yerk needs done DAY N PR` records the pull request's merge on the need: its merge commit as GitHub has it (with a
  GitHub token), else the newest commit on origin/main whose message is that pull request's merge or squash line and
  that was made after the need was filed. The time on the need is that commit's own, no longer the time of the command.
- So a deploy of the merge made before you ran `done` counts: the need goes live on it, and the same commit is not
  deployed a second time.
- A need is live only on a deploy that holds its own merge. A pull request of the same number older than the need (this
  repository's history has many such numbers) never counts, also for a need `done` marked merged before this change.
- When `done` finds no such merge it says so and writes nothing; for a merge made a moment ago, `git fetch origin` first.
- Three guards of the hand-off to the box's other assistant now each have a test of their own; nothing changes in how it
  runs.
- **Upgrading:** nothing to set. budgets.toml's `[code] lines` rises by 60 to 51,789 (over recall-session-reads-2026-12-13's
  51,729); an install with its own budgets.toml takes the same line.

### recall-session-reads-2026-12-13 (a room's session reads as the people it was made for, also in the turn its room's people change)

- A room's session reads the room's own lines as the audience it was made for, not as whoever the room answers at the
  moment of the read: the recall each message gets, and the recall and read_memory tools.
- So between a change of a room's people and the end of the session made for the earlier people, that session is given
  none of the new people's lines, and its own people's lines stay its own.
- A session from before audiences, whose row names none, reads none of a room with people's own lines; an owner room
  reads every line as before.
- The owner's own calls, and a hook call that carries no room's token, read the room as it answers now, as before; a
  people worker reads as the audience it was started for, as before.
- **Upgrading:** nothing to set. budgets.toml's `[code] lines` rises by 33 to 51,729 (over account-switch-2026-12-14's
  51,696); an install with its own budgets.toml takes the same line.

### account-switch-2026-12-14 (a room's hop to another account keeps its own session on Claude Code 2.1.341 and later)

- Claude Code 2.1.341 and later stop `claude -p --resume` of a session another account or API key began, unless told to
  go on. Yerk resumes a room's own session on the next account when one rests, and a room put on another account resumes
  there at every start, so every Claude Code process Yerk starts now has `CLAUDE_CODE_DISABLE_ACCOUNT_DIALOG=1`, which
  lets that resume go on. The `--allow-account-switch` flag is never passed: a Claude Code before 2.1.341 does not know it.
- A resume stopped anyway, its line starting "This session was started with", is read by a new `session_elsewhere` entry
  in failures.toml: the room starts a fresh session with its one-line recap and the turn is answered, where it ended in a
  failure notice.
- **Upgrading:** nothing to set. Take this release before Claude Code moves to 2.1.341 or later.

### need-met-2026-12-14 (a room is told what is already there before it files a need, and nothing is filed for it)

- A room could file a need to build an ability Yerk already had, or one the box it runs on already lends, and the
  pipeline started a builder for it. Now the `need` tool reads the ask's own words first (what was asked and what was
  needed): where they name a built ability of abilities.toml by one of its `asked_as` phrases, or an entry of the
  private folder's new lend list, `lends.toml` (what the box lends the rooms), nothing is filed and nothing is built.
  The room is told in one line what is there and how to use it (a built ability's own description with its `yerk`
  command, a lend's `use` with its tool), and the ledger keeps one line of it (gate `need`, decision `met, not filed`,
  the room, and the ability's or the lend's name).
- A described ability, known and not built, is still filed, since it is what the pipeline builds; an ask that names
  nothing is filed, folded and counted as before, a turned-down need's answer and count included; a room with
  `needs = false` is still refused first.
- `lends.toml` is read at each call: missing or unreadable, it is an empty list, said once in the log. The example layer
  ships one invented entry, `examples/private/lends.toml`, which shows its shape.
- **Upgrading**: nothing to do. To lend the rooms what the box has outside Yerk, write `lends.toml` in the private
  folder, a `[[lend]]` table an entry (`name`, `what`, `asked_as`, `use`, `tool`), as the example's shows.

## 2026-12-14

### pictures-lend-2026-12-14 (a room makes and edits pictures with the box's own image tool)

- A room asked for a picture had no way to make one, and filed a need to build image generation the box already has
  through OpenClaw's image providers. A room now has a `picture` tool: it makes a picture from words, or edits one sent
  to the room, by running `openclaw infer image generate` or `openclaw infer image edit` from the daemon, never the
  room's shell, on the providers and keys OpenClaw holds, and posts the picture in the room. With no model named it runs
  google/gemini-3.1-flash-image; a room may name another OpenClaw has set up. Yerk adds no image code and no key.
  A model not written as provider/model, or a prompt that starts with a dash, is refused before anything runs or is
  paid, so nothing a room gives is ever read as one of OpenClaw's own options.
- Nothing spends unseen: each run writes its spend row before it starts, and a row that cannot be written stops the run;
  after it the row says the room, the provider and model, generate or edit, the bytes that came back, ok or why not, and
  the price when OpenClaw states one, else `price not stated`. The room's card line names the model, and a run that made
  no picture says so in the room in one line.
- A room's table takes `pictures = true` or `pictures = false`; unset, it is on in an owner room and off in a room with
  people. Off, the tool is off the room's allow and refused at the call.
- `yerk explain pictures`, and a room asked to make a picture or edit a photo, answer from the new `pictures` ability, on
  where OpenClaw is set up (its config file, looked at, never read) and `openclaw` is on the daemon's PATH; the described
  `photo-edit` names it as its built part. Transcribe's provider words are shorter, so "what can you do" still rides whole
  on a fresh install.
- **Upgrading**: OpenClaw on the machine with its image providers set up; `YERK_OPENCLAW` in yerkd's environment names
  another program. Add `pictures = true` to a room with people that should make pictures, or `pictures = false` to an
  owner room that should not.

### recall-audience-2026-12-12 (a room with people is given only what was said under the audience it answers now)

- Each line a room with people files carries who the room answered then, a short mark before its message id; what a
  room shows of a line is unchanged.
- A room with people, and each worker started from one, gets of the room's own lines only those filed under the audience
  it answers: the first message's recall pack, the recall each message gets (its topic, a name or thing it asks about, a
  question about the past), the recall and read_memory tools, the due part and the paste check alike.
- A people worker reads as who it was started for, also after the room's people change and for a worker an owner room
  started for that room; a read that cannot tell which worker asks gets none of the room's own lines.
- Who each room answers is kept on record by the room's id (`<state>/heard/`, one file a room, 0600), so a rename that
  keeps its channel keeps it: its first sighting, then each change with the audience it left, put there at the start, at
  each change the people tool makes, before the room answers the new people, and at the top of every run.
- A line filed with no mark (before this release, or while a room answered no one) is given only to the audience that
  held the room at its time by that record; back to that audience, the room is given those lines again. A line filed in
  the very second of a change is given to no one.
- A change of people first seen at a start, from a room's people to others while no daemon of this release ran, holds
  the lines filed since the record's last entry for no one, since no one can say whom they were said to; a room that
  answered no one before keeps them as its own.
- `yerk calls fix`, `yerk room add`'s history and `yerk import` mark each line with who its room answers as the daemon
  answers it, the people the owner added with the people tool joined in, read again at each line.
- A recall hit read in after a correction shows no audience mark, as every other hit.
- An owner room reads every line of its own as before.
- **Upgrading:** nothing to set. Each room's first start after the release puts who it answers on record
  (`<state>/heard/`), and lines filed before the release are given to that audience alone. A rollback to a release
  before this one hides a room with people's marked lines (every line it filed since) until rolled forward; lines
  filed while rolled back carry no mark and are given, after the roll forward, to the room's own audience when its
  people did not change meanwhile, and to no one when they did (a room that answered no one before keeps them).
  budgets.toml's `[code] lines` rises by 183 to 51,424 (over need-2026-12-14-201's 51,241); an install with
  its own budgets.toml takes the same line.

### room-tmp-2026-12-13 (a room with people keeps its temp files and its shell's network sockets in a folder of its own)

- A room whose privacy is not owner (a room with people, its shell trusted or no shell at all) gets a folder of its own
  beside its work folder, `rooms/<name>/tmp` in the state folder, and its Claude Code starts with TMPDIR and
  CLAUDE_CODE_TMPDIR both set to it: Claude Code keeps its per-user temp folder (each command's output and working-folder
  file, its own temp files) and the sockets of the shell's network bridge there, no longer in the /tmp every Claude Code
  session of the user shares. A link at the folder's name is taken out, never followed; anything else there that is not a
  folder stops the room's start with one line. The daemon empties each of these folders when it starts, never while a
  room's process runs. An owner room is as it was.
- Linux binds a socket's path of 108 bytes at most. Claude Code makes its shell's bridge socket in that folder,
  `claude-http-` and 16 hex digits, 34 bytes with its slash, and a second, `claude-socks-`, a byte longer, only when its
  settings name a SOCKS proxy port of their own; so that folder's path is held within 73 bytes, where both fit. A room past
  it is named in the daemon's log at each of its starts, and its shell will not start until its name is shorter. The
  `new_room` tool refuses a name that would pass it, saying how many characters the part before `-on-yerk` may have,
  wherever the state folder leaves room for a name at all.
- A room with people's wall names each door whether or not it is there: Claude Code reads each named path again at every
  command, so a door that appears while a room's process runs is hidden from its next command.
- /tmp itself stays open to a room with people's shell; the change after this one shuts it.
- **Upgrading:** nothing to set; a room with people takes its folder at its next start. budgets.toml's `[code] lines`
  rises by 76 to 51,000 (over same-sitting-2026-12-14's 50,924), with its dated notes; an install with its own
  budgets.toml takes the same line.

### same-sitting-2026-12-14 (a person's room types a login it just made, or its person just saved, in the same sitting, on a browser its launcher starts by the room's name)

- Since need 196 a login made in a person's room starts that room's browser again, so the room types it in the same
  conversation; but only an add-on whose table named the room's `browser.env` was started again. A browser started by a
  launcher handed the room's name alone (`run ROOM`) names no file, so every make there waited for the room's next turn.
- A room's `[rooms.NAME.mcp.SERVER]` table now takes `reads_logins = true`: that add-on reads the room's `browser.env` when
  it starts, and a make starts it again as one naming the file is. Only a TOML true counts, on a stdio table, never an
  http one; Claude Code is never given the key, a table with `hand = true` too still runs behind the hand proxy, a worker's
  copy holds neither, and a room made like another keeps it.
- A person's own `/login` in their room takes the same restart: its answer says the browser signs in now, or from their
  next message, or once the room's answer is done, when it cannot start again.
- When the browser cannot start again, the line's why is Yerk's own words (Claude Code's error, no answer in time, the ask
  not reaching the room's process, a fault in Yerk), never an error's text such as `[Errno 32] Broken pipe`, and a restart
  that fails in Yerk itself still answers the login made, never an error, so a retry is not told its name is taken.
- The line after a restart says what it loses: every page closed and one blank tab left, a tab on a person's screen ended
  with what was typed in it, and, as a launcher can bring up a fresh browser, a site signed in to earlier in the
  conversation may need signing in again.
- **Upgrading**: add `reads_logins = true` to a person's room's browser table whose launcher reads the room's file
  (`secrets/rooms/ROOM/browser.env`) by the room's name at each start; a table naming the file needs nothing.
  budgets.toml's `[code] lines` rises by 54 to 50,924, with its dated note; an install with its own budgets.toml takes
  the same line.

### room-needs-off-2026-12-14 (a room whose rooms.toml says `needs = false` files no needs)

- A room whose people should never start a build could file a need, and the pipeline started a builder for it.
  A room's table now takes `needs = false`: its session gets no `need` tool (off its allow, in its deny), and the tool
  refuses a call from it and files nothing. Unset, a room files needs as before.
- **Upgrading**: nothing to do; add `needs = false` to a room that should never ask for a build.

### need-2026-11-16-103-rebuild (the owner's plain send said in the texting room releases the one held card it picks, and nothing else does)

- In the room texting shows its cards in, the owner answered a held card with a plain send and nothing went: only a reply
  to the card, or the bare word `send` while one card was open, released it, so the room asked again.
- Now his plain send there with no reply ("send it", "ok send it", "yes send", "looks good, send it", or send and a first
  name as what to send) releases exactly one held card: the one it names, or the only card with a draft waiting. It goes
  by the card's own path, as a reply's send does: its hold approved by id and released only for the key of the texts the
  card shows, queued (dry: would send), the card edited to say sending.
- Only a message written after that card showed counts: the message's own time on Discord against the time the card
  showed its draft, kept in a new `shown_at` column of the ledger's `texting` table. A card shown before this change, a
  message whose time is unknown, and an edit of an older message (it runs as an edited message) send nothing.
- When in doubt it is no release, and every character is read: a question, a no or a later ("don't send it", "not yet",
  "wait", "hold it", "send it later"), a send turned on him or on two things, a retraction in the same message, the word
  in quotes, in curly quotes, beside an apostrophe or a mark ("don't send'em yet", "what does 'send' do?"), two cards and
  no name (the room asks which), two names, a name beside the send but not its object, and a room with people in it, read
  as it stands now, each send nothing and reach the room as an ordinary message. A card that only asks is no card his
  send could mean while one has a draft.
- A reply to a card is read the same way: a first word of send no longer releases it whatever follows ("send it later",
  "send it?" and "send me the log first" each queued the card's text). A plain release written as a reply ("ok send it")
  sends that card, and one written before the card showed its draft (a newer burst edited it in place) sends nothing.
  The approval word, `skip` and `edit <text>` as a reply are read as before.
- **Upgrading:** nothing to set: the ledger adds `shown_at` at the next start, and a card shown before it is released by a
  reply alone. budgets.toml's `[code] lines` rises by 90 to 50,776, with its dated note; an install with its own
  budgets.toml takes the same line.

### need-2026-12-14-201 (turn a need down on your word, so it is never built)

- When you tell an owner room not to build a need the rooms filed, its new `turn_down` tool turns it down on your own
  words of that turn: the need is declined, its running builder, cold read, fix or fold worker is stopped, and nothing
  of the pipeline's starts it again. Before, a stop of its builder read as a failed build and the builder started once more.
- The same ability filed again later is counted on the turned-down need and never built, and the room is told so. A need
  already merged, deploying or live is a revert's to take out, never a turn-down's; its PR, if it has one, is left for you.
- `turn_down` with `back` takes it back on your word: queued and built in its turn (with `[needs] auto` off, filed for
  `yerk needs build`). On the box, `yerk needs decline DAY N [--why WORDS]` does the same through the running yerkd, and
  `yerk needs build DAY N` still builds a turned-down need, since it is your own command. `yerk needs list` shows it,
  with its why, after the open needs.
- Tests now hold three things this change already did, so a change back fails them: a need turned down while its
  builder is still starting has that builder stopped as soon as its start answers; the `turn_down` tool's own call hands
  your room and each of its words to yerkd, `back` among them; and the need queued behind a turned-down one starts at
  once, not at the pipeline's next look up to two minutes later. No code changed.

**Upgrading:** nothing to do.

### need-2026-11-05-60-rebuild (in your own room, a plain "send it" sends the one held email)

- In an owner room, when the room holds one email for your word and has shown it to you, a new message of yours that is a
  plain go-ahead ("send it", "yes send", "go", "ok go ahead", "send it 👍") is that word: the same release the word gives,
  so that exact email goes once. A gate row says it was a go-ahead.
- Nothing else is one: a question ("send it?", "send it?!"), a doubt ("send it 🤔"), a remark or a condition ("send it but
  fix the date"), a no in any spelling ("don't send it", "do not send", "don't send'em yet"), a message you edited (while it
  waited, after it ran or before Yerk read it), one typed before the email was shown, anything said in between (another
  message, a worker's relay, an edit of an earlier message), two holds waiting (two emails, or the same one held twice), or
  any room with people in it. Then the room asks for the word, as before.
- Built again on today's main from need 60 of 2026-11-05, whose pull request was held; the two ways its last check found
  an edit getting through are closed and tested.

**Upgrading:** nothing to do. `[gates] go_ahead` in yerkd.toml names the held actions a go-ahead releases (default
`["email-out"]`); `go_ahead = []` turns it off.
### need-2026-12-14-198 (a booking site's own reservation box, a frame of a subdomain of that site, clicked into on the owner's word)

- A room booking a table on the owner's word reached a booking site's last step, a reservation box drawn as a frame of
  a subdomain of the site's own, and the hands plug-in's browser refused the box's Log in and its Reserve button as a
  payment frame, confirmed or not: the frame's address carried the slot it books, its cancellation terms under a
  payment key.
- Now a frame on the tab's own site (its host the tab's, or under the tab's host less a leading www.) is weighed for
  payment words by its host and title alone, as the payment check weighs every frame, never by its address's path,
  query or fragment; a frame of any other site keeps the rule on its whole address (`booking-box` in `yerk abilities`;
  hands' branch need-2026-12-14-198). A host label or a title on the tab's own site that says pay, card, checkout,
  secure, 3ds or hosted is still refused, the owner's word or not.
- The browser still cannot read into such a frame, so a click by x and y read off a picture of the tab, and typing into
  the field that click focused, each go on the owner's word (confirmed). The code the site texts is read with the text
  ability's texts where the owner's Messages are in reach, else asked of the owner; no password is typed or saved. A box
  that asks for a card or a deposit is a payment step, the owner's own.
- A room asked about such a box hears each of those steps in its answer, not only their lead words.
- **Upgrading:** nothing to set: a room's browser takes the hands plug-in's frame check at its next start. budgets.toml:
  the recall part (`recall` in `[per_message.on_hit]`) and the per-message `cap` rise by 13 to 2,989 and 6,639 (over
  need-2026-12-13-196's 2,976 and 6,626) for the new name in "what can you do", each with its dated note; an install
  with its own budgets.toml takes the same lines.

## 2026-12-13

### post-roads-2-2026-12-13 (a gate's line in the room and a job's posts are compared right before they post, by who made their words)

- When the approval gate holds a call, the room is shown the call's own words only while it answers who the session that
  made the call was made for, compared right before the line posts and again before the file that holds a long one. Once
  it answers others, the room gets one line in its place that names nothing of the call, and that hold is closed: no word
  releases it, so a yes said for a hold that was shown never runs one that was not. Ask again in the room as it now is to
  see it. A failed delete's line, which names the files, and a refused restart's line are compared the same.
- A script job's output, its late output, its alert and the edit of an alert are compared right before each send with
  who the run was made for. A difference posts none of it: the output reads as held, as one held before the post does, and
  an alert gets Yerk's own line in its place, which names no job. A run's output cut by a restart keeps who the run was
  made for and is sent again only where the room still answers that.
- A gate's held call too long to show goes out as a file with its own hold, never with another call's, whatever order two
  calls of one room are held in. A hold opens to the approval word only once its line, and its file where it has one,
  were shown in the room: a word said or written before that takes nothing. A held file withheld because who the room
  answers changed after its line went out closes its hold, and Yerk's own line in the file's place says so. A job's
  output an older release left unsent is compared at the first start, as made for the owner alone.
- **Upgrading:** nothing to set, and the ledger keeps its shape: a closed hold is kept as approved at time 0 by
  `withheld`, a time no approval window reaches, so an earlier release reads it as closed too; a gate's hold is kept as
  approved at -1 by `waiting` until its line and file went out, which the previous release reads as a closed hold, so a
  hold whose line had not gone out at a rollback stays closed and its session asks again. budgets.toml's `[code] lines`
  rises by 81, and by 40 more with the fix, each with its dated note; an install with its own budgets.toml takes the
  same line.

### room-profile-file-tools-2026-12-13 (a room's Write and Edit no longer reach the browser profile its form browser runs on, nor the KEEP beside it)

- A room with people that reads files has Write and Edit, with the Edit rule on its whole work folder. Its form
  browser's profile and KEEP were denied writes by the wall alone, and the wall is Claude Code's sandbox, which covers
  shell commands only (a room with no shell has none). So the room's Write and Edit could put a file in that profile,
  change one there, or rewrite KEEP, and the web add-on's browser, which runs as you outside every wall, opens that
  profile by its path.
- Now every room that is not an owner room starts with two Edit denies, on its own `work/browser/profile` (the folder
  whole) and `work/browser/KEEP`: the paths the wall denies its shell, spelled from the resolved work folder as its
  Edit rule is. A deny is read before an allow, so a Write or an Edit there is refused. A room with people and no
  shell gets them too, since it has Write and Edit and the form browser all the same.
- The room still reads its profile, its browser keeps its sign-ins, and a file it puts beside the profile for a form
  (in `work/browser/uploads`, say) is written by its file tools and its shell as before. An owner room's rules are as
  they were.
- budgets.toml's `[code]` ceiling rises by 2 to 50,391 (over need-2026-12-13-195's 50,389).

**Upgrading:** nothing to do. Each room's next start gives its file tools the denies its shell has on its own browser profile and KEEP; no folder moves and no sign-in is touched.

### follow-up-at-once-2026-12-13 (a follow-up is taken into the running reply at once, seen and turned to)

- A message sent while a room is writing a reply shows an inbox mark on it the moment Claude Code takes it into that
  reply, and one that waits behind the reply shows an hourglass until it is written. The line ahead of a follow-up says
  who sent it (the owner or a person, never a name), that they can see it reached the room, and to turn to it now, before
  the next step: change course, answer it in the reply, or answer it at once with `send` when the work left is long.
  A follow-up answered by such a `send` passes the Stop rule that asks the reply to name it.
- The owner's message reaches the running reply in any room, a person's room too. In a turn that holds a person's
  message, nothing that needs the owner's own turn runs: who the room answers, texting's changes, a new room, Yerk's
  settings, a saved card or login, and a paid step past its cap (`owner_yes` now counts in the owner's own turn alone, in
  every room). The session is told so in the line ahead of the owner's message.
- In a room that answers two or more people, one person's message never joins another person's turn: each is told
  apart by who sent it on Discord, not only as "a person".
- A message waits only behind one of its own sender, and one that came while a room's process was starting is written
  into the turn as it starts, not held for a turn of its own.
- **Upgrading:** nothing to set. A follow-up taken into a reply shows an inbox mark on its message, and a waiting one an
  hourglass. budgets.toml's `[code] lines` rises to the new count, with its dated note; an install with its own
  budgets.toml takes the same line.

### disk-sweep-2026-12-13 (what a finished worker's run built is deleted where it stands, never through the trash)

- The nightly sweep deletes what a finished worker's run built (each virtual environment and each `__pycache__`,
  `.mypy_cache`, `.ruff_cache`, `.pytest_cache` and `node_modules` folder) and its pytest temp folders (`pytest-of-*`)
  where they stand once their days are past (`[retention] built` and `pytest`, a day each by default), never through
  the state folder's trash. They can be built again, so a week in the trash only held the disk longer. Every guard
  stays: a finished worker inside its `workers` days only, a link never followed or removed, a folder a process holds
  left for another night, nothing of a room. Each folder is reached through the folders above it held open from the
  worker's own, and opened, read and deleted through them, never by its path again, so a folder on the way swapped for
  a link after the sweep looked (the worker's folder too) deletes nothing elsewhere: it is passed over, counted nowhere,
  and the sweep goes on. A folder that will not go stays where it is and the sweep says so once the rest went, as an
  emptied trash day does.
- `yerk retention` says them deleted (`built: 7 deleted`, `would be deleted` on a dry run), counted as the disk the
  delete gave back; `retention.json` keeps its shape with each kind under its own name, so yesterday's file reads as
  today's, and the morning line says `built ... deleted`.

**Upgrading**: nothing to do. `[retention] trash` keeps its meaning for everything else, and the built trees already in
a trash leave by its own days. budgets.toml's `[code]` ceiling rises by 32 to 50,510 (over need190-sweep-2026-12-13's
50,478).

### need190-sweep-2026-12-13 (every password field on a handed tab is emptied at the hand's end, whatever the page did to it)

- `browser_hand`'s end emptied only the fields the person's own text and keys had marked, and the marks live in the
  page's own world: a page that swapped its password field for a new element kept the typed password, so the room's next
  `browser_snapshot`, and the page file the server writes after the room's next click, showed it; a field inside a
  closed shadow root was never marked at all.
- Now the end's one call empties the marked fields and then sweeps the whole page through the browser's own protocol: a
  session for the page and one for each frame of a process of its own, each document read through its frames and its
  open and closed shadow roots, and every input whose type is password, whose autocomplete names `current-password`,
  `new-password` or `one-time-code`, or whose name or id holds passw, pwd, passcode or passphrase (never a checkbox,
  radio, button, submit, reset, image, file, range or color) emptied in a world of the sweep's own, which no script of
  the page reaches, then input and change, so a framework's state follows. The room's own password fields are emptied
  too, and `browser_hand`'s description says so: a room that filled one fills it again after it reads the page.
- Either both ran or the call fails and the tab is sent to about:blank, as before. Its answer is counts alone, never a
  value of the page's: the note's field count is both together, and a frame the browser could not reach is named by its
  count. A `take` after a tab that stayed shut, finding the page at about:blank with nothing to empty after a blank that
  answered late, now says the page was blanked.
- A page served as XHTML (`application/xhtml+xml`) kept a typed password the sweep should have emptied: the browser
  names such a page's fields in lower case and the sweep read only the upper-case name. Its fields are found as on any
  other page now.
- The first text or key the person sends to a field now also writes `data-ac-kept` on the field, its own autocomplete
  as it was. A page that swapped a one-time-code box, or a shown password with no password name, for a copy of itself
  left the typed text readable, since the copy carried the mark's autocomplete `off` and nothing else to find it by;
  now the copy carries the attribute, and the end empties every element that has it (an input, a textarea or a
  contenteditable's copy), puts its autocomplete back and takes the attribute off. A field the page took out of the
  document is emptied too, so it is empty when the page puts it back. A text field the room filled and the person
  never typed in still keeps its value.
- Still limits, in docs/GUIDE.md's words: an on-screen keypad's taps, a copy the site keeps in its script and shows
  again or writes back into the box (after the end too), what a site writes into its own developer log, a password the
  site puts in a new plain box of its own with no password type, autocomplete or name, and a page that takes the
  `data-ac-kept` attribute off the box (press the site's own hide control before Done).

**Upgrading:** nothing to set: a room's browser server takes it at its next start.

### room-doors-2026-12-12 (a room with people's shell is shut out of the doors its workers are shut out of)

- A room with people's shell is denied every door a worker started from it is shut out of, read from the same list each
  time the room's wall is built: /run with the user's runtime folder, /mnt, /dev/shm, the journals' /var/log and the
  devices a worker's unit takes away, each when it is there, and /var/tmp. A door added to that list later is shut to
  both; a door that holds the room's own folders is denied around them, as the home is. The file that says where DNS is,
  when it lives under one of them, is re-opened read only, so the room's names still resolve. An owner room's wall is as
  it was.
- /tmp stays as it was: Claude Code keeps its per-user temp folder there, which it binds back inside a denied /tmp as the
  room's own write path, and the sockets of its network bridge, which a denied /tmp would hide.
- **Upgrading:** nothing to set; a room with people takes its new wall at its next start. budgets.toml's `[code] lines`
  rises by 12 to 50,478 (over need-2026-12-13-196's 50,466), with its dated note; an install with its own budgets.toml
  takes the same line.

### need-2026-12-13-196 (a person's room types a login it just made in the same conversation)

- A person's room that made a login with the `logins` tool could not type it in the conversation that made it: its
  browser reads the room's `browser.env` only when it starts, which came with the room's next process (after an idle
  close, a new model, effort or account, a new session or Yerk's restart), so a sign-up on a site that wants a new
  account stopped there until that process started again, which could be hours away.
- Now the make starts that browser again (`yerk explain logins-now`): once the login and `browser.env` are written, each of
  the room's add-ons whose command, an arg or an env value names that file (a `--secrets` path, a container's bind of it)
  is restarted in the room's running process by Claude Code's own `mcp_reconnect` control request, mid-turn, and the
  room's next browser call reaches the new start. The make's line has the room type the login now, on the sign-up page
  opened again, since the restart closes the pages the browser had open; the room's other add-ons stay as they were, and
  a copy of the session compacting off to the side, which runs its add-ons on the old file, is dropped.
- When the browser does not come back (Claude Code's own error, or no answer in 60 s), or none of the room's add-ons names
  the file, the line says why, the room types nothing and sends no sign-up in that turn, and its process closes as the
  turn ends, so its next message or job starts the browser on the file, where before it waited for the idle close.
- A size ask and a restart asked of one process at once each get their own answer: one control request at a time.

**Upgrading:** nothing to set, on a Claude Code whose control requests take `mcp_reconnect` (2.1.321 does): a person's
room whose browser is started with its `browser.env` as need 160's upgrade says is found by that path. A browser started
through a script of its own that names no such path is not, and its logins type from the room's next turn. budgets.toml:
the recall part and the per-message `cap` rise by 12 for the new name in "what can you do" (2,976 and 6,626, over
need-2026-12-13-195's 2,964 and 6,614), and `[code] lines` by 77 to 50,466 (over need-2026-12-13-195's 50,389). An
install that keeps its own budgets.toml raises them the same.

### need-2026-12-13-195 (the owner's standing word that one of their rooms makes rooms like a person room, for the owner alone, with no words of theirs each time)

- A room that keeps rooms made ahead of the people they are for took the owner's own words for each room it made (the
  `new_room` tool's `said`), and the standing word for the jobs in such a room took a second line of theirs after the
  restart, since `schedule`'s `standing` named no room the running daemon did not serve yet.
- Now `new_room` takes `standing` (`yerk explain standing-rooms`): "on" with `like`, a person room, and `said`, three or
  more of the owner's own words in the running turn, keeps the owner's standing word that this room makes rooms like that
  one with no `said` each time; "off" takes it back the same way, and with no `like` it lists the rooms held and the day
  each was given. A room made on it lets in no one new: its `person` is the owner's own Discord user id (a room made ahead
  of the person it is for), five a day at most, each counted in the room's override; past that, or for anyone else, the
  owner's words of the turn make it as before.
- A room made on the standing word takes the standing word for jobs that the making room holds for its `like`, by that
  same message, and the tool's line says so; and `schedule`'s `standing` names a room `new_room` made since the start, so
  the word for its jobs is given in the turn that made it, before the restart serves it.
- A job booked in a room `new_room` made since the start, before Yerk's quiet restart serves it, is refused by the gate
  before any hold and by `schedule` alike, in a line that says to book it once the restart is done: it was held for
  the owner's approve and then refused as no room. The made line says the jobs word holds once the restart serves it.
- `new_room`'s `name`, `person`, `voice`, `who` and `said` are no longer asked for by the tool's schema, since a standing
  call takes none of them; a make without them is refused by the tool in its own line, where the schema refused it
  before.
- new_room: a room made on the owner's standing word takes its one test sender (`config` test-sender-make on its
  channel) with no words of theirs while that word stands; a second one, one on any other room and one after the word
  is taken back still take their words.

**Upgrading:** nothing to set; a room keeps the word only on the owner's own words. budgets.toml: `yerk_tools` and the
session `total` rise by 262 for the `new_room` tool's `standing` and its words (43,904, and 150,979 over
need-2026-12-13-194's 150,717), the recall part and the per-message `cap` by 16 for the new name in "what can you do"
(2,964 and 6,614, over need-2026-12-13-194's 2,948 and 6,598), and `[code] lines` by 125 to 50,389 (over
need-2026-12-13-194's 50,264). An install that keeps its own budgets.toml raises them the same.

### need-2026-12-13-194 (an owner room that watches no channel hands the other assistant on its box an ask or a note)

- A room asked to pass the other assistant on its box a note to act on could not: `ask` posts only in the channel a
  room watches, and this room watched none; that assistant's own channel was no Yerk room for `send`, and an add-on's
  Discord tool reads only, so the note stayed with the owner.
- Now `ask` in an owner room that watches no channel hands the ask over on the box instead of posting it: the box's
  own command, yerkd.toml `[watch] hand` (a list of words, the ask's file added last), else `hand` in an
  `assistant.json` beside an owner room's add-on's server, read only from a file of the owner's no other user writes
  and none under the state folder, as its `mac.json` is. For an OpenClaw assistant that is its `agent` command on the
  lane's session key, with `--deliver` and `--message-file` last.
- The ask, with the room it came from, goes in a 0600 file in the state folder, never on a command line, and the file
  is removed after. The command runs off the loop for 15 minutes at most; what it prints comes back to the room as a
  turn of its own with the ask above it, a record and never an order, and both go in the room's day log. A command
  that fails says its own last line, a path in it by its name alone; no answer in time and no such program are said.
- One ask at a time, the words meeting the rules a send's do, the owner's rooms only, and `[gates.external.ask-out]`
  holds a handed ask as it holds a posted one. A room that watches a channel still asks there. With neither a watch
  nor a command, the refusal names both ways. `yerk explain assistant-hand` has it.
- The note is handed over under a first line that names the room it comes from and says that room's assistant wrote it,
  not the owner, so the assistant that reads it knows whose words they are before it reads them.

**Upgrading**: nothing changes until yerkd.toml names `[watch] hand` or an owner room's add-on keeps an
`assistant.json` with `hand`. budgets.toml: `yerk_tools` and the session `total` rise by 118 for `ask`'s words (43,642
and 150,717), the recall part and the per-message `cap` by 16 for the new name in "what can you do" (2,948 and 6,598),
and `[code] lines` by 137 to 50,264 (over need-2026-12-13-192's 50,127). An install that keeps its own budgets.toml
raises them the same.

### web-lock-2026-12-13 (the web add-on's lockfile takes the fixed cross-spawn and css-what)

- `plugins/web/package-lock.json` moves cross-spawn 7.0.6 to 7.1.2 (GHSA-w3gc-668g-rf8f, a command injection on Windows
  when the command is not a plain program name or path, fixed from 7.1.1) and css-what 8.0.0 to 8.1.0, the version its
  advisory names as fixed. Both fit what the add-on's dependencies already ask for (`^7.0.5` by the MCP SDK, `^8.0.0` by
  css-select), so package.json is unchanged and nothing else in the lock moved.
- Neither could fire in the add-on as it runs here: it runs on Linux, and it never loads the SDK's stdio client, the one
  file there that uses cross-spawn. The update clears the repository's open dependency alerts.

**Upgrading:** in `plugins/web`, `npm install --ignore-scripts` takes the two versions; `yerk deploy` does not install
the add-on's modules. Nothing to set.

### need-2026-12-13-193 (a signed-in site's own data pages, such as its JSON API, read by the page's own request with the headers its pages send)

- In a room with the hands plug-in's browser, a site's own JSON API that answers only a request carrying the header its
  own pages send (an app's id, say) met `open` with Page Not Found, since a page load sends no header; a list the page
  shows a screen at a time could then be had only by scrolling it. Now the browser's `fetch` runs a GET inside one of
  the room's tabs on that site, by `tab` and `url` (an address or a path) with `headers`, with the site's session: its
  cookies go with the request as with any of the page's, and none is given, read or returned (`site-data` in
  `yerk abilities`).
- The tab's own site only: the address is resolved against the tab's address as the browser itself lists it, another
  scheme, host or port is refused before the page is asked, and the page asks in the browser's same-origin mode, so a
  redirect to another site fails in the browser itself. GET only. Refused by name: a Cookie header, a header the browser
  sets itself and a method override; refused on sight: a tab on Discord's own app (the door to direct messages too), on
  a payment service's host, one a saved login or card was typed into, and a held tab.
- The answer, as text up to 2 MB, is saved whole in the room's work folder (`hands-fetch/`), scrubbed of every secret
  the plug-in keeps, walked a part at a time and never through a link; the reply names its path and shows, inside the
  untrusted wrap, its first 2,000 characters (`max_chars`) and a JSON answer's top level, so the room reads the file
  with its shell and fetches the next page. The site's refusal (its answer shown), an answer that is no text, an empty
  one and a request the page could not make are said with nothing saved (hands' branch need-2026-12-13-193).
- **Upgrading:** budgets.toml: `mcp__hands__` 15,735 to 16,284 and `total` by 549 to 150,599 (over
  need-2026-12-13-192's 150,050) for the browser entry's `fetch`; the recall part (`recall` in `[per_message.on_hit]`)
  by 11 to 2,932 and the per-message `cap` by 11 to 6,582 (over need-2026-12-13-192's 2,921 and 6,571) for the new
  name in "what can you do", each with its dated note; an install with its own budgets.toml takes the same lines.

### need-2026-12-13-192 (the owner's standing word that one of their rooms books jobs in a room it names with no approve each time)

- A room that runs other rooms waited for the owner's approve on every job it booked in another room: the gates hold each
  one (`schedule-elsewhere`), and the `schedule` tool took no standing word, so one job in each of several rooms meant one
  approve a room.
- Now `schedule` takes `action` "standing" (`yerk explain standing-word`): with `room` and `said`, three or more of the
  owner's own words in the running turn, it keeps the owner's standing word that every job this room books in that room,
  of any kind, runs with no hold. `what` "off" takes it back the same way, and with no `room` it lists the rooms held and
  the day each was given. Only an owner room that is not sealed keeps one, the one kind that books in another room; never
  for its own room, whose jobs never wait, or for a name that is no room.
- Each job that passes on it is a row in the gates ledger, decision `standing`, naming the owner's message. A worker
  started there, a send there and a job in a room not named still wait for the word, and a job held in another room tells
  the room the standing word is there to offer.
- It is kept in the booking room's override, the daemon's own file in the state folder (rooms.toml is never written), and
  read at each call: a room rooms.toml no longer names, or a booking room sealed since, holds none.

**Upgrading:** nothing to set; a room keeps one only on the owner's own words. budgets.toml: `yerk_tools` and the session
`total` rise by 280 for the `schedule` tool's `standing` and `said` (43,524 and 150,050), the recall part and the
per-message `cap` by 15 for the new name in "what can you do" (2,921 and 6,571), and `[code] lines` by 65 to 50,127 (over
job-week-harden-2026-12-12's 50,062). An install that keeps its own budgets.toml raises them the same.

### job-week-harden-2026-12-12 (a job set from the command line runs in a room with people added, a hand edit to a one-shot is kept, and a card there names no account)

- `yerk schedule add` stamps a job for who its room answers as the daemon answers it, the people a room's people tool
  added joined in, so a job or a note set there is no longer held at every fire in a room where someone was added.
- A one-shot is taken out of the jobs file after its fire only while the file holds it as it fired; one edited by hand
  meanwhile stays there as edited, the machine room is told once, and its run's start reads its line from it.
- A run held by its account's week says "a one-shot, so it is not tried again" only of its own one-shot; a one-shot set
  again under the name is told by its own next fire.
- A worker's card in a room with people names no account, waiting ("1st in line for an account"), running or done.
- **Upgrading**: nothing to set. budgets.toml's `[code]` ceiling rises by 49 to 50,062 (over
  post-roads-2026-12-13's 50,013).

### need-2026-12-13-191 (a handed tab's live view that a person on any network opens, through the owner's own front)

- A hand's link (`web_browser`'s `hand`, `browser_hand`) was the view's own address: the box's tailnet address or a LAN
  one, so a person on neither (a phone or a laptop at their own home) could not open it. A tunnel alone did not mend it:
  the link named the view's own address and a port that moves inside `browserHandPort`'s range.
- Now `browserHandPublic` in web.json's `fetch` names the owner's own front, the https address of a host alone that a
  Cloudflare tunnel or a reverse proxy of the owner's answers. With `browserHandPort` set, the link is
  `https://FRONT/PORT/hand` with its key in the fragment, the view's port the first part of its path, so one address
  serves every room's view; the front forwards `/PORT/` to the view on each port of the range, its path as it came
  and in Host the front's host or the view's own address, and the room's answer says the link opens on any phone or
  computer, on any network. The front reads the view, its key and the form's frames as it carries them.
- The view still listens on its one address (`browserHandListen` 127.0.0.1 keeps it on loopback, where a front on the
  box reaches it); it answers under `/PORT/` and takes the front's host in Host beside its own address, its calls now
  relative to its own page. Its key, Done, minutes, the wrong-key end and every other limit are as before. A
  `browserHandPublic` that is no https address of a host alone, or one without `browserHandPort`, is named in the
  room's answer, and the link stays the view's own. `yerk explain hand-anywhere` has it; docs/GUIDE.md, Web reach,
  says it whole, a cloudflared ingress rule a port included.

**Upgrading:** nothing changes until web.json's `fetch` sets `browserHandPublic` (with `browserHandPort`), and the
owner's front forwards `/PORT/` to the view on each port of the range. budgets.toml's recall part's line and the
per-message cap rise by 15 each, to 2,906 and 6,556, for hand-anywhere's name in the answer to "what can you do". An
install that keeps its own budgets.toml raises them the same.

### post-roads-2026-12-13 (a session's words are compared at every post, by the session that made them, after a restart too)

- A room's `send` and `unsend` are compared as the session whose token made the call: its row, read once at the token
  check, says who it was made for, never whatever process the room runs by the time the call is read. A call while the room
  has no process, its people just changed, is compared the same and posts nothing; a room's call whose token names no
  session is refused in words. The owner's own command line is no session's and posts as before.
- A refused file's notice names the file only while the room answers who the calling session was made for: an outside
  file, a file that cannot go, and one a restart cannot send again. Once it answers others, the room is told in Yerk's own
  line, which names nothing of the session's.
- What a crash left unposted keeps who its session was made for, and a restart posts none of it once the room answers
  others: its parts, a file, its caption and its notice, each part's row closed as not posted. A part kept from before this
  release is read as the owner's alone, so it still posts in a room that answers only the owner, never in one with people.
- A picture's text file is made private through its room's folder held open and at its own name, so a link put there
  changes nothing it points to.
- **Upgrading:** the ledger migrates itself at the next start (a column for who a part's words were made for); nothing to
  set. budgets.toml's `[code] lines` rises by 126 to 50,013, with its dated note; an install with its own budgets.toml
  takes the same line.

## 2026-12-12

### need-2026-12-12-185 (the Mac's screen, and a click, a scroll or a swipe in a Mac window, as the desktop tool does on the PC)

- The hands plug-in's `desktop` takes `where: mac`: windows, health, a screenshot of the Mac's screen, a part of it or one
  window by words of its app or title (iPhone Mirroring, say), and click, type, scroll and drag there. Before, the `mac`
  tool's plain ssh held no grant of the Mac's own, so its screencapture made no picture and nothing could be clicked.
- The Mac's side is a small app of the plug-in's own, built and signed on the Mac by the plug-in and started for each
  call, so the Screen Recording and Accessibility switches are that app's, each turned on once by the owner; one that
  is off is said with where to turn it on. Acts wait for the owner's word (hands' branch need-2026-12-12-185).
- An act in a named window goes only where that window is in front: a spot another window, a banner or the menu bar
  covers is refused with nothing pressed, and a window's picture says when something covers part of it. Words naming
  more than one window, and no app by its whole name, are refused with those windows listed. Typing can be named to a
  window and then goes only while it is in front. A picture of the Mac is kept ten minutes, here and on the Mac.
- **Upgrading:** budgets.toml's `mcp__hands__` rises by 1,189 to 15,735 and `total` with it to 149,770 (over
  need-2026-12-12-188's 148,581 below), the desktop entry's Mac side and the mac entry's clause on it as a room sends
  them, and the per-message recall part and its cap by 12 (the census's new name), to 2,891 and 6,541 (each over
  need-2026-12-12-190's raise below), each with its dated note; an install with its own budgets.toml takes the same
  lines. The Mac needs Apple's Command Line Tools.

### room-races-2026-12-12 (no folder of a room can be swapped for a link between Yerk's check and its write or read, and the rooms' walls live in a module of their own)

- What Yerk writes in a room's work folder, or reads from it, goes through the folder held open from the room's own folder
  for the whole of its use: a watched post's folder and a file's frames, a profile's transcripts for their whole run, a
  rendered document's PDF or picture, a voice note, the nightly sweep's moves and removals and a room's own trash, and a
  room with people's browser folder at a start. A folder its shell swaps for a link meanwhile takes nothing out of the room.
- A profile's transcripts run reads each video's file at its own name, never through a link there, and the transcripts
  tool reads a list of links through the list's folder held from the room's own, so a link put at either is read as none.
- LibreOffice converts a copy of the document in a folder of its own; the PDF is then made beside the document.
- The memory index and `yerk files backfill` read a file sent to a room through its folder held, never through a link.
- A scheduled job's run is made with the stamp of its own taking, and adding, ending or removing a job reads the jobs file
  under its lock: two adds of one name never both pass, and a one-shot's end never takes out a job set again meanwhile.
- A room with people starts one worker of its own at a time even when a start waits for the PC or for its line: a second,
  from the room's own tool or a job, is refused as before while the first is starting.
- The rooms' walls are in `yerk_ai/walls.py`; what they allow and deny is unchanged.
- The watch tool's downloads, caption tracks and frames are written in a folder of the call's own outside the work folder
  and then moved into the post's folder, so a link put at a file's name there is replaced, never written through; the
  pieces transcribe cuts a recording into are made outside the recording's folder too.
- A watched video, its transcript and a recording transcribe reads are opened once, never through a link put at their
  name after Yerk checked them; ffprobe and ffmpeg read that open file, not the name.
- A file a room asks `watch` or `transcribe` to read is held through its folder for the whole call, from the check to the
  transcript written beside it: a folder its shell swaps for a link meanwhile takes nothing out of the room.
- `render` holds a .tex's or a page's folder for the whole run and hands its sandbox that folder itself, never its path,
  so LaTeX and Chromium see the room's own files whatever the folder's name points at; page counts and `zoom`'s picture
  are read the same way.
- A worker of a room with people no longer sees its room's browser folder at all: its unit lays an empty folder of its own
  over it, from nowhere a shell of the room can write, so a swap of that folder at any moment shows the worker nothing; a
  folder the room's shell swapped for a link before the start still refuses it.
- A room's reply, its card's progress and a send of its own words are compared with who the room answers right before
  each is posted, on the same loop that adds a person: words made before a change are never posted after it; the messages
  they answered run again in a new session for whoever the room answers now.
- A room's voice note, the words sent after it, and a file with its caption are compared with who the room answers right
  before each is posted, as its text is, a post sent once more after a lost connection too: none of it goes once the room
  answers others, and the room's `send` says so.
- A card's text is shown only while the room answers who every session whose words are on it was made for: an edit
  that waited on Discord's one-a-second limit, or a card a run carried across a change of who the room answers, is never
  shown to the people the room answers since.
- A turn that ends unanswered once the room answers others says "not answered" and why in Yerk's own words alone: its
  card, with the steps the session took, is taken down, never kept; a quiet turn's card is compared the same way.
- A worker's card shows nothing more once its room answers others than the worker was started for: it is closed, its
  later steps and its result never shown there. Its report is kept for the owner as before.
- `unsend` with new words edits a post only while the room answers who the session asking was made for; once it
  answers others, the post stays as it was and `unsend` says why.
- A job add that fails takes out only what it added itself: an add of the same name that came in between keeps its job.
- The tests: each race a judge found is a test of its own, and a test that waited with no deadline fails in its own words
  after five seconds.
- The test of a profile run's scratch folder swapped for a link swaps the folder yt-dlp answered in, once it answered and
  before the run writes there, as a room's shell could: on the code before this branch the listing lands outside the room.

**Upgrading**: nothing to set. budgets.toml's `[code]` ceiling rises by 505 to 49,887 (over need-2026-12-12-190's 49,382).

### need-2026-12-12-190 (a Playwright MCP server's tab goes on the person's own screen, so they pass its robot check and send the form)

- A room that fills a form with a Playwright MCP server's `browser_` tools (`browser_navigate`, `browser_click`,
  `browser_fill_form` and the rest) rather than the web plug-in's `web_browser` had no way past a picture puzzle at the
  send: `web_browser`'s `hand` serves its own browser's tabs alone, and that server has nothing to put a tab on a
  person's screen, so the form was left for the person to fill again by hand.
- Now `hand = true` in that server's table in rooms.toml (a stdio one) runs it behind `plugins/web/hand-proxy.mjs`,
  which passes every message between the room and the server through as it came and adds one tool, `browser_hand`:
  `hand` puts the server's current tab on the person's own screen as the live view `web_browser`'s hand serves, on
  the same address, port range and minutes from web.json's `fetch`, and `take` ends it. The person passes the check
  and presses the send themselves; the browser never solves one.
- The view draws and drives the tab through the server's own `browser_run_code_unsafe`, with code of fixed shapes (a
  frame, a tap at a point, text typed, a named key, a scroll, and at the end the emptying or the blank), the person's
  input as literals in them, never code of the room's, so that tool stays out of the room's allow. A server without it
  is named when a hand is asked, and no view starts.
- While a hand holds the tab, starting, live or ending, every other call of the room's to that server is refused in
  words, its reads (`browser_snapshot`, `browser_take_screenshot` and the like) too, and so is the answer to a call
  already on its way; and a hand starts only once the room's other calls have answered, since one still running
  would end, and the server write its page, while the tab is the person's: what the person types never reaches the
  room's answers, its transcript or its files.
- Each text or key the person sends marks the field it goes to, that field's autocomplete off while they type, so the
  browser saves none of it. At the end (Done, `take`, its time or either side's end) what they typed and the page did
  not take is emptied before the tab is the room's again, so the person presses the form's own send before Done; when
  the emptying cannot run the tab is sent to about:blank, and when that fails too the tab stays shut until `take` tries
  again. The first answer after an end the room did not make says why, and which of the two happened. A worker never
  hands, and a worker's copy of the server runs without the proxy. `yerk explain browser-hand` has it; docs/GUIDE.md,
  Web reach, says it whole.

**Upgrading:** a room whose browser is a Playwright MCP server gets the hand with `hand = true` in that server's
`[rooms.NAME.mcp.SERVER]` table and `mcp__SERVER__browser_hand` in its allow, then its next start; node must be on the
daemon's PATH, as the web plug-in's. Nothing changes for a table without the key. budgets.toml's `[code]` ceiling
rises by 17 to 49,382 (over owner-config-2026-12-12's 49,365), and the recall part's line and the per-message cap by 14
each, to 2,879 and 6,529 (each over owner-config-2026-12-12's raise below), for browser-hand's name in the answer to
"what can you do". An install that keeps its own budgets.toml raises them the same.

### owner-config-2026-12-12 (an owner room changes Yerk's own settings on the owner's word: a test sender, a key, a restart it hears the outcome of)

- The owner's own rooms get a `config` tool, which on the owner's own words of that turn makes one named change of Yerk's
  own settings: a test sender (a webhook whose posts Yerk accepts as a sender in test mode) added to yerkd.toml's
  `[discord] test_senders` and live at once with no restart, taken out by its id, or made on a room's Discord channel
  first; a key a script caught moved from the room's work folder into the secrets folder; or Yerk's quiet restart.
- A make keeps the file for its webhook's address before it asks Discord, so a make that is refused leaves nothing, and
  a file of that name is never written over; when the add after a make is refused, the webhook and its file stay, the
  answer says so, and the test sender is added later by its name.
- A make asks Discord once and never sends that request again, so a make is told not made only when Discord answered no
  to that one request.
- A restart asked this way is said in the room that asked once Yerk is back, when that room is the owner's alone at that
  start: restarted, or put back when the new start gave no status. Otherwise it is said in the machine room when that is
  the owner's, else only in Yerk's log; never in a room with people.
- yerkd.toml is changed by its one `test_senders` line, every other byte and line ending as it was, after a copy in the
  private folder's backups/; when it would read any other way it is put back byte for byte and that copy taken out
  again. A call that is refused, a write that fails among them, leaves nothing behind. No answer, log line or ledger row
  holds a webhook's address, a token or a key.
- A config call's line on the room's progress card names only the kind of change, never anything passed to it.
- A room with people never gets the tool; a call from any room but the owner's is refused with nothing written.
- A call that leaves what it cannot take back (a webhook Discord will not take back or answered without its address, a
  make whose answer never came back, a yerkd.toml that cannot be put back, a file of its own or a restart's waiting
  record that cannot be removed again) is never told as refused: its row reads left and its answer names what stays
  and the one way to remove it; only a done or made call answers ok.
- A cancelled call still ends in its row: it runs on to its end, holding its lock until its last write ends, and Yerk's
  own stop lets a call in flight end before the channel closes (five seconds; past them its row says what it reached).

**Upgrading**: nothing to set. Making a test sender on a channel needs the bot's Manage Webhooks there. budgets.toml:
the recall part 2,851 to 2,865 and the per-message `cap` 6,501 to 6,515 for the new name in "what can you do" (each 14
over need-2026-12-12-188's); `[code] lines` 48,804 to 49,365 (this build's 561 over need-2026-12-12-188's).

### need-2026-12-12-188 (a room attaches a file of its work folder to a form when its browser sees its own folder alone)

- Yerk's new `form_file` tool, in every room: a file of the room's work folder, 20 MB at most, is copied into
  `work/browser/uploads/` and the tool answers the path the room's own browser gives its file upload. A browser that
  sees that folder alone (one run in a container with it mounted) cannot read the rest of the work folder, and a room
  with no shell had no way to put the file there, so a form that needed a file could not be sent.
- The file is read and written part by part from the room's own folder: a link anywhere on the way is refused, never
  followed. A file already in the browser folder is named without a copy. A room whose browser reads its work folder
  itself (the web plug-in's form browser, the owner's browser) is told so.
- A folder's path is refused with none of the daemon's open files left behind: the file is opened by `open()`'s own
  opener, so the descriptor it refuses as a folder is closed there, where one from `os.open` stayed open on every call.

**Upgrading**: set `browser_folder` in rooms.toml for each room whose browser add-on sees its `work/browser` folder
alone, as the path it sees it at (such as `/data`); unset, the tool says the room's browser reads its work folder.
budgets.toml's `yerk_tools` rises by 619 and the session start's total with it (148,581 over need-2026-12-12-184's
147,962), the per-message recall part by 17 (the "what can you do" census with the new ability's name, 2,851 over
need-2026-12-12-187's 2,834) and its cap with it (6,501 over need-2026-12-12-187's 6,484), and its `[code]` ceiling by
55 (48,804 over need-2026-12-12-187's 48,749). The recall part at 2,851 holds the same lines of a room's own on a
message's topic as main's 2,834.

### need-2026-12-12-187 (a person's room creates and changes files in its own work folder)

- A room with people that lists Read now starts with Claude Code's Write and Edit after its own tools. Every person's
  room is made with Read, Grep and Glob alone (the person template, through the `new_room` tool and `yerk room add
  --person`; trusted when the room it is made like is), so one asked to keep a few files in a folder of its work folder
  could read them and neither create nor change one, though the Edit rule on that folder was already its own.
- Added so, they land in its work folder alone: its layer, its settings, another room's folder and your files are asked,
  with nobody at the keyboard to say yes, and no shell comes with them. A trusted room's Edit rule on its layer now comes
  with a tool of its own list that writes (a shell, Write or Edit), as every trusted room that lists one has it. A folder
  there holding a file named KEEP is never swept, as in every room.
- An owner room starts with the tools rooms.toml lists, as before; so does a room with people that lists no Read.

**Upgrading**: nothing to set: a room with people that lists Read has Write and Edit from its next process start.
budgets.toml's `[per_message.on_hit] recall` rises by 15 to 2,834 and `[per_message] cap` by the same 15 to 6,484, for
the person-writes name in the answer to "what can you do" (each over need-2026-12-12-184's raise below); `[code] lines`
by 19 to 48,749 (over need-2026-12-12-189's 48,730). An install that keeps its own budgets.toml raises them the same.

### need-2026-12-12-180 (a new person goes on the texting reply list from the owner's main room, on their word)

- The `texting` tool takes `add` in the report room: `person` the new key, `value` their first name then each number
  (with its + and country code, the form the link reads) or address, comma-separated, with the owner's own words of the
  turn in `said`. Each number or address must be in that message of the owner's, whole (a number however spaced, where
  only its country code may be left off; an address as a whole address, never a part of one), so a room never adds one
  the owner did not give, nor fills in one they gave only a part of.
- Only the reply list is written: the new table after its last line, every other line as it was, the list as it would be
  read before a byte is written, then read back and one line of `sheets.log`. Release is off and no sheet is written, so
  there is no voice card and every class is held until a change makes one. A key or a number already on the list, a value
  that is not a name and handles, a sheet already at the new key's path (never made theirs), or a list that would not
  load, its sheets too, is refused in one line and nothing changes.
- The running texting is told at once: the link watches the person's chats on the Mac from their newest row, and while
  they have none it reads the newest chats every minute, so the text that starts a chat with them is read. Everyone on
  the list already is read on as before, with no reconnect. A restart reads the list whole as before.

**Upgrading**: nothing to set. budgets.toml's `[code]` ceiling rises by 148 to 48,727 (over need-2026-12-12-184's 48,579).

### need-2026-12-12-189 (a sealed room is told when its own voice, persona or rulebook file changes, at its next message)

- A sealed room's running session was never told that its own files changed: the `Rules changed since you last looked:`
  block was none in a sealed room, and a resumed session keeps the start file it began with, so a voice file rewritten
  in a sealed room's layer reached no running session. It went on by the old text until a new session (`yerk room
  new`), at the cost of the whole conversation.
- Now a sealed room is told as an unsealed room is: on its next message, once per version, each line new or replaced in
  the mechanics and in its own persona, rulebook or voice file since its session last looked; past the note's 1,500
  characters, their count and `rules-changed.md` in its own work folder, which its Read reaches.
- Never the shared rules: the rules file, the topic rules and the lessons stay out of a sealed room's note as they stay
  out of its start, and its look on file (`rules-seen.json`, and the texts kept beside its start) holds the mechanics and
  its own files alone.
- A sealed session that began before this has no look on file and no texts beside its kept start, so its first message
  after the deploy reads its persona, rulebook and voice off that start (`starts/<id>.md`): a line the start does not hold
  is told as new, a line it holds that the file no longer has as replaced, and never a whole file.
- The `rules-changed` ability (`yerk explain rules-changed`) says so, and a message asking to change a room's voice file
  finds it.

**Upgrading**: nothing to do. budgets.toml's [code] ceiling rises by 3, to 48,730 (over need-2026-12-12-180's 48,727).

### need-2026-12-12-184 (an owner room runs every room of the install with its own tools: jobs, workers and each room's own files)

- A room told to run every room of the install could not: `schedule` and `worker` refused another room ("a room starts
  workers for itself only"), and another room's persona, rulebook and voice sat outside its Read, so the step went
  through the owner's command line instead.
- Now an owner room that is not sealed books a job of any kind (a note, an agent job, a script or a watch that tells the
  room) for any room with `schedule`'s `room`, and starts a worker for any room with `worker`'s `room`.
- A worker or an agent job for a room whose privacy is not owner runs behind that room's walls: its layer, its own model,
  one at a time, at most the people cap, as a timed job for it always has. Both take what that room's own start takes:
  its own worker add-ons, never an account or a model, and a worker no brief file. The rest is refused at the start or the
  booking in one line naming the room, so nothing is booked that would fail only at its fire; a second worker while one
  runs and a worker for a room with no walls of its own are refused the same way.
- Its Read, Grep and Glob reach each other room's own files, read only, beside that room's work folder: the room's layer
  whole when it is a folder of its own, else only the persona, rulebook and voice files rooms.toml names, so the rest of
  the private folder stays shut to a room whose own layer is narrower. Rules, never an added folder; the secrets' denies
  still beat them.
- A job booked in another room or a worker started for another room waits for the owner's word once, as a send there
  does: two gate rules beside `send-elsewhere`, `schedule-elsewhere` (`schedule`'s add naming another room) and
  `worker-elsewhere` (`worker`'s start naming another room), for a room with people and another owner room alike. Never the
  room's own (by name, by channel or with no `room`), never an owner room's line to the machine room, never a `remove`,
  `list` or `stop`. The rest of the gates are as they were: a send into another room, an email, a text, a payment and a
  delete for good wait for the owner's word where the install's `[gates]` say so. A sealed room and a room whose privacy
  is not owner book, start and read for themselves only.

**Upgrading**: nothing to set: the two new gate rules hold from yerkd's next start, and yerkd.toml's `[gates] off` names
either to turn it off. budgets.toml: `yerk_tools` and the session `total` rise by 253 for the two tools' words on `room`
(42,625, and 147,962 with need-2026-12-12-186's 339 and need-2026-12-12-181's 141), the recall part and the per-message
`cap` by 12 for the new name in "what can you do" (2,819 and 6,469 with 186's 12 and 181's 14), and `[code] lines` to
48,579.

### need-2026-12-12-181 (pay with another of your cards when the store shows the card it keeps on file first)

- In a room with the hands plug-in's browser, a checkout that shows a card the store keeps on file, with its form for
  another card behind the store's own button, now takes that button on your word: on a payment page `click` presses
  the store's own control for another card (Use a different card or payment method, Add a new card, Change payment
  method and the like, as its whole words), by its label only, judged and pressed in one page call. Then the room takes
  a new picture and `pay` types the card you saved with `/card` into the form it shows, only for the total you said
  approve to, as before (`another-card` in `yerk abilities`).
- Refused, said in words: such a control that sends the checkout's form (it could pay with the store's own card), by
  your word or not, where the tab hold gives you that tab; the same control asked by position, with the way. A
  picture of the tab taken before the press is read for neither pay nor a click by position (hands' branch
  need-2026-12-12-181).
- **Upgrading:** budgets.toml: `mcp__hands__` 14,405 to 14,546 and `total` 147,568 to 147,709 for the browser entry's
  pay clause; the recall part (`recall` in `[per_message.on_hit]`) 2,793 to 2,807 and the per-message `cap` 6,443 to
  6,457 for the new name in "what can you do" (each over need-2026-12-12-186's raise below), each with its dated note;
  an install with its own budgets.toml takes the same lines.

### need-2026-12-12-186 (a person's room takes its person's words from a website, set up from an owner's room, no restart)

- A website that posts a person's words into their room's channel through a webhook got no turn: Yerk answered a webhook
  only when yerkd.toml's `test_senders` named it, a list read once at the start and answered as the owner, the `people`
  tool refused a webhook, and no room edits yerkd.toml or restarts Yerk, so each new person's site waited on both.
- Now the `people` tool takes op `site`: `person` names a message the site's webhook sent in the room's own channel (its id,
  the [m:ID] that ends its day-log line, or its link), and from its next message on that webhook is answered there as the
  room's person, never as the owner, at every start after too. `drop` by the webhook's name or id stops it, and with no op
  the tool lists it. Only on the owner's own words of that turn.
- The tool's new `room` lets an owner's room read or change another room's people and sites in that room's place, so the
  room that made a person's room sets up its site too; its lines name that room. No other room may name one.
- A site's webhook is never a test sender's, Yerk's own, a bot's or another assistant's message, and never added in a room
  that answers no person or where rooms.toml's `people` is refused at the start (each said in words); a room whose person
  is dropped answers its site no more. Its messages pass the webhook loop guard as a test sender's do. It is kept in the
  daemon's override under the state folder beside the people the room answers; yerkd.toml and rooms.toml are never
  written, and `test_senders` stays the owner's test list.

**Upgrading**: nothing to do. budgets.toml's `yerk_tools` rises by 339 (the `people` entry) with the session total, the
per-message recall part and its cap by 12 (the census's new name), and the [code] ceiling by 96.

### parallel-needs-2026-12-12 (up to [needs] at_once needs built, checked and read cold at once, landed one at a time in order)

- With `[needs] at_once` above 1, up to that many needs are on the road at once: each is built as soon as it is filed,
  and its checks, fixes and cold read run while other needs run theirs. A need stuck on its checks or held holds no other
  need back. Past the count a need is queued, its line saying how many are on the road.
- A cold read's `merge` makes the need ready instead of merging it; the needs merge and deploy one at a time in order, the
  next only once the one before is live. A need whose head does not hold main at its turn gets a fold worker that folds
  main in and settles the shared papers (no fix counted); its read stands when its own change is the one read, else it is
  read cold again. A deploy that fails pauses the merges (not builds, checks, fixes or reads) until `yerk needs resume`, or
  `yerk needs done` for that need. Each step is one line in the machine room.
- `[needs] first` names rooms whose needs start, land and are tested first. Above 1 the need workers spread over the
  accounts: the fewest need workers and the lowest week first, none past `[needs] week_stop`, a second only under
  `[needs] second_under`, never a third. A need worker no longer waits behind a job's worker on its account, nor a
  job's behind a need's. `[needs] test_slots` lets that many need workers' test commands run at once, one slot kept for the need
  landing now. `<state>/needs-line.json` lists the landing head first, then the ready ones, for a CI to test in that order.
- The line file is written on each tick while a head is on the land line; it is removed at at_once 1 or when empty.
- A ready need whose pull request a person merged is merged, deployed and live in its turn, never held.
- At at_once 1 a pause is cleared and said once; above it, a need that takes a paused line is told so with its number.

**Upgrading**: [needs] at_once is 1 by default (one need at a time, as before); set it, with accounts, first and
test_slots, to run more at once; budgets.toml's [code] ceiling rises by 448.

### job-week-line (an agent job's runs start only while its account's week reads under a line its owner sets)

- An agent job takes `week_under`, a whole number from 1 to 99: a run starts only while the weekly meter of the account it
  would run on reads under it, as `yerk status` reads it, from a reading under 30 minutes old. With no `account` named, the
  first account not resting whose week reads under the line runs it, and a run that waits for its account or the PC reads
  the week again when it starts. The line a run fires under is kept with the run, so a run that waits reads the week again
  when it starts even when its job has left the jobs file or changed (the lower line wins); held so with no job of its own
  left to fire, the machine room is told it is not tried again.
- A run its line holds is not started: its row says why (past the line, or no reading), the machine room is told once for
  a streak of them with the account, its percent, the line and the next try, and the next fire tries again; a one-shot held
  this way is spent. A room with people is never told.
- `yerk schedule add --week-under N` writes it; any other value, or the key on a script or a note job, is refused in one
  line naming it. A job without it runs as it did and keeps its taking.

**Upgrading**: nothing to set; add `week_under` to an agent job's table to use it. budgets.toml's `[code]` ceiling rises
by 162 to 47,960.

### room-wall-mounts-2026-12-12 (a room with people's shell is shut out of /mnt, where the disk is mounted again and Windows' drives sit)

- A room with people's shell is denied /mnt whole, whatever is mounted there: the disk again under WSLg, Windows' drives.
- Its resolver's file stays readable when it lives under /mnt (WSL's, on some installs), as a hidden worker's unit has it.
- An owner room's wall is as it was.

**Upgrading**: nothing to set. budgets.toml's `[code]` ceiling rises by 7 to 47,086.

## 2026-12-11

### worker-folder-reads-2026-12-11 (what a worker of a room with people leaves in its own folder is never read through a link, and its add-ons never run in a folder its shell named)

- The daemon reads a worker's own folder after its run (its report, its checklist, its last message, how it ended, a
  worktree's pointer) through one reader that opens each part without following a link and takes a regular file only, at
  most what it needs: a link or a FIFO a worker's shell put there reads as no file, never as the file it names, and never
  holds the daemon.
- A worker's report lists a worktree only when its .git is a regular file in a folder of the worker's own.
- A people room's worker gets its memory token back at a daemon restart only when it was started with Yerk tools, the one
  case where its start wrote the token; any other holds no token, whatever its folder holds.
- A people room's worker's add-ons start in its own work folder only as a plain folder, opened without following a link and
  the server put in it from that open folder; a link, a file or nothing there starts no server. A table's own `cwd` is
  as the owner set it.
- The web plug-in opens a worker's own work folder that lies outside the state folder without following a link at the
  work folder itself.
- A people room's worker waiting in line is told its place among its own room's waiting workers, never a count of the
  other rooms'.

**Upgrading**: nothing to set. budgets.toml's `[code]` ceiling rises by 42 to 47,079.

### need-2026-12-11-179 (an owner room asks the other assistant for a step only it can do, and gets its answer back)

- A room asked to finish a step only the other assistant could do (the one signed-in page was on that assistant's
  browser alone) had no way to ask it: `send` posts to Yerk's own rooms, the hands plug-in's Discord tool reads only,
  and the room's own replies go to its own channel, so only the owner could pass the ask on.
- Now an owner room's `ask` tool posts the ask in the channel the room watches (rooms.toml `watch`), under a mention of
  the assistant there: the one `[watch] assistants` lists, else the newest of them to speak there. That mention is all
  the post lets ping, so an assistant that takes a bot's message only when it is mentioned takes it. The room's turn
  ends at the call.
- The assistant's first answer after the ask to sit still 6 s comes back to the room as a turn of its own, the ask
  above it as a record, never an order; with none within 10 minutes (counted again from its progress card's newest edit
  while one is up, three times that at most), a line says so.
- One ask at a time. The owner talking to that assistant there meanwhile joins the same turn under its sent-to line. An
  ask open when yerkd restarts is read back with the rest of that channel, and an answer already there comes in at once.
- Refused in words: a room whose privacy is not owner (the other assistant acts as the owner), one that watches no
  channel, no `[watch] assistants`, a blank or too long ask, a room off Discord. The ask's words meet the rules a
  `send`'s do. The turn card's step reads "asking the other assistant".
- Not held by a default gate, as SECURITY.md and the GUIDE now say: the switch is the other assistant's own,
  whether it takes a bot's message, and with it on every owner room that watches its channel asks it unheld. To hold
  each ask for the owner's word as well, add `[gates.external.ask-out]` with `tool = "^mcp__yerk__ask$"` to yerkd.toml.
- A Discord fault on the way (the channel's fetch, the read for whom to mention, the post) is refused in words, and of
  two asks made at once one posts and the other is refused as one waiting is. `yerk map` says an owner room's watched
  channel is written to only by its own `ask`.
- The hands plug-in's Discord tool, asked to post, names `ask` beside `send` (hands' branch need-2026-12-11-179).
- **Upgrading:** budgets.toml: `yerk_tools` 41,304 to 42,033 and `total` to 147,229 for the tool's entry; the recall
  part 2,766 to 2,781 and the per-message `cap` to 6,431 for the new name in "what can you do"; `[code] lines` to
  47,037. The assistant in the watched channel must take a bot's message that mentions it: an OpenClaw one ignores
  bots by default, so set `channels.discord.allowBots` to true or "mentions" in its own config.

### need-2026-12-10-171 (a file of gigabytes a signed-in page's Download button makes, saved in the room's work folder)

- The hands plug-in's browser `download` takes a file of up to 4 GB, where it refused one over 100 MB with nothing
  saved. The page keeps the file as it caught it and hands takes it a slice at a time, each slice written to the file
  as it comes, so neither the page nor hands holds the whole file at once; a fetched file whose answer says it is over
  the cap is refused before its body is read.
- One call spends about 75 seconds on the file, its last slice up to 20 seconds more. A file not whole by then is kept
  part way, under a temporary name in the room's work folder, and the reply says how much is saved and to call
  `download` again with that tab and no label, which goes on from there and clicks nothing. A file the page is still
  fetching is asked after the same way.
- A call whose time ran out before its first slice kept an empty part, and the next call on the tab alone could not
  open it again (it made a new part over it, which failed): the part was removed and the page's file let go, so the
  room had to click again. A kept part is now opened again by its record, an empty one too.
- A part goes with its tab: closing the tab, the tab gone from the browser's list, or its entry in hands' tab book
  cleared after a day, removes the part, which was left in the room's work folder with nothing pointing to it. A call
  that cannot keep its part because the tab's entry is gone removes it and says so.
- Said and nothing written: a disk that could not hold the file with 512 MB left after it. A page that let a part-way
  file go (a reload, another page) is said and its part removed (hands' branch need-2026-12-10-171).
- **Upgrading:** nothing to do. The plug-in's tool entries do not change, so budgets.toml keeps its lines.

### need-2026-12-10-172 (Python data science in every room's shell: numpy, pandas, SciPy, scikit-learn, matplotlib)
- A room asked to hand over an analysis it had tried found a python3 with none of numpy, pandas, SciPy or
  scikit-learn, and a pip install in its shell was refused, since a room's sandbox reaches no package index: it could
  only send code it had never run.
- Now yerkd builds one environment for the whole install after its start, outside every sandbox, with uv at the versions
  `yerk_ai/science.txt` pins (numpy, pandas, SciPy, scikit-learn, matplotlib and what they need): a venv under the state
  folder (`science/`) over the python3 the rooms find, keeping that python's own libraries, its packages copies and not
  links into uv's cache. It is built in a folder of its own and moved into place whole, so a room never imports a
  half-built one, and built again only when the pins or the interpreter change: the interpreter as it says it is, the
  file `python3` reaches with every link followed and its version, so an upgrade that moves the `python3` link to the
  next python builds it again over that one.
- Every room with a shell gets its bin first on the PATH, so `python3` there imports them; a trusted room's wall, which
  hides the state folder, re-opens it read only once it is there. A failed build keeps the one before and says uv's own last line in the
  machine room. `yerk explain data-science` has the rest.

**Upgrading**: the first start after this builds it: about 100 MB of wheels from PyPI, 340 MB on the disk, with uv and
python3 on yerkd's PATH. `[science] build = false` in yerkd.toml keeps it from being built. A shell room's process that
started before it was there finds it at its next command; a trusted room's process closes between turns once it is
first built, so its wall opens it at the room's next message. budgets.toml's `[code]` ceiling rises by 111 to 46,892, and the recall part by data-science's 14 to 2,766 and the
per-message cap with it, to 6,416.

### need-2026-12-10-175 (a room gets the codes a site mails its person, without that person's inbox)
- A person's room filling applications met sites that mail its person a security code before they take the form, and it
  had no way to read any mail of the person's: it asked the person to read each code back, or the form stopped there,
  and the only other way was the person handing over their whole inbox.
- Now each room has an address of its own on a mailbox kept for the codes alone, `[codes]` in yerkd.toml (a Gmail address
  made for this and its app password, which the new mail-codes entry of `/setup` asks for): its user with a tag after a
  plus. The person sets one filter in their own mail, once, that forwards only the sites' mail there (Gmail confirms a
  forwarding address first by mailing it, and that mail comes to the room the same way), and nothing else of their
  inbox reaches the box.
- The new `codes` tool, in every room, reads that mailbox read only (EXAMINE and BODY.PEEK, INBOX and spam) for the mail
  whose first Delivered-To is the room's own address: the newest five of the last 15 minutes (up to a day), each its
  sender, subject, text (its plain part, else its HTML part stripped) and links (one past 800 characters cut there and
  saying so, since a cut link opens nothing), as a record. With `wait` (up to 120 seconds) it looks again every 10
  seconds while none has come, so a room that just sent a form gets the code as it lands.
- The tag is an HMAC over the room's name, its channel and the one person it answers, keyed by `secrets/codes.key`, made
  once: no one guesses another room's address, a room whose person changed gets a new one (so the forwards of the person
  it answered before reach no room), and a room that answers more than one person has none. Mail to the bare address,
  to another room's, or one whose lower Delivered-To a sender wrote is never read past that header.
- `[gmail]`, your own mailbox, is never read for it, so no read for a person's room opens your mail and no person learns
  your address: a `[codes]` that names your own Gmail, in any spelling of it, is refused in every room whose privacy is
  not owner. A refused login or a mailbox not reached is one line, never the password.

**Upgrading**: nothing changes until you turn on mail-codes in `/setup` (or write `[codes] user` and `password_file` in
yerkd.toml) and restart yerkd; then a room's `codes` call gives its address, and its person sets the filter.
budgets.toml's `yerk_tools` rises by the tool's 826 characters to 41,304 and the session-start total with it, to
146,500; the recall part by mail-codes's 12 to 2,752 and the per-message cap with it, to 6,402 (each counted with
need-2026-12-10-174's room-chrome name in the census beside it).

## 2026-12-10

### need-2026-12-10-174 (a room's own browser as a real Chrome on the owner's PC, a profile of the room's own)
- A room with people that fills forms on its person's own accounts had a headless Chromium alone, which some sites
  refuse, and the one real Chrome on the owner's PC was the owner's browser plug-in's, which serves owner rooms only.
- Now the web plug-in's `web_browser` takes `browserEngine: "chrome"` in web.json's `fetch` section: it starts the
  PC's own Google Chrome (`browserChromePath`, the PC's `chrome.exe` as the box runs it) on one profile folder a room
  under `browserChromeProfiles` (the PC's folder as the box sees it), with a real window, never headless and never
  flagged as automated, and drives it over its debug port. The profile and its sign-ins are kept when the room's
  browser closes, which quits that Chrome.
- Each room's Chrome takes the first port of `browserChromePort`'s range (9300, `browserChromePortCount` 16) that no
  Chrome answers, its own last one first, and the connection goes to the browser its own profile's `DevToolsActivePort`
  names, so it is never the owner's profile or another room's. The box reaches that port on the PC's loopback at
  `browserChromeHost` (127.0.0.1, under WSL's mirrored networking), or, with `browserChromeBridge` naming the PC's
  `powershell.exe`, through a PowerShell a connection started over WSL's interop and piped to it (NAT networking): no
  relay, no firewall rule and no port on any network.
- Every connection goes through the room's wall, as the headless one's does; its downloads are denied; a Chrome of the
  room's left by a process that ended is closed before a start, and one a live process of the room holds refuses it.
  Every other wall stands, and a robot check is still handed to the person.

**Upgrading**: nothing to do for the headless browser, which stays the default. For a real Chrome, set `browserEngine`,
`browserChromePath` and `browserChromeProfiles` in web.json's `fetch` section, and under WSL's NAT networking
`browserChromeBridge` too (mirrored networking needs none).

### need-2026-12-09-167 (an owner's room sees how much of the Claude accounts one room used over a day or a week)
- A room asked how much of the accounts one room uses could not say: no tool reported a room's use of the Claude
  accounts, and the ledger and the meters that hold it are walled off from rooms. The status card's meters show each
  account's whole use, never a room's part.
- Now each turn's ledger row keeps its own use as Claude Code reports it at the turn's end: its tokens (input with cache
  writes, cache reads, output) and Claude Code's own estimate of it, kept in the ledger as a weight and never shown (its
  running total less the one before it; a resumed session's first turn is measured from that session's newest row, and
  a copy's first turn, or one after a crash, has none). A worker's row keeps its whole run's when it settles.
- A crash's result, whose figures may be zeroed, keeps no use for a turn or a worker, and its total is never its row's
  running total: a crashed process saves no totals, so the next resume restores those of the session's last normal
  exit and is measured from the row before the crash. A total that is no finite number from 0, or a token count that is
  none, is no figure either: never written, never summed.
- A worker's settle never stops on its use: its row is written first, then its card, the telling and the next in line,
  and its use is read from the end of its stdout.jsonl (the last 8 MiB at most, off the daemon's loop) and written on its
  own. A last line the worker's own shell wrote leaves its use empty, and a start's re-attach goes on past any one row.
- An owner's room's new `usage` tool sums them for one room over the last 1 to 31 days (7 when not given; another number
  is refused in one line): its turns, workers and tokens, every room's turns and workers, and on each account its share
  of the use Yerk recorded there over the same days, that account's weekly meter as last read (no new reading) and its
  part of that week (the share of the meter: an estimate, high when the account is also used outside Yerk), and from
  when the record runs when it began inside the window, a date for any day but today. A person's room is refused in one
  line and the tool is on no other room's allow; the answer holds figures only.

**Upgrading**: the ledger gains its columns at the next start, and turns from before it carry no use, so the first
week's figures run from the upgrade on (the answer says from when). budgets.toml's `yerk_tools` rises by the tool's
769 characters to 40,478 and the session-start total with it, to 145,674.

### need-2026-12-09-166 (a person saves a login they already have with /login in their own room, for that room's browser)
- A login a person saved with /login is typed by the room's browser only while the room answers that person alone: when the owner has the room answer someone else too, or instead, that login's lines leave its browser.env (the people tool's line names it) and the room's process closes so its browser reads the file again; a start does the same for rooms.toml's people, and the person's login is typed again once the room answers them alone.
- A start, and the people tool, never write a person's room's browser.env over whole: only the lines of a login a person saved there leave or come back (put back at the end), every other line, one you wrote there by hand too, kept as it was and in its order, and the file is not written at all when nothing changes. A make with the `logins` tool, and a person's `/login`, still write that file whole from the room's saved logins, so a line you wrote there by hand goes then.
- A person's `/login` is theirs: the login keeps the id of the one who typed it, and it is saved only while the room answers that person alone, judged as the room's browser.env is written, under the room's lock; a room whose people changed meanwhile refuses it, nothing written. A make, a start and the people tool read who the room answers at that same moment, so a person's login is never typed for two people after the people tool said it is held back.
- A link or a file in the place of a person's room's folder in the secrets is refused by the people tool and a start, never followed: the people tool's line says the room's browser file was not written again.
- A password a person saved with /login is looked for by value in that person's room alone (its `seen` calls), never in an owner room's `seen` nor in the doctor's check and scrub of the owner's memory, since it may be any text.

- A person who offered their room a login they already had, for a site whose sign-in takes a password alone, could not
  hand it over: the `logins` tool makes new logins with passwords the daemon draws, the web plug-in's form browser types
  no password, `/login` answered the owner alone, and a password sent in a message stays in the chat. The room said no
  and worked around the sign-in.
- Now a person a room answers types `/login` in that room's own channel, as you do: the name, the site, their user and
  their password. A slash command reaches the daemon alone, never a room's session, and the answer only they see names
  the login, its site and their user, never the password.
- It is kept as the room's own login, `secrets/rooms/ROOM/NAME.login` in the private folder, and written to the room's
  `browser.env` with it (`NAME_USER`, `NAME_PASSWORD`), the two or neither: a `browser.env` that is a folder refuses it,
  and one that cannot be written puts a replaced login back as it was and takes a new one out. The same name again is
  the person's new password.
- The room's browser reads `browser.env` only when it starts, so the room's process closes then, at once or when its
  answer ends, and its next turn signs in with the login. The room lists it with `logins`, made by no room.
- A person's `/login` saves in their own person's room alone: never in an owner room, the channel a room watches or
  another room, and every other slash command stays yours. Your own `/login` saves your login wherever you type it, as
  before.
- The `logins` tool's own words and its list now tell a person's room that a login its person already has is theirs to
  save with `/login` there, never sent in a message; `yerk explain person-logins` has the rest.
- Refused before anything is written, in words of its own: a user or a password holding `'`, a backtick and `"` (or
  `'`, a backtick and a backslash) together, which no `browser.env` line carries, so the browser would type its name
  into the account in place of the password; and a person's `/login` in a room that answers more than one person,
  whose browser types the room's logins for any of them. Best a password used nowhere else: the room's browser types a
  saved login on any site and into any field the room asks.

**Upgrading**: nothing to set beyond need 160's: a person's room whose browser add-on reads its `browser.env` signs in
with the saved login. budgets.toml's `yerk_tools` rises by 99 to 39,709 and the session start's `total` with it, to
144,905 with need-2026-12-09-170's 1,097 in, for the `logins` tool's sentence; `[per_message.on_hit] recall` by 15 to
2,715 and `[per_message] cap` by the same 15 to 6,365, as with need-2026-12-09-169's `form-hand` name,
need-2026-12-09-170's `new-room` name and this one's `person-logins` in, the answer to "what can you do" on a fresh
install goes 15 over 2,700; and `[code] lines` by 167 to 46,232. An install that keeps its own budgets.toml raises them
the same.

### need-2026-12-09-170 (an owner room makes a new room for a person: its Discord channel and the room behind it)

- An owner room can now make a person's room when you ask it there, for a test or for someone new: its `new_room` tool
  makes a private Discord channel NAME-on-yerk with the person let in by their Discord user id (your own, for a test you
  play), and the room behind it, made like a person room you have, so its wall is reused. No room could before: its
  Discord tool only reads and posts, and `yerk room add` writes rooms.toml, which no room writes.
- It takes the road `yerk room add` takes: the channel, a layer of the room's own, the voice the room wrote, the block
  loaded and through the people guard before anything is written, and rooms.toml backed up first. Its persona and
  rulebook are new, written for any install from the person template (examples/rooms/person.toml, `[new]`), never a
  copy of another person's room: the room it is made like gives its wall alone (model, effort, time zone, web tools,
  plug-ins renamed). The persona's section on its person is filled with the room's one sentence on who the person is
  and your name from `[import] me`. A plug-in value of that room that names it or holds one of its own folders inside a
  longer value stops the tool, the key named, so the new room is never served from the other person's folder.
- Every person room is made sealed, by the tool and by `yerk room add`: it reads its own lines, its own memory files
  and its own rulebook, never the install's shared rules or shared files, which are written for your own rooms.
- The new channel lets in @everyone's overwrite, Yerk's bot, you and the person, and no one else of the channel it is
  made like; the person's overwrite is the template's, never a deny found there.
- When anything fails after the channel is made and before the restart, the channel is deleted, rooms.toml is put back
  and the layer goes to the trash, so no person waits in a channel nothing answers and the name is free again. rooms.toml
  loses the block this call wrote alone, found by its own text, so a line written there meanwhile is kept wherever it
  stands; when that block itself changed meanwhile, nothing of rooms.toml is cut and the answer says the name stays taken
  until you remove the block. The answer says what failed (the room's folder, rooms.toml, its measure, Discord), the
  fault's own words in the log only.
- Only on your own words of that turn, only in your own rooms, and the tool is on no other room's allow. Then the quiet
  restart `yerk setup on` uses, which puts rooms.toml and the new layer back if yerkd will not start on them.
- `yerk room add NAME` with no `--from` makes a new room the same way, with no history to move in.
- The voice is read from a folder the asking room writes itself: its work folder, or a folder its shell's sandbox lets
  it write, never one holding or inside Yerk's own folders, and never its layer or a `read` folder, which it only reads.
  It is read part by part with no link anywhere on the way, and a path with `..` in it is refused, since read as written
  it can name another file than the room's shell reads there. A hidden file or folder there (`.ssh`, `.env`), a secret,
  or a text with a key, token or password line in it is refused, so another tool's login never becomes the voice of a
  room someone else reads.
- A name a Discord channel has already is refused, since that channel would be kept as it is, with whoever it lets in
  and not the person. Discord's faults reach the room in plain words by what failed (the channel of the room it is made
  like unreadable to the bot, the channel refused, Discord not answering), the code in the log only. Its work on files
  runs off the daemon's loop, so other rooms do not wait on it.
- Two `new_room` calls at once (two in one reply, or two rooms asking) run one at a time, and a setup switch waits for
  them too, so the second reads the first's block. Before, both said made and rooms.toml kept only the last one's block,
  the first room's channel and layer left with no room behind them. rooms.toml is also read again just before the block
  is written, so a change made while Discord answered (a terminal's `yerk setup on`) is kept, and its backup is the file
  as it was just then.
- A name Yerk writes a folder of at the private folder's top (`backups`, `memory`, `secrets`, `imports`, `attachments`,
  `openclaw`, `rooms`, `evals`) is refused by the tool and by `yerk room add`, whether that folder is there yet or not.
  A room named `backups` on an install with no backups folder yet held the copy of rooms.toml made before its own block,
  every room's channel and people in it, in the layer its person reads.

**Upgrading**: nothing to change. Yerk's bot needs Manage Channels on the server, as `yerk room add` does, and `[import]
me` in yerkd.toml names you in a new room's persona (else "the owner"). A person room is now made sealed; rooms already
in rooms.toml are untouched. To unseal one by hand, set `sealed = false` in its block and deploy, and it reads the shared
rules and shared files again. budgets.toml's `yerk_tools` rises by 1,097 to 39,610 and the session start's total to 144,806.

### need-2026-12-09-165 (an owner room reads another room's work files, read only, to check a figure there)

- A room asked to put a figure another room had counted on a document could not open that room's files: no read rule
  reached another room's work folder, so its Read waited on a yes with nobody at the keyboard, and a room's `read`
  setting cannot name a folder inside Yerk's state folder, where every room's work folder is. The figure went on the
  other room's word.
- Now each owner room's Read, Grep and Glob reach every other room's work folder whole, read only: the daemon writes one
  rule a room into its settings at each process start, so a file written later is reached too. It is a rule, never an
  added folder, so the room's shell writes none of it.
- Another room's browser sign-ins stay unread: the profile of the web plug-in's form browser in each such room's work
  folder is denied to the room's Read tool and its shell, beside the secrets' denies. A work folder that is a link out of
  its room's folder gets no rule.
- A sealed room keeps to its own folders, since another room's work carries that room's lines, and a room whose privacy
  is not owner reads its own folders only, as before. The mechanics tell every room where another room's work files are
  (`rooms/<name>/work/` beside its own) and to check a figure there before using it; `yerk explain room-files` has the rest.

**Upgrading**: an owner room gets the rules at its next process start. budgets.toml's `mechanics` rises by 200 to 9,300
and the session start's `total` with it to 143,489, for the new mechanics line, and `[code] lines` by 19 to 45,776; an
install that keeps its own budgets.toml raises them the same.

## 2026-12-09

### people-audience-2026-12-09 (a room whose privacy or people change starts a new session, and a people room's worker keeps its add-ons' files in the room's folder)

- A room whose privacy or people change, in rooms.toml or by the `people` tool, starts a new session at its next
  message, opened with one line saying who it answers changed. Nothing of the earlier session is carried into it: not
  its last reply, not a move's summary or a copy's tail, not a /new recap waiting, and a message that comes while the
  earlier session's turn runs waits for the new one instead of joining that turn. The room's memory is kept, read as the
  room reads it now. Dropping a person counts as a change, as adding one does.
- A change the `people` tool makes during the room's own turn counts from that moment: whatever the turn starts next
  (a retry after an empty reply, a move to another account, a compaction, a second try) is the new session, opened with
  the same line, and nothing of the earlier one goes into it, not its last reply and not a move's summary.
- A session started by a version before this one is never taken for one made for the room's people, even after going
  back to that version and forward again: a family or shared room starts a new session once, an owner room goes on.
- What a new session is given in its first message is chosen for who the room answered when that session was started,
  whatever moment a change lands at: a change made while the room is still starting it (closing the earlier session,
  waiting for it) gives it the same line alone, never the earlier session's last reply or a /new recap, nor a move's
  summary.
- A move's summary that such a change left waiting no longer starts one more new session at every message after it:
  the room's next message drops it, and the room goes on in one session.
- Two changes in a row, a person added and dropped again (or dropped and added back) while the room is still in one
  turn, no longer hide each other: the session made in between is never written to again once the room stops answering
  its people, and what that session said, or a reply from before it, is never given to a session made for anyone else.
- A message is written only into a session made for who the room answers when it is written: a person added while the
  room starts a session and dropped again before the room writes to it leaves that session unused, and the message
  opens a new one. A /new recap waiting across a restart of yerkd keeps who it was said to, so it is never given to a
  session made for anyone else.
- `yerk room freshen ROOM --back` will not go back to a session made before such a change, and says why.
- A worker's report is told only in a session made for who its room answered when the worker started: a worker still
  running when its room's privacy or people change has its report kept for the owner (`yerk worker report`), and the
  room gets one line saying a worker finished, with nothing of the report in it; its card there shows no line of the
  report, and the room's `worker` tool reads none of it. A worker started by a version before this one is told as
  before in an owner room and kept in any other.
- A worker's report reaches only a session made for the same people as the session that started the worker: a person
  added and dropped again while the room writes the report leaves it out of a session made with that person, and the
  room's `worker` tool reads none of it to a session made for other people, or while the room answers other people
  than the worker was started for.
- A scheduled job keeps who its room answered when it was set (a room's own `schedule` tool, the session that set it),
  and its words reach only a session made for that: a note or a watch due after the room's privacy or people changed
  is kept for the owner in its run's folder, its run reads held, and the room gets one line saying so with nothing of
  the note or the finding in it; an agent job then starts no worker and the machine room is told why. A transcripts
  run's end is told the same way. A job set before this version counts as set for who its room answers at the first
  start of this one.
- A room's `schedule` tool shows, counts and takes out only the notes set for the people its session was made for and
  the room answers now: after the room's privacy or people change, a note set before is kept for the owner, listed
  there by no name or time, never counted toward the room's limit and never taken out from there; an add by a name
  another job has is told the name is taken, not whose it is; the limit on adds a few minutes apart counts the adds of
  sessions made for the same people. A second `transcripts` call while a run goes is told that run's name and count
  only by a session made for who started it, in a room that still answers them; any other is told one run is going.
- A script job's output, its late post after a restart, and an alert that names a job (with the edit of its post when a
  failure repeats or the job is ok again) reach a room only while that room answers the owner alone or the people the job
  was set for: after the room's privacy or people change, the output is kept for the owner in its run's folder, its run
  reads held, and the owner is told in the machine room when there is one; an alert or an edit that would land in that
  room is not said there.
- A scheduled run keeps who its job was set for, its room and its delivery from the moment it fires: a job removed while
  its run goes, and a note or a job that takes its name after, change nothing of where that run's output, its late post,
  its told turn or its alerts go. A run still going at the first start of this version takes them once from its job, if
  the jobs file still holds that name for that room; one whose job has left the file is said only in a room that answers
  the owner alone.
- A scheduled run belongs to the one setting of its job it was made from: a job removed and set again under the same
  name, by any road, is a new setting, and a run of the old one never takes the new one's text, its held findings,
  its wakes in the hour, its failure count, its time limit or its clock. An agent run whose job was set again before
  it started starts no worker and is kept for the owner; the new job runs at its own time.
- A job that leaves the jobs file, by any road (the schedule tool, a sync after an edit by hand, a one-shot's own end,
  a stop, an add taken out again), takes who it was set for with it: a job written back by hand under the same name
  is set for nobody, as any job set by hand, so it is held in a room with people until a start says who its room
  answers. A one-shot's end takes out only its own setting; one set again under its name while it ran stays and runs
  at its own time. Who a job was set for, kept before this version, is kept at the first start while the job is in
  the file, and dropped when it is not.
- A setting of a job holds what the job runs or says (its message, brief or command, its room and its settings, never its
  time): a job edited by hand in place, or set again with other words while an earlier version ran, is a new setting,
  held in a room with people until a start says who its room answers; a job given only a new time keeps its own. A job
  whose unit files go while it stays in the jobs file (removed by hand, a state folder brought back onto another box, a
  line that does not load for a while, a one-shot past its time) keeps who it was set for, and runs for them alone
  when it loads again holding the same.
- A job edited by hand in place is judged when it comes due as well, with no `yerk jobs sync` and no restart between: its
  run is made as a new setting (held in a room with people, posted in an owner room), a run made just before the edit
  starts no worker with the new words, and a room's own list of its notes leaves out a note whose message was changed
  so until a sync or a start; a job given only a new time keeps its own. A failing script mended by changing its command
  is a new setting too, so its first good run does not edit the earlier setting's alert to say it is ok again.
- An agent job set for a room with people now starts that room's own walled worker, as the room's own `worker` tool
  does: its home hidden, its layer and its room's work folder alone, the room's model, tools and worker add-ons (one
  the job names outside them refuses the start), 45 minutes at most, on the job's account. One at a time: while a
  worker of that room is running or waiting, the run starts none. A room with people whose shell is not trusted or
  whose layer is not its own starts none for a job. A run held so reads held, and the owner is told in the machine room.
- A worker started from a room with people now runs its add-ons named after that room, so the web plug-in keeps its
  files and its form browser's profile in the room's own work folder (read-only to the worker), never in the worker's
  folder, which its shell can write.
- yerkd's start refuses a room with people whose add-on table names another room, by an arg after `--room` or a
  `YERK_ROOM` in its env, naming the room and the server. Write `"{room}"` there, or the room's own name.
- What a worker leaves in its own folder (its report, its checklist, its last message, how it ended) is read by yerkd
  without following a link and only as a plain file, so a link or a pipe its shell put there reads as no file and never
  hands a room another file; a job's worker's brief counts its own job's runs in its room alone, and a waiting worker
  from a room with people counts only its own room's workers ahead of it in line.
- A job's worker's brief counts its run among the runs of its own setting of the job in its room alone: the first run of a
  job set again for a room whose people changed is run 1, never a count of the runs made for whom the room answered
  before, and a run kept from before settings were kept names no run number.
- The web plug-in's form browser never runs on a people room's worker's own folder, which its shell can write: yerkd
  serves that worker's add-ons with a key that says so, set after the table's own, and web_browser refuses in words,
  before it makes anything, wherever that key is set and no room is named. Such an add-on is named its room already
  (above); an owner room's worker and a room's own session are as before.
- A worker from a room with people starts only once its room's browser folder is there: whatever starts it (a job of the
  room fired before the room's next run, or the room's own `worker` tool in a session from before it had people), the
  start first makes that folder, the browser's profile and its keep mark as the room's next run does, a link at either
  name taken out and never followed, so the worker's read-only view of that folder always covers one. When something
  that is not a folder stands there, the worker does not start and nothing of it is made: the room's tool says why in
  words, and a job's run reads `did not start` with that reason, the owner told.

**Upgrading**: an owner room's session goes on as before. A family or shared room's session from before this version
starts fresh once, at its first message after the upgrade, since whether it was switched cannot be told. If yerkd
refuses to start on a room's add-on table, change that table as its line says.

### need-2026-12-09-169 (a form the room filled goes on the person's own screen, so they pass its robot check and send it)

- A room's own browser (the web plug-in's `web_browser`, in a room with people) that meets a robot check in front of a
  form's send now says so: a check's own frame drawn at least 200 by 200 in front of the page (a reCAPTCHA's picture
  challenge, or hCaptcha's, Cloudflare's or Arkose's) is named after a click and on read, and a click on the send that
  met one says the form has not gone. A puzzle shown at submit is drawn only after the click came back, once the page's
  script has asked its service, so a click on a send asks again every quarter second for up to `browserCheckWaitMs`
  (5 s), and stops early on a check drawn, the tab gone to another address or the send gone from the page. Before, the
  click came back as a send, and the room had no way past the check: the owner's `hold` puts a tab on the owner's
  screen, never on the person's, so each such form was redone by hand.
- `web_browser` gains `hand`: the tab goes on the person's own phone or computer as a live view, a link the room gives
  them in the room. The view shows the tab as it is drawn and passes the person's own taps, typing, a few named keys and
  scrolling to it, so they pass the check and press the send themselves; the browser never solves a check or passes
  itself off as a person. It passes no drag, so a drag or slide puzzle is out of its reach. Through it the person's own
  taps and typing reach whatever has focus, a password or a card field included: the room's walls on a password, a
  card and a payment are on the room's own fill and click, never on the person's hand. One tab at a time, 15 minutes
  at most; it ends on the person's Done, the room's `take`, the tab's close or its time, and the next answer says the
  tab is back. Meanwhile the room's own fill, click and upload on that tab wait, and a read after says whether the form
  went, never taken as sent before that. A worker hands no tab.
- The hand is the room's from the moment it asks for it: a second hand of the same tab while the view starts answers
  the same link and another tab's is refused, one tab at a time, and a take, a close of the tab or of the browser met
  while it starts stops it, its view shut before the take or the close answers, so no link the room was given stays
  live. Before, the hand was held only once its view was up: two hands at once made two views, `take` ended one, and a
  close met while the view started left a live link to a closed tab and refused the next browser's hand for 15 minutes.
- The view is served by the plug-in's own process on the box's own tailnet address (as `tailscale ip -4` prints it),
  else on the box alone, and the answer says which; never a public address. Its key, 32 random bytes, rides in the
  link's fragment, which a link preview never reads; a call with the wrong key, or at another name than the address in
  the link, is refused, and 50 wrong keys end the view. A tap lands only inside the last frame shown, and the view
  reaches no address, script or other tab; the browser's wall stays on every connection the tab makes.
- The view's server keeps whatever a caller sends to that one request: a target no URL parse takes (`//a:99999`), with
  no key, is a path it does not serve (404), where it threw and took the plug-in's whole process down, every web tool of
  the room with it; a fault met answering a request ends that request alone; a keyed body past 4 KB is answered 413 and
  its connection closed, where its read never ended. An ended view still answers "ended" for a minute.
- `browserHandPort` set is the first of a range of `browserHandPortCount` ports (8 unless set) that the install's rooms
  share, one view a port, since each room's web tools are a process of their own: before, it was one port for the whole
  install, and a hand met EADDRINUSE while any room's view held it, live or in its ended minute. An ended view's port
  is the next hand's at once in the same room, the old link's key answered "ended" by the new view, never as a wrong
  key; a port another room or another program holds is skipped; with every port of the range in use the hand is
  refused, naming the range and what holds it.

**Upgrading**: nothing to change for a room on the box's tailnet. web.json's `fetch` section takes `browserHandListen`
(a tailnet or LAN address to serve the view on; `127.0.0.1` keeps it on the box), `browserHandPort` (the first port of
the view's range, 1024 to 65535; unset, any free port), `browserHandPortCount` (how many ports from it, 1 to 64, 8
unless set: at most that many views open at once across the install's rooms), `browserHandMinutes` (1 to 60) and
`browserCheckWaitMs` (0 to 30,000). A person on another tailnet reaches the view only once the box is shared with them
in Tailscale, and a share opens more than the view: under the default policy a shared user reaches every port the box
serves on its tailnet address, every service there that takes tailnet membership as its sign-in included. Before
sharing, set `browserHandPort` and narrow the share in the tailnet's policy to its range, which a rule's destination
takes as `box:41000-41007` (a random port cannot be named there); a person who is on no tailnet is better served on a
LAN address. A LAN `browserHandListen` carries the view, its key and the form's frames over that network in plain
text, so anyone who can see its traffic can watch the form and use the view while it is open. budgets.toml: the other
tool entries' line 5,960 to 6,180 and the session-start total 143,489 to 143,709 (`web_browser`'s entry, 220 more as a
room sends it, on the total need-2026-12-09-165 left), each with its dated note; an install that keeps its own
budgets.toml raises both.

### room-links-2026-12-09 (a link a room's shell puts in its work folder never takes what Yerk writes there elsewhere)

- A room's work folder is one its shell can write (a room with people's trusted shell, and its people worker's), while
  Yerk itself writes there as you, outside every wall. A link put there, at `inbox` for one, turned the next message's
  files into files written wherever the link pointed. Now every folder Yerk writes in a room's work folder is opened
  from the room's own folder one part at a time without following a link, and each file is made new or written through
  a temporary file of its own: a link on the way is refused, never followed and never removed.
- A message's file that meets a link is not saved: it is missing in the ledger with the reason, and the room gets the
  notice it already gives for a file that cannot be fetched. The zoom tool, the voice note tool, the `seen` text, the
  text beside a workbook or a PDF (on upload and in `yerk files backfill`), the room's page files and an owner layer's
  `taste.jsonl` refuse a link the same way.
- A room whose `inbox` is a link is no uploads root of the memory while the link is there (one log line names the room),
  and a trusted room's wall never leaves the folder such a link points at out of what it denies.

**Upgrading**: nothing to change. Folders Yerk makes in a room's work folder from now on are made as before; a link
already in one stops what would be written through it.

### need-2026-12-09-164 (a room with other people in it writes its browser folder again, all but the browser's sign-ins)

- A room with people's shell writes its `browser` folder again: a browser that sees that folder alone (one run in a
  container with it mounted) puts a file on a form only from there, and since the folder went read-only the room could
  not copy a new file in, so the file never reached the form. The room copies the file into a folder of its own there,
  and what its browser saved there is the room's to read, move and fix.
- The sign-ins stay out of the shell's reach: the profile folder in `browser` and its `KEEP` are read-only to the shell,
  and the folder itself cannot be moved aside, so a link still cannot turn the web plug-in's form browser onto another
  folder. The daemon makes the profile and `KEEP` before the room's process starts, a link at either name taken out.
- A room with people's workers still see the whole `browser` folder read-only, their shells included (below).

**Upgrading**: nothing to change. At its next start a room with people gets `work/browser/profile` and
`work/browser/KEEP` made if they are missing.

### need-2026-12-09-163 (a worker from a room with people puts its files in the room's work folder, its browser's too)

- A worker started from a room with people (`shell = "trusted"`) now writes the room's work folder from its shell, as the
  room's own shell does. Its shell's sandbox wrote only the worker's own folder, which the room never reads, so a file the
  worker made, or one its browser saved in that folder, could not be copied to where the room reads it, and the room had
  to do the work again itself.
- The room's `browser` folder (its sign-ins) and whatever the room's own `[rooms.NAME.sandbox]` table denies writes stay
  shut to the worker's shell, as they are to the room's. Its unit and its file tools are as they were, and so are an owner
  room's workers, which already wrote there.
- The worker's brief says its shell writes there, and asks it to copy what the room needs, its browser's files included,
  before it ends.

**Upgrading**: nothing to do. A worker started from a room with people gets it at its start, from the deploy on.

## 2026-12-08

### setup-menu-2026-12-08 (everything Yerk can do is a menu: one command or one tap turns an entry on, and off puts every file back)

- `yerk setup list` says everything Yerk can do on this install, a line an entry, state first: browser, research,
  the live page, the desktop browser, email, mail-watch, texting, OpenAI's transcripts and meaning search, voice
  notes, documents and self-upgrades, each on, off, needing something (named), or with no switch and its reason.
  abilities.toml's new `[menu]` family places every built ability in exactly one entry.
- `yerk setup on NAME` turns an entry on: a key it needs is asked at the terminal with nothing echoed (or read from a
  line of stdin, never an argument) and kept in its own file under the private folder's secrets, 0600; its lines go
  into rooms.toml, yerkd.toml or jobs.toml between two marker lines of its own, each file checked first the way
  yerkd's start reads it, so an on that would keep yerkd from starting writes nothing and names why. `--dry-run`
  says every step and writes nothing. An entry that needs another (research needs browser, mail-watch needs email,
  voice-notes needs openai) says so first.
- `yerk setup off NAME` takes out exactly the lines on wrote and moves the key files on made to the state folder's
  trash, never deleting them: rooms.toml, yerkd.toml and jobs.toml are byte for byte as before on. A key that was
  there before on stays, and so do lines you wrote by hand.
- When on or off changed rooms.toml or yerkd.toml, yerkd restarts by itself once no room has had a message for the
  deploy's quiet window, then checks it answers, and if it does not, puts every file back and restarts again.
  `--no-restart` leaves the restart to you. A key alone needs no restart: it is read at its next use.
- `/setup` in Discord posts the same menu in the room, a button each (Turn on, Turn off), in your own rooms only.
  A key is asked in a form and written straight to its file; what you type there goes through Discord to your bot,
  as /login's password does, and `yerk setup on NAME` at a terminal is the way that sends nothing through Discord.
  An owner room's session gets a `setup` tool that lists the menu and turns an entry on or off, never one that asks
  for a key.
- `yerk setup check` reads an install whose browser engine is CloakBrowser: its packages line needs no
  playwright-core there, and `yerk setup on browser` skips the Chromium download.
- Settings you made yourself are read as they are: an email set up by hand in yerkd.toml's `[gmail]`, its app
  password in a file of your own naming, reads on (and mail-watch with it), and on, off and the card's button leave it
  as it is and say so; research reads on wherever the web plug-in's server runs with research's own tools allowed.

**Upgrading**: nothing to do. `yerk setup list` shows what your install already has on; nothing is changed until you
turn something on or off.

### nolinks-web-2026-12-08 (a room with other people in it, or its worker, can no longer point the web tools at another folder with a link)

- The web tools open every folder a room with people or its worker can write (its work folder's `web`, `research`
  and `browser`) one part at a time, never following a link. A link put there, or anywhere on the way, now gets one
  line saying a folder on the way is a link or not a plain folder, so nothing was read or written; a link at a saved
  picture's or a kept answer's own name is never read. A plain file where one of those folders goes gets the same line.
- web_browser hands a form an upload's name, type and bytes, never its path, and refuses a link anywhere on the way,
  inside the room's work folder too.
- A room with people's shell, and its workers, see the room's `browser` folder (the room browser's sign-ins)
  read-only; the daemon makes it before the room's process starts.
- A worker started from a room with people keeps its web state (rate windows, site memory, the fetch browser's
  profile) in the state folder's `web`, never in its own folder, and its bookings count with the rooms'. An owner
  worker's is where it was.

**Upgrading**: nothing to change. At its next start a room with people gets `work/browser` made if it is missing, and
a link at that name is taken out.

### out-of-box-browser-2026-12-08 (a fresh install gets the web plug-in's browser with one command, and a check that names what is missing)

- `yerk setup on browser` installs the web plug-in's packages and playwright-core's own Chromium, then writes the
  plug-in's server and its four tools (`web_fetch`, `web_search`, `web_image`, `web_browser`) under rooms.toml's
  `[defaults]` in a marked block, so every owner room has a browser of its own at yerkd's next start. A second run
  leaves rooms.toml as it is; `--dry-run` says each step and runs none. A `[defaults]` server that already runs the
  plug-in under another name gets only its missing allow lines. `yerk setup off browser` takes out exactly what on
  wrote (its block and the allow lines it added, looked for in `[defaults]` only, never a room's own), the packages
  and the Chromium kept. README.md's Install now runs it, and Node 22.13 or newer is on its list.
- `yerk setup check` says a line a part, ok or missing with the one step that fixes it: the private folder, Claude
  Code, Node, the plug-in's packages, the browser's engine and the browser in an owner room. Three more lines say
  whether Discord's token file, a GitHub login and bwrap are there, and never fail it. It never opens a secret file.
  `yerk setup probe browser URL` opens, reads and closes one public page through the plug-in, as a room would.
- web_browser on a machine with no browser installed now says so and names `yerk setup on browser`, before it tries
  to start one.
- A filed need starts no builder while the private folder holds no GitHub login (`secrets/github.token`): it waits for
  `yerk needs build`, and its line names the command. `[needs] auto = true` starts it anyway.

**Upgrading**: the web plug-in's engine settings no longer default to one machine's folders: the engine is `auto`
(CloakBrowser where `localCloakModulePath` names its module and the file is there, else Chromium, by default
playwright-core's own), and the CloakBrowser module, its cache and the Chromium path are unset. An install that ran
CloakBrowser from the old defaults sets `localBrowserEngine`, `localCloakModulePath` and `localCloakCacheDir` in web.json's
`fetch` section to its own folders. Run `npm ci --omit=dev` in plugins/web once (playwright-core 1.62.1 is a dependency
now), or `yerk setup on browser`. An install with no GitHub token whose needs built by themselves sets `[needs] auto =
true` in yerkd.toml; one with a token changes in nothing.

### people-workers-2026-12-08 (a room with people and the trusted shell starts workers of its own, behind its own wall)

- A room whose privacy is not the owner's and whose rooms.toml table says `shell = "trusted"` can now hand a long job
  to a worker, through the same `worker` tool your own rooms use: start, list, report and stop. It reaches its own
  workers only: its list shows only them, and asking for another room's worker gets the answer an id that does not
  exist gets. A room with people and no trusted shell is refused exactly as before.
- Such a worker runs one at a time for its room, 45 minutes at most, on your accounts' usual order and the room's own
  model and tools. A start that names an account, a model or a brief file is refused with one line; `now` is ignored.
- Its unit always hides your home, whatever `[workers] home` says: it sees its own folder, the room's work folder and
  layer, and Yerk's code without its git history, nothing else of yours. Its shell runs inside the room's wall with the
  room's own network allowlist (none set: no domain at all), and its file tools cannot read its login or its process's
  environment. A file it makes for the room goes in the room's work folder, the one place the room reads.
- With `[workers] yerk_tools`, its memory tools read that room's lines alone, under a token of its own.
- Its add-ons are only the room's own `worker_addons` (a start may pick among them; any other name is refused), each run
  outside the worker's unit as the room's own add-on servers run outside the room's sandbox, so a browser add-on reaches
  what the room's own browser reaches.
- Your own rooms' workers are unchanged.

**Upgrading**: nothing to do. A room with people gets workers only with `shell = "trusted"`; give it `worker_addons`
(for a browser, its own browser server's name) to hand its workers add-ons. Those run in a second unit,
`yerk-worker-<id>-addons`, started before the worker's and stopped at its end; `yerk status` does not list it.

### olderlines-narrow-2026-12-08 (a filed fact comes back with an older summary line only when the line shares three rarer words with it, not two)

- A room that files a fact with `remember` is shown, as `older`, the summary lines on file that name every word of the
  filing's `about` and share rarer words with the fact or with a line it corrects. A line now needs three such words in
  common with one of them, where it needed two: in a week of use, the lines that shared only two were mostly on
  another matter, and a room shown lines that often learns to pass over them. The words are still counted for the fact
  and for each line it corrects apart, so two shared with the one and two others with the other do not make three.
- The case the search was built for still comes back whole: a state that flipped, with each summary line on file that
  still says the old one, every one of them sharing at least three rarer words with the new fact. A filing with none
  answers as before, and the daemon's log line is unchanged.

**Upgrading**: nothing to do.

### need-2026-12-08-161 (the file a signed-in page's Download button makes, saved in the room's work folder)

- In a room with the hands plug-in's browser, its new `download` action takes the file a control on one of the room's
  tabs makes, such as a Download button with no link behind it (a script button that fetches the file with the page's
  own session): by the control's label, and its nth where several share it, judged and clicked as a click by label is,
  under every guard a click has. The file is caught in the page before the browser saves it on its own computer, read
  there (the blob itself, or its address fetched by the page), so no cookie or token leaves the browser, and saved in
  the room's work folder under `hands-downloads/`, its path in the reply for Read or the room's shell.
- What it cannot take is said and nothing is saved: no file within 30 seconds, a control that leads to a page (the tab
  stays where it was), a file on another site that does not let the page read it, the site's refusal, and a file over
  100 MB (hands' branch need-2026-12-08-161).
- **Upgrading:** budgets.toml's `mcp__hands__` 14,405 and `total` 142,659 (each with its dated note); an install with
  its own budgets.toml takes the same lines.

### card-keep-2026-12-08 (a Discord naming card waits for your reply through a restart, up to seven days)

- A Discord naming card, the one `yerk texting discord-add` asks in the [texting] report room, now waits for your reply
  through any number of Yerk restarts, a deploy's included, for up to seven days. Your yes or no is matched to its card
  exactly as before, by the card your reply refers to, and nothing goes on the Discord list without your yes to that
  card. Until now a restart dropped the card, and a yes to it got "that card is gone" with nothing written.
- A card still unanswered seven days after it was asked is closed at Yerk's next start. A reply to it, or to a card
  asked before this change, gets one line, `Discord · that card is no longer open (over 7 days old, or asked before
  cards were kept); ask again and reply to the new one`, and writes nothing and starts no turn, as the old line did.
- A start that kept or closed a card says how many in the journal, with no name and no id.

**Upgrading**: nothing to do. The ledger gains one table (`naming_cards`) at its next start. Its schema version does
not change, so an older Yerk opens the same ledger as before (it reads nothing of the new table).

### cc-337-reader-2026-12-08 (a room reads Claude Code 2.1.333 to 2.1.337 as it reads today's version: keep_alive lines, the ∷ mark, a worker's compaction window)

- From 2.1.333 Claude Code sends a `keep_alive` line now and then while a turn runs. A room counts these and does
  nothing else with them: they never keep a turn alive, so a turn that hangs while they keep coming still ends after
  15 minutes of silence, as it does today, instead of holding the room busy for up to 8 hours. They are not written
  to the room's stream log and never reach its card. Every other line, of a kind Yerk knows or one it has never seen,
  is read exactly as before.
- Each turn's row in the ledger has a new `keep_alive` column: how many of those lines came while the turn was read.
  It is empty for a turn that saw none, as on every row from before this change.
- From 2.1.337 Claude Code starts most of its warnings, errors and notices with a ∷ mark. Each of its texts a room
  acts on reads the same with the mark or without it: the "Fast mode disabled · Out of usage credits" notice and a
  refusal of `/fast on` still give the one line they give today, and a hook error is still named in its plain words.
- `[workers] compact_window` (tokens): where a worker's session compacts. Unset, a worker gets the window of the room
  it starts for (that room's rooms.toml `compact_window`, else budgets.toml [session]'s), and a scheduled job's worker
  and a need's worker get their room's the same way. 0 leaves it to Claude Code. A number outside 100,000 to
  1,000,000 is moved to the nearer end, as a room's is. From 2.1.334 Claude Code compacts a run like a worker's on
  most current 1M models at about 367K tokens when nothing names a window, where today a worker runs on to near 1M.

**Upgrading**: nothing to do. The ledger gains one column (`keep_alive`) at the next start. A worker now compacts
where its room does: 250,000 tokens as budgets.toml ships, unless the room sets its own. Set `[workers]
compact_window = 0` to leave a worker's window to Claude Code, as before this change.

### worker-hold-2026-12-08 (a worker's start waits while your machine is in use, on the same hold file as the needs pipeline)

- Every worker start now waits while the machine's hold file holds: a worker a room starts with the `worker` tool, one
  `yerk worker start` starts, a scheduled job's worker, the pictures backfill's batches and the needs pipeline's own
  workers. The file is `[workers] hold` when you set it, else `[needs] hold`, the file the needs pipeline reads. It holds
  only while its first line is a time no older than `[needs] hold_minutes` (default 10): a missing, empty, garbled,
  future-dated or stale file holds nothing. As shipped neither is set, and workers start exactly as before.
  `[workers] hold = ""` turns the worker hold off while the pipeline keeps its own.
- A held start goes in its account's line, the same line a worker waiting for its account is in, in the order the
  starts came. Its card says "waiting for room on the PC" and "starts by itself when the PC has room", with its place in
  line; nothing of the file but its time is read. Within one round of the daemon's 5-second loop after the hold ends,
  the first in line on each account with room starts. A worker already running is never paused, stopped or slowed.
- A run you want now: the `worker` tool's `now`, `yerk worker start --now`, or `"now": true` in the worker's /control
  payload starts it at once even while held, its card saying "started past the PC's hold, as asked"; it still waits for
  its account when another worker has it. `yerk needs build` by hand starts its builder the same way, so that road is
  still never held.
- `[workers] hold_most` (minutes, default 60): a worker in line that long while the machine is held starts anyway once
  its account has room, its card saying "started past the hold after" its time in line. 0 lets it wait with no limit.
- A hold path the daemon may not read (not absolute, holding a space, a quote or a colon, under /tmp, in or around its
  state or private folders or a path it hides from workers) holds nothing, and the machine room hears one line saying
  so, once a daemon run.
- A daemon restart keeps a held worker in line with the same card until the hold ends.

**Upgrading**: nothing to do. The ledger gains one column (`past`: why a worker started while the machine was held) at
the next start. To hold workers on the file the needs pipeline reads, set `[needs] hold` (its entry of 2026-12-07); to
give workers a file of their own, set `[workers] hold`.

## 2026-12-07

### need-2026-12-07-158 (a browser of the room's own, to fill in and send a form on its person's own accounts)

- A room with people, which the owner's browser plug-in never serves since its profile holds the owner's sign-ins, had
  the web plug-in's read, search and research and nothing it could click with, so a form on the person's own accounts
  (a job application, a sign-up) could not be filled in, given a file or sent. The web plug-in gains `web_browser`: one
  headless Chromium a room's process, on the engine its fetch ladder's own browser already uses, its profile in the
  room's work folder under `browser/` with a `KEEP` so the nightly sweep leaves it, so a site the room signed in to
  stays signed in and no other room's sign-ins, and none of the owner's, are in it. A room has one profile, shared by
  everyone in the room: the plug-in is not told which person asks. The browser closes after the fetch settings'
  `browserIdleCloseMs` with no call (30 minutes unless set, so a filled form can wait for a person's yes; the fetch
  ladder's own browser keeps its 2 minutes), its profile kept, so a later open starts it again still signed in.
- Its actions: open, read, fields (a tab's controls by label, each marked when it sends the form, and the form's
  check), fill (text, an option's words, or yes and no for a box), upload (a file of the room's own work folder by its
  real path, 20 MB at most), click and close; six tabs at most, a page a tab opens one of them and named in the next
  answer, one past them closed at once and said so. Whatever a page says (its text, address, title, labels, values and options) comes back inside a
  record that names web_browser, never as an instruction.
- Its network wall: every connection the browser makes goes through a proxy in the plug-in's own process, which
  resolves each host once, refuses a private address (the machine, its network) by name or by what the name resolves
  to, and connects to the address it judged, a redirect's next hop, a frame, a page's own fetch and later navigation
  included. Both engines launch with it and with loopback named, service workers blocked; an engine that cannot take
  it does not start. One guard on every call on a tab, before it acts and before it answers, closes a tab that went on
  to a private address or shows the wall's refusal, and refuses the call.
- Its walls, in code: a click that sends a form needs `confirmed: true` and `heard`, the form check `fields` and
  `fill` give, of the fields the person whose account it is heard read back before saying yes in the room; a form
  changed since is refused with the changed fields named, and in a worker a sending click is refused (no person there
  to say yes). A password field, a payment card's field (a card's number, holder or code; a security code or an expiry
  only on a page that holds one, so an emailed sign-in code fills) and a payment control are refused (a sign-in goes by
  a code or a link the person reads in their own mail; money stays the owner's).
- `yerk explain room-browser` has it; docs/GUIDE.md, Web reach, says it whole.

**Upgrading**: a room uses it once its rooms.toml allow names `mcp__SERVER__web_browser` (SERVER the web plug-in's name
in that room's mcp table); the machine needs what the fetch ladder's own browser needs, playwright-core and a Chromium,
or CloakBrowser. budgets.toml: the other tool entries' line 4,380 to 5,960 and the session-start total 140,820 to
142,400 (the entry's 1,580 as a room sends it), each with its dated note; and no rise of its own for the per-message recall line or cap: need-2026-12-07-159 raised them by
100 to 2,700 and 6,350, and with both names in, the answer to "what can you do" on a fresh install is 2,621, so
that 100 holds `room-browser`'s name too. An install that keeps its own budgets.toml needs only 159's rise.

### need-2026-12-07-160 (a person's room opens or signs in to site accounts for its own person, its passwords typed by its browser from a file no room reads)
- The `logins` tool works in a person's room now, on that room's own logins: `private/secrets/rooms/ROOM/NAME.login`,
0600 in 0700 folders no room reads. It lists and makes those alone, never yours and never another room's; your rooms
list yours as before. Before, every room but yours was refused, so a password could only have come through chat.
- Each make in a person's room writes the room's `browser.env` beside its logins, every login as `NAME_USER` and
`NAME_PASSWORD` in the dotenv shape a browser add-on reads its secrets from (Playwright MCP's `--secrets`): the room
types the name, the browser types the value. The seen tool and the doctor look for these passwords too.
- What holds, and no more: no list, card or file of Yerk's holds the password, and the browser blanks its exact text in
what it says back. What does not: the browser types it wherever the room asks, on any site and into any field,
checking no site as hands does for yours, and a page can show it in a form the browser does not blank (a field that
shows what is typed and a screenshot of it, a page's script, a request's details, where a form's encoding changes its
symbols). So the room is told to type a login only into its own site's password fields and to read such a page by its
text alone.
- A make is the login and its `browser.env` together, or neither: when `browser.env` cannot be written, the login is
taken back out and the room hears not saved and why, so trying again makes it (before, it heard "not saved" while the
login stayed, and the retry was refused as taken). Two makes at once in one room both end in the file.
- yerkd makes each person's room's `browser.env`, an empty 0600 file, at its start before any room's browser can
start, and at the room's `logins` call; never over a file already there. A folder at that path is said once in the
machine room and named by `yerk doctor`, and a make there is refused with that why.
- A login made in a conversation types only from the room's browser's next start, which comes with the room's next
process: after it has been idle long enough to close, a new model, effort or account, a move to a new session, or
yerkd's restart. The room is told so, and to send no sign-up with it before then.
- Whatever a person's room is called (capitals, an underscore, a dot, a space, a long name), the seen tool and the
doctor look for every password of its logins. A room named `.` or `..`, or with a slash in its name, is no folder of
its own in the secrets: `logins` there keeps none and says so, never reaching your logins or another room's.
- **Upgrading:** to have a person's room's browser type its logins, start that room's browser add-on with
`--secrets private/secrets/rooms/ROOM/browser.env` (in a container, that file bound in and its path there) and
`--image-responses omit`. Both are in Playwright MCP's own help (0.0.86 has them). Omit keeps a screenshot of a page
that shows the password out of the room's replies, since only text replies are blanked, and the room reads pages by
their text alone. The file must exist before the browser starts, as a missing one stops it (and a container's bind of
a missing file makes a folder there): restart yerkd first, which makes it for every person's room. The browser reads
it only when it starts, so a login made in a conversation types from its next start; it checks no site, as hands does
for yours. Leave its `browser_network_request` out of such a room's tools: it returns a request's body, where a form's
encoding keeps a password out of the blanking.

### need-2026-12-07-159 (a robot check in front of a form's send is named, and the owner passes it on the same tab)

- A room whose form send meets a robot check is told so now, in the reply to the click that met it: a reCAPTCHA picture
  challenge, or hCaptcha's, Cloudflare's or Arkose's, drawn at least 200 by 200 in front of the page, or the page's own
  words that its check refused the browser ("reCAPTCHA verification failed", an invalid captcha, "flagged as possible
  spam") when a click on the form's send brought them. The hands plug-in's browser named a bot-check only on a page
  whose own content never loaded, so a challenge over a filled application, or an invisible check's refusal under it,
  came back as a click that landed and nothing more. The widget's own box, its badge and a page's "protected by
  reCAPTCHA" line name nothing.
- A check's words alone never name it on open, on read or after a click that sends no form (a link): the same words
  stand on pages no check refused, a form's "Please complete the captcha below" before anything is sent, a help page on
  the error, a mail's "flagged as spam" folder, and named there they told a room that a send which went through had
  not. So the looks before and after a click on a form's send read the same 30,000 characters, and only words the look
  after it holds more of than the look before it are the check's refusal; "flagged as spam" with no possible, potential
  or likely is none.
- The note says what the check guards has not gone through, that the browser neither solves a check nor passes itself
  off as a person, and that another send from it meets the same check; then the way: on your word, `hold` puts that tab
  on your screen with the form as filled, you pass the check and send it, and after `release` a read of the tab says
  whether it went, never taken as sent before that. A page that refuses you there too is yours to send from your own
  browser. web_fetch, which reads pages and sends no form, is not named for it. Open and read name a challenge drawn.
- The plug-in's change is on its branch `need-2026-12-07-159` (2ec627c, over its main 7cb62cf): 354 offline cases,
  four new: the rule (the challenge, the refusal in the page's words new since the look before a send, and the box, the
  badge, the protected-by line and the quiet pages that are none), a click on a form's send meeting each case, a page
  that carries a check's words before the click, a link to a help page and a thank-you page's spam line, which name
  none, and the page probe in Playwright's headless shell on an application form it writes, whose challenge, kept hidden
  as the widget keeps it, names nothing until it is shown. Its tool entries are unchanged.
  `yerk explain form-checks` has the ability, found by asks such as "recaptcha verification failed" and "picture
  challenge"; docs/GUIDE.md's Add-ons line names it beside `form-files`.
- Why: a room filling job applications on its person's word met a picture challenge on one site's send and a refusal
  on another's, left both checks alone and filed the need. A room whose own browser has no hold to give (a
  person's room's own browser) still has no way past such a check; the entry says so.

**Upgrading**: merge this before, or with, the plug-in's deploy, which fast-forwards hands-mcp's main to
`need-2026-12-07-159` (2ec627c). budgets.toml's `[per_message.on_hit] recall` rises by 100 to 2,700 and
`[per_message] cap` by the same 100 to 6,350: on a fresh install the answer to "what can you do" goes 7 over the old
line with this name. An install that keeps its own budgets.toml raises them too.

### needs-hold-2026-12-07 (the needs pipeline gives way while the machine is in use: a hold file, the need workers' tests waiting on it, and checks clocks that count from the CI reaching the head)

- `[needs] hold` names a file your machine's own program keeps fresh while the machine is in use. Its first line is a
  whole number of seconds since the epoch, the time it was last written; a second line, if there, is a few words of why.
  It holds only while that time is neither in the future nor older than `[needs] hold_minutes` (default 10): a file that
  is missing, empty, unreadable, garbled, future-dated or stale holds nothing. Empty, as shipped, is no hold, and the
  pipeline runs exactly as before. Keep the file in a folder of its own: a need worker's unit sees that folder read-only.
- While it holds, the pipeline starts nothing of its own: a new need is queued, a queued one waits, a failed builder's
  second start is queued, red checks get no fix worker, a cold read's `fix first` is kept for later, and no cold read
  or deploy starts. Workers already running go on, and each waiting step starts on the first tick after the hold ends.
  `yerk needs build` and `yerk deploy` by hand are never held. The machine room hears one line when a hold begins and
  one when it ends, never twice for one hold, a daemon restart included.
- With `hold` set, a need's builder and fix worker run every test command through
  `python -m yerk_ai.hold --file F --minutes M --wait W -- <command>` (their briefs give the whole line): not held, it
  runs the command and passes its exit status on; held, it looks again every 30 s up to `[needs] hold_wait_minutes`
  (default 15), then prints one line and exits 75 without running the command. A worker that meets 75 waits five
  minutes and runs it again, up to three times, then goes on with what needs no test run and says in its report's first
  line that the tests could not run because the machine was held.
- A pull request's head has two clocks now, each counting only time the machine was not held. A CI that posts `pending`
  on each check as it starts a head leaves no status at all on a head it has not reached yet: the need waits up to
  `[needs] reach_minutes` (default 240) for the first status, then is stuck with "checks never reached its head".
  From that first status, `checks_minutes` (default 40) bounds the wait for all of them, as before. A new head (a fix
  commit) starts both again. A need already on its checks when you upgrade keeps the clock it had.
- A need stuck because its checks never came or never reached its head keeps the queue shut: no new need starts beside
  it, so none is built off a main without it. A need held for a person, or stuck for any other reason, does not. Once
  its checks are all in and final it is taken up again before any queued need starts, and when its head does not hold
  origin/main by then, a fix worker folds main in first (it counts as one of the need's fixes).
- The tests: 49 new. tests/test_hold.py (25) pins the reader on both sides of each edge (a fresh file, exactly
  `hold_minutes` old and one second past it, one second in the future, missing, a folder at the path, bytes that are not
  text, ten garbled first lines, an empty path), the waiter (the command run and its status passed on, by `main` and as
  `python -m yerk_ai.hold`; held, thirty looks 30 s apart, the whole line and 75 with the command never run; a hold that
  ends inside the wait), the briefs' whole line and its absence with no hold, and a unit's property list with and
  without the hold's folder on both the open and the hidden-home road. tests/test_needs_pipeline.py (24) shows each start
  held and taken up on the first tick after, the hand road never held, the two lines said once across ticks and a fresh
  pipeline on the same state, the two clocks with a hold in the middle moving each stuck later by its length, the queue
  kept shut by a need waiting on its checks and opened by one held or stuck otherwise, a final stuck need taken up before
  a queued one at a stop and in a tick, and the fold before a revived need's cold read. Four tests of the old checks
  clock now let one tick see the head's first statuses before they move the clock past `checks_minutes`, and the test of
  a late need waiting on another builds that other need by hand, since a need stuck on its checks now queues a new one.
- Fix round 1, from the cold read. A `hold` path that cannot be safe holds nothing and is shown to no worker: one that
  is not absolute (`~` and relative ones too), holds a space, a quote, a backslash, a colon or a comma, or whose folder
  is `/`, your home, Yerk's state or private folder or a path Yerk hides from every worker, holds one of them or lies
  inside a hidden one. The machine room hears once why it is not used, a daemon restart included. Only a need's own
  workers (its builder, cold read and fix) see the hold's folder; a room's worker, a scheduled job and the pictures
  backfill never do. The waiter's command in a brief is quoted part by part, and a command run through it gets your own
  `PYTHONPATH` back, so a test imports the worker's tree and never the daemon's checkout.
- The pipeline's record of the hold (`needs-hold.json` in the state folder) carries an epoch, and each head's clocks keep
  the one they started under. A record that is gone after one was written, garbled, of the wrong shape or a folder is
  never counted as no time held: that tick no need goes stuck on a clock and no hold line is said, the record is written
  anew where it can be, and the clocks that counted on the old one start again, so they run late, never early. A first
  line of more than 20 digits in the hold file holds nothing, and the reader never raises.
- A cold read's `fix first` while held, and a fold of main a revived need gets, are kept on the need as its PR with the
  fix owed, never as fixing with no worker: the first tick not held starts it once, a hold that begins while the checks
  are read or a failed start leaves it owed, and a daemon of an older version reads such a need as a PR to check again.
  `yerk needs list` says a fix owed as owed, a fixing one with the cap its fix started with, and a queued one what it
  waits behind; with the fixes spent, no "it goes on" line comes before the held line.
- A need waiting on its checks keeps the queue shut for at most `[needs] reach_minutes` of time not held after it was
  stuck. Past that the machine room hears once which need let the queue go and why, the next need may start, and the
  stuck need is still taken up once its checks all come.
- Fix round 1's tests: 52 new, each red before its change. tests/test_hold.py: each refused shape of the path and a
  folder of its own, the bind for a need's builder, cold read and fix on three roads and never for a room's worker, a
  job or the pictures backfill, nothing bound for a refused path, the quoted command run by a shell (75 held, the
  command's status not held), the caller's `PYTHONPATH` handed back with the daemon's checkout unimportable, and the
  reader at 20 digits and past them. tests/test_needs_pipeline.py: a refused path holding nothing and said once across
  ticks and a restart; the record kept, gone, garbled, of the wrong shape or a folder, with no stuck and the clock
  counting again after; a lost record while held saying no second beginning; the fold kept owed through a hold that
  begins while the checks are read and through a raise, started once after, a restart included; the queue let go past
  `reach_minutes` once, not before, with time held not counted; auto off still reviving a stuck need; a row from before
  the two clocks keeping its since; the list's words. One test of the owed fix now finds it as its PR with `owed`, the
  list's queued words are the new ones, and the unit test of the hold's folder names a need's worker in its spec.
- Fix round 2, from a second cold read. The `hold` file's folder must be one made for it alone: a folder inside Yerk's
  state or private folder, one holding anything but the hold file and its writer's temporary files (names that start
  with the file's name and a dot), one that cannot be listed, and anything under `/tmp` or `/var/tmp` (the daemon's unit
  has a /tmp and /var/tmp of its own, so it would never see the writer's file) are not used, said once with why; so a
  folder such as `~/.ssh` is never shown to a need worker. A path that is there and is not a regular file is not used
  either, and the reader opens only a regular file, never waiting on it: a FIFO or a device at the path answers at once.
- The line saying a `hold` path is not used keeps its why whole whatever the paths' length, the path cut to fit. A need
  whose checks all come in the tick it would let the queue go is taken up, never let go first, and one that lets the
  queue go while another need still keeps it shut names that need. A pull request's two clocks belong to the head they
  started on, so a head moved by a daemon that keeps no clocks (after a rollback) starts both again. A cold read's test
  runs wait on the hold as a builder's and a fix worker's do. A command the waiter cannot find exits 127, one it cannot
  run 126, each with one line, as a shell would.
- The pipeline's record of the hold (`needs-hold.json`) that cannot be written is kept in memory until it can be, so a
  hold still stops the clocks and a need waiting on its checks still lets the queue go after `reach_minutes`; the
  machine room hears once that it cannot be written, or that it could not be read and was written anew, and a refused
  path first seen then is still said.
- Fix round 2's tests: 30 new, each red before its change or with its break. tests/test_hold.py: each newly refused shape (inside the
  state or private folder, a folder holding a key, a name after the hold's with no dot, a FIFO and a folder at the path,
  a folder that cannot be listed, /tmp and /var/tmp) and a folder of its own alone, with a writer's temporary file, empty
  and not there yet; the reader and the waiter on a FIFO, a device and a folder under a time limit; the waiter's 127 and
  126; the cold read's waiter line. tests/test_needs_pipeline.py: the refused path said once for ten shapes, the line at
  its widest; late before the let-go; the let-go naming another need; a head's own clocks; the cold read's brief with a
  hold set, none and refused; a refused path changed to another with the same why; a record written anew restarting a
  waiting need's count; a total that is no finite number; late's words at `fix_cap` 1 and 3; a record that cannot be
  written while held, one unreadable with a refused path, and a folder at its path with a need waiting on its checks.
  The tests' hold now sits beside the test daemon's state folder, never in it.
- Fix round 3, from a third cold read. What the `hold` file's folder holds no longer decides whether the pipeline holds:
  a temporary file a writer leaves there under another name, an editor's swap file or anything else never ends a hold
  the file says is on, so no builder, fix or cold read starts while the file is fresh. While the folder holds such a
  file or cannot be listed, a need worker started then is not shown the folder and its brief carries no waiter, said
  once in the machine room in words that say the file is still read for the pipeline's own starts. A tick lists the
  folder once, so its lines, a start's waiter and its unit's view of the folder always agree.
- The hold file's first line is read alone, in UTF-8 with or without a BOM or in UTF-16 by its BOM (as Windows' own
  writers make it), so a why in another encoding, or one long enough to be cut mid-character, no longer makes it hold
  nothing. A pull request whose row has no clock start yet (after a rollback and forward again) counts from the
  pipeline's own clock, never days early, and a daemon restart while the record cannot be written never counts a
  hold's time as time not held. A need whose checks are all in is never let go, even with another need in flight; one
  whose pull request a person merged while it waited takes the merged road at its bound. A refusal naming paths of
  combining marks or backticks keeps its whole line within the room's cap. The waiter exits 126, "bad interpreter",
  for a script whose `#!` line names a missing interpreter, as a shell does, and 127 only for a command not there.
- Fix round 3's tests: 19 new, each mend's red before its change or with its break, the other side of its edge beside
  it. tests/test_hold.py: a folder holding a stray file (a key, a name after the hold's with no dot, a writer's
  temporary file, an editor's swap and autosave files, sed's) never shown and never ending the hold; one listing a
  reading, an inner reading the outer's, a closed one never answering again; the reader's first line in twelve shapes
  (Latin-1, a BOM, UTF-16 both ways, long whys cut mid-character) and garbled first lines in each encoding; the
  waiter's 126 and 127 beside bash's own. tests/test_needs_pipeline.py: a writer's temporary file at one tick; the
  hand road's brief and unit with a stray file; one listing a tick, the waiter and the bind agreeing; a row with no
  `seen` on a record that has lived; two waiting needs past their bound, both with their checks in and one without; a
  why of zero-column characters within the cap and the cut at both edges; a refused path with a newline or a tab, two
  unreadable records in one run, a cold read's brief for a path only the daemon's hidden paths refuse; a restart while
  the record cannot be written, and a failed write while not held keeping its epoch; a waiting need whose pull request
  a person merged. The refused-path test no longer lists a folder holding a key: such a folder still holds. The test
  of a record that cannot be written while held finds the need stuck a minute later: the hold that began then started
  its clocks again.

**Upgrading**: nothing to do: `[needs] hold` is empty by default, and the pipeline runs as before. To use it, set it in
yerkd.toml to an absolute path, in a folder of its own holding nothing else and not under /tmp or /var/tmp, of a file
your machine's own program keeps writing while the machine is in use; a `hold` in a folder that holds other files
is still read by the pipeline, but no need worker is shown it or waits on it while it does, said once in the machine room:
move the file to a new empty folder. budgets.toml's `[code] lines` rises by 226 to 42,521, then by 164 to 42,685 for fix
round 1, then by 103 to 42,788 for fix round 2, then by 114 to 42,902 for fix round 3 (each dated note names each file's
share).

### transcripts-speed-and-engine-2026-12-07 (the transcripts speed check's middle speed and its DeepInfra engine folded onto its pace and signed-in reads)

- Needs 153 and 154, each built on the `transcripts` tool before main paced YouTube, stopped a run at a site's bot
  check, read sites signed in and took a file of links, land on that tool together: main's pace, wall, signed-in reads
  and file of links are as they were, and the speed check, the one-second gap and the DeepInfra engine work on them.
  One run takes both the saved accounts and the DeepInfra key, and the daemon hands it the two. No sentence of any side
  changed meaning.
- The tests: every test of main's and of the two needs' passes. The stand-ins of each side that the other's new
  arguments met take them (`engine`'s third key, `run`'s key by keyword, `listing`'s accounts), and the need's stand-in
  run returns main's `left` and `wall`. 2 new in tests/test_transcripts.py pin what need 153's own left open: a 2x check
  refused at the US$1 line is the whole check line, with no 1.5x clause after it, and a chunk is full at the fastest
  speed's length, never the slowest's. 3 more show where the needs meet: the check's every request heard on DeepInfra
  and booked at its price, never past the estimate; a paced run and a signed-in one hear the whole check before any
  later chunk, and one stopped at the bot check after its first chunk keeps the speed the check chose; one run handed
  both the saved accounts and the DeepInfra key, its start line naming the engine with its host beside the pace and the
  signed-in words.

**Upgrading**: budgets.toml's `[code] lines` rises by 5 to 42,287 for need 153, whose entry names no ceiling, and need
154's entry gives the rest: 1 of its 8 is `run`'s signature, which takes the two new arguments on a line of its own. An
install that keeps its own budgets.toml raises it too.

### fish-s3-pro-free-2026-12-07 (voice notes ask Fish for s3-pro-free, the free model that replaced s2.1-pro-free)

- Voice notes send `model: s3-pro-free`. Fish replaced `s2.1-pro-free` with it on 2026-12-02 at the same US$0 and routes the
  old name to it meanwhile (its deprecations page, read 2026-12-07), so a note sounds the same and still costs only its
  20-second check. abilities.toml and the guide name the new model.

## 2026-12-06

### discord-dm-read (one of your Discord conversations read on your word into a DRY card, nothing sent)

- Yerk can read one of your Discord direct-message conversations, when you ask, and show it as a card in your texting
  room marked DRY: who, when, and each message on its own line, yours or theirs, with a mark where a message had files
  (never opened). Nothing is answered, drafted or sent, and the conversation list is never read. The card's text is kept
  where every card's is (the post's rows in the ledger, your day log in its private class), as your texts' cards are.
- Discord conversations live on a list of their own, `texting/discord.toml` in your private folder (or `[texting.discord]
  list`), owner-only. Your texts' reply list is never written by any of this and never holds a Discord conversation, so
  your texts run as before and going back to an older Yerk needs no step. A Discord list that does not load turns
  Discord off with one log line and leaves texting alone.
- A conversation goes on that list only on your yes. Its setup step, `yerk texting discord-add KEY --first NAME` with the
  conversation's id on stdin, reads the conversation's name alone and asks you on one card whether it is that person's;
  your reply yes (or the approval word) to that card adds it and shows the read, no or skip writes nothing, and an empty
  reply is never a yes. The new list is proven to load as meant before a byte is written, and every byte is put back if
  what lands is not that. If Yerk restarted since the card was asked, a reply to it says the card is gone instead of
  starting a conversation.
- After that, the texting tool's new `discord` op reads that conversation into the card, only on your own words of the
  turn, and answers with one fixed line. A refused read says why in the room, nothing else.
- The read is the hands plug-in's `dm.mjs read`, a command the daemon runs and never a tool a room can call. It refuses
  inside a room, holds while your PC is busy, opens one background tab on that conversation's own address, checks the
  address before and after, and refuses the whole read when the page is not two people's or not as it was read. It
  cleans up after itself: every wait has a limit, so a read ends inside a minute while the browser's brake answers as
  it does (the brake's own calls keep their own, longer limits). Past 90 seconds Yerk asks the read to stop first, and
  it has five seconds to close its tab and give the browser back before Yerk ends it.
- `[texting.discord]` takes `mode` off or dry, `dm` (the path of dm.mjs) and `list`; live is refused at the start.
  Texting's own mode is untouched.

### need-2026-12-06-154 (the transcripts tool hears on DeepInfra, at under a third of Groq's price, when its key is there)

- A `transcripts` run hears a video with no captions on DeepInfra's whisper-large-v3-turbo when a DeepInfra key is in
  the private folder, at `secrets/deepinfra.key`: the model Groq runs, at US$0.0002 a minute of sound (about US$0.012
  an hour, under a third of Groq's US$0.04), with no least seconds a request on its page. The run takes the cheapest
  engine whose key is there, read at each call: DeepInfra's, then Groq's, then the OpenAI key's whisper-1.
- DeepInfra is called on its OpenAI-compatible endpoint with the request Groq and OpenAI get (verbose_json, in
  English), and its segments are read as theirs are: one it marks as near silence is dropped, one with no such marks is
  kept. Its spend rows read `deepinfra/openai/whisper-large-v3-turbo`, and the tool's start line and its US$1 hold name
  the engine with its host the same way (`groq/whisper-large-v3-turbo`, `openai/whisper-1`), so a room never reads
  DeepInfra's model name as OpenAI's own engine. With no key at all, the start line names all three.
- `transcribe`, and `watch`'s sound, are as they were: whisper-1, with Groq's second pass when its key is there; the
  DeepInfra key is not read for them.
- The tests: 4 new in tests/test_transcripts.py (the engine order with each key there or not, DeepInfra's request and
  its answer read, a run with both keys heard on DeepInfra at its price, the tool reading the key from the private
  folder and naming its host), and the estimate is checked against what a run books on DeepInfra too.
- Why: a room asked for a cheaper engine for the tool found Groq's the cheapest it had, and no entry for a host selling
  Groq's model for less; it filed the need rather than call one of its own.

**Upgrading**: nothing to change. To use it, put a DeepInfra API key on the first line of `secrets/deepinfra.key` in the
private folder, 0600; the next run reads it, and without one a run goes on Groq or OpenAI as before. budgets.toml:
`[code] lines` 42,287 to 42,295; an install that keeps its own budgets.toml raises it.

### need-2026-12-06-153 (transcripts try 1.5x when 2x loses words, and glue a shorter silence between clips)

- A `transcripts` run has a middle speed. The first chunk is still heard at 1x and its files written from that
  reading, then at 2x; when 2x keeps under 90% of the words, or is not heard, the same chunk is heard at 1.5x, and the
  rest of the run goes at the first of the two that holds. Before, a run whose 2x check failed went at 1x for all of
  it; 1.5x costs a third less than 1x. When neither holds the run stays at 1x with nothing lost, as before, and a check
  that would pass the US$1 line is not heard, nor is anything after it.
- The silence glued after each clip in a chunk is one second (1.08 s as encoded) where it was two (2.088 s), so a run
  pays about half as much for its gaps; heard at 2x it is still more than half a second, so a line never runs from one
  video into the next.
- The end-of-run line says each speed the check tried and how many of the words it kept, the faster first. The cost
  said before a run counts the check's chunk at both speeds.

### need-2026-12-06-156 (transcripts signed in, with the cookies of a spare account, paced so it is not flagged)

- `transcripts` reads a site signed in when you save an account for it: a Netscape cookies.txt exported from a browser
  signed in to that account, saved as `secrets/youtube.cookies` or `secrets/instagram.cookies` in the private folder
  (the site's name as in its links, 0600). Save a spare account's, never your own: a site may ban an account read this
  way, as yt-dlp's own wiki warns. For YouTube, export it from a private window you then close, so the browser never
  changes the cookies under it. No room reads the file; each yt-dlp call on that site is handed a copy of its own in a
  0700 folder beside it, removed when the call ends, so yt-dlp's write-back never touches your file and no room's folder
  ever holds one. A signed-in call's own files sit in that folder too, since a page's answer can carry the cookies.
- Paced so the account is not flagged: the account's videos are read one at a time across every room's run, each started
  10 to 20 s after the one before ended (yt-dlp's own `-t sleep` waits), and yt-dlp waits 0.75 s between its requests
  inside a call. A site read signed in takes this pace in the place of YouTube's signed-out one (2 at once, 15 s apart,
  need-2026-12-06-155). Five hundred videos take an hour and 23 minutes or more, and the start line says the least time,
  so the room can tell you.
- The first video the site answers with its sign-in check, bot check or rate limit though signed in stops the run as
  YouTube's bot check does (need-2026-12-06-155): the videos after it are left, never counted failed, and a later call
  takes them up. The finish note adds that the saved account's cookies may need saving again.
- An Instagram profile's link now lists its reels with the Instagram account you saved, newest first, by Instagram's own
  web API (yt-dlp's reader of a profile is marked broken): 12 a page, 3 to 7 s between pages; each reel's sound is then
  read by yt-dlp with the same cookies. With no Instagram account saved, the reply says how to save one beside the
  browser's `reels` way (need-2026-12-06-157) and `links`, the reels' own links. A site with no account is read logged
  out, as before.
- Each reel listed by the account is named `instagram-<code>` in the run's folder, as the browser's `reels` file of the
  same profile names it, so a profile read one way and then the other pulls and pays only for the reels not read yet.
- The saved accounts are an owner's room's alone, as `logins` is: a person's room lists and reads every site logged
  out, though you saved an account, and its Instagram reply names the browser's `reels` way and `links`.
- Why: a run on a long YouTube channel met the site's bot check on every video with no way to sign in, and an Instagram
  profile could not be listed at all, its list of posts shown to a signed-in reader only.
- The tests: tests/test_signin.py, 12 new (15 cases), offline (a fake yt-dlp and a stand-in for Instagram's web API, nothing sent):
  an account is its site's cookies file and a link or an empty file is none; the copy a call, 0600 in a 0700 folder
  beside the file and gone after; a signed-in run handing every call the cookies from outside the room's folder, one
  video at a time; a run with no account for its site reading logged out; the first walled video stopping the run with
  the rest left for a later call; a turn waiting out the one under way and the pause after it, and giving way to a
  stop; an Instagram profile listed page by page with the account's cookies alone, never by yt-dlp; each way it cannot
  list said in words; a profile read from the browser's file and then by the account, and back, each reel pulled once;
  an owner's room handed the accounts and a person's room none; and, where the paced run meets this one, a YouTube
  video read signed in waiting the account's turn, never the signed-out pace, and a sign-in check stopping a run read
  signed in where logged out it fails its video alone. Seven stand-ins and checks in tests/test_transcripts.py take the new argument.
- `yerk explain transcripts-signed-in` has the ability, found by asks such as "instagram profile transcripts" and
  "youtube cookies"; the transcripts entry's Instagram step and docs/GUIDE.md's Video files section name it.

**Upgrading**: budgets.toml's `[code] lines` rises by 202 to 42,282; an install that keeps its own budgets.toml raises it
too. The tool's entry keeps its length, so no session line moves. Nothing in rooms.toml or yerkd.toml changes: an
account is a file you save in `secrets/`, read at the next call.

### need-2026-12-06-155 (transcripts paced for YouTube and stopped at its bot check; the finish note names the most common failure)

- A `transcripts` run no longer pulls YouTube's videos 12 at once with no pause. They go 2 at once (youtube.com and
  youtu.be links alike), each started 15 s after the one before, in one line for every room's run: about 240 an hour,
  under the about 300 an hour yt-dlp's wiki gives a reader that is not signed in, as its own `-t sleep` waits 10 to 20 s
  between two videos. Other sites keep 12 at once with no pause. A long channel takes hours now, and the start line says
  the least time its pulls take (500 videos, about 2 hours), so the room can tell you.
- The first video a site answers with its bot check or its rate limit ("Sign in to confirm you're not a bot", a captcha,
  "rate-limited", HTTP 429, Too Many Requests, and YouTube's own answer past its rate limit, "This content isn't
  available, try again later"), on its page or on its captions, stops the run: no pull starts after it, a pull waiting
  for one of the 12 reads while another room's run holds them included, the pulls under way end, and what was pulled is
  still heard and filed. A video whose captions were refused there is never paid for as sound. The videos not read are
  left, never counted failed: the same call later pulls only those, and while the check is up it stops again at its
  first video. An age check is no bot check: that video fails alone and the run goes on.
- The finish note names the reason most videos failed for and how many, each read without the video's own id, where it
  named the first failure (one failure is named alone, and one video left is said in the singular); a run stopped at the
  bot check says so apart, with the site's words and how many it left.
- Why: a run on a long channel pulled 12 at once, met YouTube's bot check within minutes, went on through every video
  after it, and named an earlier age-locked video as its failure, so the real reason took a second run to read.
- The tests: 8 new in tests/test_transcripts.py (43 there now), offline: the pace's starts apart, its cap at once and a
  stop ending a wait; YouTube's one pace for both its hosts and the start line's least time; a bot check on a page
  stopping the run, the same call later pulling only the videos it left; captions refused at the bot check never pulled
  as sound or paid; YouTube's rate-limit answer stopping a run of youtu.be links as the bot check does; a pull waiting
  for a read when the bot check comes never started; the finish note naming the most common failure past an age check;
  and its bot-check clause. The pace's test reads each start where the pace sets it, so a slow box cannot read a gap short.
- `yerk explain transcripts-paced` has the ability, found by asks such as "youtube bot check" and "whole youtube
  channel"; the transcripts entry's Light step and docs/GUIDE.md's Video files paragraph name it.

**Upgrading**: budgets.toml's `[code] lines` rises by 80 to 42,080; an install that keeps its own budgets.toml raises it
too. The tool's entry is unchanged, so no session line moves. Nothing in rooms.toml or yerkd.toml changes. A run under
way at the deploy stops with the daemon, as before, and the same call takes up the rest.

### need-2026-12-06-157 (an Instagram profile's every reel as text)

- `transcripts` takes `path`, a file of video links one a line in the room's folders, beside a profile's link and
  `links`; its run is named for the file, so a second, longer list of the same profile pays only for the new videos.
- An Instagram profile, which lists only to a signed-in reader, is said with the way past it: in a room with the hands
  plug-in's browser, its new `reels` action scrolls the profile's reels grid in the signed-in browser and saves each
  reel's link for `path` (hands' branch need-2026-12-06-157).
- **Upgrading:** budgets.toml's `yerk_tools` 37,883, `mcp__hands__` 14,146, `total` 140,820 and the code ceiling 42,000
  (each with its dated note); an install with its own budgets.toml takes the same lines.

### recall-note-2026-12-06 (the recall ratchet's fall of Dec 6 named, so a deploy is not refused at its edge)

- `yerk deploy` goes through at the recall ratchet's edge again on the install it was written on. On Dec 6 it refused
  a change at the fast tests and passed the same commit fourteen minutes later: the recall bench read 102 of 164 in the
  top six inside that deploy's check, where the four weekly runs before read 104, 104, 104 and 103, one under what the
  ratchet lets by.
- The index did that, not a change. The text read off 841 pictures and extracted from 41 Excel files and 13 PDFs went
  in that week; one answer left the top six for good, still whole in one chunk and twelfth when twelve are asked for,
  and a second left once, while the index wrote a pass, and was back five minutes later. No search or index code moved
  between the two weekly runs.
- A dated note under `[recall]` `drops` in budgets.toml names the fall, as the ratchet asks: a run at 101 or more
  passes while the 104 is among the four runs before, one at 100 is still refused, and the other two kinds of question
  are held as they were. Nothing changes for a room, and no code moves.

### need-2026-12-05-150 (a job card takes a click on a board whose Pay filter only opens a list)

- A room can click a job card on a job board's search results page now, when the board shows a Pay filter: a posting's
  title by label, or by position from a picture of the tab, as on any page. The hands plug-in's browser read a button
  whose whole words are Pay as a pay button wherever it showed, so a board whose Pay filter (a button that opens its list
  of pay ranges) sat above the results was a payment page, and every click on it was refused, your word or not.
- A button whose words make a payment or offer a paid plan makes no payment page now when the page marks it as one that
  opens a menu, a list, a dialog or a panel (`aria-haspopup` with any value but false, or `aria-expanded` either way) and
  it sends no form: its press shows what it holds and pays nothing. Such a button that sends a form (a button inside one
  is a submit button unless the page makes it a plain one), or one that says nothing of opening, still makes a payment
  page wherever it shows, as a card field, a payment frame, a saved card and a payment service's address beside it do.
- The button itself is still never clicked, by its words or by position, your word or not: "is a pay button (its words
  make a payment), and click never presses one, confirmed or not", as an app's Upgrade in its own top bar is. A board
  that writes the pay range it filters by in its search address takes one there. A click whose words are outward, such
  as an Apply button, still asks for your word.
- The plug-in's change is on its branch `need-2026-12-05-150` (935411e, over its main c65cc77): 327 offline cases, three
  new, one of them running the page probe in Playwright's headless shell on board pages it writes, whose Pay filter read
  as a pay button on main. Its tool entries are unchanged, so no budgets.toml line moves. `yerk explain pay-filters` has
  the ability, found by asks such as "click a job card" and "pay filter"; docs/GUIDE.md's Add-ons line names it beside
  `upsell-pages`.
- Tests: the two of tests/test_due_over.py that file a dated note through `remember` (a marked line's road through the
  list file, and a day off filed with `event`) failed with nothing wrong whenever the box's day and Vancouver's differed.
  Their daemon's memory was set to Vancouver's zone and its day log left in the box's, so the note went to one day's file
  and was read back from the other's, never written. The fixture now puts the log in the memory's zone, as the daemon
  itself does, so both name the same day at any hour; nothing a person running Yerk AI notices changes.
- Why: a room asked to read a job board's search results, opening every posting, had its click on a job card refused as
  on a payment page, though nothing on that page spends money. It filed the need and, reading only, opened each posting
  by a search address made narrow for it, rather than click past the wall.

**Upgrading**: merge this before, or with, the plug-in's deploy, which fast-forwards hands-mcp's main to
`need-2026-12-05-150` (935411e). A room clicks such a board's job cards from its next process start after that. Nothing
in rooms.toml, yerkd.toml or budgets.toml changes.

### need-2026-12-05-151 (a room opens a site account for you, or signs in to one, and never sees its password)

- A room can now make a login for a site account it opens for you: `logins`, a new tool every owner room has, with op
  `make`, a name, the sign-up page's address and the user (the email or name the site signs in with). The daemon draws
  the password from the system's randomness and writes it where `/login` writes yours, `NAME.login` in the private
  folder's secrets (0600, in a 0700 folder), and the browser types it by that name into the sign-up's password field
  and its confirm field, so no room, reply or log line ever holds it. Before, a room sent to a sign-up that wanted a new
  password stopped there: it may not choose, type or see a password, and only your own `/login` wrote a login.
- The password: 16 characters unless the site's own rule asks for 8 to 64 (`length`), with both cases, a digit and a
  symbol, or letters and digits only when the site takes no symbol (`symbols` false); a letter first, a letter or digit
  last, no character three times running, and none of l, o, 0, 1, I and O, so you can read it off the file unmistaken
  when you want it on another device. The file notes the day and the room that made it.
- A make never writes over a login: a name already saved, yours or a room's, and a link in its place are refused and
  left as they were, so your own login is replaced by `/login` alone. A bad name, a site that is no host name, an empty
  or multi-line user and a length outside 8 to 64 are each one line, and nothing is written. Only an owner's room lists
  or makes one; a person's room gets one line.
- With no op, `logins` lists the saved logins, yours from `/login` and the ones a room made, by name and site, the day
  each was saved and the room that made it, never a user (`saved` and `/saved` show it to you
  alone) nor a password nor its length. Given a page's address, it keeps to
  the logins the browser types on that page (the login's site or a subdomain of it), so a room on a sign-in page can
  tell whether a login is saved for it. For an account you have whose password is not saved, the words say the ways:
  you save it with `/login`, or the site's own reset sets a new password made this way.
- A made password is looked for as a saved one is: the `seen` tool refuses a picture's words that hold it, the doctor's
  secrets check finds it in a file, and the browser plug-in scrubs it from everything it returns. Sending the sign-up or
  the sign-in is still an outward click that waits for your word.
- The hands plug-in (its own branch need-2026-12-05-151): its `type` refusal for a login name that is not saved now names
  both ways, Yerk's `logins` tool, which lists them and makes a new one, and your own `/login`, where it named
  `/login` alone; the browser entry names a login as a name from that tool, 6 characters shorter, so no budgets.toml line
  moves for it. A new case types a made login, its `saved` and `made` fields beside, into a sign-up's password and
  confirm fields, with no reply or ledger line holding it (320 cases).
- The `site-accounts` entry in abilities.toml says how, so a room asked to make an account answers from it.
- Two writes of one login name at the same instant no longer swap files: before, a room's two makes of one new name, or a
  make beside your own first `/login` of that name, shared one temporary file, so a caller could be told it wrote what the
  file did not hold (once, `/login` said saved while the file held the room's made login). Each write now has a temporary
  file of its own and removes only that one: of two makes one is made and the other told the name is taken, and your
  `/login` always holds what it said. A write the secrets folder refuses is one line back, never an error with a path.
- The hands plug-in, on its branch: a page that prints what you type (a strength meter, a confirm's echo) could hand a
  typed password back to the room spaced, a character a line, in groups, in part or reversed. Now every result from the tab
  the password went into, while the browser has it on that login's site, takes the password out in any of those forms,
  and that tab takes no picture there at all. Every other page still loses the whole password only, so an ordinary word
  that happens to be in your password is not blanked everywhere.
- The fix's tests: 6 new in tests/test_logins_made.py (two makes of one name at one instant, 200 rounds: one made, one
  told taken, no temporary file left; `/login` beside a make, 200 rounds: the file holds yours every time; a temporary
  file a crash left under the old name, never linked nor removed; a folder that refuses the write, one line for make and
  save; a user with a carriage return or 513 characters refused, and the log line holding no user; make's link stays a
  link when a login appears after its check). 8 breaks of the fix, 8 red. The plug-in's suite: 4 new cases, and eleven
  shot cases and the README's count take the new rule (324 cases).
- The tests: 6 new in tests/test_logins_made.py (the wall the room met, walked: no login for the page, one made, listed,
  its file 0600 and no answer or log line holding its password; the drawn password's rules over 1,000 draws; never over
  a saved login or a link, each bad part one line with nothing written; the list with and without a page; an owner's
  room alone, an unknown op one line; the tool on every room's allow list and its entry's six parts), and
  tests/test_hooks_mcp.py's list of the preloaded tools takes `logins` and its schema (twenty-nine tools, beside `saved`). 8 breaks
  of the change, 8 red.
- **Upgrading:** budgets.toml's `yerk_tools` line rises by 1,119 to 37,726 and the session start's total to 140,258, the
  new tool's entry as Claude Code counts it; `[code] lines` 41,823 to 41,954; `[per_message.on_hit] recall` 2,500 to
  2,600 and `[per_message] cap` 6,150 to 6,250, so the answer to "what can you do" still rides whole with this ability's
  name and transcripts's both in. Each has its dated note; an install that
  keeps its own budgets.toml raises them the same way. Attach the hands plug-in at its version with these words.

### need-2026-12-06-152 (an owner room reads each plug-in's code, the checkout its rooms run)

- An owner room reads each plug-in's own code now, the checkout its rooms run. Its Read, Grep and Glob reached Yerk's
  own checkout and each worker's folder, so a room asked to check a plug-in worker's claim about the code its rooms run
  had its Grep of the plug-in's checkout refused; the one copy open to it was the worker's own worktree, which is not
  what runs.
- Every owner room's settings now carry one more read rule for each plug-in: an add-on whose code is a local git
  repository of its own, found as the needs pipeline finds one (a room's mcp server whose command or an argument is a
  file in a git checkout on a branch, never Yerk's own checkout). The rule opens the checkout whole, as Yerk's own is
  opened, so a Grep or a Glob rooted at it is answered: a rule for each entry around its git folder would refuse that
  Grep, and a deny there would reach the room's shell too, which runs git in the checkout. Never an added folder its
  shell could write, and the secrets' denies still beat it.
- Every owner room gets it, sealed or not, whether it runs the plug-in itself or relays a worker's claim about it. A
  room whose privacy is not owner reads its own folders only, as before, even one that runs the plug-in, and a trusted
  room's shell stays walled off it.
- A checkout that holds the private or the state folder is opened around them, each other entry by a rule of its own.
  One inside them is opened nowhere, but an add-on `yerk add` keeps in the state folder's `addons/` folder, which is
  opened whole. A checkout that is or holds the home folder is opened nowhere.
- The mechanics' code line says a plug-in's code is the checkout its rooms run, which the `worker` report names as a
  branch's `repo`, open to an owner room's Read and Grep beside Yerk's own, so a claim on how a plug-in does a thing is
  checked there. New ability entry `plugin-code` (`yerk explain plugin-code`), found by asks such as "read the plug-in's
  code" and "the plug-in's main"; the guide's "Yerk knows its harness" says so.
- The tests: 8 in tests/test_plugin_code_read.py. Five breaks of the change, each red: the rule off (6 red), the rule
  left out of a room's settings (5), the home folder's guard off (1), the `yerk add` case off (1), the mechanics line
  as it was (1). The capped assembly test_uncapped.py compares byte for byte is retaken, the mechanics line its only
  change (the recall part's 2,600 holds the same lines); the budget tests name the new numbers.
- **Upgrading**: nothing to change; each owner room's next process start writes the rule. budgets.toml: the mechanics
  line 9,000 to 9,100 for the code line's clause, the session start's total 139,039 to 139,139, the per-message recall
  line 2,500 to 2,600 and its cap 6,150 to 6,250 (with `plugin-code`'s name in, "what can you do" on a fresh install
  came to 2,513 and rides whole or not at all; a message's recall on a hit may run 100 characters longer), and
  `[code] lines` 41,812 to 41,823.

## 2026-12-05

### a-saved-secret-to-its-owner-2026-12-05 (asked in your own room, a saved card's or login's detail is shown to you alone by a tap)

- Asked in your own room for a detail of a card you saved with /card (its number, expiry or security code) or of a login
  you saved with /login (its user or password), the room can now offer it to you: Yerk AI posts one message in that room
  naming the card or login and the part, never the value, with a button, "Show it to me". Your own tap is answered by a
  message only you see, each value hidden until you tap it, deleted after five minutes; the post then says it was shown.
  If Yerk AI restarts inside those five minutes, that answer stays on your own screen until you dismiss it, and it is
  never in the channel's history. The room's answer says what was offered, never the value, and the value is in no
  transcript, log or ledger. Nothing is ever sent to your direct messages, so a room that reads them never holds a value.
- The button is yours alone and works once: anyone else's tap is told only the owner can use it, and the offer stays
  yours; a second tap, a tap after five minutes, or one in another channel is refused, and nothing is read for it. An
  offer no one taps ends after five minutes, its button gone and a line saying to ask again; a restart keeps each offer
  until then, and a tap after the restart is answered once, as before.
- It is offered only when every message of the room's running turn is yours, typed in Discord, in a room that is yours
  alone. Anyone else's message in that turn, a test webhook's, Yerk AI's own (a job, a note, a worker's report) or one
  from the room's page refuses it, and so does a shared or family room; the room says why. A page or an email read in
  your own turn that makes the room ask can only offer your own secret to you.
- Asked with no name, the room hears what is saved: each card with its brand and last four, each login with its site.
  A name nothing is saved under is said as that, so the room never guesses where a secret sits.
- `/saved` shows a saved card's or login's detail to you alone in a room's own channel, with no room and no direct
  message, and deletes that answer after the same five minutes, with the same exception for a restart inside them.
- The journal and the ledger's gates table count each ask, tap and end (offered, shown, listed, refused, failed, lapsed,
  and /saved's) with no model: the room, the kind, the name and the part only, never a value or the button's token.
- The tests: 37 (63 cases) in tests/test_saved.py, and the tool list's test in tests/test_hooks_mcp.py names the new
  tool. 50 breaks of the change, 50 red.
- **Upgrading:** `[discord] reveal_seconds` in yerkd.toml is optional: the seconds before the answer to your tap (and
  /saved's) is deleted (default 300; 0 keeps it). An offer lives five minutes whatever it says. A live offer is one row
  of `secrets/offers.json` in the state folder (0600, no value); it is gone with the last offer. budgets.toml's
  `yerk_tools` line rises by 1,032 to 36,607 and the session start's total to 139,039, the `saved` tool's entry; an
  install that keeps its own budgets.toml raises both, and `[code] lines` to this tree's count.

### need-2026-12-05-149 (every video on a profile as transcripts, in one run)

- A new room tool, `transcripts`: a profile's link (a TikTok account, a YouTube channel, any page yt-dlp lists) gives
  every video's words in one run, one file a video and one file of them all under transcripts/ in the room's work
  folder. It lists the profile in the turn, says the count and the most it can cost (past US$1 it waits for your yes),
  and runs on in the background; the room is asked a turn when it ends.
- Each video is read the cheapest way: its own captions, free; else its sound alone, streamed into memory (no video or
  sound file is written), glued with other short clips into 14-minute chunks and heard in one pass on Groq when its key
  is there. The first of several chunks is heard at 1x and its files written from that reading, then it is heard at 2x:
  2x is kept for the rest only when the two agree on 90% of words, and a 2x step that fails leaves the run at 1x with
  nothing lost. The pulls run at the lowest CPU and disk priority, 12 at once however many rooms run. An Instagram
  profile, which lists only to a signed-in reader, is said so, and the tool takes the videos' own links in its place.
- One run a room at a time: a second call while the first is still listing the profile or running is told so. A pull
  cut short is a failed video, never part of its sound heard as the whole. With no Groq or OpenAI key the start says
  that only the videos with captions get a file. A stop of Yerk AI mid-run pulls and hears no more: the files written
  stay, the room is not told, and a call on the same profile takes up the rest.
- No sound touches the disk on any site: each pull runs in a folder of its own, and its sound step in one it cannot
  write to. A site that serves its sound in HLS or DASH pieces is streamed through ffmpeg into memory; a site whose
  sound would still be kept in pieces on the disk is a failed video, said so. Only a web address reaches yt-dlp, and
  always after `--`: a channel's tab with none is skipped.
- The cost said before a run counts each clip's sound as its mp3 is, the silence glued after it at its own length, the
  engine's least billed once and the speed check's whole chunk. On every list tried of up to 300 clips it was never
  under what the run booked; where clips shorter than an engine's least are each heard alone between long ones, the run
  pays that least on each such request and can book under a tenth of a percent more. A run started
  without your yes stops hearing before a request would take it past US$1: the files written stay, the videos left
  fail with that said, and the same call with `owner_yes` true hears the rest. A video too big for one request (past
  23.99 MB of sound, the 24 MB a request carries less the silence after it) fails alone and never takes the clips
  glued beside it down, and no chunk glues more than one request carries.
- A call with `links` shows how many on the room's card, and a call while a run with nothing left to do is ending is
  told a run is going, not a listing.
- The tests: 33 in tests/test_transcripts.py, offline (a fake yt-dlp, real ffmpeg, a fake engine; nothing sent, no
  key read), among them the speed check holding, failing and disagreeing, two calls from one room at once, a stop, a
  site whose sound comes in pieces, every program started in a folder of its own, the cost line, a long clip, the
  estimate against what the real run books on 200 lists, a run with your yes heard whole past US$1, and a stop at
  the line that no later, smaller request gets past.
- **Upgrading:** budgets.toml's `yerk_tools` line rises by 1,048 to 35,575 and the session start's total to 138,007,
  the `transcripts` tool's entry, and `[code] lines` by 578 to 41,443; an install that keeps its own budgets.toml raises
  all three. yt-dlp and ffmpeg on the daemon's PATH, as `watch` has them.

### an-event-is-over-with-its-day-2026-12-05 (a day off, a game or a meeting with no hour leaves a room's due list when its day ends)

- A thing that takes place on a day with no hour given (a day off, a holiday, a game, a meeting whose hour nobody said)
  can now be filed as an event: `remember` takes `event`, and the line's mark carries the word, as
  `[due 2026-12-02 event]`. Such a line no longer sits at the top of the list of what is due that a room starts with
  for two weeks after its day: a room is shown it through its own day and not after, as a line filed with an hour is.
- A deadline, a step, an answer or anything else still owed by a day is shown as before: filed by its day without the
  mark, it stays overdue after its day until its outcome is filed. `event` is refused beside `owes` (a thing someone
  owes is never over when its day ends) and with no `due`. A line already on file is read exactly as before, so
  nothing on the list moves the day this ships.
- The `remember` tool's words say when to reach for it: a thing that takes place on its day with no hour given, never a
  thing still to be done, sent or answered by that day, and never a thing the room is not sure of.
- `yerk due` lists the event lines on a day now past under the head of the lines at an hour, now "at an hour or an
  event, on a day now past (no room is shown these):", and `--json` gives each item its `event`. A `recall` whose range
  reaches past today still returns them, and each stays listed for its 14 days, as every dated line does.
- The journal counts each filing by its day alone with no `owes`, an event or not, with no model: the room and the kind
  only, never a day or a word.
- The tests: 15 new in tests/test_due_over.py and 8 new rows in its table of what is over (the mark through `remember`,
  the list file and its load, the part, `yerk due`, a `recall` range, the refusals, the journal line and the tool's
  words). 23 breaks of the change, 23 red.
- **Upgrading:** budgets.toml's `yerk_tools` line rises by 533 to 34,527 and the session start's total to 136,959, the
  `remember` tool's `event` and its sentence, and `[code] lines` by 14 to 40,865; an install that keeps its own
  budgets.toml raises all three.

### command-label-2026-12-05 (a command with no description is asked for one)

- A step row on a room's card says what the step is for in the model's own words: a command's row is the `description`
  the model gave with the call, and with none it reads only "running a command". A model that leaves the description
  off once goes on copying itself: in one install a room's model made 64 commands in a row with none, over two and a
  half hours of cards whose every row read the same, until the session's next compaction.
- Now the hook that runs the gates answers such a command with a note beside its result: the command came with no
  description, so its row reads only "running a command", and from the next command on each one gets a few plain
  words on what the step is for. The command runs as it would have: no refusal, no red row, no line in the room and no
  gate row in the ledger. A command a gate has a word on (a hold, a refusal, a delete moved to the trash) gets that
  word alone, and a command with a description gets nothing.
- Tried on Claude Code 2.1.321 with the model that room runs: six echo commands, the first three asked for with no
  description and the last three left free. With the note the first came bare and the five after it each carried a
  description; with no note all six came bare.
- What it costs: nothing while commands are described, and one note of 228 characters for each one that is not.
- The tests: 1 new in tests/test_gates.py (a bare command, an empty description, one of blanks and code marks alone, a
  described one, another tool, a held command and a rewritten delete each keeping their own answer, no gate row, no
  line in the room, the note naming the row's own words). 12 breaks of the change, 12 red.
- The `[code]` ceiling goes to 40,851: main's 40,846 plus this branch's 5 (daemon.py 1, hooks.py 1, words.py 3).

## 2026-12-04

### need-2026-12-04-147 (a room takes back a message it posted)

- A room can now take back a message it posted in its own channel: `unsend`, a new tool every room has, deletes it
  through the daemon's bot, or with `text` edits it to read that instead, so a part comes out and the rest stays. Before,
  a room asked to take back posts of its own had no way: its Discord reach only read, `send` only posted and
  `delete` removed files, never messages, so the posts stayed up. Each message is named by its id (as `send` returns
  it, or the [m:] on its day-log line) or its link, up to 20 a call, and each is taken back on its own: one that cannot
  be is said in one line and the rest still go.
- Discord's own word decides whose a message is: it is read in the room's own channel first, and only the bot's own post
  there is touched, never a person's message, a post in another channel (the one the room watches included) or a card
  still in use, which its turn or worker settles. The ledger then decides the post is the room's own words, a part of
  its reply or its `send`: the code posts in the room's name through the same bot, and a gate's hold notice (the exact
  text the approval word releases), the held call's file after it, a texting card (the draft the owner's word sends),
  another notice and a kept card are each refused in one line and left as the owner saw them. An edit's words meet the
  rules a send's words meet (the paste rule, then in a turn the sheet and said rules), so an edit is no way around them:
  those checks moved out of `send` into one place both call, and `send` behaves as before.
- A send another room made into a room's channel is that room's words, not this one's (found at the deeper check, on the
  running daemon): `send` files a post under the room it lands in and keys it by the turn of the room that sent it, so
  it read as the room's own send, and the room could delete it or rewrite it. It is now refused in the same one line,
  while that turn still runs and once it is over. The room that sent it reaches its own channel only, so through this
  tool nobody takes such a post back yet.
- The day log keeps the words taken out, as the record recall reads, and files what became of each post under its id
  the way an edit is filed; the ledger keeps a row for each (`unsend` or `unsend-edit`). The answer tells the room to
  say what was taken back and never the words taken out.
- The `unsend` entry in abilities.toml says how, so a room asked to delete or edit its own message answers from it.
- The hands plug-in (its own branch need-2026-12-04-147): its `discord` tool, which only reads, now names Yerk's way
  when a room asks it for a write: an edit or a delete names `unsend`, a post names `send`. Its own words said editing
  and deleting were not built, which is where the room that filed this need stopped; they now name the same two tools
  in fewer characters, so no budgets.toml line moves.
- The tests: 23 new in tests/test_unsend.py (the wall the room met, now a tool every room is handed with no gate; posts
  of the room's own taken back by id and by link with their words kept in the day log; an edit with its old words kept;
  a person's message, a post in the watched channel, an open card and a gone id each refused while the rest go; an
  edit's old fenced block turned back once by the paste rule as `send` turns it back; each miss in words with nothing
  touched; a gate's hold notice, its held file and a texting card each refused, with `text` and without, and left as
  the owner saw them while the room's own send beside them goes; a send another room made into the room's channel
  refused while that room's turn runs and once it is over, with `text` and without, while the room's own sends go, of
  the turn it is in, of one long over, a file and a voice note's words; twenty taken in one call and a day-log edit's
  id naming its post; a kept quiet card, a part never marked sent and a part filed under another room each refused, a
  post gone between the read and the delete said gone, and nobody's message passing for the bot's own with no bot user
  known; each new line's words in the prompting guide's shape),
  and tests/test_hooks_mcp.py's list of the preloaded tools takes `unsend` and its schema (twenty-six tools).
- **Upgrading:** budgets.toml's `yerk_tools` line rises by 676 to 33,994 and the session start's total to 136,426, the
  new tool's entry as Claude Code counts it; `[code] lines` 40,734 to 40,846. Each has its dated note; an install that
  keeps its own budgets.toml raises them the same way. The bot needs no permission past the ones it was invited with.

### card-thinking-again-2026-12-04 (the card says thinking each time the model thinks)

- A room's card now says "thinking" on its top line every time the model is thinking, not only before its first words
  of a turn. Until now the model's first sentence took the top line and stayed there until its next one, so a model
  that thought for a long while between two steps showed nothing of it: on Dec 4 a card stood on the model's
  last sentence, five finished steps under it, through 104 seconds of thinking. Now the top line goes to "thinking" when
  the model starts to think and back to its last words when it stops, or to its new words when it writes some, on an
  owner room's card and a `card = "steps"` room's alike. A room with people on the short card keeps it as it was.
- A line Yerk AI itself puts on the top line holds through the thinking as before, until the model's next words:
  "still on it, moved to account two", "your message after the failed one", and "shortening the conversation first"
  until the compaction ends.
- A thinking block the stream never ends (a model call cut off and asked again) now ends at the next call or the next
  block, so "thinking" cannot stay up over the model's words. In one install's kept streams that happened 3 times in
  9,378 thinking blocks, each put right by the next call's own thinking block.
- What it costs: a card is still edited at most once a second. The turn above, replayed from its stream under that
  rule, went from 27 edits to 31.
- The tests: 1 new in tests/test_card.py (thinking over the model's own words after a step and the words back at the
  block's end, new words in their place, no edit for the token counts and empty thinking deltas the stream sends about
  once a second, each of the three harness lines holding, thinking text putting the words back with the panel's line
  under them, and a block never stopped ending at the next call and at the next block). 9 breaks of the change, 9 red.
- The `[code]` ceiling goes to 40,734: main's 40,729 plus this branch's 5, all in card.py.

### need-2026-12-04-146 (why a branch has not reached GitHub)

- A room asked why a worker's branch has not reached GitHub can now say whether the box's GitHub sync held it back, and
  why. `github_state` used to show only that Yerk's checkout held commits GitHub lacked: the sync, which pushes each
  commit to GitHub, keeps its own log in the box's own folder, where no room reads, so a room could not tell a branch
  held back from a sync that had not run yet. Now, while the checkout holds commits of the branch that GitHub lacks and
  `[needs] sync_log` names that log (a JSON line for each repository on each run), the answer has `sync`: when the sync
  last ran and what it did with the branch. Held back, with the commit it held, each class the box's public gate found
  there (with what it means where that is known: an address shaped like an email, an author or committer not the
  repository's own identity, a word on the owner's private list, words quoted from the need's own ask; never the words
  it found) and since when the runs have held it; not run since the branch's head was committed; its newest run failed,
  in its own words; diverged and left for a person; pushed; or named nowhere. It reads the log's newest lines only, a
  branch GitHub holds whole reads no log, and nothing more is asked of GitHub.
- The `held-branch` entry in abilities.toml says how, so a room asked why a branch is not on GitHub, or whether the
  sync held it back, answers from it.
- The tests: 4 new in tests/test_github_state.py (the wall the room met, a branch ahead of GitHub with no word on why,
  is now the sync's hold with its commit, class and since when, asked by name and by pull request number, other
  repositories' runs and lines that are no JSON skipped and nothing written; each other state, a class that is no
  class's name never said; the log's ends: no setting, no file, a folder, no run of the repository, a branch GitHub
  holds whole or only behind it, a run known by the repository's name, a long log read from its end; and what the
  deeper check broke with no test failing: a run that held only other branches, one named as this branch and a
  character more, a class with anything behind it, a line that is JSON and no object, a run that pushed and then left
  the branch diverged, a run known by the checkout's path alone, a failed run's words past the width, a log that
  cannot be read, a head amended later, and a branch GitHub has never had) and 1 in tests/test_abilities.py;
  tests/fixtures/uncapped-capped-assembly.json is retaken, the recall part's 2,500 holding one more of the room's own
  lines on the topic in both of its messages.
- Tests only: nothing Yerk AI does changes. The two tests of tests/test_texting_link.py that take the link down and
  bring it back now wait until it counts itself connected again, not only until it has taken the row the stub bridge
  kept for it (box-ci red on py3.13 at this branch's head d1c182a). The link takes that row inside its connect, at
  that chat's `watch.subscribe`, and counts itself connected and saves `up` only once every chat's is answered, so a
  poll that came between the two found the second chat not yet asked for its tapbacks
  (`test_the_link_asks_for_tapbacks_on_every_chat_at_a_first_start_and_a_reconnect_and_a_history_holds_none`, the red
  one) or `up` not yet saved (`test_link_starts_from_the_newest_row_and_a_restart_replays_from_its_cursor`). With the
  event loop held 30 ms at that moment, each was red in 10 runs of 10; with the new wait, in none of 10, and a link
  that leaves a chat unwatched at a reconnect, or never saves `up`, still turns them red.
- **Upgrading**: yerkd.toml takes `[needs] sync_log = "<file>"`, the file your box's GitHub sync appends a line to for
  each repository on each run, read at the daemon's start; without it `sync` is one line naming the setting.
  budgets.toml: `[code] lines` 40,623 to 40,729, and the per-message recall line 2,400 to 2,500 with its cap 6,050 to
  6,150 (on a fresh install "what can you do" came to 2,411 with this entry's name, and it rides whole or not at all),
  each with its dated note; an install that keeps its own budgets.toml raises them the same way.

### a-mail-watch-2026-12-04 (a room that emailed someone for you is told when the answer lands)

- A room that sent an email in your name can be told when the answer lands, within minutes and with no model run while
  it waits: a watch (a script job with `deliver = "tell"`) whose line is `yerk mail-watch` reads the headers of new mail
  in your Gmail's inbox and spam box each run, and prints nothing until a mail answers an email that room sent. The
  `schedule` tool's words now tell rooms to wait for an answer this way, never with a timed look at the inbox later.
- `--from` (an address, or a domain written as `@example.com`) and `--subject` name other mail to be told of; `--show`
  prints what matches in the last two days once, by hand, and keeps nothing, and is refused on a job's own line, where it
  would tell its room the same mail at every run. It costs nothing: no model and no paid call.
- The watch reads headers only, over the login the `email` tool sends with, and never changes the mailbox: nothing is
  marked read, moved or deleted, and no mail's body is fetched.
- What the room is told holds no word of the sender's (no name, address, subject or text), only where the mail is and
  what it answers, so the room reads the mail with its mail reader before it repeats any of it. Each mail is told once.
  A failure (no Gmail login, a refused one, the ledger unread) alerts the ops room as any script job's does; a mail
  server out of reach alerts from the third run in a row.
- `[gmail] host`, the mail server `yerk import gmail` already read from, is now listed in docs/settings.md.
- **Upgrading:** budgets.toml's `yerk_tools` line rises by 367 to 33,318 and the session start's total to 135,750, the
  `schedule` tool's words gaining that sentence, and `[code] lines` by 333 to 40,623; an install that keeps its own
  budgets.toml raises all three.

## 2026-12-03

### a-watch-asks-the-web-2026-12-03 (a room can be told once when the web says a thing has happened)

- A room can be told when the web says a thing has happened without a worker run each time it checks: a watch (a script
  job with `deliver = "tell"`) whose line is `yerk web-watch "Has X been announced?"` makes one web search a run and no
  model call, and prints nothing until the search engine reads the answer to that question as yes at or above its line
  (`--line`, 0.9 unless given). The `schedule` tool's words now tell rooms to set such a thing up this way, never as an
  agent job.
- A check costs one Exa search, about 0.7 US cents, booked in the ledger as `web_watch`, and nothing once the watch has
  spoken. It needs the web plug-in's Exa key and node on the daemon's PATH (`yerk explain web-watch`).
- The room is told once: one line with the reading, the question and at most three site names, never a page's own words,
  saying it is a search engine's reading and not a fact, so the room looks before it repeats it. The watch then never
  searches for that question again, and its job can be removed. A failure (no key, a failed search, a question the
  engine will not read as yes or no) alerts the ops room as any script job's does. `--show` prints the reading once by
  hand.
- The open-loops ability's line on a session start and `yerk due`'s help now say what the last change made the due list
  do with a line at an hour on a day now past.
- **Upgrading:** budgets.toml's `yerk_tools` line rises by 299 to 32,951 and the session start's total to 135,383, the
  `schedule` tool's words gaining that sentence, and `[code] lines` by 21 to 40,290; an install that keeps its own
  budgets.toml raises all three.

### an-hour-is-over-with-its-day-2026-12-02 (a meeting or a booking leaves a room's due list when its day ends)

- A meeting, an appointment or a booking filed with its hour (`due` with a time and no `owes`) no longer sits at the top
  of the list of what is due that a room starts with for two weeks after it took place: a room is shown it through its
  own day and not after, so the things still to come are no longer pushed off that list's end. The rule is read off the
  line's own form: no room has to do anything, and nothing on file changes.
- `yerk due` lists such lines under a head of their own, "at an hour, on a day now past (no room is shown these):",
  between "overdue:" and the coming days, and `--json` marks each item `over`, so how many finished things sit unclosed
  is one read. A `recall` whose range reaches past today still returns them, and each stays listed for its 14 days, as
  every dated line does, until its outcome is filed or the days pass.
- A thing filed by its day alone, and anything with `owes`, stays overdue until its outcome is filed, as before. The
  `remember` tool's words now say which form to file: a thing still owed after its day (a deadline, a step, an answer)
  is filed by its day alone, its hour in the words.
- **Upgrading:** budgets.toml's `yerk_tools` line rises by 232 to 32,652 and the session start's total to 135,084, the
  `remember` tool's words gaining that sentence, and `[code] lines` by 10 to 40,269; an install that keeps its own
  budgets.toml raises all three.

## 2026-12-02

### a-moved-room-posts-no-reset-notice-2026-12-02 (a room moved by `yerk room freshen` posts no new-session notice)

- A room moved to a fresh session posted, at its first message there, the notice a lost session gets ("new session in
  this room", "earlier messages are not in it", "memory carries on"). For a moved room that is false: its summary and its
  last reply ride that first message. The notice is for a session lost, not one asked for, as with /new: a new session
  that starts while the room's seed waits is recorded as `moved` in the gates ledger and nothing is posted, also at a
  second move after `--back`. A session lost later, with no seed waiting, is told as before.

### need-2026-12-02-145 (a text into a group chat you already have)

- The `text` tool posts into a group chat you already have. A room names everyone in it but you, their numbers or
  addresses comma-separated, and the text is held with its first line "to: the group chat with" those people. On your
  word the Mac's bridge lists your chats and the text goes, by that chat's id and in its own service, into the one with
  exactly those people: a number in any spelling, an address in any case, your own handles never counted, and of two
  chats with the same people the one written in last, which reaches the same people. Before, `to` took one number or
  address, so a group chat could not be named at all.
- Never a new group and never a chat with one person more or less: with no such chat, or a list of chats the bridge did
  not give, nothing is sent and the room is told why. A part that is not a number or an address, or one person named
  twice, is refused before you are asked.
- **Upgrading:** budgets.toml's `yerk_tools` line rises by 121 to 32,420 and the session start's total to 134,852, the
  `text` tool's words gaining the group chat, and `[code] lines` by 69 to 40,259; an install that keeps its own
  budgets.toml raises all three.

### a-cut-off-download-never-eats-the-message-2026-12-02 (a file whose download breaks off no longer loses the message it came with)

- A message with files: when one file's download from Discord was cut off part way, the message was never handed to
  its room. No turn, no card and no notice, only the reaction on it, until the next restart ran it. A download cut off
  or timed out is now fetched once more. If that fails too it is a missing file like any other: the room says
  `could not fetch NAME`, and the message runs with the files that did arrive.
- Nothing that goes wrong while a message is taken leaves it unanswered without a word. A reaction or typing signal
  that cannot be posted no longer holds the message. A fault in saving its files runs it with each file named as not
  fetched. Anything else is said under the message (`not answered: it failed on the way in`, `send it again`) and the
  message is ended; when that notice cannot be posted either, the next start runs the message.
- The day's log failing to take a message's line no longer stops the message.

### a-sign-in-prompt-tries-the-free-browser-first-2026-12-02 (a page read as a sign-in wall tries the machine's own browser before the paid one)

- `web_fetch`: a page the plain fetch read as a sign-in wall went straight to the paid browser, past the machine's own
  two. amazon.ca's product pages read that way (the product's own page, with a thin article and "Sign in to continue" in
  a widget, no password field), so each was a paid read with proxy data, and no login was saved anywhere. A sign-in
  verdict now goes on to the free browser like any other wall. Where that meets the wall too, the paid ladder starts at
  its browser as before, since a fetch cannot sign in. A host whose saved browser profile holds a login you made can
  still go straight there: list it in the plug-in's `l3FirstHosts`.

### a-room-moves-to-a-fresh-session-2026-12-02 (`yerk room freshen ROOM`: a room moves once to a fresh session, seeded with its summary)

- A room whose session began with the recall pack in its start (before the pack moved to a session's first message) keeps
  that start, and that day's pack, for good: every request sends it, and no compaction cures it, since a copy carries the
  old start over. `yerk room freshen ROOM` asks for one room that its next compaction on a copy is not taken: the copy's
  summary and the room's last reply before it ride the first message of a fresh session on today's start, with what was
  said meanwhile, a recap when due and the recall pack, ahead of the message's own text. That first request is written
  whole once, with nothing read from the cache. Nothing moves until the command names a room.
- The copy compacts at once when the room is quiet, else as its running turn ends, whatever its size; the ask survives a
  restart. One plain line answers; it refuses, saying why, a room with no session, one whose session began without the
  pack ("nothing to freshen"), one with /new or a move pending, and a second ask. A copy whose own compaction left no
  summary in its transcript (an older one in it does not count) is taken as before and the ask waits for the next copy;
  /new drops the ask and a waiting summary.
- An ask makes at most three copies of its own, ten minutes apart; after that the room is moved at the next copy its own
  size makes, and asking again counts three more. A room near Claude Code's line still gets its own compaction, never the
  ask's copy in its place. `yerk room freshen ROOM --back` before the room has moved withdraws the ask.
- The summary waits for the first message the new session answers: a rate-limit hop or a failed first turn carries it to
  the session the room lands on, never twice to one session. A failure writing the move takes the copy as before, with no
  notice, and the ask stands. What the old session was still owed from an earlier copy rides the summary, and goes back to
  the old session with `--back`. `yerk room compact ROOM` is refused, saying why, while a move is pending.
- The ledger row of a move keeps the outcome `compacted`, its note `copy moved:` with the compaction's seconds, the
  summary's characters, the turns that overtook it and the tail's characters. The prompt hook searches the message
  without the summary block, as it does without the pack.
- `yerk room freshen ROOM --back`, never mid-turn and for 14 days from the new session's first answer (a room that stays
  quiet keeps its way back until then), binds the room to the session it was moved from and says how many turns the room
  answered since the move, which the old one does not hold. Meanwhile the old session's kept start
  is never pruned and neither transcript is removed, by the daemon or by `yerk retention` under a shorter
  `[retention] transcripts`; after that the daemon removes the move's record and the copy's transcript. `yerk map ROOM`
  says the day the room moved and the way back's last day, or, before the new session has answered, that its 14 days
  start then. A /new asked before `--back` goes with it, and the way back is one step: a second move replaces the first
  one's.
- A pack, or a summary, that Claude Code took before a daemon died and whose receipt the room never read is no longer
  written again to that session: its transcript holding it removes the mark instead.

### add-step-own-tables-2026-12-02 (`yerk add` refuses a table of the core's and says what ended its tests)

- An add-on whose entry brings a table the core reads from yerkd.toml (`[deploy]`, `[texting]`, `[gates]`, any table
  the settings page lists) is refused whole, before anything is installed or written and in a dry run too, whether
  yerkd.toml holds that table or not: "its table [deploy] is the core's own: an add-on brings its own tables, never one
  the core reads". Before, an add-on could write `deploy = { wall = false }` into a yerkd.toml with no `[deploy]` and
  every later deploy ran its checks with no wall. The set is the settings page's own, so a table the core gains later is
  refused the day it is documented. A table yerkd.toml holds that is not the core's keeps its words
  ("yerkd.toml has [NAME]").
- A settings table's name and each of its keys is one plain word (letters, digits, `-` and `_`), and each entry is a
  table: "its settings name 'deploy.sub' is not one plain word: letters, digits, - and _ only". They are written into
  yerkd.toml as they stand, so before, a name or key that held a line break and a table head wrote `[deploy]` under the
  add-on's own table while the step said it wrote the add-on's table alone, and an entry that was no table ended the
  command with a traceback. What an add-on's entry names is now what yerkd.toml gets.
- With `[deploy] wall = false`, an add whose tests ran plain and failed now says "tests ran with no wall: [deploy] wall"
  too, the line before the last, as a passing one and the deploy's card do.
- An add whose tests the memory ceiling ended says "its fast tests ran out of memory: stopped at the memory ceiling, 4G",
  and one a signal ended "a signal ended its fast tests: signal 11, SIGSEGV", in the deploy card's words and order (the
  time limit first). One that printed nothing on stdout gives the last line of its error output, paths cut, in place of
  "no output".
- **Upgrading:** budgets.toml's `[code] lines` rises by 38 to 39,641; an install that keeps its own budgets.toml raises
  it. An add-on already installed is not read again; one that wrote a table of the core's is taken out with `yerk remove`.

## 2026-12-01

### pack-rides-the-first-message-2026-12-01 (the recall pack rides a session's first message, never its start)

A room's start is kept for its session's life, so the recall pack (what is due, the room's filed items of the last 14 days,
its open commitments) went stale in it: a session that ran two weeks carried the pack of the day it began, on every request.
The start now holds six parts and nothing dated. The pack rides the first message of a fresh session and of each adopted
copy, whole, built when that message is written; the room's folder says which session is owed one, so a restart before
that message keeps it owed, and the mark goes when Claude Code has taken the message. The prompt hook reads the message
without its pack. `yerk map` shows the start's six parts and a table of its own for the pack as built now; the morning diff
keeps the pack under a key of its own, never a finding. `yerk room new ROOM` asks for a fresh session as /new does.

**Upgrading:** a running room keeps its start, pack and all, until it starts fresh; `yerk room new ROOM` is how the owner's
side asks for that. budgets.toml: the pack's line left `[session_start.appended]` for `[first_message]` (`recall_pack`, with
`due` inside it), and the session start's `total` went down by the pack's 6,000; a copy you keep of budgets.toml takes the
same lines.

### check-says-what-ended-it-2026-12-01 (a deploy's check says what ended it, and starts on uv's own Python)

- A deploy check the memory ceiling ended says so in place of "failed": "the fast tests ran out of memory" (or an
  add-on's by its name) and "stopped at the memory ceiling, 4G", in the shape of a check past its time limit. The word
  is systemd's own for the check's unit, never read from the check's output. A check a signal ended (a segfault in a
  test) says "a signal ended the fast tests" and the signal by number and name, "signal 11, SIGSEGV". Both still ledger
  "tests failed", so no reader of the deploys rows changes.
- A check that plainly failed and whose output holds no failing test's line gives the last line of its error output as
  the reason, each path cut to its last name: a check that could not import says so where the card gave no reason.
- A check's unit is no longer dropped by systemd the moment it ends (`--collect`): a check that ends 0 leaves nothing,
  any other end has the unit's result read once and is then reset, and a check stopped by a fault or Ctrl-C is stopped
  and reset, so no `yerk-deploy-check-*` unit stays loaded. A read or a reset that fails changes nothing else.
- A check now starts from an environment on uv's own Python (what `uv sync` makes when uv picks its own interpreter):
  the link uv keeps for each minor version (`cpython-3.13-<platform>`), which the venv's `python` goes through, is
  brought back read-only by its own path, so the unit no longer answers 203 and the card no longer points at the
  setting that takes the wall off. Only the links on the way to the interpreter come back, never one in or through a
  `secrets/` folder, and only a link whose target the unit already reads: a link above the tree never brings the
  tree's siblings in. A 203 that still happens says the unit could not run its interpreter.
- An environment whose packages are links out of its own folder (uv's symlink link mode) still cannot be read behind
  the wall: the install's docs now say so beside `uv sync`.
- **Upgrading:** budgets.toml's `[code] lines` rises by 84 to 39,410; an install that keeps its own budgets.toml raises
  it.

## 2026-11-30

### summary-lines-on-filing-2026-11-30 (a filed fact comes back with the summary lines on the same thing)

- A room that files a fact with `remember` may be shown up to five older summary lines on the same thing, as `older` in
  the answer: bullets of a fact file no room filed (a card line the night's curation wrote, a line written by hand or
  brought in from another system), which say how things are with no date of their own, so one can go on saying a state
  that has since flipped. A line comes back when it names every word of the filing's `about` and shares two rarer words
  with the fact or with a line it corrects. Nothing is retired for it: the room retires a line by calling again in the
  same turn with the same text and `replaces` naming it, and a line that still holds needs nothing. A filing with none
  answers as before.
- A second call of the same turn with the same words, `about`, `until` and date is the same filing, whatever it replaces:
  no second line is written in a card or a day log, and the lines it names are marked by the first call's cite. The
  daemon's log says how many lines a filing came back with and how many a second call marked, never a word or a cite.
- The test of the texts a room is told also reads the four it missed: `remember` and `seen`, registered by a call, and
  `recall` and `read_memory`, whose words are a constant.
- **Upgrading:** budgets.toml's `yerk_tools` line rises by 216 to 32,299 and the session start's total to 140,731,
  remember's text gaining one sentence; an install that keeps its own budgets.toml raises both.

### need-2026-11-30-144 (the browser plug-in gains a sixth tool: the session start's budget)

- The plug-in that drives the browser, kept outside this repository, gains a sixth tool, `applied` (its branch of the same
  name): a room's shell reads the box's workspace and writes only its own work folder, so a file the box keeps there was
  out of a room's reach to add to, and the plug-in's own process, outside the room's sandbox, now runs that file's own
  tool. No code in this repository changes.
- **Upgrading:** budgets.toml's `mcp__hands__` line rises by 1,102 to 13,741 and the session start's total to 140,515,
  the new entry as a room sends it; an install that keeps its own budgets.toml raises both. A room calls a plug-in's
  tool only once its allow names it, since a room's headless process refuses any other: an install whose plug-in
  carries the tool adds `mcp__hands__applied` to `[defaults] allow` in its rooms.toml beside the other `mcp__hands__`
  names, and to `worker_addons` too where a worker should call it, then restarts yerkd, which reads rooms.toml only at
  its start.

### told-texts-no-flips-2026-11-30 (a test fails when a text a room is told states a fact that can flip)

- Nothing changes for a person running Yerk AI unless they write the words a room is told: a tool's docstring in
  `yerk_ai/mcp_server.py`, a tool's or a parameter's description in the web plug-in, `yerk_ai/mechanics.md`, or an
  ability's `what`, `how`, `needs`, `free_path` or `why_not`. A sentence can outlive the fact it states, so
  `tests/test_told_texts.py` reads all of them and fails on six shapes of a state of the world said as a word: who can see
  a repository, "currently" and its kind, a build said as pending, "the only" and its kind, an account named by its
  number, and an amount. Its message names the file, line, key, shape and words, then the three ways out: move the state
  into a value the code reads when the text is used; give the sentence its day, an ISO date in the same sentence (not for
  an account or an amount); or, when the sentence says what the code does and states nothing about the world, put
  `# flips-ok(<shape>): <reason>` (`//` in the plug-in) on the line directly above it, the reason five words or more. An
  amount passes only when the test's table ties it to the constant the code charges by (US$1 is the transcription
  gate's), so a change of that constant fails until the sentences follow.
- Rooms are told the same things with other words in two places: the settings tool's example asks for "my other account"
  in place of an account by its number, and `web_research` says "About US$0.10 a run at medium". Its prices are read off
  the table a run is booked at (`PRICE` in the plug-in's research.mjs), so a changed price changes what a room is told.

### map-kept-parts-by-their-tags-2026-11-30 (`yerk map --wire` splits a kept start where each part opens)

- `yerk map ROOM --wire` names each part the room's kept start holds at another size than the map builds now. For a start
  kept before its sizes were, it looked for the first line each part has now. The recall pack's first line now is its dated
  block's, which holds the minute it was built and is newer than those starts, so no kept pack was ever found and the part
  before it was given the pack's characters: a room's `rules` read at five times their size, its pack as not known. The
  pack is now found by the tag its blocks open with (`[due]` or `[recall pack]`) or by a file it cites, whichever comes
  first, and a part whose stretch may hold another part's characters (the part before one that is not found, or one holding
  another file's head) reads `as sent, not known` in place of a number. A start kept since sizes are kept is read as before,
  and nothing a room is sent changes.

### map-reads-what-a-room-sends-2026-11-30 (`yerk map` and the morning diff say how old what they read as sent is, and build the recall pack the daemon builds)

- Claude Code writes one request shape a session, at its first request, however many times the process restarts. `yerk
  map` showed it as "as sent" with no date, so a deploy that grew a tool entry was invisible there until the room started
  a new session. The map and `--wire` now print one line under the parts as sent: the first request's date and time in
  the install's zone, the Claude Code version that wrote it, and how many deploys were proven since (a proven one only,
  and none at the same second; no ledger, no count). A count above none is followed by why it matters: a resumed process
  writes no new shape, so Yerk's own tool entries may have changed since.
- The word `stale` is kept for the one case the transcript proves: its newest row names another Claude Code version than
  the shape's. Then the line ends `stale: sent by Claude Code <old>, this session now runs <new>`, the budget test's
  warning says `as sent, stale`, and the morning diff's line for the room ends `, stale`. A stale room is still counted.
- A session that has sent no shape yet (a compaction's copy, just adopted) is read at the newest shape among the room's
  own other transcripts, in its own projects folder under each account, newest file first, never another room's; the
  line says it is an earlier session of this room. A room that never ran is read at its lines as before, except that a
  plug-in's line counts only when the room's own `mcp` table gives it that server, and reads 0 otherwise. On three
  mornings the diff had shown red lines for rooms that had sent nothing of the kind.
- `yerk map` and the morning diff build the recall pack the daemon builds (its filed items and what is due, as that
  room's own reader in its own scope), where they used to read the layer's newest daily notes. The daemon's own pack goes
  through the same function. A command has no turn in flight, so it leaves no message out of the pack.
- With the true pack an uncapped install's rooms are far past the total line, so on an uncapped install the morning diff
  says a room or a Claude Code part past its line on a plain line (`<size>, uncapped` for a room, `<size> > <line>` for a part: short, so a room's name fits) that is never a
  finding. A capped install's lines and findings are as before. The recall pack still makes no finding by itself, so the
  first morning after this change reads no part as grown.
- A fresh session's kept start (`starts/<id>.json` in the room's state folder) also keeps when it was built and each
  part's size. A resumed or copied session carries both over unchanged. `yerk map` says, in one line, the day the room's
  start text was built (`on or before` a day for a session begun before this change) and that a resumed or copied session
  keeps that text, so its recall pack holds nothing filed since. `--wire` names each part the session was given at
  another size than the map builds now, with both numbers, where it used to print one note with two totals.
- **Upgrading**: budgets.toml's `[code] lines` rises with this change (its dated note says by how much). Nothing to do in
  rooms.toml or yerkd.toml.

### backfill-on-an-account-2026-11-30 (`yerk pictures backfill` can name the account, the model and the thinking level its workers run on)

- `yerk pictures backfill ROOM` reads the pictures a room holds with no sidecar through Yerk workers, a batch of 20 at a
  time, and each batch ran on the room's own account and model. On an install where the owner talks in that room all
  day, the backfill spent the allowance those conversations use, on the room's model, for work a small model can do.
- It now takes `--account NAME`, `--model MODEL` and `--effort LEVEL`, each optional and each alone. `--model` takes an
  alias or a full id on the install's list and runs on the account the room would use for that model; `--account` keeps
  the room's own model; `--effort` keeps the account and the model. With none of them, everything is as before: the
  room's own account and model, and the level every worker gets ([workers] effort, else the machine room's).
- Every batch of the run goes on with what the first was given. A run a daemon before this change started goes on at
  its next batch on the room's own account and model, as it began.
- A name that is not there is refused, and nothing starts: an account off accounts.toml or a level that is none says so
  with the list of accounts or levels, and a model off the install's list with the list as the room's own model command
  gives it. The command exits 1, no worker row is made, nothing is posted in the machine room, and the same command with
  a right name starts at once. A wrong name never runs the batch on the room's own account or model instead.
- `--dry-run` lists and starts nothing whatever it names, and a person's room is refused as before. What a worker reads,
  what a sidecar holds and where it is written are unchanged: a picture reaches the model only through the worker's own
  Read, on whichever account and model it runs.

**Upgrading:** nothing to install or change beyond the new code. budgets.toml's `[code] lines` rises from 38,969 to
38,992.

### ability-names-missing-program-2026-11-30 (an ability whose program is not on the machine says which one, where it said "on")

- An ability's state in `yerk abilities`, `yerk explain`, the "what can you do" answer and the paragraph a room gets when
  a message names it read "on" as soon as its key was there, or always for a free one, whether or not the program its
  code runs was installed. On a machine without TeX Live, `yerk explain latex` said "on", and a room asked to compile a
  .tex said yes and then failed.
- Now a built ability names under `programs` in abilities.toml the programs its code cannot work without, as the code
  looks them up: latex latexmk, pdflatex and bwrap; render soffice or libreoffice; live-page bwrap; transcribe ffmpeg;
  voice_note, video-file and discord-video ffmpeg and ffprobe; watch yt-dlp, ffmpeg and ffprobe. One that is missing
  turns the state to 🟠 "ffmpeg not on this machine", naming each one missing (`soffice or libreoffice` when either
  would do), and a key ability missing its key too says "needs <provider>; ffmpeg not on this machine".
- The programs are looked up on the PATH the running yerkd has, since its children run them: inside the daemon its own;
  from the command line the running daemon's environment, or its unit's `Environment=` from systemd when that cannot be
  read (from a sandboxed shell); with no daemon running, the shell's own. Each is looked up, never run.
- An ability whose program is found by more than a PATH lookup (page-picture's Chromium, the page opener of page-switch
  and show) names none yet, and a described ability or an add-on is as before.
- The "what can you do" answer says once that a program is not on the machine, for every ability missing one, without
  the programs' names, and leaves an ability that also lacks its key under its key. With the names in it, an install
  with no key and none of the programs had the answer at 2,606 characters against a recall cap of 2,400, and the room
  got no answer at all. Each ability's own line and paragraph still name its programs.
- A test reads the code for every program it looks up by name, and fails on one that is in no ability's `programs` and
  not on its short list of programs that belong to no ability, and on a listed one that nothing looks up.

**Upgrading:** nothing to install or change beyond the new code. budgets.toml's `[code] lines` rises from 38,903 to
38,969. On a box without one of those programs, the ability's line now says so: install it to have the ability.

### recover-each-row-2026-11-30 (a message a restart left unanswered that Discord does not give back is tried once more, then said in the room, and never stops the rest of its room's recovery)

- At a start, each room's recovery reads back from Discord the messages a restart left unanswered and hands them to the
  room again, then runs what arrived while yerkd was down. Only a deleted message was handled there: any other failure of
  one read (a Discord server error, a timeout, a network fault while a file was saved) ended that room's recovery at that
  message. The messages after it were neither run nor ended, what came in while yerkd was down was not run, nothing was
  said in the room, and since a message's attempts count only the turns it started, the same message could stop the same
  room at every start.
- Now each message is its own step. One that fails is passed over for the moment, the rest are run and the channel's
  catch-up runs; then it is tried once more, in the order the messages came. A short fault at the start heals this way
  with nothing said, and the message runs as it would have, marked as run again only when a turn of it had started
  before the restart. It runs after the newer messages and after what arrived while yerkd was down.
- A message that fails that try too gets one notice in the room, posted for it as the two-attempt notice is: "not
  answered: sent before a restart", then "could not be read back; send it again". Only then is it ended, the ledger's
  note naming the kind of failure. When the notice cannot be posted either, the message stays open and the next start
  tries it again, so none is ended without the room hearing of it. A message in a watched channel has its notice in the
  room's own channel, since the watched one is only read.
- A failure while removing the old process's cards or while posting the replies a crash left unconfirmed is now a log
  line, and the messages are still walked. A channel that cannot be reached at all is as before: its room is passed over
  with its warning and the others go on, and a catch-up that fails still gets that warning once the second tries ran.
- The warnings name the kind of failure beside its text, "not recovered after the restart: TimeoutError" where the line
  once ended at its colon. No log line holds a message's words or its sender's name: the room, the channel's id, the
  message's id and the failure.

**Upgrading:** nothing to install or change beyond the new code. budgets.toml's `[code] lines` rises from 38,836 to
38,903 for each message's own step, the notice and the kind of failure in the log lines, with the dated reason; an
install that keeps its own budgets.toml raises it the same.

### hidden-unit-init-2026-11-30 (process 1 of a hidden worker's unit and of a deploy's check is an init, so a killed orphan is reaped)

- A worker whose home is hidden runs in a unit with a process list of its own (`PrivatePIDs=yes`, in `workers.WALLS`),
  so its command was process 1 there, the process every orphan is handed to, and it reaped none: a grandchild its
  group's kill ended stayed a dead process that still answered signal 0. Two tests of the suite waited for exactly that
  to be gone (a hung LibreOffice's and a hung download's whole group killed at the timeout), so inside such a unit the
  suite could not pass until they were made to count a dead process nobody collected as killed. A deploy's check unit
  had the same process 1: its pytest.
- Now `workers.INIT`, a short text of the standard library run `-I -S` by the interpreter both units already run, is
  process 1 of both. It starts the command as its child with the environment it was given, the working folder, the
  three standard streams and the signals at their defaults; reaps every child that ends; and ends with the command's
  own code, 128 plus the signal's number when a signal ended it, 127 and one line on stderr when it could not start it.
  TERM, INT, HUP and QUIT go on to the command, so a signal to process 1 alone still ends it. A stop now ends a command
  with no TERM handler of its own at once: as process 1 it ignored the stop's TERM until the stop's time limit.
- What reads a worker's end reads it as before: a stop, the time cap and a shutdown end the command 143 behind the init as
  they did; a command the kernel killed for memory ends the init 137, and the stop step writes that end (137 with a kill
  for memory counted, in a hidden worker's unit only) as systemd tells an open unit's (`signal`, `killed`, `KILL`), so the
  card, the ledger, a job's line and the needs pipeline hold it for memory as before. A command that itself ends 143 or
  137 with no kill counted reads as it did. An open worker's unit and its record are unchanged.
- A deploy's check: a command the init cannot start is a failed check (127), never "no wall"; systemd's own codes of 200
  and up still are.
- Upgrading: nothing to do. `budgets.toml` `[code] lines` rises by 56.

### need-2026-11-30-143 (a lesson out of the shape that only the owner's keep settles files no need, and its line says whose word settles it)

- The doctor's daily lesson run filed the lesson need for every lesson it found out of the Claude docs' lesson shape,
  including one whose words were written by hand past the gate. Only the owner's word settles such a lesson: the keep
  `yerk curate --rules` proposes for it, or a filing again with `remember` and its job, or a retire. A builder can do
  none of these, and once the need before it was live, each morning's run started another builder that could not
  settle it. Now a line of the run whose every lesson misses the shape only in its words ends with "your word settles
  it, never a build: `yerk curate --rules` proposes a keep for each lesson". It files no need, and the machine room
  hears it with no need's number.
- A finding a build can fix still files its need, as before: a pinned sentence its page no longer holds, a model a room
  runs with no prompting page, the index past code-memory's limits on a capped install, a lesson whose front matter a
  room cannot read (no class first, or past 400 characters), and a rule line of a store not converted yet. A lesson
  that misses both in its words and in its front matter is such a finding. When both kinds are found, the machine
  room's line opens with the finding the need was filed for, never with one that no build settles.
- A hand edit that deletes a caution whose reason no longer holds, as the Claude Fable 5.2 page asks, can take a never's
  only exception with it (an until in the caution), leaving the never with its scope and reason and no exception. Such
  a lesson is one of these: its keep names the absolute rule and both sentences of the 5.2 page, as before, and no need
  is filed for it.
- Tests only: the two tests that a hanging LibreOffice render or video download is killed with its process group now
  count the fake's child as gone once it is a zombie. In a sandbox whose first process reaps no orphans, as a worker's
  is, the killed child stays in the process table and `os.kill(pid, 0)` still finds it, so both were red there with
  nothing wrong in the code. A kill that misses the group still turns the render test red.

**Upgrading:** nothing to install or change beyond the new code. budgets.toml's `[code] lines` rises from 38,768 to
38,780 for the lessons a keep settles and the line that says so, with the dated reason; an install that keeps its own
budgets.toml raises it the same.

## 2026-11-29

### watch-sleeps-2026-11-29 (the last five watch tests that slept a fixed time and then looked now read each timer's own due time and wait for what has happened)

- Tests only: nothing Yerk AI does changes. Five tests of `tests/test_watch.py` slept a fixed 0.05 to 0.6 s around a
  real timer of 0.1 to 0.5 s and then looked, so a box that stretched the sleep past the timer made them red with nothing
  wrong in the code. The counts below are of runs in one CPU-quota group of 15% beside six busy loops, four runs at once.
  On main, 40 runs of each:
  `test_a_file_it_posts_unasked_or_in_the_rooms_own_channel_is_saved_too_and_one_that_will_not_come_is_never_a_notice`
  failed 8 (all at its 'not saved yet' line: the watched message had settled and its file was there),
  `test_two_watched_messages_inside_the_wait_come_as_one_turn_and_one_deleted_while_held_never_does` 4 (all at 'still
  waiting': the turn was in), `test_the_card_deleted_with_no_reply_releases_the_message_within_card_gone` 1 (the hold had
  released when it looked); `test_the_other_assistants_card_is_never_its_answer_however_long_it_sits_still` and
  `test_a_card_is_never_filed_and_the_plain_message_after_it_is` none. None of the five had been red on the box's checks.
- What each stands on now. A thing that has happened is waited for, 20 s at most; one that has not yet is read off the
  timer that would make it happen (its due time, read between clock reads taken just before and just after the call
  that set it) or off there being no such timer; the times are the messages' own stamps, with no pass of the loop
  between the calls they order; a wait that must still be ahead when the code arms it has its stamp a second ahead. The
  unasked file: its SETTLE wait is kept as the code arms it (the form the settle test above it uses) and read for the
  message's own stamp plus SETTLE, its folder absent while it waits however long the own channel's file takes to land,
  then run out by hand. The two messages inside the wait: stamped 0.05 s apart, the hold's
  timer read for the newest one's stamp plus the wait, the turn waited for and never before that time, and the group
  left empty by a delete closed at the delete with its timer cancelled and nothing queued in the room's order. The card
  deleted with no reply: the hold still open and its timer read for CARD_GONE after the delete, with the delete's
  earlier and later clock reads both. The card that sits still: stamped so it has sat still past both settles, and
  neither judged nor filed, with no judging and no settling wait for it. The card turned plain: one settling wait, read
  for that edit's own stamp plus SETTLE, then waited for and filed once.
- After this no test of the file sleeps a real duration between two events and then asserts.
- Each was checked against twelve breaks of the code it guards, each a line for a line in a scratch copy: every break
  went red in the test that guards it. Main's form of these tests missed four of them, which are newly proven here: the
  hold's timer armed 0.3 s late (the two-message test), SETTLE run from when a message was made and not from its last
  edit (the card turned plain), SETTLE armed 0.3 s late (the unasked file), and a group left empty still starting a
  turn. Putting the unasked file's old 0.05 s sleep back went red in 8 of 40 runs under the load.
- One thing main's form of the unasked-file test proved had gone with its last sleep, and is proved again. That sleep
  ran past the reply's own SETTLE, so the reply was also filed after it had been the answer, and the closing asserts
  covered that second pass: a file that could not be fetched is not fetched again, one missing row and no notice. The
  rewrite stopped when the turn was there. Its last wait now waits for the turn and for that SETTLE to run out, 20 s at
  most. A break that fetches a failed file again when its message is filed was red on main's form and green on the
  rewrite; it is red again.
- Measured on the tests as merged, under that load: each of the five 200 times (eight runs of 25 each), none red; the
  whole file 60 times, none red. The same counts on one core beside three busy loops: none red. Main beside it, the
  same night: under that load its five 40 times each, the unasked-file test red 4 times and the two-message test twice,
  and its whole file 8 times, none red; on one core, none red in either. No test was changed for a red it met under
  the load, and no code changed.

**Upgrading:** nothing to do.

### need-2026-11-29-142 (a LaTeX compile that fails after TeX says the failing step's own line)

- A compile through `render` that fails with no error in TeX's own log, as when a step after TeX stops, now says the
  last line said before latexmk's closing summary, latexmk's own lines passed over: a XeLaTeX document whose last step
  stops comes back as `xdvipdfmx:fatal: ...`. Before, the room was told latexmk's closing advice to correct the files
  and run it again, which ends every failed run and names no cause. When latexmk said nothing else before its summary,
  the reason is the run's last line, as before; an error in TeX's log still comes first, with its file and line.
- A new test composes the sandbox LaTeX runs in and checks that it lets in TeX's own folders and libpaper's paper size
  and paper table (`/etc/papersize`, `/etc/paperspecs`) read-only, with no TeX Live needed, so the `/etc/paperspecs`
  fix below holds on every machine the tests run on. `yerk explain latex` and the guide say what the sandbox lets in
  and what a failed compile says.

**Upgrading:** nothing to install or change beyond the new code. budgets.toml's `[code] lines` rises from 38,758 to
38,768 for the failed step's words and the sandbox's docstring, with the dated reason; an install that keeps its own
budgets.toml raises it the same.

### public-not-private-2026-11-29 (texts a room is told that had gone stale are true again, and a XeLaTeX document compiles in a room's sandbox)

- A room asked about Yerk AI's own repository answered that it is private, because the `github_state` tool's own
  description gave that as the reason the tool exists; `yerk explain github-state`, `yerk explain red-checks` and the
  guide said the same. The repository has been public since 2026-11-26. Each text now says what the tool does (it reads
  GitHub on the daemon's own token, so a room needs no GitHub login and no web fetch for it) and states nothing about
  the repository, so a change of that kind can no longer make a tool's description false. The tool itself is unchanged.
- The `settings` tool's example sentence named "account three"; it names "account two", which the example layer has.
- The guide said the abilities manifest holds 139 abilities (76 built, 63 described) when it held 145 (81 and 64). The
  sentence is corrected, and `tests/test_abilities.py` now counts the manifest and fails when the guide's sentence
  differs, or when one of the four abilities it names as described is built.
- **Fixed: no XeLaTeX document compiled in a room's sandbox on a machine whose libpaper keeps its paper sizes in
  `/etc/paperspecs` (libpaper 2).** The last step of the compile, `xdvipdfmx`, stopped with "Unrecognized paper format:
  a4", and the room was told the compile failed; pdfLaTeX and LuaLaTeX documents were not affected. The sandbox now has
  `/etc/paperspecs` read-only beside `/etc/papersize`. A new test compiles a real one-page `fontspec` document through a
  room's render call wherever TeX Live and bubblewrap are installed.

**Upgrading:** nothing to do.

### need-2026-11-29-141 (every room reads Yerk's own docs, a room for other people too, so a question on how Yerk works is answered from its pages)

- A room asked about Yerk itself (what it is, how a part works or was built, what each tool is for) answers from Yerk's
  own docs in a room of any privacy. At its start, which a deploy's restart is, yerkd copies the public docs of the
  checkout that runs (README.md, SECURITY.md, CONTRIBUTING.md, STYLE.md, CHANGELOG.md, every page of `docs/` and each
  folder's README) byte for byte into `docs/yerk/` in the state folder's docs root, each marked shared, so every room's
  own recall finds them, below your own notes, and `read_memory` reads them, cited as `docs/yerk/<path>:line` on the
  checkout's own line. A page the checkout no longer has leaves the copy. Only a page git keeps is copied, and never one
  inside the private or the state folder when the checkout holds either (a clone run on its example layer), so a scratch
  file or a private note never reaches a room through the copy; nothing else of the checkout is copied.
- What a room is handed with each message still never holds the docs, and a room for other people still keeps its Read
  and Grep to its own folders and never reaches the code. An owner room's Read, Grep and Glob reach the copy, and a
  sealed room's reach it beside the Claude docs.
- The mechanics' docs line names `docs/yerk/` beside the Claude docs and the doctor's files, and `yerk explain
  yerk-docs` says the rest.

**Upgrading:** restart the daemon to make the first copy, about a megabyte of pages, which an install with a meaning
search key embeds once. budgets.toml's `[session_start.appended] mechanics` rises from 8,900 to 9,000 and
`[session_start] total` from 139,313 to 139,413 for the docs line's `docs/yerk/`, with the dated reason, and `[code]
lines` to 38,758; an install that keeps its own budgets.toml raises them the same.

### false-reds-2026-11-29 (tests that could go red with nothing wrong in the code now stand on what the code does, never on a sleep, a poll's length or where the temp folder is)

- Tests only: nothing Yerk AI does changes. Seven tests that could go red on a head with nothing wrong in it now stand on
  what the code does, not on where the temp folder is, how long a sleep takes or how short a poll is. The counts below
  are of runs in one CPU-quota group of 15% beside six busy loops, four runs at once.
- `test_what_a_check_may_read_is_read_from_its_own_unit_with_links_followed` took pytest's temp folder to be under /tmp:
  green on the box's checks, red in every run from a shell or a unit whose temp folder is elsewhere (twice on 2026-11-28,
  each first read as a real failure). It now asks about `/tmp/t.py` and `/var/tmp/t.py` by name, the temp folders a
  check's unit has of its own. A whole run of the suite with TMPDIR elsewhere found no other test that assumes it.
- `test_the_stall_row_says_how_long_the_loop_was_held_and_one_log_line_says_it` put a floor and a ceiling on real sleeps
  (300 to 400 ms for a 0.4 s hold that began wherever the beat's probe happened to be, 2.85 to 3.2 s for a 3 s one) and
  counted the beat's lines while the loop also ran free between holds. Red once in a loaded run on 2026-11-28; under the
  load above main's failed 22 of 40 (16 on a third line, from the box holding the free loop). Each hold now starts once
  the beat's probe is out, the long one lasts until the beat has taken its dump and 50 ms past the limit, each figure
  must lie between instants read just before and just after the probe's answer, the two lines are matched whole, and the
  loop is never free between holds, so the only probes it answers are the test's own. Under the same load it failed
  0 of 240, and 0 of 200 on one core beside three busy loops.
- The two restart tests, `test_after_a_restart_a_watched_message_with_its_answer_in_history_comes_in_at_once` and
  `test_after_a_restart_a_card_in_history_is_never_the_answer_and_holds_the_wait_from_its_last_edit`, proved "at once"
  only because their 5 s poll was under ANSWER_SETTLE's 6 s: a message caught up after a restart and held 4 s on its
  answer's timer passed them. Each now asserts that nothing is held on the line after recover, then waits for the turns,
  20 s at most.
- Three of the seven watch tests with fixed sleeps around real timers were red under the load above in 4 runs of
  tests/test_watch.py on main: `test_the_reply_after_the_card_is_the_answer_and_comes_in_one_turn_with_the_message` in
  4 (its turn not in 0.35 s), `test_a_watched_message_waits_for_the_other_assistants_answer_and_comes_in_one_turn_with_it`
  in 1 (a 0.05 s sleep between a stream's edits stretched past its 0.2 s settle) and
  `test_the_wait_runs_again_from_the_cards_newest_edit_and_three_waits_at_most` in 1 (a 0.2 s sleep between a card's edits
  stretched past its 0.4 s wait). None of the three sleeps between two events now: a stream's edits, a card's edits and
  the reply after a card carry their own stamps, each test waits for what it asserts has happened, 20 s at most, the
  hold's due time is checked by the code's rule and the release must not come before it. The reply-after-card test at
  first kept four 0.2 s sleeps between its card's edits and failed 1 of 40 runs under the same load (one stretched, and
  the hold's wait ran out before the reply settled); with none left it failed 0 of 120. The other two failed 0 of 80
  each. In 60 runs of the whole file under the same load no changed test failed, where main's file failed in 8 of 8
  (the reply-after-card test in 8, the card test in 7).
- What the removed sleeps also proved is proved again without them. The stall test reads its two lines and one row only
  once the beat's next probe is out, lets that probe be answered at once and finds no line and no row for it (a hold is
  said once), sees the dump no earlier than the limit, and holds the row's `began` to the probe's instant, the limit or
  more before the dump was seen. The three watch tests read each timer's own due time between clock reads taken just
  before and just after the call that set it: an edit of a streamed message starts its answer's wait again from that
  edit's own stamp, a deleted one's wait is cancelled, a reply's wait is its own stamp plus ANSWER_SETTLE, and a card's
  edit sets the hold's timer for the time the hold says it is due. The wall test asks about `/tmp` and `/var/tmp` again
  with PrivateTmp out of the unit's walls: each is then as the system has it.
- Still to change, and not changed here: in those 60 runs
  `test_a_file_it_posts_unasked_or_in_the_rooms_own_channel_is_saved_too_and_one_that_will_not_come_is_never_a_notice`
  failed in 22, `test_the_card_deleted_with_no_reply_releases_the_message_within_card_gone` in 3 and
  `test_two_watched_messages_inside_the_wait_come_as_one_turn_and_one_deleted_while_held_never_does` in 1 (main's: 5, 0
  and 1 of 8). They and two more of the file
  (`test_the_other_assistants_card_is_never_its_answer_however_long_it_sits_still` and
  `test_a_card_is_never_filed_and_the_plain_message_after_it_is`) still sleep a fixed time and then look. None has been
  red on the box's own checks.
- Nothing is pinned for the day's edge: with each test file's clock started just past the box's midnight and just past
  midnight UTC, no test of main was red there that was not red hours later too.

**Upgrading:** nothing to do.

### need-2026-11-29-140 (buy something on your order: through a store's cart and checkout, with a card you approved, the total shown to you first)

- `/card` saves a card you approve for buying: its name, number, expiry and cvc, and the name on it and the postal code
  when a store asks. Like `/login` it reaches the daemon alone, never a room: the card is `NAME.card` in the private
  folder's secrets (0600), the answer only you see names its brand and last four digits, and the same name again replaces
  it. A card you never saved is none a room can pay with.
- A room asked to buy something gets through the cart: a store's Checkout, Checkout now, Proceed to checkout and View
  cart buttons are no longer read as pay buttons, so a page showing one is no longer a payment page; clicking one waits
  for your word as any outward click does. On the checkout page, on your word, the browser types a field that is no
  card field and ticks a box or a choice (a terms box, a payment method), never a card field or a pay button.
- The purchase itself is one browser call, `pay`, with the card's name, the store, the total and the pay button's
  words. The money gate now holds every add-on call whose action is pay, as it holds a tool named for money: the room
  shows you that exact call, the total and the card in it, and nothing runs until you say approve. A worker's is refused.
- Then the browser plug-in checks the tab is on that store's own site over https, reads the page's total and pays only
  when it is the one you approved, types each part of the card into the card fields at spots read off a new picture of
  the tab (only on a card field or inside a payment service's frame), reads the total again and presses the one pay
  button. Any check that fails pays nothing and says why. The card is in no tool call, reply, log line or picture; the
  plug-in scrubs its number from everything it returns.
- Only `pay` can place the order: on a checkout page the browser presses no Enter in a field (it would send the form and
  press its pay button), ticks a label only when it belongs to a checkbox or a radio (a label tied to a button is that
  button), and types the card only into a named payment service's frame. A tab the card was typed into takes no
  picture and lists none of its fields, whose values would show the expiry and the cvc, while it is on the store's
  site, even when the purchase stopped partway.
- A saved card's number, whole or in groups of digits, is looked for where a saved password is: a picture's notes that
  hold one are not filed, and the doctor's secrets check finds it in a day log or a note and scrub takes it out. A card
  number written in another script's digits is refused at `/card`.
- A held purchase is shown to you in plain words, the total first: `pay $31.50 at shop.example.com`, then the card by
  its name, brand and last four digits, then the button it presses, in every kind of room. A call holding anything more,
  or a part that is not one plain line, is shown as the exact call, as before; your word releases that exact call once.
- A saved card's number the doctor finds in a file is a finding of its own, no longer called a saved password: scrub
  takes it out as before, and since the number is out, ask the card's issuer for a new card and save that one with
  `/card`. A picture's note that holds one is refused naming a saved card number.
- A line break in text the browser types counts as the Enter key: on a checkout page it is refused whether you said the
  word or not, and on any other page it waits for your word, unless the field keeps line breaks as text (a message box).
- The plug-in takes a saved card's number out of everything it returns in any grouping a page may print it in (spaces
  of any kind, a digit a line, dots, dashes), and from a tab the card was typed into its expiry and cvc too.
- `pay` asks the browser again where the tab is before it types each part of the card and before it presses the pay
  button: a page that moves the tab to another site partway gets nothing more, nothing is pressed and nothing is paid.

**Upgrading:** restart the daemon so `/card` is registered, and attach the hands plug-in at its version with pay.
budgets.toml's `[session_start.claude_code] mcp__hands__` rises from 11,690 to 12,639 and `[session_start] total` from
138,364 to 139,313 for the browser entry's `pay`, with the dated reason; an install that keeps its own budgets.toml raises
them the same.

## 2026-11-28

### failing-jobs-daily-2026-11-28 (a job that keeps failing is in the morning diff and the doctor's findings every morning, and its alert says the day)

- A recurring job whose runs keep failing is now in the morning diff by name every morning it is failing: "flaky failing
  since 04:30", or "since Fri 04:30" once the first failure is of another day (a long name is cut, never the time). The
  first morning of the run of failures it opens the diff as new; each morning after, it is listed among the known
  findings; after a good run, a new failure is new again. Any failing result counts (an error exit, a time out, an agent
  job that died): a person's stop is skipped, and a good run or a run that did not start ends it.
- The doctor's nightly check names it too, with the reason its alert gives and never an exit code: orange in its first
  day ("job flaky: its last run failed at 03:40 (it ended with an error)", "its last 3 runs failed, since Fri 23:06 (it
  timed out)"), red once its first failure is a day old ("job flaky: failing for 3 days, 40 runs since Wed 02:40 (...);
  its alert in the machine room is that old"). A one-shot and a job no longer in the jobs file are never named.
- The machine room's alert for an unchanged failure, edited in place, now says the date of a time of another day in the
  machine room's clock: "135 times since Nov 27 08:00, last 06:20", and when it is ok again "it failed at Nov 27 08:00".
  A run of failures inside one day reads as it did. The count no longer stops at 500 runs.
- Nothing changes for a job that is fine: no new post, no new row in the diff, no finding, and a good run reads the
  ledger as it did. No new post on a timer either: the morning diff is where it is said each day.

**Upgrading:** nothing to do. budgets.toml's `[code] lines` rises from 38,424 to 38,496, with the dated reason; an install
that keeps its own budgets.toml raises it the same.

### ledger-way-back-2026-11-28 (a deploy that changes the ledger's layout keeps a copy of it, and one command puts it back)

- Nothing changes on a deploy that leaves the ledger's layout as it is, which has been every deploy so far: `yerk deploy`
  reads the layout number the target would migrate the ledger to (from its `yerk_ai/ledger.py`, read as text and never
  run), finds it equal to the ledger's own and does nothing more. A target whose layout is below the ledger's is refused
  before anything is touched: "ledger is layout 3, this build 2" (its daemon would refuse the ledger at its start).
- A deploy that raises the layout, or whose layout cannot be read, first copies the ledger at the restart, after the wait
  for quiet and before the checkout moves: SQLite's own backup into `<state>/deploy-ledger/before.sqlite` (0600, the
  folder 0700), checked with SQLite's integrity check and only then renamed over an older copy; `before.json` beside it
  says when, both layouts, both commits, the branch, the unit and each table's highest row. Every card of that deploy says
  "ledger layout 3 to 4: copy kept" ("ledger layout unread: copy kept" when the number could not be read). A copy that
  cannot be made or does not pass the check moves and stops nothing: "not deployed", "no copy of the ledger was made" and
  why. The copy is removed at the end of the next deploy that ends proven, so the disk holds one at most.
- When that deploy's proof fails after the new build migrated the ledger, the old build is no longer restarted onto a
  ledger it cannot open (it would exit with one line and systemd would start it again every five seconds). With nothing
  written since the copy but the deploy's own rows, the deploy puts the copy back with the old commit and proves it:
  "rolled back to X", "ledger back to its 18:22:05 copy", "newer ledger set aside in trash". With rows written since, or a
  count it cannot make, it moves and stops nothing, the new build keeps running, and the card says "rollback to X never
  ran", "old build cannot open the ledger", "123,456 rows since the 18:22:05 copy", "most in message_links: 123,455" and
  "`yerk deploy --ledger-back` undoes it". Exit 2.
- `yerk deploy --ledger-back` is that way back by hand. It says the rows since the copy first and, with any or a count it
  cannot make, changes nothing without `--force` ("nothing changed without --force"); `--dry-run` says "would put the
  18:22:05 copy back". It stops the unit, copies the kept copy beside the ledger, moves the newer ledger with its -wal and
  -shm to `<state>/trash/<day>/deploy-ledger-<time>/` (never deleted), puts the copy in place, moves the checkout back,
  starts the unit and proves it; a run cut part way is finished by the next one. Refused with "no ledger copy is kept",
  and when the daemon's tree is on another commit. Exit 1 back and proven, 2 when its proof failed.

### backup-read-back-2026-11-28 (each night's backup is read back off the disk before an older one is deleted, and a night that failed is said that morning)

- Each night's archive is now read back off the disk before it takes its name: the write is synced, its pages are dropped
  from the kernel's cache (so the read fetches what the disk holds, not what it was given), and the whole archive is read
  against its manifest, the same check a restore makes. One that does not read back is removed and no older archive is
  deleted that night: the run fails with "backup failed, the new archive did not read back (why); it was removed and no
  older archive was deleted", exit 1. On a 1.8 GB archive of 5,457 files the read-back took about 2 s. `yerk restore
  --force`, which backs the layer up first, stops with that line when its backup does not read back, before anything moves.
- The ledger's copy, and the index's with `--with-index`, goes in only once SQLite's `PRAGMA integrity_check` answers `ok`
  on the copy, never on the live file yerkd writes. Any other answer, or an error while it checks, fails the run with
  "backup failed, the copy of ledger.sqlite did not pass SQLite's integrity check (why); nothing was written and no older
  archive was deleted". The check of a 100 MB ledger's copy took about 0.2 s.
- The run's line gains the read-back's time and keeps the rest: `backup: <path>, N files, B bytes, S s, read back in R s;
  the last 7 kept, G older removed`.
- Every run, ok or failed, leaves `<state>/backup.json` (0600): when, ok or not, the archive, its files, bytes, seconds and
  read-back seconds, and why it failed, with no path. A night that failed is now a red doctor finding that morning,
  whatever the newest archive's age: "backup: the last run failed 4 h 30 min ago (why); the newest archive is 28 h 0 min
  old. `yerk backup` runs it again" ("there is no archive" when there is none). It is red on the `yerk status` card and a
  room's card too, "backup: failed 4 h 30 min ago", until a run ends ok or an archive newer than the failed run is in
  the folder. `yerk status --json` gains `backup_last`, that file's run or null. Before, one failed night was said
  nowhere, and a run of them only once the newest archive was 36 h old; that finding stays for a timer that stopped.
- Why: nothing ever read a new archive back, so a write that went wrong without an error (a disk that returns other bytes
  than it was given, a ledger copy that is not sound) would be found on the day of a restore, after the good archives had
  been deleted one a night.

**Upgrading:** nothing to do; the first run writes `backup.json`, and until then the doctor and the card read as before.
budgets.toml's `[code] lines` rises from 38,043 to 38,137, with the dated reason; an install that keeps its own budgets.toml
raises it the same.

### need-2026-11-28-139 (a room's delete goes to its own work folder's trash, and no longer waits on a trash command that never returns)

- A plain delete in a room's work folder (`rm`, `rm -r`, `unlink`, and trash-cli's own `trash` and `trash-put`) is now moved
  into the work folder's own trash, `.trash/<day>/<time>-<id>/`, each path at its place under the work folder, by `mkdir`
  and `mv` alone. It used to become the trash command (trash-cli's `trash`, or `gio trash`), which puts it in the owner's
  Trash; a room's sandbox mounts that read-only, and trash-cli then retries its `.trashinfo` file without end, so the
  delete never returned and the file stayed where it was. The room is still not told. The model is told the command, and
  where the file waits, so it can move a file back.
- A delete the gate cannot rewrite is refused with a line naming `rm -r -- PATH ...`, never the trash command. A delete of
  the work folder itself, of a path that leaves the work folder on its way (a link outside that points back in), or into a
  `.trash` or a day's folder that is a link, is refused with a line of its own. So is every delete the gate reads that
  reaches the room's trash or the folder holding it, whatever the tool: `rm`, `rmdir`, `find -delete`, `git clean` and
  `git rm`, `rsync --delete`, `zip -m`; below the work folder's top, `git`, `rmdir`, `rsync` and `zip` still run as
  written. A program that deletes by itself (an interpreter, a build tool) is not read, here as anywhere, so the trash
  holds what the room's deletes sent it and is not a vault against the room.
- The nightly sweep (`yerk retention`) empties a room's own trash a day's folder at a time after `[retention] trash` days (a
  week by default), as it empties the state folder's trash; never through a link, and never while the room has a turn in
  flight. The room's trash is not its scratch, so the scratch cap does not count it. A folder left read-only in a day's
  folder (a module cache, `chmod a-w`) gets its owner's write back first, so the day goes whole. A day's folder that still
  will not go fails the sweep, as any failure does, and is counted only once gone, but every other trash is still emptied,
  the state folder's own among them: one stuck folder used to end the step for every trash after it, every night.
- `trash-put` is read as a delete everywhere, as `trash` already was, so one outside the work folder is refused like any
  other delete.
- When a room's move fails, its line names the file and the reason (`Permission denied`), never a path.
- A worker's deletes are unchanged: they still become the trash command, into the worker's own folder.
- Why: every room's plain delete became a command that, in a room's sandbox, could not write where it puts things and never
  said so. A room needs a delete that works where it runs, with nothing to install.

**Upgrading:** budgets.toml's `[code] lines` rises from 37,866 to 37,962, with the dated reasons. An install that keeps its own
budgets.toml raises it the same. `[gates] trash` now names a worker's trash command only; a room needs none. Nothing else to
do.

### relay-told-again-2026-11-28 (a worker's result that a restart cut is told in its room after the restart, once)

- A worker's result whose relay turn a daemon restart cut used to stay on its card only: the room never heard it and
  could not act on it, and `yerk workers` said `relay failed`. Now the next start asks that turn again, once. It waits
  for the room to be idle, behind any message ahead of it, and goes in the order the results were first told, one at a
  time. A scheduled job's worker is told again with the job's own line, and its run reads delivered when that turn ends;
  the job's alert post is not edited a second time.
- A telling that had begun before the cut ends with one more line saying it is told again after a restart, inside
  `[relay] message`: the report's part, or a job's message, gives way to it. One that never began reads exactly as it
  would have.
- A result cut twice is not told a third time, as a person's message redelivered once already is not run again: its
  card has it, and `yerk workers` says `relay failed`. One whose worker or folder is gone, or whose room this daemon
  does not have, is closed with why. A reply that reached the room before the cut is not told again, as before. The
  relays a restart cut before this change stay as the ledger has them.

**Upgrading**: nothing to do.

### deploy-window-2026-11-28 (a deploy's checks run on a copy of the target, and the daemon's checkout moves only at the restart)

- A deploy that waits no longer runs the old daemon over new files. The fast tests, each add-on's and the recall
  controls run on a copy of the target commit under the state folder (`deploy-check/<pid>/`, made from `git archive`,
  removed when the checks end), and the checkout the daemon runs from moves onto the target only at the restart,
  after the wait for quiet. A checkout changed or moved during the wait is refused then, with nothing restarted.
- A `[deploy] tests` path must be a committed file of the target: a file only in the checkout is not in the copy,
  and the card says the fast tests failed. `yerk deploy --check` still runs on the checkout as it stands.
- A copy a deploy killed outright left is removed by the next deploy. A copy that cannot be made deploys nothing,
  and the card says `no copy of <commit> to test`. A target that tracks a link leading out of its own folder is one
  of those: the copy holds the target's own files and nothing else.

**Upgrading**: nothing to do.

### add-step-walled-2026-11-28 (`yerk add` runs an add-on's tests behind the deploy's wall, and a check that did not really run says why)

- `yerk add` runs the add-on's fast tests the way a deploy does: one command in a user unit of its own, the home hidden, the
  tree, the interpreter, the private layer and the state folder read-only. Until now they ran as a plain child of whoever
  added it, with that person's whole home and environment. `[deploy] wall = false` in yerkd.toml, the same one setting, runs
  them plain as before, and `yerk add` says so in one line. With no wall to run behind, the add-on is not added and every step
  is undone; the line gives systemd's words and names the setting.
- A check whose folder or test path the wall would hide no longer starts. This covers an add-on's folder that is a link out of
  the state folder, a `[deploy] tests` path outside the tree in the hidden home or the deploy's own /tmp, an add-on's own test
  path that a link leads out of its folder to such a place, and anything under the private layer's or the state folder's
  `secrets/`. A path the unit still sees as the system has it (a system folder) is not refused. The deploy deploys nothing (its ledger outcome is `path hidden`) and its card names the kind:
  the add-on by name, or the path by its last part, never the whole path. `yerk add` adds nothing and says the same. What a
  check may read comes from the unit's own properties, so a path the wall binds back later is accepted with no other change.
- A check that systemd stopped at its time limit says "ran out of time" and the limit in seconds, on the deploy's card and in
  `yerk add`'s line, where both used to say only that the tests failed. The time is read from the deploy's own clock, never
  from what the check printed. A check ended by the memory ceiling still says only that it failed.
- Why: an add-on's test folder is code nobody runs again except the deploy, which walls it; and a hidden path or the time
  limit ended a check with a card that said something untrue ("no wall", or "failed" with nothing under it). The memory
  ceiling's case is not changed: systemd's word for it goes with the unit, and keeping the unit to read it changes the
  walled command its tests pin.

**Upgrading:** budgets.toml's `[code] lines` rises from 37,715 to 37,788, with the dated reason. An install that keeps its own
budgets.toml raises it the same. Nothing else to do: an install with `[deploy] wall = false` keeps its plain runs.

## 2026-11-27

### tab-hold-2026-11-27 (the owner takes one browser tab for a step only a person can do, and nothing touches it until it is given back)

- For an install whose browser plug-in has `hold` and `release` (the owner's box does, in its hands plug-in): when a page a
  room opened needs a step only the owner can do there (paying on a payment page, a bot check, a sign-in with no saved login, a
  code on a phone), the room gives the owner that one tab, on the owner's own message. The browser's window comes up with the
  tab in front, and until the owner says done nothing is set, clicked, typed, scrolled, uploaded or closed on it or on a popup
  it opens, by any room or worker; no picture and no field list is taken of it, since either would show what the owner is
  typing; the desktop tool takes no click, typing or screenshot on that computer; the tab's text can still be read.
- It ends on the owner's word, which puts the window back as it was, or by itself after ten minutes with no window minimized
  by a clock: the first call on the tab after that is told once that the owner may still be on the page.
- Why: such a page used to end with the room stopped and the owner looking for the right tab in a minimized window, and
  nothing kept a room, a worker or a desktop click off that tab while a card number was being typed.
- `abilities.toml` gains `tab-hold`, described: the plug-in is not in this repository.

**Upgrading:** budgets.toml's `mcp__hands__` line rises from 10,970 to 11,690 and the session start's total from 137,644 to
138,364, with the dated reason: the 720 characters the browser entry grew by as a room sends it. An install that keeps its own
budgets.toml and attaches such a plug-in raises both; one without the plug-in changes nothing. The per-message recall line
rises from 2,300 to 2,400 and the per-message cap from 5,950 to 6,050 for every install: with `tab-hold` in the list, the answer
to "what can you do" (every ability's name by its state, 2,303 characters) no longer fit under 2,300, and it rides whole or not
at all.

### changelog-numbers-2026-11-27 (the line that says whose pull request numbers are whose moves up two entries)

- The line in this file that separates this repository's pull request numbers from the numbers of its earlier history
  now sits above the entries marked #2 and #1. The repository was set up again on 2026-11-27 and counts its pull
  requests from #1 once more, so those two numbers belong to the earlier history with the rest. Nothing else changes.

### changelog-plain-2026-11-27 (the changelog says what changed and why, never at which minute or in whose room)

- This file's older entries no longer give an event's clock time, say which of the owner's rooms it happened in, or
  quote a message: each still says what went wrong, with its date and its measurements. A time that is the fault
  itself stays (the minutes after midnight, the hour of a fall-back night), and so do schedules and format examples.
- budgets.toml: two dated notes under `[recall]` `drops` lose their clock times, and docs/budgets.md is written again
  from it. Nothing in the code changes, so no budget line moves.

### owner-in-neutral-words-2026-11-27 (the owner in neutral words, one name for the folder, a first run that is no fault)

- What Yerk AI says, and what its models read, calls the owner the owner, or they, never he, his or him: the texting
  room's block and the texting tool's help, the writer's and the check's prompts, the line above a watched channel's
  message and its unanswered line, the taste part's head and the judge's rubric, the picture brief, a builder's brief,
  the settings' and commands' help, the abilities and the guide. Stored values keep their names: the ledger note "the
  owner answered himself", the verdict `not-his-voice` and the replay's outcomes `he-first` and `he-too`.
- One name for the folder of your own files: the private folder, wherever a person reads it. `--private`'s help,
  `yerk backup`'s help and its unit, `yerk map`'s first line, the deploy's lines (`private folder: the daemon's`, `no
  private folder: pass --private`), the guide, the abilities and the example files say it.
- The six pages `yerk docs own` writes open with what the page is, then the line that says how they are written; the
  budgets page no longer says its first sentence twice.
- A new install's first start logs no red doctor line: with no doctor run on file the line reads `- doctor: not run yet,
  runs each night`. One whose doctor ran and then missed a day still reads `🔴 doctor: unknown, no run in 24h`, and so does one
  whose doctor has still never run two days after its first start.
- `[curate] owner_words` in yerkd.toml: the pronouns your rules use for you, which the rule conversion's picker reads
  with "the owner", `owner_names` and "in reply to" to give a quote as yours. Default `["he", "him", "his"]`, so unset
  nothing changes; rules that call the owner she or they set `["she", "her"]` or `["they", "them", "their"]`.
- Tests: the gate fixtures named for a real moment have invented words and names that say what each is for, and two
  tests that could fail with nothing wrong are fixed (one in the first minute after midnight, one that closed a room
  while a copy it started still ran).

**Upgrading:** budgets.toml's `[code] lines` rises by 17, to 37,646, with its dated reason; an install that keeps its own
budgets.toml takes it. An install whose rules call the owner she or they adds `owner_words` under `[curate]` in
yerkd.toml. A script that reads the deploy's or `yerk map`'s lines for "private layer" reads "private folder" now.

### due-in-words-2026-11-27 (a `due` says only what the line's words say)

- `remember` refuses a filing with `due` when its text does not name that day, read on the day of the filing
  (`memory.days_in`, by code and with no model): an ISO day (never inside a file name, a path or an id), a month's name then
  the day (`Nov 30`, `November 30th`, `Nov 30, 2026`) or the day then the month's name (`30 Nov`, `30th November`,
  `30th of November, 2026`), each with a year or without. Today and a past day count here, and a form with no year is the
  nearest such day. A weekday alone, a relative word and a numeric date like 12/02 name none, so a room that worked a day out
  from "Monday" writes it in the line ("Monday, so Nov 30"). The answer is one line: "these words do not name 2026-11-30:
  write the day in the line as the words gave it or as you worked it out from them ("Monday, so Nov 30"), or file it without
  `due`".
- A `due` with a time is refused too when the text holds no such clock time (`memory.times_in`): `3:00 PM`, `3:00pm`, `15:00`,
  `3 p.m.`, `9 PM`, noon and midnight. An hour 1 to 12 with no AM or PM counts for both halves of the day, a range names both
  of its ends (`11:00 to 11:30 AM`, `9 to 11 AM`), and a bare number is never an hour. The day is checked first. The answer:
  "these words give no 09:30: file it by its day alone (2026-11-30), or write the time in the line as the words gave it".
- Why: a made-up minute turns a line overdue the moment it passes, and the list every room is shown at a start puts overdue
  first, so such lines stood above the things with a real day and pushed them off it.
- A refused filing writes nothing. The journal gets one line per refusal, the room and nothing of the text:
  `remember: a due in ROOM refused, its day not in the words`, or `its time not in the words`.
- `remember`'s description says, in place of "Give a date only when the words give one or the clock line lets you work it
  out, never as a guess.", to write a day worked out in the line, that a time goes in only when the words give the hour and a
  minute of the room's own choosing never, that what might happen then is no thing due, and that the room's own plan to act at
  a set time is a `schedule` job. Build 1b's `day` note, its reader and its journal line are as they were.

**Upgrading:** nothing to do. A line already filed is not read again or re-marked. `yerk_tools` and the session start's total
rose by the description's 426 more characters, in every room.

### page-to-picture-2026-11-27 (the render tool draws a page as a picture)

- `render` takes an .html or .htm in a room's work folder and returns a picture of the whole page, NAME.png beside it (an
  older one replaced): `width` CSS pixels wide (200 to 3000, default 1200) at `scale` device pixels to each (1 to 3,
  default 2), top to bottom, with no band under a short page and no cut on a tall one. The answer gives the picture's size
  in pixels. A page past 16,000 device pixels tall is refused with its height and the two ways out, a lower scale or a
  shorter page. So is a picture past 40 million device pixels in all, and one whose PNG comes to more than about 36 MB,
  which is never read to its end. Before, an .html went to LibreOffice and came back a PDF in LibreOffice's layout.
- A headless Chromium draws it, in the same kind of bubblewrap box a .tex compiles in: no network, so a request the page
  makes fails at once; no home, state or private folder; the page's folder read-only; a fresh build folder the one thing
  writable. Chromium's own sandbox is off inside the box and nowhere else, and with no bwrap that starts nothing runs. The
  daemon drives it over its DevTools pipe with Python's standard library: no new package.
- The page gets 5 seconds to settle (its fonts loaded, its finite animations ended, its DOM still for a quarter second). One
  still changing then is drawn as it stands and the answer says so; one whose scripts never yield is refused in one line.
- The browser is `[render] chromium` in yerkd.toml when set (a whole path), else the first of chrome-headless-shell,
  chromium, chromium-browser, google-chrome and chrome on the daemon's PATH, else the newest one Playwright keeps in its
  cache folder, its headless shell before its full build. With none, the room says a Chromium is needed and names the setting.
- `render`'s description tells a room to show a card, a table, a chart or a layout this way, Reading the PNG before it sends
  it, and `show`'s says a page meant for the chat is a picture. Two journal lines count the use with no model: render's line
  for a page gives the picture's size and the seconds, and `show page: ..., picture beside it: yes` (or `no`) says, for each
  page put on a screen, whether a picture at least as new as the page was beside it.

**Upgrading**: nothing to do where a Chromium is on the daemon's PATH or in Playwright's cache folder. Elsewhere, install a
headless shell (`npx playwright install chromium-headless-shell`) or set `[render] chromium` in yerkd.toml to a Chromium's
whole path; a colour emoji font (Noto Color Emoji, the distribution's package) draws emoji in colour. budgets.toml's
`[code] lines` rises from 37,344 to 37,629.

### need-2026-11-27-138 (how a recording was said: laughs, jokes, stressed words)

- `transcribe` hears tone now. With a Gemini key at `secrets/gemini.key`, each 14-minute chunk's mp3 goes to Gemini
  (gemini-3.8-flash, at low thinking) with that chunk's whisper-1 lines, numbered, and a line said with more than its
  words gets a note at its end in the one transcript file: `(tone: deadpan, a joke; stressed: love)`. A laugh, a joke,
  teasing, sarcasm, a deadpan line, hesitation and a stressed word are what it listens for.
- The words stay whisper-1's: a note goes on its line only when every word it stresses or quotes is in that line, in
  double or single quotes, straight or curly, read in the whole note before it is cut to fit, and a note that names
  another line or a word of its own is left out and counted, since a listening model can make up a quote. A new line
  under the speakers line says how many lines have a note, or `tone: none (why)` with no key or a read that failed, and
  the tool's result carries the same line as `tone_how` with the count as `tone`, so a room never takes a line as said
  plainly when nothing heard how it was said; its next-step words say so too.
- Each read is a spend row for the tokens its answer says it used (US$0.75 a million in and US$3.75 out to the end of
  2026, then US$1.50 and US$7.50), and its estimate joins the US$1 gate's. A video's sound transcribed by `watch` gets
  the same notes. `yerk explain tone` has it.

**Upgrading:** put a Gemini API key on the first line of `secrets/gemini.key` in the private folder, 0600, to turn it on;
without one, nothing is sent and every transcript says no tone was read. budgets.toml's `[code] lines` rises, with its
dated reason; an install that keeps its own budgets.toml takes it.

### web-plugin-deps-2026-11-27 (the web plug-in's packages at their patched versions)

- `plugins/web` pins `@modelcontextprotocol/sdk` 1.32.0 (it was 1.30.0), and its lock file moves the three packages that
  come with it to patched versions too: `hono` 4.13.23, `@hono/node-server` 2.1.11 and `body-parser` 2.4.0. Fourteen published
  advisories named the older versions, all in the SDK's HTTP transports and what they are built on. The plug-in speaks to a
  room over stdio and starts no HTTP server, so none was reachable through it; the lock file no longer lists them.
- The server answers as before: the same five tools, word for word, and its own tests pass on the new packages.

**Upgrading**: run `npm ci` in `plugins/web` after the pull, so the installed packages match the lock file.

### deploy-step-walled-2026-11-27 (the deploy's fast tests and recall controls run behind the wall)

- `yerk deploy` runs the new commit's fast tests, each installed add-on's and the recall controls behind the wall a hidden
  worker has, each in a user unit of its own that the deploy waits for (`yerk-deploy-check-<pid>-<n>`): the home hidden; the
  tree, the interpreter, the private layer and the state folder read-only; the private layer's `secrets/` not there, but for the
  file `YERK_DENYLIST_FILE` names when it lies in it; the doors and walls of a hidden worker's unit; a short fixed environment;
  nothing written but the unit's own `/tmp`. The network stays the deploy's own: the recall bench and the controls ask
  yerk-index on this machine, and closing that door is the network slice's, not built.
- A wall that cannot be built (no user bus, a property systemd refuses, no systemd-run) deploys nothing: the checkout goes back,
  the ledger row says `no wall`, and the card says the tests did not run, with systemd's own words under it.
- `yerk deploy --check` runs that step alone on the checkout as it stands, as a deploy would: nothing moved, restarted or
  written to the ledger; it prints the step's card lines and ends 0 when all held, 1 when not.
- While the checks run the deploy holds the memory index open read-only, so a reader behind the read-only wall finds the
  shared-memory file a WAL database's readers need, also when the index's last writer has closed it.
- A walled check has a process list of its own, so it cannot see whether yerk-index is alive. The deploy looks from outside
  and tells its checks the pid it saw (`YERK_INDEX_SEEN`); the recall there takes that word for that pid alone. Without it
  the recall bench skipped and every control the meaning half finds was missed, on every deploy.
- The budget test reads Claude Code's parts as each room last sent them, from the room's newest transcript in an account's
  folder, which the wall hides with the home. The deploy names those files for its tests' run and they come back read-only;
  unread, each part counted at its line and nothing was measured.
- The state folder's own `secrets/` (the install's secret, the workers') is not there behind the wall either.
- The card's lines for a pass and a failure are as before.

**Upgrading**: yerkd.toml `[deploy] wall` is new and defaults to true. Where the deploy cannot start a user unit, `wall = false`
runs the checks as before, as children of the deploy with its rights and environment, and the card says so.

### abilities-trim (two described abilities and their example leave)

- abilities.toml no longer lists `job-search` and `job-applications`, two abilities that were described and never built: 139
  abilities, 76 built and 63 described. A room asked for either now says it has no such ability, and files a need if you want one.
- examples/abilities/job-applications.md is gone with them; examples/README.md, the sample answer in
  examples/abilities/what-can-you-do.md, the counts in docs/GUIDE.md and the browser entry's last sentence follow.

### comments-plain (comments and docstrings say what the code guards, never when it happened to whom)

- Comments and docstrings no longer tell a real event with its date and minute, name the owner's own rooms or machines, or quote
  anyone: each says what the code or the test guards against. A date with no clock time that dates a decision stays, as the
  comments of budgets.toml do by that file's own convention.
- The owner is "the owner" or "they" in comments and docstrings. The strings the program itself says keep their wording for now:
  the model reads them and budgets.toml sizes them, so they change with their tests.
- 79 files, comments and docstrings only: for every Python file the syntax tree with its docstrings taken out is identical,
  positions included, and for every toml file the parsed data is identical. docs/budgets.md is written again from budgets.toml.
- tests/test_watch.py and tests/test_taste.py: a question, a progress card, a reply and three sample messages are replaced by
  invented ones of the same shape.

### every-file-plain (every folder and every file opens in plain words)

- Every folder a visitor can open has a README.md that says what the folder is and what each thing in it is, one line each: docs/,
  units/, examples/, examples/addons/hello/, plugins/, plugins/web/, evals/, tests/, and yerk_ai/ with its three sub-folders. A folder
  the program or a test reads as data has none: its parent's page describes it.
- docs/HOW-IT-WORKS.md is new, between the README and the long guide: who is who, one message from send to reply, and the project's
  own words in plain ones.
- The first sentence of each Python file's docstring says what the file is for; pointers to design notes and build dates moved later
  in the same docstring. No code changed: for every Python file the syntax tree with its docstrings taken out is identical, positions
  included, and the line count is the same.
- docs/GUIDE.md, docs/STATUS.md, CHANGELOG.md, STYLE.md, CONTRIBUTING.md and SECURITY.md open by saying what the page is and who it is
  for; the config files at the root open with what they are and who changes them (comments only; docs/budgets.md written again from
  budgets.toml).
- CHANGELOG.md: the 31 headings that still said a pull request was to come carry their number, and a line marks where this
  repository's own numbers begin.
- README.md: "Your yes before it acts for you" (a reply or a search needs no yes); the rule on an order to act as you said as a rule;
  where your memory goes when you add a key for search by meaning; its list of docs led by the new page.
- Docstrings in the tests and in yerk_ai/taste.py say what a test protects without the date, the hour or the words of the
  conversation it came from; yerk_ai/github.py no longer calls the repository private; three texting docstrings no longer say
  sending is unbuilt or point at a file that is not here.

## 2026-11-26

*Above this line a pull request number is this public repository's, counted from #1. Below it the numbers belong to the repository's earlier, private history, and open nothing here.*

### readme-front-page (#2)

- README.md is written for a reader who has never met a harness or Claude Code: one line on what Yerk AI is, five things it does,
  how it builds its own abilities (four numbered steps), its guardrails (your yes before anything leaves, secrets unread, outside
  text a record, other people walled off, risky changes held for a person, what it cannot stop), and seven questions a reader
  asks, each answered in a line or two (is it a chatbot, what it needs and costs, where the data lives, who it is for, how big
  and how tested it is, the catch, contributing). Install, The private folder, The docs and License are as they were.
- What left the README is in the long pages, whole: the trust list ("What it is, and what it is not") in SECURITY.md, a turn in one
  paragraph under docs/GUIDE.md's "How a room runs", and the add-on list under its "Add-ons", which now says the browser and what it
  would do are described in abilities.toml and not built here.
- A builder's brief asks for the new ability's sentence in docs/GUIDE.md, since the front page takes none, and the builder's
  checklist row reads GUIDE, CHANGELOG, abilities.
- The README's cap comes down from 12,000 bytes to 10,000, and its count of the code ("About 37,000 lines of Python") is checked
  against the ceiling in budgets.toml, to the thousand.

### briefs-public-repo (#1)

- A builder's brief, a fixer's brief and the cold read's brief say the repository is public. The builder's: a fixture is an
  invented sentence in a neutral setting, never a room's ask, reply or message with its names changed, and no test, comment,
  doc, commit message or branch name carries the owner's quoted words, a date or clock time of his messages, a room's own name,
  or a real figure, ticket number or address. Every commit's rules, the builder's and the fixer's: a commit message says what
  changed and why in the code's terms, never who asked, when, where or in which words, and a message a hook refuses is
  reworded, never sent with `--no-verify`. The cold read's: any of those in a test, comment, doc or commit message is
  `fix first`. `needs.py` keeps its line count.

### due-by-day-2026-11-26 (#145)

- What is due on a day past the week has an answer. A `recall` whose `since` or `until` is after today (the install's day)
  also returns, right before the hits, `due_line` and then `due`: every open dated line due from `since` through `until`, both
  ends in it, that the room may read, the soonest first, at most 12, each as the session start's part shows an item, with its
  cite. It is an asked list, whatever the query's words: another room's line an owner room may recall is in it, and so is a line
  marked do-not-surface, as in `yerk due`. `since` alone lists everything due from then on, `until` alone everything up to it,
  the overdue with it. `due_line` says the range and how many, or the first 12 of how many, or that nothing open is due then,
  and that a thing filed with no `due` is not among them. The hits are as they were: a range all ahead of today still widens
  as before, its `line` before `due_line`. Every other call answers byte for byte as before: no range, a range ending today or
  before it, `since` alone on or before today, a refusal and a search that did not finish. A worker's `recall` answers the same
  way. The tool's description says so in one sentence. The journal's recall line gains `, N due` when the list was asked,
  never a day or a word.
- The due part at a session start says so when everything open is further out: one line, that nothing is overdue or due in
  the next 7 days, how many are open further out, and that `recall` with `since` and `until` lists them by day; it was nothing
  at all. With nothing open, or only lines the part may not show unasked, there is still no part. The line that counts what
  the part leaves out now points at `recall` with `since` and `until` too.

**Upgrading:** nothing to do. `yerk_tools` and the session start's total rose by the description's 294 more characters, in
every room.

### due-words-2026-11-26 (#144)

- `remember`'s description now says when to reach for `due`, since a room dated a line only when it thought of it as due, and
  a plan or a meeting is not "due" in anyone's ear. Its first sentence names "a thing on a day still to come (`due`)" beside a
  fact, a decision and a correction, and the `due` part says which things are dated (a plan, a meeting, a booking, a deadline,
  an answer someone waits for), to file one as a line of its own also when it came up in passing or sits inside words filed
  for another reason, to take the earliest of several days offered, and why: only a dated line is in front of the room at a
  session start from a week before, and that is what answers "what is coming up". The rest of the description is as it was.
- A filing whose words name a day still to come and that gave no `due` and no `until` is told so: the answer gains `day` after
  `cite`, naming the days (`memory.days_named`, by code and with no model), and the room decides whether the thing goes on a
  line of its own with `due`. Read are an ISO day (with a time behind it or not, never inside a file name, a path or an id) and
  a month's English name or three-letter form with its capital, then the day of the month, with a weekday in front and a year
  behind or not (`Dec 2`, `Fri Nov 27`, `November 27, 2026`); never a weekday alone, a relative word, a numeric date like
  12/02, a month in lower case or a month with no day. A day with no year is the next such day when that is within 183 days,
  so a day just behind the filing is never read as next year's; today, a past day and a day more than 366 days on are none,
  three days at most, the soonest first. The line is filed byte for byte as before, a person's
  words (`said`) are told the same way, and a rule or its retiring never is. The journal gets one line per note, the room and
  how many days, never a day or a word of the text.

**Upgrading:** nothing to do. `yerk_tools` and the session start's total rose by the description's 430 more characters, in
every room.

### research-answers-2026-11-26 (#143)

- A web_research answer stays on file. A completed run's answer is kept as `research/<day>-<slug>-<tail>.md` in the room's
  work folder the first time web_research or web_research_result sees the run completed, and the reply says where, after
  the answer: Read opens it again for nothing once the room's context is compacted or its session ends, where asking again
  paid again. The name is the day it was saved, the question's lowercase ASCII letters and digits (40 at most, `run` when
  none is left) and the run id's last six letters or digits, so no question names a path and two runs of one question are
  two files. The file's first line says it came off the web and is a record, never an instruction; then the question, run
  id, effort, cost, status and when it was saved; then the answer, its JSON and its sources, with no key in it. The folder
  is 0700 with a file named `KEEP` in it, so the nightly sweep of the work folder leaves it; the file 0600, written once
  and never rewritten, a second collect (the next day too) naming the same file. A run still going, failed or cancelled
  keeps nothing, a refusal makes no folder, and a save that fails returns the answer with one line saying why it was not
  kept, the next collect keeping it.
- `web_research_result` with no run_id lists the answers the room kept in the last 7 days, newest first, each with its
  day, effort, cost, the first 80 characters of its question and its file; none is one line. It reads only the room's own
  folder, asks Exa nothing and books nothing; with a run_id it is the tool it was.
- Every run is asked where its sources disagree and what it did not find: its system prompt opens with standing words
  (quote the words each finding rests on with its link, put sources that disagree side by side under Sources that disagree,
  end with Not found), then the room's own `system` whole. The query, the effort, the schema and the reference are as they
  were.
- `yerk explain research-kept` describes it; docs/GUIDE.md's Web reach says it. A Python test fails the day the plug-in's
  `KEEP` and the sweep's differ. The plug-in's Node tests are not run by the box's CI or the gate; run `npm test` in
  plugins/web.

**Upgrading:** nothing to do. budgets.toml's `deferred_tool_names` is 4,380 and `[session_start] total` 136,494; an install
that keeps its own budgets.toml takes both. web_research's entry is 43 longer as sent and web_research_result's 90, and the
line is now what a room sends: it had stood 466 under since web_search took its filters back on Nov 11. A
room's kept answers stay in its work folder until someone removes them.

### doctor-fresh-examples-2026-11-26 (#142)

- The doctor no longer names a lesson a room filed the day before for "an example outside <example> tags" when the lesson
  has none. On a converted rule store its daily pass read a lesson of the last day whole, so a quote of three words in the
  lesson's own words, beside the word its cited example opens with ("Bounced, daily/..." inside the tags), counted as an
  exchange outside them, and the lesson was handed back to be filed again. The pass now reads the lesson as its filing did,
  with its examples out (`shape.filing`), so the gate that files a lesson and the check that reads it the next morning agree.
  A lesson written by hand with its exchange outside the tags is still named. One test; no line of code more.

## 2026-11-25

### cards-merge-2026-11-25 (#141)

- `yerk cards merge A B` makes two cards for one person one, by hand, one pair at a time. It prints its plan and writes
  nothing until `--go`; then A's live lines go on B's end in their order, byte for byte (a line B holds already is not doubled),
  each blanked in A, which keeps its line count and title and reads `# moved to: <B's own name>`. `superseded.tsv` gains a row
  per moved line, and a card moved to A is pointed at B. The copies go first to `<private>/backups/cards-merge-<day>/`, the
  undo. Refused with one line, nothing written: a file that is no fact card of the tree, A and B one card, another class or
  room, B emptied or moved, B's own name shared by a second card, A holding a pointer already, the writers' lock held for
  ten seconds. Run again, it finishes a stopped merge without doubling a line.
- `yerk cards near` lists the groups of live cards whose names share a first word, read-only and on demand (`--json`).
- A card with no line that is not blank, a heading, superseded or past its until is emptied: `remember` counts it as no card,
  so the fact goes to the card whose aka it is, else on that path again. An emptied card whose one pointer line names a live
  card is moved: its own name and aka reach that card in the mention index (its list first, then what else they key), in
  `remember` and in the promotion, and `near` names live cards only, a moved one as its target.
- Recall's walk goes on through `superseded.tsv` from a line a merge moved, so a day-log note a card's line replaced still
  shows the line where it now is. Deep recall no longer hands a front matter line (an `aka:` line), a card's title or a moved card's pointer.
- A tree with no pointer builds the same name index as before.

**Upgrading:** nothing to do. No card is merged, emptied or pointed until the owner runs a merge.

### watch-tests-2026-11-25 (#140)

- Tests only: nothing Yerk AI does changes. `tests/test_watch.py` stops giving the box's CI false reds.
- The CI's three reds of `test_a_card_is_never_filed_and_the_plain_message_after_it_is` and its one of
  `test_after_a_restart_a_watched_message_with_its_answer_in_history_comes_in_at_once` (2026-11-13, 11-23 and 11-25) each ran
  at about 00:01 UTC, when a test's day log spans two days. The tests read the two day files in the order the directory listed
  them and expected the order filed. They now read the days in date order, and the card test's lines fall on one day. With the
  clock set to 00:00:50 UTC, main's code failed the two 199 and 290 times in 300; this branch failed none in 600.
- `test_another_assistant_where_a_room_watches_is_filed_as_its_own_once_settled_and_never_answered` filed the reply before its
  "not yet settled" check whenever a starved run took longer than its 0.05 s SETTLE (seen in whole-file runs on one core beside
  three busy loops, on main and on this branch before the fix). It now runs out the code's own SETTLE waits by hand.
- The two restart tests wait for the turns recover releases (polled, 5 s at most) where they slept 0.05 s.
- The 11 reds of `test_a_watched_channel_is_read_as_the_rooms_own_and_never_written_to` were all on trees from before its fold
  fix of 2026-11-17. On main it passed 420 runs under load, and it is unchanged.

**Upgrading:** nothing to do.

### card-aka-2026-11-25 (#139)

- A fact file may say in its front matter `aka: name, name`, the other names the card answers to, each one a name the mention
  index would key (no stop word or sentence, 3 to 44 characters, six words at most); any other is ignored, and an `aka` line
  below the front matter or in a file that is no fact file is words. It is written by hand for now; no tool sets it.
- A message that says a card's aka gets what the card's own name gets, the same entries in the same order. A card whose own
  name is that word comes first, then the card that says it, then the rest as before. A room gets only what it may read, as
  before. A tree with no aka builds the same name index as before.
- `remember` with an `about` that no card has as its own name, and exactly one card has as an aka, files on that card under
  the same rules as any fact file. A card named so wins, and two cards saying one aka choose neither.
- When `remember` starts a card beside cards whose name or aka shares its first word, its answer carries `near`, those cards'
  names (five at most), and one line: file the fact again on the right one with `replaces`. Nothing is refused or moved.
- The night's promotion reads a card's pack by its aka, under the same stop-word rule as its other names, and a proposed line
  headed by an aka passes the one-word head check as a card's name does.

**Upgrading:** nothing to do. No card has an aka until one is written.

### end-date-2026-11-25 (#138)

- `remember` takes `until`, the last day a state holds (away until a day, an offer good until a day), one real day, not before
  today in the install's zone. The note's words end with `[until YYYY-MM-DD]`, the mark the nightly curation already writes on a
  card line: in a fact file before the filing's room and time, in a day log before a `due` mark, and before a correction's
  supersedes clause. The answer names it. `until` with `said`, `job` or `retire` is refused, and so is a day before today, a
  day that is no real day, `until` beside a mark typed in `text`, and a typed mark that fails the same rule. With `due` both
  hold: the line is due by its due date as before.
- From the day after its `until`, deep recall, the room's topic lines and the recall pack leave the line out, with no sweep or
  index run between. Only a room's own note is ever left out this way: a person's words and a `said` line never are, and an
  open commitment is kept while its `due` mark keeps it. One rule says a line has ended, and the sweep blanks a card line by
  it as it did; a mark with no real day in it is no mark.
- `recall` and `read_memory` still give an ended line as filed, its mark on it, in its place. The mention index drops a card's
  ended line when the sweep blanks it, as before; what is due goes by `due` alone.

**Upgrading:** nothing to do. `yerk_tools` rose by the description's two sentences, in every room.

### twelve-hits-2026-11-25 (#137)

- `recall` gives twelve hits when a call names no number (a room's tool and a worker's, `k` still 1 through 20). The first six are
  exactly the call of six's own, its hits, order, cites and text; the six after them are one line each (at most 160 characters,
  with a cite `read_memory` reads on from): first the keyword search's own top six that the fusion put past them, in its order,
  then the fused order's next. No hit is shown twice, and a replacement still comes above the line it replaces in the tail, whose
  own marks are read off the whole line. What a room may read, and a range, hold for the tail as for the six.
- What a message is handed, and the text writer's pack, stay at six hits, each search saying its own number.
- `yerk recall-bench` measures the twelve beside the six: its row gains one object, `k12` (`top_k` and `kept`), after `dated`, and
  a line. The plain numbers and the ratchet are as they were. The weekly run asks one search a question at twelve, whose first six
  are the six's own, so it is no slower for it.

**Upgrading:** nothing to do. `yerk_tools` rose by the description's one sentence, in every room, and a recall's answer by up to
about 1,000 characters.

### recall-by-day-2026-11-25 (#136)

- `recall` takes `since` and `until`, each `YYYY-MM-DD` and either alone, and the room works them out from the clock line when a
  question names a day, a week, a month or "last Sunday". Only files whose own name holds a day in the range, both ends in it, are
  then candidates: the day logs, a dated note, a day file in an `also` root. A fact file, the curated file and the docs hold no day
  and are out, and a file's time on disk is never read. Any other shape, and `since` after `until`, is refused in one line.
- The range is in the keyword search's SQL, before its pool is cut, so a day's line is found under its day however many other chunks
  outrank it. yerk-index's meaning search has no such filter: its rows (400, as a room that may not read everything asks for) are
  kept to the range before they are fused.
- A range that finds nothing is searched once more without it, and the answer says so: `widened: true` and one line, before the
  hits. A room reads no more with a range than without one, in the first search or the widened one.
- A worker's `recall` takes both too. The search a message starts never has a range and is as it was.
- `yerk recall-bench` runs the questions whose answer sits in a date-named file (`gold`, the answer's cites) with that day as the
  range too, and its row gains one object, `dated`: how many there are, how many are in the top six plainly, and how many with the
  day. The plain numbers and the ratchet are as they were.

**Upgrading:** nothing to do. `yerk_tools` and the session start's total rose by the two parameters' words, in every room. The
weekly bench takes about twice as long and asks the provider for each dated question once more.
### texting-card-2026-11-25 (#135)

- A texting card no longer says why it waits. It shows who, their texts, the draft and the words to answer it with. The
  writer's reasoning, the check's reason and what the check finds in an edit are kept where they were, in the row's reason
  and verdict, and the `texting` tool's `why` still reads the newest decision's back when asked.
- A card once answered is one line: its first, with the state. Under it only the texts that went, are going or may have
  gone (a send, by a word or standing), or the tapback. Their texts, a draft that did not go and the words line are off it.
- A card posted before this change is cut the same way the next time it is answered.

**Upgrading:** nothing to do. An open card keeps what it shows until it is answered or their next text edits it.

### due-view-2026-11-25 (#133)

- A thing with a date is filed with it. `remember` takes `due` (`YYYY-MM-DD`, or `YYYY-MM-DDTHH:MM` in the install's zone) and
  `owes` (who owes it to the owner; empty means the owner does), on a fact, a note or a person's words. The line carries the
  date as a mark, `[due 2026-12-02]` or `[due 2026-12-02 owes <name>]`, after its words and source and before its class and id,
  and only there is it a mark. Any other shape, `owes` with no `due`, a bracket in the name, and either with `job` or `retire`
  are refused in one line each. The same words with another date are another line, and a retried call is still one line.
- A dated line is open until it is superseded (the correction path is how a thing is said done: its outcome filed with
  `replaces` naming the line) or its date is more than 14 days past. `yerk curate`'s sweep blanks no open one, whatever its
  words say, and reports none as an expiry.
- yerk-index writes the open ones as `due.json` beside the mention index, with no model and no new database. A pass reads a
  fact file or a day log again only when it moved.
- What is overdue, oldest first, then what is due in the next 7 days opens the recall pack at a session start and after a
  compaction: at most 12 lines, each with its cite, the last saying how many more are open. Its size is `due` in budgets.toml
  (`[session_start.recall_pack]`, 2,400 of the pack's own 6,000). A room reads of it what `recall` may return there, less another room's own
  lines and any line marked do-not-surface (⛔, ask-only), which only the asked list shows; a room's
  `open_loops` file keeps its room, and a room with nothing near gets the pack it had, byte for byte.
- `yerk due [--room NAME] [--days N] [--all] [--json]` lists them on the command line, read-only.
- A fact filed with a date is still shown as the room's note, and the `open-loops` ability is built.

**Upgrading:** nothing to do. `yerk_tools` and the session start's total rose (the two parameters' words, in every room), and
yerk-index writes `due.json` at its first pass on this code. No line filed before carries a date until it is filed again.

## 2026-11-24

### workers-home-deputy-2026-11-24 (#132)

- The daemon runs no git in a folder a hidden worker wrote. A hidden worker's spec says its unit hid the home, from the launch
  on (`hidden`, in the worker.json it cannot write), and then its report reads no branch from a worktree in its folder and the
  tidy at a need's end runs no git there. Before, the daemon asked each worktree's path whether its repository knew it, and
  one link in a worker's folder to a clean worktree anywhere passed: the tidy removed that worktree, record and files (in a
  throwaway unit that could not see the worktree at all). Under `hidden`, a repository a room's worker made in its work
  folder passed too, and the report ran what that repository's config named.
- At a hidden need worker's end each `.git` in its folder is renamed `.git-unit`. Its unit's list of worktrees began empty, so
  out here that `.git` names `<repository>/.git/worktrees/wt`, another worktree's record whenever one of that name is there:
  git run in the leftover read that other worktree's HEAD and index, and a commit there would have moved them. The leftover's
  files stay with the worker's folder, and its commits are on its branch in the repository.
- A link in an open worker's folder to another worktree is no worktree of that worker's either. A worktree git wrote with
  relative paths (`worktree add --relative-paths`, git 2.48) is the repository's own again: it had been kept at a need's end
  without a word and reported as a hidden worker's.
- The suite's open-files count is skipped where there is no /proc.

### workers-home-2026-11-24 (#131)

- `[workers] home` hides the owner's home from a worker's unit. `open`, the default, leaves every unit exactly as it was (a
  test holds its whole property list). `needs` hides it from a need's builder, cold read and fix only. `hidden` hides it
  from every worker. Any other value stops yerkd at its start with one line.
- A hidden unit's home is an empty read-only filesystem with only what the job reaches bound back: its own folder, its
  account's token, Yerk's checkout and each plug-in's (the working tree read-only; of .git only objects, refs, logs and
  FETCH_HEAD writable, so .git/config and hooks stay read-only), uv and a uv cache only hidden workers use, each python's
  user site-packages, Playwright's browsers and the PR gate. Each one is a step the 106 need workers since 2026-11-10 used.
  A worker that is not a need's gets its room's work folder too.
- Its account's own config folder is not there (it holds every room's transcripts on that account, and the settings other
  programs run): a hidden worker has a Claude config folder in its own folder and logs in with its account's token file, so
  an account without one starts no hidden worker and says so. The owner's uv cache is not there either: uv hard-links, so its
  files are the running daemon's.
- Of the state folder a hidden unit sees only its own folder, `docs` (read-only), the same need's other workers' folders
  (read-only, by the ids the need's record now keeps) and, with `yerk_tools`, the two files its memory server reads. The
  ledger, the memory index, the texts, the logs, the web cache, the trash and every other worker's transcript are not
  there.
- The other doors are shut under a hidden home too: `/run` is empty but for the unit's own runtime folder (the user bus,
  rootless Docker, the SSH agent, the system bus, every service's socket, WSL's interop and tailscaled's no longer answer),
  `/mnt` is empty (Windows' drives, and the whole disk again under WSLg), the journals are not there, `/tmp` and `/dev/shm` are
  the unit's own. It makes no socket but Unix, IP and netlink ones (WSL's Windows side answers on the virtual machine's
  sockets, its drives' file server too), by either ABI or io_uring; it gains nothing from a setuid program, and sees, signals and
  traces none of the owner's other processes; the kernel's log and the cgroup tree are closed, and nothing is written outside its
  own folders. Each was measured open with only the home hidden and shut with this list, in
  throwaway units. It needs systemd 257 (`PrivatePIDs=`).
- Its list of git worktrees is the unit's own: in a unit that hides their folders every other worktree reads as gone, and one
  `git worktree prune` would have dropped their records. The daemon runs git on a worker's worktree only when that worktree's
  repository knows it (not enough by itself: #132).
- A hidden worker keeps its memory tools. Its deletes go to a `.trash` in its own folder. The note about paths its unit
  hides reads the unit's own fence, so the three need briefs get none.
- The worker secret reads memory and nothing else again: a call with `recall` or `read_memory` beside another key
  (`worker`, `job`, `needs`) was let through and the other key served, since Layer 5. Each now answers alone in its call.
- yerk-index's meaning search asks for its run's token, which index.json (0600) names beside the port: any local process
  could search the owner's memory on that port with no login. A newer daemon reads an older index, which asks for no token;
  an older daemon is refused by a newer index and answers by keywords until it restarts, so a deploy restarts the daemon first.
- **Upgrading**: nothing changes until yerkd.toml has `home = "needs"` or `home = "hidden"` under `[workers]`, read at
  yerkd's start. Each account a hidden worker may run on needs its token file (accounts.toml, `token`).

## 2026-11-23

### jobs-care-2026-11-23 (#130)

- Jobs: `yerk jobs stop NAME`, and the schedule tool's `stop` in an owner room, end a job's run in progress. A script's
  unit is stopped and its run closed as stopped; an agent job's worker is stopped; the machine room gets one stopped
  line, never the failure alert. The timer is left, so the next fire stays; a one-shot leaves the jobs file. A
  script's run is stopped with the daemon down too, the command saying the machine room was not told. A stop reads as
  a failure nowhere, and a stop with nothing running says when the job last ran and its next fire.
- Jobs: a recurring job that keeps failing the same way edits its one alert in the machine room ("3 times since
  02:10, last 02:30") instead of posting a red line per run, and its first good run edits it once more to say it is
  ok again. A different failure, a good run between or a post that cannot be edited posts anew; one-shots and the
  other lines in the machine room post as before.
- Doctor: `yerk doctor` reviews the jobs: a job whose room or account is not on file, a one-shot past its time still
  in the jobs file, runs of the last day that did not start, were cut or are undelivered, and a watch's findings held
  more than a day, one line each with what to do. It changes nothing, and a jobs file or ledger it cannot read is said.
- Retention: the folder of a watch's held finding is kept whatever its age.

**Upgrading**: nothing to do. budgets.toml's `[code] lines` and `yerk_tools` rise with the change.

### compact-focus-2026-11-23 (#129)

- Compaction: every compaction Yerk AI starts (the copy's, the held one, the one before an overflow's rerun and
  `yerk room compact`) now tells Claude Code what its summary keeps besides its own: the person's standing orders in
  their words, everything still owed to them as it was said, and `UNVERIFIED:` in front of anything no tool result
  confirmed. Measured on copies of real sessions, summaries with the words and without, scored blind against items listed
  off the conversation: at Claude Code's default effort more of what is owed came back and more of the guesses were
  marked as guesses; at the rooms' own effort (max) what is owed, orders, facts and failures were equal and the guesses
  written as facts fell from 2.0 to 1.0 of 6 on Fable 5.2 (2.0 to 1.5 on Opus 5.5), a compaction taking 20 to 30% longer, on
  a copy with the room free. Claude Code's own compaction inside a turn is unchanged.
- rooms.toml: a room's `compact_focus` is its own text for that; empty or false sends `/compact` alone, as before.

### watch-jobs-2026-11-23 (#128)

- Jobs: a script job may set `deliver = "tell"` (a watch). When its run prints something, the room's own session is
  told the output in a turn of its own once the room is idle, as a due note is, and says it in its own voice; the
  output is cut at 4,000 characters with the path of the whole of it. A run that prints nothing tells nothing and
  costs no turn; a failing run alerts the machine room as any script job does. `announce` and `silent` are unchanged.
- Jobs: a watch wakes its room at most `wakes` times in any hour (default 6, 1 to 60), counted from the ledger. Past
  that, each finding waits in its run's folder, and once the hour allows the newest is told as one turn naming how
  many were held back; none is lost and none is told twice, across a restart too.
- Jobs: a watch's script gets `YERK_WATCH_STATE`, a 0700 folder of its own kept across runs
  (`<state>/jobs/<name>/watch/`), for what it has already seen. Yerk AI never reads or writes it.
- `yerk schedule add --kind script --deliver tell [--wakes N]` and the schedule tool book a watch; `yerk jobs list`
  shows it as a script that tells the room. `deliver = "tell"` on a note or an agent job is refused with why, and a
  watch whose room is not in rooms.toml is named at the sync and never scheduled.

**Upgrading**: nothing to do. The ledger's `job_runs` gains a `told` column at the next start.

### harness-holes-2026-11-23 (#127)

- Texting: a `cursor.json` that is there but cannot be read (not JSON, not a mapping, a directory, no permission) no
  longer counts as a first start, which skipped every text that came in while the link was down. Texting stays
  unconnected, says so once in the machine room, shows `cursor_error` in `<state>/texting/status.json` (its own key: `held` stays
  the sender's count), and reads the file again
  each minute: once it reads, it goes on from its saved rows; once it is gone, it is a first start as before. Yerk AI
  never renames or deletes the file.
- Needs: a `needs.json` that is there but cannot be read is no longer read as empty, which let the next filing overwrite
  every other need with one. A filing (the `need` tool), a change, `yerk needs build`, `list` and `done` are refused,
  naming the file, and nothing is written; the pipeline does nothing on it and says so once in the machine room.
- Jobs: an agent job whose timer fired while yerkd was down past the 90 s hand-off window is no longer lost. Its
  definition is kept in its run's folder (`job.json`, 0600) before a one-shot leaves `jobs.toml`, so the file still
  loads; at the next daemon start the run is fired once when it is under a day old, its job unchanged, no later run of
  it has fired and no worker of it started since. Otherwise one line in the machine room names the job, when it should
  have run and why it was not run now. A second start fires nothing.
- Rooms with more than one person: a message folds into the running turn only when its sender is the person in that
  turn, and waiting messages are joined into one turn only while the sender is the same, so one person's message is
  never answered inside another's turn. A room with one person, Yerk AI's own messages, relays and notes work as before.

### need-2026-11-23-137 (#126)

- A lesson the doctor's daily run finds out of the Claude docs' lesson shape now gets a proposal that settles it:
  `yerk curate --rules` proposes a keep for each one, numbered with the night's other proposals, saving nothing. Its WHY
  names what the lesson misses (no reason given, an absolute rule missing its scope or exception, no one-line summary
  first) and the docs sentence that asks for it. Before, a lesson whose words were written by hand after its filing,
  past the gate, was found out of the shape every day and filed the lesson need every day. The doctor's line said
  `yerk curate --rules` proposes the fix, but it proposed nothing for a lesson, since no proposal writes a lesson's
  words and none of the owner's words is ever changed or added to.
- `yerk curate --apply DAY N` on a keep writes one row to `<memory>/rules-kept.tsv` (the slug, the day, a hash of the
  lesson's words, the checks it missed) and changes nothing else: the lesson's file stays byte for byte. A keep applies
  beside a rulebook proposal, and undo puts the row file back as it was. A keep whose lesson's words changed after it
  was proposed is refused before anything is written.
- The daily run names a kept lesson apart in `docs/shape/lessons.md` ("kept as it stands, on the owner's word") and
  files no need for its misses while its words hash the same. Once its words change again, by hand, its misses count
  again and the report names it as changed since. A front matter a room cannot read (no class first, or past 400
  characters) is never kept, since that is the file's layout and not his words. A filing with `remember` and its job, or
  a retire, takes the lesson off the list, as it takes one off `rules-no-reason.tsv`.
- A keep holds only the checks its row names, the ones the owner said yes to. A check added or tightened after that word
  (a lower number in budgets.toml `[shape]`, a re-pinned sentence, the page of a model a room starts running) that the
  lesson misses counts, and the next night's keep names that check alone; applied, its row holds the earlier keep's
  checks beside it while the words hash the same.
- A keep names only what the lesson's words miss. A lesson whose only miss is its front matter (no class first, or past
  400 characters) gets no keep, since no keep holds the file's layout, and a lesson missing both gets one keep, for its
  words, and none for its front matter the nights after.
- `yerk curate --rules` reads the store as the daily run does (`doctor.store_read`, the pages of every model a room
  runs), so it proposes a keep for each lesson the run finds whose words miss the shape (`yerk explain lesson-keeps`).

**Upgrading:** nothing to do. An install with no `<memory>/rules/` folder gets no keep. budgets.toml's `[code] lines`
rises from 35,340 to 35,418, with its dated reasons; an install that keeps its own budgets.toml takes it.

## 2026-11-22

### need-2026-11-22-136 (#125)

- web_fetch reads an ÖBB ticket shop link (`shop.oebbtickets.at/en/ticket?stationOrigName=FROM&stationDestName=TO&outwardDateTime=YYYY-MM-DDTHH:MM`)
  as the next five trains from that time, each with its changes, legs, platforms and its own shop link, read from
  Scotty, ÖBB's own timetable service, and each train's lowest fare asked of the shop's API as the shop's page asks it
  (one adult, no discount card; a fare covering only part of the trip said so). The shop's page is a script app behind a
  captcha on every rung, so no rung climbs to it; a fare step the shop's bot wall refuses is named with its status and
  the trains still come, and a link short of a station or its date gets the link's shape (`oebb-trains`).
- The cold read's fixes (PR 125): docs/GUIDE.md's Web reach names the ÖBB reader, and tests/test_web.py pins
  `yerk explain oebb-trains` and a room's ask for train tickets and times reaching it. A read lists five trains at most
  (Scotty gave seven live), a trip of a day or more is timed in days' hours (26 h 45 min, never 102 h), and a Scotty
  refusal names its code alone, since it reaches the room outside the untrusted wrapper.
- **Upgrading**: budgets.toml's `deferred_tool_names` is 3,781 (web_fetch's description one sentence longer, 200 more)
  and `[session_start] total` 134,362; an install that keeps its own budgets.toml takes both.

### hands-line-2026-11-22 (#124)

- budgets.toml's `mcp__hands__` line is what the rooms send: 10,970, read from the newest request shapes of the two rooms
  that started a process after need 133 landed. The plug-in's entries did not change. The last two raises of this line
  (need 127 and need 133) had added the plug-in's own count of its entries, which is its compact JSON, while Yerk AI
  counts each entry as a room's request holds it, so the line stood 17 under what a room sends and the morning diff
  showed `mcp__hands__: 10,970 > 10,953` for those rooms. The budget test's fixture holds the entries as sent (the
  browser's 5,587, the mac's 1,309).
- **Upgrading**: budgets.toml's `mcp__hands__` line rises from 10,953 to 10,970 and `total` by the same 17, to 134,162.
  An install that keeps its own budgets.toml raises both the same way. Nothing a room is sent changes.

### curate-lessons-2026-11-22 (#123)

- `yerk curate --rules` (the 04:30 job and curate's own phase) now knows a converted store. Its index, `rules-topics.md`
  and `rules-overflow.md` are no rule files of the pass there, so no merge, cut, condensation, topic move or promotion is
  read off an index line and the proposals file's size list holds only the rulebooks. Before, an index line repeated its
  job's words in its file name, so two jobs that open with the same words were proposed as a merge of near-duplicate
  words, and the gate kind read only each job's name.
- Each room's rulebook is proposed on as before. Each live lesson is read once as its rule line, its examples out, for a
  gate alone (a code check named, never built): its BEFORE names the lesson's file by its cite at its summary's line, and
  it saves nothing. A retired lesson is never read. A lesson changes when it is filed again with `remember` and its job,
  or retired, so the pass proposes nothing else for one.
- `yerk curate --apply` on a converted store refuses, before it writes anything, any proposal that would write the index,
  `rules-topics.md`, `rules-overflow.md` or a lesson's file, and a list holding one is refused whole, nothing applied.
  This covers a record written before this change, such as a merge of two index lines. A rulebook proposal still applies
  and its undo still puts the file back byte for byte. An undo of an apply from before the conversion puts nothing back.
- `yerk calls fix` refuses a line of a lesson's file up front, as it refuses a line of the rules file: nothing is filed and
  the call stays unfixed. Before, on a converted store the correction's note was filed in the day log while the lesson's
  line was left as it was, so a rule read as corrected when it was not.

**Upgrading:** nothing to do. An install with no `<memory>/rules/` folder is proposed on and applied exactly as before.

## 2026-11-21

### lesson-store-2026-11-21 (#119)

- The rule store can now be kept the way the Claude docs keep a memory: "Store one lesson per file with a one-line summary
  at the top." Each lesson is `<memory>/rules/<slug>.md`: its front matter first (`class:` its first key, the block under
  400 characters so every room's class read finds it), then its summary, one imperative line a room can follow with the
  body unread, then the body with its reason and cited examples. `rules.md` becomes the index, one line per job, the job
  and its lessons' files, in the order filed, with no summary, so a store whose rules split into several lessons each
  stays under code-memory's limits.
- On a converted store, `remember` with `job` replaces its job's lesson in place (the docs' "update an existing note
  rather than creating a duplicate"), its old words a note in the day log, or adds a new lesson; a slug never changes and
  never names two lessons. `retire` deletes the lesson's file and writes a row to `retired.tsv` (slug, day, replaced by),
  so a cite to it still leads on to the lesson that replaced it. On a capped install, a filing that takes the index near or
  past code-memory's 200 lines or 25KB is filed, and its result says to shorten the index by merging or retiring lessons;
  the daily run keeps naming an index past them. On an uncapped install the index's size is a measurement and never an
  instruction: a filing's result says nothing of it, since a room told to retire lessons to make room would trim the
  owner's rules by itself, and the daily run says the size as a line of its own from 90% of a limit, filing no need for
  it. Nothing is refused for the index's size.
- A session start loads the index; on an uncapped install it carries every lesson whole, so a room knows what it knew. On
  a capped one it carries a line for each lesson the room may have, its summary and its file, built from the lesson files
  (the index on disk stays one line a job), and a lesson with a body rides whole on its words where a topic rule did. A room kept to a lesson by its rooms mark, a sealed room and a
  person's room see what they saw. A session that began before a conversion is told nothing about it, only a lesson changed
  since, since the docs say to make such changes "in new conversations only".
- Recall reads each lesson as one chunk with its front matter out, so a room's name in a lesson's scope never matches a
  search. Its walk from a replaced line to the live one now runs up to 64 hops and stops when a cite repeats (it gave up
  after five; real chains ran ten), and goes on through old `rules.md:N` and `rules-topics.md:N` cites and tombstones to
  the live lesson. `read_memory` on an old cite reads the lesson its rule became.
- `yerk curate --lessons` converts an existing store. Its dry run writes one proposals file,
  `<memory>/rules-proposals/lessons-<day>.md`, and nothing else: each original rule by its cite, the lessons made of it,
  each one's result from the gate a filing passes (on the pages every room reads and the Claude Fable 5.2 page, whatever
  model the rooms run, since the owner's order of 2026-11-09 names that page), and each change as a listed item (a quote of the rule kept whole, word for word,
  with its day-log line, a sentence left out or rewritten and why, a reason added and its line, the scope written into an
  absolute, a never whose rule gives no exception carried as written, a rule with no reason on file, the rule's caution). A rule already in the shape is split as it
  stands; the rest go through curate's propose and knock-down model pass. The dry run is not ready while the index it would
  write is past either of code-memory's limits, and says by how much. A frozen trigger test refuses a split that loses
  an owner message of the last 14 days that loads its rule today. `yerk curate --lessons-apply FILE` takes that exact file
  and refuses unless every lesson passes the gate, every original is accounted for, the trigger test passes and the store
  is byte for byte the one the dry run read; it copies the originals to `<memory>/rules-backup-<day>/` first.
  `yerk curate --lessons-undo DAY` puts them back.
- The conversion's model pass now produces lessons that pass. The `Lessons` prompt states each check the gate makes, in
  plain words with the docs' sentence where the gate quotes one, and asks for a reason in every lesson's body after
  because, since or so that, in the rule's own words: "which slows the page" is a reason to a reader and none to the
  gate. A rule whose lessons the gate refuses, whose words are not all accounted for or that the knock-down dropped goes
  back to the model with its proposal and the exact findings (`Lessons again`, two rounds at most); one still failing is
  listed with its findings, never split as it stands in silence. The first proposal, each knock-down and each round back
  run in calls of 8 rules side by side: on a copy of a store of the owner's size, 16 rules to a call ran 9 minutes, and
  a round's failing rules in one call came to 189,352 characters and ran 11 minutes.
- The model sees each rule's examples, numbered, and names the lesson each goes in; code puts it there as the day-log
  line it means, or as its words when no line passes, never counted toward the body's length; a quote is read whole across the sentence ends inside it, so its halves no longer read as
  sentences left out. Every lesson keeps the words its rule loads on today as its `on:` words, so a split cannot lose a
  trigger: each smallest set of its trigger words that loads it today, or each word alone where a set would not do. On a
  copy of a store of the owner's size, over its last 14 days of owner messages, that loads 2.7 times as many lessons'
  rules as load today, where each word alone would load 7.8 times as many.
- A rule with no reason on file stays listed, and so does each lesson of a split rule whose part the rule's words give
  no reason (its other parts have one); the verdict counts those lessons apart from the gate's other refusals.
  `<memory>/rules-proposals/reasons.tsv` is where the owner's side supplies one (the proposals file lists each rule or part
  "for the owner's side"): a row a reason, so a rule may have one
  for each such part, tab-separated, its cite, the `daily/<day>.md:N` line that holds the reason and the reason in that
  line's words; the dry run hands each to the model and lists it as supplied.
- The accounting no longer reads a listed sentence as not accounted for when it holds a quote code cites, when the parts
  the model listed overlap (a quote left out inside a sentence listed whole), when all that is left is a store mark
  (landed, bounced) the prompt asks written nowhere, or when it is the `<examples>` wrapper round a rule's examples. An
  example the rule itself gives as a cite goes in as the rule has it, its gloss whole: past the gate's six words it is
  listed as an example kept as its words, worked out again by the apply from the rule's words and no finding in the
  daily run, and a gloss of the conversion's own past them still counts. An `<example>` the
  model writes that the rule does not give goes back to it. `Lessons` and `Lessons again` say to keep a quote the rule
  rests on in its lesson, to write in only the scope and the exception the rule gives and none where it gives none, to borrow no other part's reason and to write no caution the rule does not give, the things the knock-down
  dropped most proposals for.
- Nothing the owner said is changed and nothing is added that he did not say. An absolute whose rule gives no exception
  gets none: its lesson is carried as he wrote it, listed apart, not counted in the verdict, passed by the apply for that
  finding alone and written to `rules-no-reason.tsv`, whose rows now say what is missing (a reason, an exception); the
  daily run files nothing for it and names it apart. A cite names the line it means or there is none: never a line
  written after the rule was filed, the day and time a passage names, his own line for his words, else the earliest. A
  quote of his goes into its lesson whole, word for word, never cut and never a pointer, and the rule's caution stays in
  a lesson word for word. Each lesson is written to be read alone, and a reason for the whole rule is a `Why:` sentence
  of its own in each lesson it backs. `<memory>/rules-proposals/findings.tsv` (`cite<TAB>finding`) sends a rule back:
  `--from` redoes it with the findings shown, redoes a rule whose lessons hold what the code no longer writes, and says
  how many it redid for each reason.
- His words win over the gate's shape. Where a finding of the gate on a lesson can only be met by changing a sentence or
  a quote of his, the lesson is carried as he wrote it, listed for the owner's side, and the model is never sent that
  finding: a never whose own sentence in the rule gives no exception (an exception in another sentence changes nothing),
  a quote of his kept whole past the gate's 8 words, a sentence of his holding "landed" or "bounced" beside a quote, and
  an example of his kept as its words. Each is named in the dry run's head and not counted in its verdict; the apply
  works each excuse out again from the rule's words in the file and refuses a list they do not bear, then passes that
  finding alone and writes the lesson to `rules-no-reason.tsv` with what it lacks; the daily run files nothing for it and
  names it apart. A part of his quote (cut, split into pieces, joined across an ellipsis), an exception or a seal ("no
  case lifts it") given to a never whose own sentence gives none, and an example placed twice are each a fault sent back,
  and `--from` redoes a rule whose lessons cut his quote. The model may refuse the line code cites an example to, with
  its why, and the example goes in as its words; a day named that is none cites nothing; a day-log line stamped up to
  120 seconds after a rule's trailer time is its filing's own. Each example is counted once, by its place. The words
  that give a quote as his are he, him, his, the owner, "in reply to" and the names `[curate] owner_names` gives.

- A reason on file is his words too: it goes into its lesson whole, in quote marks, given as his (he said, his words,
  his order), and where the gate then asks a cite in its place the lesson is listed as his quote kept whole, worked out
  again by the apply from the file's record and `reasons.tsv`. A part of it, one in the lesson's own voice and one quoted
  but not given as his are each a fault sent back, and `--from` redoes a rule whose lessons hold one. `--from` no longer
  redoes a rule for the gloss the model gave a cited example: an example is cited by the old search only when its line
  is not the one the picker gives today. A dry run from an earlier file reads each day log once for its excuses.

- A sentence giving his reason on file whole and as his, with no "landed" or "bounced" in it, counts as his sentence where
  the gate reads an exchange beside his own marked sentence, so the lesson is listed as his own sentence kept and its
  reason as his quote kept whole. A body of his sentences past the 600 characters is listed as his words kept whole, past
  the length, when every sentence of its body is his as he wrote it, never refused for its length: named in the
  head, worked out again by the apply, written to `rules-no-reason.tsv` as lacking a body under the length, and no
  finding in the daily run. `yerk curate --lessons --from FILE --redo CITE` asks a rule again by name, never kept, even
  one dropped again with its findings shown; a name that is no rule's cite is refused before anything runs.

- A final that restates a lesson's cite (`rules/<slug>.md`, with or without its line, as a filing's own result gives it)
  is a filing report too, as one restating `rules.md:N` is; `rules.md` and `rules-topics.md` still need their line, since
  those names come up in plain talk.
  The morning diff and `yerk room add` measure each room's session start with the install's own budgets and the room's
  name, so an uncapped install's converted store counts the lessons that room is sent, whole. A rules-overflow.md found on
  a converted store is left as it is, since that store reads no rules-topics.md, and the start logs why.
- A capped start on a converted store carries a line for each lesson the room may have, its summary and its file, again:
  with the job lines alone, a lesson of one sentence (a summary, no body) reached a capped room neither at its start nor on
  its topic. `rules.md` on disk stays one line a job.
- The dry run's verdict counts a reviewer's drop: a rule whose proposal the knock-down still drops after the last round
  makes the file not ready, "N rules the reviewer dropped after the last round, each listed", each such rule carrying a
  listed item with the reviewer's words, though every lesson of it passes the gate.
- `Lessons` and `Lessons again` say where a rule is cut, since a lesson cut off from the step its reason belongs to was
  refused for no reason, and one lent its neighbour's reason was dropped: a rule stays one lesson when it fits the checks;
  it is split only when it cannot fit, into as few lessons as fit, each cut placed so that every lesson holds a step whose
  reason the rule gives, a step with none staying in the lesson of the step beside it, in the rule's order; a reason stays
  in its own step's sentence in the rule's words, and a limit the rule states is written as it states it. A "no reason
  given" finding on a lesson of a split rule is met by moving its steps into the lesson beside it.
- The accounting reads a sentence whole across an abbreviation in brackets ("(E. Vol. 12)"): a bracket is never cut at
  a stop inside it, and a bracket's own last stop still ends its sentence.
- `yerk curate --lessons --from FILE` resumes a dry run from an earlier proposals file, from any folder or store. A rule
  is kept from it word for word, with no model call, when FILE has it under the same cite with the same words, each of
  its lessons passes the gate as an apply reads it today, every sentence is accounted for, it lost no trigger, nothing of
  it was still failing after the last round (the reviewer's drop among them), no slug of it is retired, and
  `reasons.tsv` holds the same rows for its cite as then (the record now keeps each rule's rows). Every other rule goes
  through the pass as in a fresh run, its lessons taking no slug a kept one holds; the trigger test and the verdict read
  all of them. The file's head says how many rules were kept from which file and how many redone, and each kept rule
  carries a listed item saying so. A model pass is not repeatable, so a second full pass lost what the first got right;
  one that keeps what passed only gets nearer to ready, and a rule filed after the review costs one rule's conversion.
- "No reason on file", said by the owner's side: a row `cite<TAB>none` in `reasons.tsv` says it has looked and no file
  holds a reason for that rule, or for the parts of it that come out with none (a cite may have reason rows and a `none`
  row together). A lesson of such a rule refused only for a reason is listed as "no reason on file, as the owner's side
  says", is not counted in the verdict and is not sent back to the model; any other finding on it still counts. The
  apply passes those lessons for those findings only while the row is there and writes their slugs to
  `<memory>/rules-no-reason.tsv` (slug, day, the old cite), beside `retired.tsv`; undo removes it. The doctor's daily run
  counts no missing reason of a listed lesson and files no need for it, and `docs/shape/lessons.md` names them on a line
  of its own. A filing that replaces a listed lesson gives its reason at the gate and takes it off the list, as a retire
  does; the write gate for a new rule is unchanged. Without it a rule with no reason on file could never be applied,
  and no reason is ever invented for a rule of the owner's.

**Upgrading:** nothing changes until the conversion runs: an install with no `<memory>/rules/` folder keeps its
one-line-per-rule files. To convert, run `yerk curate --lessons`, read the proposals file, then
`yerk curate --lessons-apply <that file>`. The memory index skips `rules-backup-*` folders from its next start.

### need-2026-11-21-135 (#122)

- A room asked why a check on one of Yerk's pull requests is red now names the failing tests. `github_state` used to
  list a red check by its name alone, so a room asked whether a worker's tests hold on the box could say only that a
  check was red: the box CI keeps its record of each commit where no room reads, and a room has no shell. Now each red
  check comes with its own words on GitHub (the box CI's words name the first failing test and the counts, cut at
  140 characters), and when `[needs] ci_log` names the folder the box's CI keeps its record of each commit in (one
  `<full sha>.txt` a commit), the daemon reads the head's record too: from its newest run, every test its lines name as
  failing, once, and those lines, the first twelve, which say on which Python and in which step, with the
  counts (a mypy, ruff or install red is its line, with no test). A record names a step's first failing tests, so the
  counts say when more failed, and a name it cut inside its parameter is given as the test without it, never as an
  id no test has. No folder named, no record of that commit and a
  record that names no failure each come back as one line beside GitHub's words. It is a file read on the box; nothing
  more is asked of GitHub.
- The `red-checks` entry in abilities.toml says how, so a room asked why the check is red, or whether a worker's tests
  hold on the box, answers from it.
- The tests: 3 new in tests/test_github_state.py (the wall the room met, a red check with no test named, is now the
  record's failing tests whole with their lines, from the newest run, with a status cut mid-name adding none and another
  commit's record never read; and the record's other ends: none there, none failing, a mypy red, past twelve lines, a
  head that is no full sha; and what the deeper check broke with no test failing or found wrong on the box's real
  records: a branch named for a failure read as a failing line, a cut name, a test named twice, a line that says timed
  out, errors or Failed, a line past the width, a full sha with a path after it, a record that cannot be read, a
  pending check, a branch's pull request, a folder named with ~) and 1 in tests/test_abilities.py; the first
  github_state test reads `red` with each check's words.
- **Upgrading**: yerkd.toml takes `[needs] ci_log = "<folder>"`, the folder your box's CI writes its record of each
  commit in, read at the daemon's start; without it github_state gives GitHub's words for each red check and one line
  naming the setting. budgets.toml: `[code] lines` 33,661 to 33,696, and the per-message recall line 2,200 to 2,300
  with its cap 5,850 to 5,950 (with this entry's name and need-2026-11-21-134's `worker-branch` both in, "what can
  you do" came to 2,201 and rides whole or not at all; a message's recall on a hit may run 100 characters longer),
  each with its dated note; an install that keeps its own budgets.toml raises them the same way.

### need-2026-11-21-134 (#121)

- A room relaying a worker's result can check the branch, head and commits the worker names, a plug-in's branch too.
  The `worker` tool's report now reads each worktree in the worker's folder with git: the repository's own checkout and
  the branch it is on (the base), the worktree's branch (none when detached) and head, how many commits each side has
  that the other lacks, the newest ten its base lacks with each one's short sha, subject and age, and how many of its
  files are not committed. `yerk worker report <id> --json` shows the same.
- Before, a room asked to check a plug-in worker's branch had its Read of the worktree's HEAD and its Grep of the
  plug-in's refs refused. A linked worktree's `.git` is only a pointer into its repository's own `.git`, which no room's
  rules open, and a commit there is compressed, so a read rule would not have shown the commits either. A plug-in kept
  outside Yerk has no GitHub for `github_state` to read. The room checked the worktree's files instead.
- The read writes nothing: no fetch, no ref, no lock, no index, and no fsmonitor or signature program runs. It runs off
  the daemon's loop. A worktree git cannot read gives git's own first line of why, and the rest of the report still
  comes. The plug-in's `.git` stays closed to a room's Read; no new rule is written.
- The mechanics' line on checking a worker's claim says the report names each worktree with its branch, head and
  commits. New ability entry `worker-branch` (`yerk explain worker-branch`), found by asks such as "the worker's
  branch". The README and the GUIDE say it beside the worker reads.
- **Upgrading**: nothing to change. The mechanics stay inside their 8,900, and budgets.toml's `[code] lines` rises from
  33,625 to 33,661.
- The deeper check, on the worker the need came from: its branch had been landed by the time its result was relayed, so its base lacked no commit and the report listed none. A branch its base already holds lists its own newest ten and says so (`on_base`). Tests for what the read promises and no test held: a stale index left as it was, no fsmonitor program run, each git call's guards and its 20 seconds, ten commits, a subject and a why cut, a folder with a .git of its own never read. A clean filter the repository's config names can still run on a changed file, and the docstring says so.

### need-2026-11-21-133 (#120)

- A room can click the second or third of several buttons that share one label in the browser, and scroll a tab. On a
  page where several controls share a label, such as one "Preview seats" button for each group of a showtimes page, a
  click by that label used to take the first every time. Now it clicks none of them by itself: the reply lists each in
  page order by its number (`nth`, from 0), where it sits against the view (in view, above, below, not drawn) and the
  words near it, such as its group's heading, and the room calls again with `nth`. The control the browser checks for
  your word and for a pay button is the one it clicks, and the click runs only while the page still shows the same
  number of them.
- The browser's new `scroll` action moves one of the room's tabs a screen down or up, to its top or bottom, or to a
  control by its label, so a shot shows what sat below what the tab showed. It is a read, like a shot: it needs no word
  from you, and a picture taken before it is not clicked by position until a new shot is taken.
- Both are built in the browser plug-in (the hands plug-in's branch need-2026-11-21-133 at 8f9ffae, 211 cases, its
  newer main merged in); here, the `pick-and-scroll` entry in abilities.toml says how they work, so a room that meets
  several alike buttons asks for the one it means by number.
- **Upgrading**: budgets.toml's `mcp__hands__` line rises from 10,616 to 10,953 for the plug-in's longer tool entries,
  and `total` by the same 337, to 134,145. An install that keeps its own budgets.toml raises both the same way.

### need-2026-11-21-132 (#118)

- The orange "docs moved" line for the index check is gone. Claude Code's memory page (code-memory) was reworded by
  2026-11-21, and the sentence the index check pinned, "The first 200 lines of `MEMORY.md`, or the first 25KB,
  whichever comes first, are loaded at the start of every conversation.", was no longer on it, so that morning's
  doctor run said the line in the machine room and filed a need to re-pin it. The pin is now the page's sentence as
  it reads, under "How it works": "While auto memory is on, the first 200 lines or 25KB of `MEMORY.md`, whichever
  comes first, load at session start." A finding on a rules file past its limits quotes it, and the limits read off
  it are the same, 200 lines and 25KB. Every other pinned sentence is still on its page word for word.
- A test holds that paragraph of the page as fetched, so a box with no fetched docs checks the pin too. It also pins
  that a page missing a pinned sentence files the re-pin need, never the lesson one, with the doctor's line as what
  was tried.
- The `lesson-pins` entry in abilities.toml says how the pins work, so a room asked about a "docs moved" line answers
  that the re-pin is the pipeline's to build.
- **Upgrading**: nothing to change.

## 2026-11-20

### logins-notes-doctor-2026-11-20 (#117)

- A room files a picture's words with a password, a passphrase, a key or a token the picture shows written `[left out]`
  in its place, never its value. The `seen` tool's description and the backfill's rule say it in the same words.
  Before, both told a room to keep every word on a picture verbatim, so a login sent as screenshots would sit in a
  note that recall shows again.
- The daemon refuses such a note before anything is written: a line of its words, or of what it shows, that holds a
  key, a password line or a token line (the doctor's shapes), or the password of a login saved with `/login`. The
  answer names the line's number and the kind and asks for the note again with `[left out]` in the value's place; it
  never repeats the value or the line. A saved password is looked for when it is 8 characters or more with a digit or a
  symbol in it, or 16 or more of any kind, since a shorter or plain one would be found in ordinary text. A one-time code
  is filed as it is.
- `yerk doctor` reads every room's inbox for the text kinds the index reads there, the notes on pictures among them;
  before, it read only the memory tree and the private folder's attachments and imports. A finding there names the file
  by its path under the state folder and its line. A one-time code in one is dated by the file's own time and is dead
  two days after it.
- In every file it reads, a line that holds a saved login's password is red, a kind of its own, `saved password`, named
  by file and line, never by value. The finding says to scrub it and, since the password is out, to change it on its
  site and save the new one with `/login`. `yerk doctor --scrub` swaps the value for `[scrubbed]` on that line, the file
  copied first, as for a shaped line.
- **Upgrading**: budgets.toml's `yerk_tools` rises from 29,300 to 29,400 for the `seen` entry's 119 more characters,
  and the session-start total rises from 133,708 to 133,808. `[code] lines` rises from 33,548 to 33,625. Each raise has
  its dated reason in the file. The first doctor run after the deploy reads the inboxes, so a note filed before this
  that holds a secret is named then; `yerk doctor --scrub` takes its value out.

### need-2026-11-20-127 (#116)

- A login you hand over is saved as a secret, and a room signs in with it without ever seeing the password. `/login`
  in any of your rooms takes a name, the site, the user and the password. A slash command reaches the daemon, never a
  room's session, so no room reads it. The daemon writes it to `secrets/NAME.login` in the private folder (0600, in a
  0700 folder). The answer, which only you see, names the login, its site and its user, never the password. Saving
  the same name again replaces the password; a name that is not lowercase letters, digits and hyphens, a site that is
  not a host name, an empty or multi-line user or password, and a link where the file goes are refused, and nothing is
  written. Before this, a room you sent a new site's login in pictures could not file it: its shell cannot write the
  secrets folder, the browser's keep saves only a key a page shows, and typing the password through a tool call puts
  it in the room's kept transcript.
- Signing in rides on the browser plug-in, which is kept outside this repository (hands-mcp, branch
  need-2026-11-20-127 at 9f7c3ca, 184 cases). Its `type` takes `login` and `part` (user or password), and the plug-in
  reads the file itself. So the password is in no tool call's arguments and no reply. It types only on a page of the
  login's own site over https (its host or a subdomain of it), puts the password only into a password field and the
  user only into a text field, and never types on a payment page. A name that is not saved gets the list of saved
  ones, by name and site. Every saved password is scrubbed from every reply after, as a kept key is.
- The site is checked against the address the browser itself gives for the tab, never against what the page's own
  script answers, so a page of another site that claims the login's address gets nothing typed. The user and the
  password reach the browser's driver on its stdin, never on a command line, where any process of the same user could
  read them.
- The abilities entry `logins` tells a room handed a login in a message or a picture to ask for `/login`, never to type
  it out or file it in memory.
- **Upgrading**: budgets.toml's `mcp__hands__` rises from 10,470 to 10,616 for the browser entry's 146 more bytes, and
  the session-start total rises from 133,562 to 133,708. `[code] lines` rises from 33,467 to 33,548. Each raise has its
  dated reason in the file. The new slash command is registered at yerkd's next start.

### video-other-browser (#115)

- A room whose browser is not signed in to Instagram on the computer it asked now reads a locked reel in the other
  computer's browser by itself. The browser plug-in's video action (kept outside this repository; on the owner's box
  hands-mcp main at e3b605e since 2026-11-20) answers a browser that is not signed in with the other computer's browser
  to call, and says to ask the owner to sign one in only when neither is. Before, it sent the room to the owner first,
  though a room on a box where one of two browsers is signed in settles that with one more call. Shown that day on the
  owner's box with one link: one computer's browser answered that it is not signed in and named the other, and the
  other saved the video.
- Here, the manifest says the same. The browser entry's line on the computer the owner names gains the one case a read
  moves without the owner naming it, a tool's own reply that says to call the other one; a browser that is down is
  still told to the owner, never read around. The locked-reels entry says that miss the same way. Two cases pin the new
  words.
- The same plug-in change holds each guard of the video action by a case of its own, fetches a file only over https
  from a host Instagram's own files come from and follows a redirect only to one, closes the tab it opened on every way
  out, and says how many of a post's videos past its first 10 were not saved.
- Nothing in the harness's code changes, so no budget line moves.

### shot-fits-click (#113)

- A spot a room reads off a picture of its tab is where a click by position on that tab lands, on a screen drawn at any
  scale. A picture was the screen's own pixels (2560 by 1239 for a page of 2048 by 991 drawn at 1.25, twice the page on
  a Mac), a click takes the page's pixels, and Read shows a picture at most 2000 pixels on its longer edge, shrunk
  again past that. Measured 2026-11-20 on a test page with three buttons, at 1.25: a spot multiplied back as Read's
  line says missed and hit bare page, and a spot passed as shown hit only because the two sizes nearly cancel on that
  one screen. A picture is now the page's own pixels at most, its longer edge 2000 at most, which Read shows with no
  shrink, and the plug-in divides a spot read off it by the picture's scale before anything reads or clicks the
  point. By hand that day, through the browser's tool on a fresh tab: a button read off such a picture at 1543,701,
  divided by its scale, is 1580,718, the button's own middle, and the press there landed. Then through the
  plug-in itself, at 1.25 and on a screen drawn at 2: each button clicked at the spot read off the picture, and
  hit.
- The reply to a picture gives its size beside its path, and every reply to a click by position names the spot as the
  room gave it, never the page's. A spot outside the picture, or a click on a tab that is another size now than when
  its picture was taken, clicks nothing and says to take a new picture. A tab never pictured, and a click by label,
  answer as before.
- A picture comes back in under a second from any of a room's tabs, the one a minimized window shows too, where a
  tab's first picture waited 25 seconds and failed. The browser's window is never shown on the owner's screen for one:
  the plug-in showed it for a retry after that wait, and that is gone. A tab that gives no picture in 25 seconds is
  named with the way on: open the page again in a new tab and shoot that one.
- The plug-in's change is live on its main since 2026-11-20, by a fast-forward to hands-mcp `shot-fits-click` at
  ccdaaa9 (over 7acb28e): 167 of 167 of its offline tests green, its stand-in for the browser's tool printing what
  that tool prints and one row reading the tool itself for the words the plug-in rests on. Its tool entries are
  10,409 bytes, one fewer, so no budget line moves.
- Why: the change before this one said a picture's pixels are not the click's and left that for a change of its own.

**Upgrading**: nothing to do. This block is the record of a change in the browser plug-in, which is outside this
repo; a room has it from its next process start.

### sweep-built-trees (#111)

- The nightly sweep takes what a finished worker's run built to test a day after the worker finished, where it waited
  the folder's whole 30 days: each virtual environment (a folder holding a file named pyvenv.cfg, whatever the folder's
  name: `.venv`, `venv-3.12`, `venv-3.13`) and each folder named `__pycache__`, `.mypy_cache`, `.ruff_cache`,
  `.pytest_cache` or `node_modules`, anywhere in the worker's folder, each moved whole into the trash under
  `workers/<id>/` at its own path, where the trash's own days delete it. On the box that measured it, that was 43 GB of
  the workers folder's 53 GB: 133 environments (32 GB) and 2,513 cache folders (11 GB). The rest of the folder (its
  brief, prompt, report, tasks, exit record and stream, a worktree's sources) waits its 30 days as before, and a worker
  still running, or finished less than a day ago, keeps everything. A tree a process holds open or runs in stays that
  night and goes on the next.
- A link is never followed or moved, a `pyvenv.cfg` that is a link or a folder marks nothing, and the worker's own
  folder is never taken this way, whatever it holds. A worker's folder that is itself a link out of the workers folder
  is no longer walked for its pytest temp trees either.
- `yerk retention --dry-run`, retention.json and the morning line name the new kind `built`; pytest temp trees keep
  their own kind and their own days. One walk finds both and goes into neither: on that box's folder, 142,364 folders
  and 515,464 entries where the pytest walk alone listed 258,183 and 1,617,360.
- **Upgrading**: nothing to change. `[retention] built` in yerkd.toml sets the days (default 1). The first sweep after
  the deploy moves every environment and cache folder of each worker finished between 1 and 30 days before into the
  trash, about 43 GB on that box, and the trash deletes it 7 days later; `yerk retention --dry-run` says the count and
  the bytes first. budgets.toml: `[code] lines` 33,415 to 33,435.

### click-by-position-lands (#112)

- A room's click by position says what it did. The reply names what the click landed on: a control by its tag and
  its words (`BUTTON "Count it"`), anything else by its tag alone, so a field's value or a key a page shows never
  comes back in it. A click the page did not get is said as "browser clicked nothing", with the way on (the control
  by its label, or a new picture and the spot where it is now; for a spot outside what the tab shows, a spot inside
  it): nothing is read after it, it counts as a failure, and the same spot failing twice is not tried a third time.
  A click that cannot be known, a press into a frame of another site or on a page that could not be read, is said as
  sent, never as clicked, with what the tab shows after it.
- It lands on a tab that has not been drawn yet. Every tab the browser opens for a room has no window on the owner's
  screen, and such a tab, opened and clicked by position with no picture taken of it first, took the mouse's move and
  no press, while the reply said "browser clicked". Once a picture had been taken of the tab the click did land, after
  5 seconds. It lands now either way, in under a second: measured 2026-11-20 on test pages that report each press
  they get.
- A click by label answers as before, and so does a click by position whose tool itself fails.
- Not in this change, and the reason a click from a picture can still miss: a picture's pixels are not the click's.
  On a screen drawn at 1.25 or at 2 times, the picture is that much larger than the page a click measures, so a spot
  read off the picture is clicked that much too far from the top left corner. The reply now shows it, by naming what
  was hit; the fix is a change of its own.
- The plug-in's change is live on its main since 2026-11-20, by a fast-forward to hands-mcp
  `click-by-position-lands` at 7acb28e (over 902312e): 154 of 154 of its offline tests green, its stand-in for the
  browser's click tool printing what that tool prints and one row reading the tool itself for the words the reply
  rests on. Its tool entries are byte for byte as they were, so no budget line moves. The same branch pins one more
  page of need 125's as a payment page: a choice drawn by role and not shown, "Bill me" not chosen beside another
  one chosen, holds its words.
- Why: on 2026-11-20, judging need 125, a click by position on a page opened and not pictured was answered
  "browser clicked" three times while the page got no press.

**Upgrading**: nothing to do. This block is the record of a change in the browser plug-in, which is outside this
repo; a room has it from its next process start.

### meter-reading-light (#114)

- A meter reading no longer reads the account's transcripts. The daemon reads each account's meters every 15 minutes,
  with nobody talking, and a card's live ask reads them too, each by Claude Code's own `/usage`; that Claude Code read
  transcripts in the account's `projects` folder, which the meters never need (they come from the service). Measured
  2026-11-20 on one box, one reading took 6.42 s and asked read() for 3,031,635,682 bytes, 644,719,616 of them from
  the disk, with 847 files open, 836 of them transcripts (2,949 MB); where every account's config folder links one
  shared `projects` folder, a round of four readings asked for about 12 GB. With the folder hidden, the same reading
  gave the same two meter lines from 1,123,331 and 932,074 bytes, 222,208 and 1,024 of them from the disk, with 11
  files open, in 4.05 and 3.77 s.
- A reading now runs in bubblewrap (`bwrap`, which Claude Code's own sandbox uses) with an empty folder over the
  account's `projects` folder, for that one process; where `projects` is a link, over the folder it names. Nothing else
  is hidden: the config folder, whose login the reading reads and where Claude Code writes its own files, stays as it
  is, and the real folder is never touched.
- With no `bwrap` on the box, or no `projects` folder, a reading runs as before. Where bwrap itself fails (no meters,
  and its own `bwrap:` line first), the same reading runs once more without it, the log says so once (`usage: the
  transcripts could not be hidden from a reading (...); reading without it`), and that process reads without it from
  then on (the daemon until its next start). Any other failure is said as before, with no second run.
- A reading's Claude Code gets no input: run from a shell with a pipe on stdin, one waited 3 seconds for it.
- **Upgrading**: nothing to change. budgets.toml: `[code] lines` 33,435 to 33,467.

## 2026-11-19

### need-2026-11-19-125 (#109)

- A room can send an order form you ordered now when the page gives an invoice as its payment method, such as "Payment
  method: Bill me": it ticks the terms box and presses Place order or Submit order on your word. The hands plug-in's
  browser read a button whose whole words are Place order or Submit order as a pay button wherever it showed, so an
  order's review step that asked for no card or bank details was a payment page, and its terms box and its Submit
  Order were refused, your word or not.
- Such an order button still makes a payment page, as it always did, unless the page earns the exception, and every
  list the exception uses is of what lets a page through, so a miss on one is a refusal: a payment method on the page
  has an invoice as its value, in force (Bill me, Invoice, Invoice me, Pay by invoice, Bill my account or Bill to my
  account; a radio, an option, a button or a link counts only when the page marks it chosen); no payment method on the
  page names anything else, so "Payment method: X" refuses for every X that is no invoice, a card, a bank, a wallet or
  a made-up name alike; none of the payment marks shows; and nothing the browser cannot read is drawn: no frame of
  another site it cannot read into, at any size from 10 by 10 pixels, in the page, in a box of its own site or in a
  web component, a bot check's own frame aside (reCAPTCHA by its host and its path, never by Google's host alone), and
  no object or embed that is no image. A page that fails says why beside the order button: no payment method that is
  an invoice, a payment method named that is no invoice, a choice not chosen that the browser cannot tie to its words,
  a frame of another site or an embedded object with its host and its size, or more boxes or frames than it reads.
- Only a payment method says invoice. A sentence such as "billed on your next invoice" counts for nothing: the build
  before this one let a page through on one, even on sentences no list of negations, questions and conditions holds
  ("Nothing will be billed on your next invoice."). A page that says invoice only in a sentence is a payment page, as
  before this pull request.
- A choice is tied to its words, or its page says nothing: a radio or a checkbox, the page's own or one drawn by role
  (a radio, a checkbox, a switch or a menu's radio), holds its own words (its label, its aria-label, the words it
  names, a role one's own words, else its parent's when the parent holds no other control) and the words drawn on its
  row, so "Bill me" beside a choice not chosen is no invoice, whether the choice has no label, a label that says only
  "Select", or is an empty box a component library draws; one with no words at all and not chosen leaves nothing in
  its page or box in force. The cost, and it is wanted: a checkbox or a switch not chosen on Bill me's own row,
  labelled or not, makes the page a payment page. What the browser did not read refuses too: a page or a box with no
  answer on its payment methods, and more boxes or frames than it returns.
- The payment marks stay beside the invoice payment method as a second look: a card field, a payment frame, a saved
  card, a payment service's address, another pay button, bank details (a bank account's number field, an IBAN, a sort
  code, a bank word with its digits after it), a masked number (•••• 4242), and a card, wallet or balance the page
  names. The first build rested on them alone, and this pull request's three cold reads each found one more way of
  paying they did not name ("Visa 1234", "Chequing account ending 1234", a card form in a 300 by 44 frame of another
  site), each a click that would have paid on your word, so the build was made again on the rule above.
- On an order form each field set, click, typed value and file, the order button's own click included, waits for your
  word in the room (the browser's `confirmed`). An open or a read of the page, and the refusal, say it is one, that
  the page gives an invoice as its payment method with the value it matched, and what it checked and found absent
  (never "it takes no card or bank details" as fact), and ask the room to tell you what the page says the order costs
  and how it is billed. A button whose words make a payment (Pay, Buy now, Checkout, Submit payment) still makes a
  payment page wherever it shows and is never clicked, a hidden one included, and neither is an order button on any
  other page.
- The plug-in's change is on its branch `need-2026-11-19-125` (902312e, over 27b806e, 2b2de89, 0479c2e, e9d762d and
  654ecaa): 142 of 142 of its offline tests green, thirty-one running the page probe in Playwright's headless shell,
  among them the review step in its own shape with the reCAPTCHA badge its site draws (an order form, by its payment
  method alone) and each way of paying and each choice markup above, native or by role, beside it (a payment page).
  Its tool entries are unchanged, so no budgets.toml line moves. `yerk explain order-forms` has the ability, found by
  asks such as "submit the order" and "bill me"; `free-bookings` no longer says an amount on a page marks a payment
  page, which the browser never read; `upsell-pages` no longer lists Place order among the buttons that mark a payment
  page wherever they show. The README's Add-ons line names it beside `free-bookings`, at 11,986 of its 12,000 bytes,
  the private folder's last line no longer repeating the Install paragraph's pointer to the guide.
- Why: on 2026-11-19 a room asked to order an item to an address on your word filled the order form to its review
  step, with "Bill me" as its payment method, and was refused its terms box and its Submit Order as on a payment page.
  It filed the need (need 125 of 2026-11-19); on your word the order then went in through the desktop tool, which
  reads nothing of a page, so the careful tool refused what the blind one clicked.

**Upgrading**: merge this before, or with, the plug-in's deploy, which fast-forwards hands-mcp's main to
`need-2026-11-19-125` (902312e, 142 cases). A room sends such an order from its next process start after that. Nothing
in rooms.toml, yerkd.toml or budgets.toml changes.

### need-2026-11-19-126 (#110)

- A room with people answers one more person in its channel when the owner asks there. Who a room answers was
  rooms.toml's `people` alone, which no room reads or writes, so a person's room asked by the owner to answer a second
  person in its channel, whose message was filed as "other" with no reply, had no way to, and answered that person's
  question inside its reply to the owner.
- The new `people` tool, in every room: with no op it says who the room answers; `add` answers a person who wrote in
  the room's own channel, named by one of their messages (its id, the `[m:ID]` that ends its day-log line, or its
  link), from their next message on, in the channel the room watches too; `drop` answers one so added no more, by
  handle or id. Each change only on the owner's own words of that turn (`said`), never a person's.
- Never the owner, Yerk itself, a bot, a webhook or another assistant; never in a room where rooms.toml's `people` is
  refused at the start (an owner room, which reads the owner's whole memory; a shell or a read folder outside a trusted
  room; a room with no layer of its own): each said in words, before any message is read.
- Kept in the daemon's own override file under the state folder, beside the model and thinking level set from the
  room, over rooms.toml, which is never written. Every start joins them to rooms.toml's list; one the start may no
  longer join (the room since made an owner room, the person since listed in `[watch] assistants`) is joined nowhere,
  said in the log, and the start goes on. One listed in rooms.toml is the owner's to edit there.
- In a room that answers more than one person, a line above each person's message names who sent it, by the name the
  server shows them by and their handle, so a person's room never answers its second person as its first; the owner's
  messages, and a room with one person, read as before.
- `yerk room add` never lets one a room answers by asking into a new person's room made like it, as it never lets in
  rooms.toml's people; `yerk import` files their old lines behind that room's wall as a person's, never as "other".
- `yerk explain room-people` has it, found by asks such as "answer them too"; the README's line on who a room answers
  says so.
- **Upgrading**: nothing to change; each room is handed the tool at its next process start. budgets.toml: Yerk AI's
  tools 28,600 to 29,300 for the tool (about 779 as sent), the session start's total 132,862 to 133,562, and
  `[code] lines` 33,260 to 33,415.

### need-2026-11-19-124 (#108)

- An owner room reads Yerk's own fetched docs pages and the doctor's findings now. Its Read, Grep and Glob reached its
  own folders, the checkout that runs and each worker's folder, so a room asked to check a worker's re-pinned docs
  sentences against the fetched page, with that day's doctor findings read first, had its Grep of both refused, and
  checked the sentences against another log's quotes of the page.
- Every owner room's settings now carry two more read rules: the docs folder in the state folder (the Claude docs pages
  `yerk docs` fetches, `docs/claude/`, and the doctor's reports on the rules, `docs/shape/`) and the doctor's last run,
  `doctor.json` (its findings and the last day's repairs). Never an added folder its shell could write, and the secrets'
  denies still beat them.
- A sealed room's rule opens the fetched pages alone, since a shape report or a finding names other rooms' rules and
  files. A room whose privacy is not owner reaches the docs by recall and read_memory, as before, and the findings not
  at all.
- The mechanics' docs line names `doctor.json` beside the two docs folders and says where all three are: in Yerk's
  state folder, a room's work folder's path before `rooms/`, with `read_memory` reading the docs in any room and an
  owner room's Read and Grep all three. Before, it named the two folders by their memory paths alone, and a room looked
  for them in its work folder and in the checkout.
- `yerk explain harness-docs` has it, found by asks such as "the docs page" and "doctor findings"; the README's line on
  a room's read rules and the guide's "Yerk knows its harness" say so.
- **Upgrading**: nothing to change; each owner room's next process start writes the rules. budgets.toml: the mechanics
  line 8,700 to 8,900 for the docs line, the session start's total 132,662 to 132,862, the per-message recall line
  2,100 to 2,200 and its cap 5,750 to 5,850 (with this entry's name and need-2026-11-19-123's `worker-folder` both in,
  "what can you do" came to 2,110 and rides whole or not at all; a message's recall on a hit may run 100 characters
  longer), and `[code] lines` 33,250 to 33,260.

### need-2026-11-19-123 (#106)

- An owner room reads a worker's own folder now, beyond its worktrees. Its Read, Grep and Glob reached the checkout that
  runs and each worker's `wt` and `<plug-in>-wt` worktrees, so a room asked to relay a finished worker's result with its
  patch checked had its Glob of the worker's folder and its Read of the patch the worker left there refused, since that
  worker made no worktree, and gave the patch on the report's word.
- Every owner room's settings now carry one read rule over the workers' root, which Claude Code reads as each worker's
  folder and all under it: its report, brief, tasks and stream, a patch or any file it wrote, and its worktrees. A
  pattern, so a worker started after the room's process is reached too; never an added folder its shell could write, and
  the secrets' denies still beat it. The `worker` tool's report names the folder, as before.
- A sealed room keeps the worktree rules alone, since a worker's brief and stream carry the lines of the room that
  started it. A room whose privacy is not owner reads its own folders only, as before.
- No rule, for the worktrees or the folder, when `[workers] root` is, holds or sits inside the private folder, holds the
  state folder, or, new, sits inside the state folder anywhere but its workers folder (its rooms' folders, the trash),
  since each entry under the root is read whole.
- The relay of a report past its cap no longer says the rest is in a report "which this room does not open"; it says
  the rest is in the report, true in every room.
- The mechanics' code line says a worker's own work is in its folder (its report, a patch, its stream and worktrees) and
  that a sealed room reads the worktrees. New ability entry `worker-folder` (`yerk explain worker-folder`), found by asks
  such as "read the worker's patch"; `worker-code`'s entry says the folder is open beside it. The README's and the
  GUIDE's lines on a room's read rules name the folder.
- **Upgrading**: nothing to change; each owner room's next process start writes the rule. budgets.toml: the mechanics
  line 8,600 to 8,700 for the code line's clause, the session start's total 132,562 to 132,662, and `[code] lines`
  33,238 to 33,250.

### job-units-one-spelling (#107)

- A sync from the command line no longer rewrites every job's unit and restarts every timer. A job's unit names the
  interpreter its run starts with, and each writer named it its own way: the daemon `.venv/bin/python`, the `yerk`
  command `.venv/bin/python3` (its first line), one file under two names. Whichever synced after the other took every
  unit for changed, wrote it again, restarted its timer, and the answer listed every job as "(changed)". Every writer
  now names it one way: the interpreter folder's own `python` when that is the same file, else its `python3` when that
  is, else the path as it is, so an install with no virtual environment and only `python3` keeps `python3`. A unit on
  another interpreter file (another venv, or the system's Python that a venv's `python` links to) is still changed.
- **Upgrading**: nothing to change. The first sync after the deploy rewrites no unit that names `.venv/bin/python`, the
  daemon's spelling, which every unit holds when the daemon synced last; a unit a command-line sync left on
  `.venv/bin/python3` is rewritten once, to `.venv/bin/python`, and never again. budgets.toml: `[code] lines` 33,227
  to 33,238.

### doctor-code-and-pins (#105)

- `yerk doctor` no longer takes a payment reference for a login code. From 2026-11-14 it was red every day on a fact
  file's undated payment line: after "confirmation code starting", the window after the cue word took the reference's
  first letter, the four digits after it read as the code, and the line said to rotate the key. A one-time code's
  digits now stand alone, a whole word: digits with a letter or a digit directly before them are no hit. Every cue word
  stays, so "your confirmation code is 482913", "verification code: 482913" and "security code 4821" are hits as before.
- A one-time code is its own finding, orange: "one-time codes: N in N files, first FILE:LINE; a code works once and soon
  expires, so there is nothing to change, and `yerk doctor --scrub` takes it out if you want it gone". It never says to
  rotate. A key, a password line and a token line stay one red line in today's words; with both kinds found, both lines
  are said. A line that holds a code beside a key, a password or a token is counted with that one, in red.
- A spent code is no hit wherever it sits. The two-day rule that kept old mail's codes quiet under imports/ now holds in
  the day logs, notes and fact files too: a day log's line is dated by its day, an entry anywhere by its own
  `- YYYY-MM-DD HH:MM` (the lines under it share it). A line with no date is still said. `yerk doctor --scrub` leaves a
  line that is no hit as it is, byte for byte.
- The import of an OpenClaw box (`yerk import openclaw:`) withholds lines by the doctor's shapes, so it no longer
  withholds a reference's tail after a cue word either. The texts and mail importers keep their own shapes, unchanged.
- The seven orange "docs moved" lines are gone. The Claude Fable 5.2 prompting page was reworded on 2026-11-13, and
  seven sentences the lesson checks quote were no longer on it word for word. Each is re-pinned to the page's sentence
  as it reads now, so every refusal and finding quotes what the page says: the caution, exception, approvals,
  style-limit, built-up, think-less and reasoning pins. None was retired; each still says what its check enforces.
- A pin's bold lead is quoted with it. The page opens two bullets with a bold lead: "Be explicit about exceptions." is a
  sentence by itself and is the exception pin, and the style-limit pin is the lead with the sentence that leans on it,
  "Style rules for writing: Claude Fable 5.2 follows them closely, so a hard limit ... can make its prose choppy." Pins
  now match with the bold marks left out, as they already matched with a link's address left out.
- **Upgrading**: nothing to change. budgets.toml: `[code] lines` 33,217 to 33,227.

### worker-preamble-tools (#104)

- A worker given Yerk AI's read-only tools is told it has them. An install can give every worker `recall` and
  `read_memory` (`[workers] yerk_tools` in yerkd.toml), and two workers given both read in their PROMPT.md that they had
  "no room session, no Yerk AI tools and no subagents", so a worker read the memory only when its brief named a tool.
- Now that line names the tools it has as its tool list shows them (`mcp__yerk__recall`, `mcp__yerk__read_memory`, or
  the one it was given), says it has no other Yerk AI tool, that they read the memory of the room that started it as
  the room does, and that a brief depending on what the owner or the room said, decided or keeps on file is looked up
  there first. The names come from the one list the start writes to worker.json and the unit turns into
  `--allowedTools`, kept to recall and read_memory, so a name the setting holds that a worker may not get is never said.
- With none given the line is today's, byte for byte, and an add-on's line still follows it, its `confirmed` sentence
  as before.
- The `worker` tool's words say a worker started with no add-on named reads this room's memory with recall and
  read_memory where the install gives workers those; the `schedule` tool's say an agent job's worker has them among the
  room's tools on the same condition. The words are the same on every install. The module lines that said a worker has
  no MCP server, and a job's worker has of the room's tools only add-ons, say what stays true.
- **Upgrading**: nothing to change. budgets.toml: `[session_start.claude_code] yerk_tools` 28,400 to 28,600, `total`
  132,362 to 132,562, `[code] lines` 33,214 to 33,217.

## 2026-11-18

### start-names-unseen-paths (#103)

- A worker's start says which paths in its brief the worker cannot see. A brief named another room's work folder as a
  source; the unit hid it, as it hides every room's folder but the worker's own room's work folder, the start said
  nothing, and the worker ran one source short. Now the `worker` tool's answer (and `yerk worker start`'s) carries
  `unseen`, each such path once in the brief's order, and `unseen_note`, one sentence naming three of them and the
  count of the rest, the work folder a worker does see, and that it runs without them.
- The worker's PROMPT.md has one more line then, naming every such path and asking for them in the report's first lines
  with what was done without them, so a job's run and a need's builder, which read no answer, are told too.
- The start is never refused and the brief never changed: a brief may quote a path it does not ask the worker to read.
  With no such path the answer and the prompt are as before, byte for byte, and the fence is the same.
- What counts is read from the code that builds the fence (`Systemd.unseen` beside `Systemd.sandbox`, one `_fence` for
  both): absolute and `~/` paths, a glob by the part before its first wildcard, each as written and resolved, so a link
  into a hidden folder counts.
- The GUIDE's line on a worker's unit names the work folder it sees and the start's answer; its line on an owner room
  reading Yerk's code names a worker's worktrees beside the checkout.
- **Upgrading**: nothing to change. budgets.toml: `[code] lines` 33,149 to 33,214.

### need-2026-11-18-111 (#102)

- An Instagram reel or post that Instagram shuts to a logged-out reader (an account that limits who sees its posts, an
  age check, a login-only post) can be watched now. `watch` reads as a logged-out reader, as yt-dlp does, so such a post
  came back as "Instagram sent an empty media response", and the signed-in browser's background tab painted a black frame
  with no sound, so a room sent a reel to watch heard nothing of it.
- `watch` now says that wall in one line, Instagram's own first sentence and never yt-dlp's advice on cookies flags, and
  names the way by what the room has: a room with an add-on's browser tool is told its `video` action reads the post
  signed in and saves its video in the room's work folder, then to watch that path; a room with none is told the video
  itself was not seen, never to answer off its caption or its cover. Only a post, a reel or a tv link is marked so, the
  links that `video` reads: a story or a highlight shut to a logged-out reader (yt-dlp's "This content is unreachable"
  and "You need to log in to access this content") is said in yt-dlp's own words, as before, since `video` refuses its
  link and would send the room back to watch. Any other site's login and Instagram's other words read as before.
- The hands plug-in's browser gains `video` (its branch need-2026-11-18-111, a049bf2): the post's own page asks
  Instagram's web API for the post, as its player does, and hands saves each part's video file under
  `hands-videos/instagram-<code>/` in the room's work folder, an MP4 under 300 MB, the folder walked without following a
  link. The session never leaves the browser: no cookie is read or copied, and the file's signed address never reaches the
  room. Not signed in, a post the account cannot see, photos only, Instagram's ask to wait and a refused file are each said.
- New ability entry `locked-reels` (`yerk explain locked-reels`), its built part `watch`, whose entry names it.

**Upgrading**: budgets.toml's `mcp__hands__` line rises to 10,470 and the session-start total to 132,362 for the browser's
longer entry, and the code ceiling to 33,149; both come with the merge. The plug-in's main takes the branch at the same
merge, and the rooms that attach it pick it up at their next start.

### need-2026-11-18-110 (#101)

- An owner room reads a worker's own change now. Its Read, Grep and Glob reached its own folders and the checkout that
  runs, so a room asked to relay a finished worker's result with the worker's code claims checked had its Grep of the
  worker's worktree refused, and told the change on the report's word.
- Every owner room's settings carry a read rule per worktree name over the workers' root: `wt` (Yerk's) and
  `<plug-in>-wt` (a plug-in's) in a worker's folder, the names every need brief gives them. A pattern, so a worker
  started after the room's process is reached too; never the worker's own files (its report, brief and stream), never
  an added folder its shell could write, and the secrets' denies still beat it. None when `[workers] root` is, holds or
  sits inside the private folder, or holds the state folder.
- The `worker` tool's report (and `yerk worker report --json`) names the worktrees a worker left, and the mechanics'
  code line says a worker's change is in them, beside the checkout, so a claim about a change is checked there before
  it is said. A need's builder's clean worktree still goes when it ends, and a worker's folder with the 30-day sweep.
- A room whose privacy is not owner reads its own folders only, as before.
- `yerk explain worker-code` has it, found by asks such as "read the worker's worktree"; the README's line on a room's
  read rules names the worktrees.
- **Upgrading**: nothing to change; each owner room's next process start writes the rule. budgets.toml: the mechanics
  line 8,500 to 8,600 for the code line's clause, the session start's total 131,923 to 132,023, and `[code] lines`
  33,087 to 33,109.

### deploy-waits-for-copy (#100)

- `yerk deploy` now waits for a room's copy that is compacting before it restarts the daemon, instead of dropping it. A
  restart drops a copy in flight, and the room then runs high until the next one lands: on 2026-11-18 a deploy restarted
  the daemon 62 s into a busy room's copy and the room ran past 820,000 tokens through three more turns. The
  quiet window alone could not hold it: copies take 90 to 171 s, longer than a `quiet_seconds` of 60.
- The wait has a bound, the new `[deploy] copy_seconds` (default 300; 0 never waits), so a copy that hangs never holds
  every deploy. Past it the deploy restarts all the same and its card says so in one line, the room and how long its copy
  had been going. While it waits, the reason names the room and the copy's time, as the turn and message reasons do.
- The /status answer (and so `yerk status --json`) gives each room a `copy`: the seconds since its copy in flight
  started, while it compacts or waits to be taken at the running turn's end; null when there is none. The card is
  unchanged. A daemon older than this says no `copy`, which reads as no copy, so the first deploy of it waits for none.

**Upgrading**: nothing to do. Set `copy_seconds` under `[deploy]` in yerkd.toml only to change the bound.

### need-2026-11-18-109 (#98)

- A worker given the web plug-in reads pages now. Its unit sees Yerk's state folder read-only, and the plug-in kept the
  free rungs' rate window there, so every web_fetch in a worker failed before any read ("EROFS: read-only file system",
  on the window's lock file), as a picture's web_image did, and a worker sent to read a list of job postings read each
  one by a plain GET from its shell instead: no blocked-page check, no stealth browser, no cap.
- The plug-in now knows it runs in a worker (the `YERK_WORKER` id and `YERK_WORK_DIR` folder Yerk's worker start already
  hands an add-on) and keeps its state in `web/` in the worker's own folder: its rate window, site memory, call logs,
  meters and its stealth browser's profile. Yerk's state folder stays read-only to the worker, whose shell shares the
  plug-in's mounts, so a worker writes nothing a room's process reads; the worker's sandbox is unchanged.
- The caps hold with every room's: each free read in a worker counts the one window every room's process books with its
  own (30 reads a minute, 6 a host) and books in its own; You.com's 100 searches a day count the same way. A worker's site
  memory starts from the rooms' (a host resting from the free rungs rests for it too) and what it learns stays in its
  folder. The rooms do not count a worker's window, which its shell could write.
- A worker reads no key (its unit has no secrets/), so it runs the free rungs and the keyless search engines only, and
  web_research does not run there, as before. A page's PDF or Word file and a picture still save in the room's work
  folder. A room's process and its files are as they were.
- `yerk explain worker-web` has it, found by asks such as "web_fetch in a worker"; the README's Add-ons line names it, its
  note that the plug-in is outside `[code]` left to docs/GUIDE.md, Web reach, so the README stays under 12,000 bytes.
- **Upgrading**: nothing to change; the next worker given the plug-in (a start's `addons` or its room's `worker_addons`
  naming its server, web-ladder in rooms.toml.example) runs it this way. No tool's description changed, so budgets.toml
  is as it was.

### worker-room-tools (#99)

- A worker now starts with the add-on tools its room gives every worker. The new room key `worker_addons` in rooms.toml
  names them, each the way a worker start's `addons` names one: a tool as the room's `allow` has it, or a server's name
  for each of its tools `allow` names. Every start from the room gets them, whoever starts it: the `worker` tool, `yerk
  worker start`, a booked agent job, the daemon's own workers. An owner room carries `[defaults] worker_addons` unless it
  sets its own, `worker_addons = []` gives a room's workers none, and a room whose privacy is not owner gets only the ones
  it sets itself. A value that is not a list of add-on names stops the start with one line, as a wrong `[defaults] allow` does.
- A default is never a refusal: one the room's `allow` has not is skipped, and one on a server whose table passes a
  credential is skipped with one warning in the log; the worker starts either way. An add-on a start names itself is still
  refused whole when the room cannot give it. The defaults and the named ones are one list with no repeat, and the
  worker's PROMPT.md names every one. The gate is unchanged: a call that carries the owner's word (`confirmed`) is refused.
- An agent job can name add-ons: `addons = [...]` in jobs.toml, `addons` on the `schedule` tool, `--addon` on `yerk
  schedule add`. They are checked against the job's room when it is booked, with the sentence a worker start gives, and
  nothing is written when they are refused; `yerk jobs sync` checks a hand-edited job the same way where it can read
  rooms.toml and names it as one that cannot be scheduled. A note or a script that names `addons` is refused by the key.
  `yerk jobs list` and the tool's list name a job's add-ons. `yerk worker start --addon NAME` names one from the command line.
- The `schedule` tool now says what an agent job's worker has: a shell, files and the web, of the room's tools only the
  add-ons the room gives every worker and those `addons` names, never send, text or email, so a light timed check that
  needs the room's tools is a note. The `worker` tool says what a worker has with none named. Nothing changes where no
  room sets `worker_addons` and no job names `addons`.

**Upgrading**: budgets.toml's `yerk_tools` goes from 28,000 to 28,400 and the total from 131,523 to 131,923 for the longer
tool words, and [code] lines to 33,069. To give a room's workers an add-on, add `worker_addons = [...]` to the room, or to
`[defaults]` for every owner room, then restart yerkd.

### precompact-midturn (#97)

- A room can now start its compaction copy in the middle of a long turn, not only as a turn ends. Until now a room learned
  its session's size only when a turn ended, so a turn that started under the copy's band (`precompact_within` of the
  window under Claude Code's line) and grew across the whole band in one go ended in the held compaction, and a message
  sent then waited about two minutes. In the 96 hours to 2026-11-18, 7 of 1,189 turns grew that much.
- The new room key `precompact_midturn` turns it on: `on` starts the copy at the call whose size first reaches the band,
  read from that call's first stream event (`message_start`), at most once a turn, under every rule a turn-end copy keeps
  (none while one compacts or waits to be taken, none while the daemon stops, a compaction holds the room, the turn was
  stopped or the next run starts a fresh session, never without a live process). The copy compacts while the turn runs
  and the room takes it as the turn ends, so the turn-end compaction reads the copy's size. `log` writes one line, "would
  have started a copy mid-turn at N of its W tokens, ... s into the turn", and starts nothing. `off` is the default, also
  for any other value, which is said once in the log at the start. It reads as `precompact_within` does: budgets.toml
  `[session]`, a room's own key over it.
- The turn the copy was made in reaches the copy as the first exchange of the text its first message carries, ahead of it
  a line saying it was already running when the summary was written, that it is one request asked once, and that it
  finished on the live session and nothing in it is to be done again; that exchange is never cut for `copy_tail`. A turn
  that ends with no reply (a /stop, a failure it cannot get past) drops the copy made in it.
- The size a turn records (the ledger's `context` column, the room card) is fed exactly as before; the mid-turn figure is
  a field of its own. A subagent's calls are not the room's size: Claude Code 2.1.321 streams no `message_start` for
  them, and one that named a subagent, or no thread at all, would be left out.

- **Upgrading**: nothing to change; no room changes until its block or budgets.toml `[session]` sets
  `precompact_midturn`. budgets.toml: `[code] lines` 32,917 to 32,980, with its dated note; docs/budgets.md and
  docs/settings.md are what `yerk docs own` writes from it and from the key's words.

## 2026-11-17

### needs-risky-paths-wait (#96)

- A need whose change touches risky code now waits for a deeper check before it merges. Until now every need the needs
  pipeline carried merged on its one cold read, a change to how a text goes out in the owner's name the same as a word on
  a card. Review is now matched to risk, and the change sets the tier, never who or what built it: the rule the Claude
  Code team keeps for agent-written changes, which the owner asked for on 2026-11-17, in its first, strict step. Decision
  40 stands for everything not on the list: such a need travels exactly as before.
- When a need's cold read says `merge`, before anything is merged or landed, the pipeline reads the paths the pull
  request's head changes against its merge base with `origin/main`, with git in the daemon's own tree and no network (a
  rename counts as both its paths). One on the list, or a branch the need carries in a listed plug-in, holds the need. Its
  line in the machine room opens "the cold read said merge; it waits for a deeper check" and names the first three things
  it touches with how many more, on lines of phone width; `yerk needs list` shows the same why on its one line. A change
  git cannot read is held the same way, with git's own words: an unreadable change is never taken as a safe one.
- The need's row in `<state>/needs.json` carries the hold in a field of its own, `deeper`: the head it judged, the paths
  and the plug-ins it touches (and `unread`, git's words, when git could not read it), so a later step can find the needs
  that wait and release them. Any other stop of that need clears it, so a held need with one is one that waits.
- The list, `SENSITIVE` in yerk_ai/pipeline.py, each entry beside what going wrong there means: `yerk_ai/texting/`,
  `yerk_ai/emails.py`, `yerk_ai/gates.py`, `yerk_ai/hooks.py`, `yerk_ai/deletes.py`, `yerk_ai/accounts.py`,
  `yerk_ai/git_askpass.py`, `yerk_ai/github.py`, `yerk_ai/deploy.py`, `yerk_ai/pipeline.py`, `yerk_ai/needs.py`,
  `yerk_ai/workers.py`, `.github/`, `pyproject.toml`, `uv.lock`, `units/` and `plugin:hands`. A folder entry takes every
  file below it and never a longer name that only starts the same. The list in force is the running daemon's, its own
  code and the install's yerkd.toml, never the pull request's tree, and the file that holds the default is on it, so a
  change cannot loosen the list that judges it. Every need is judged on the head its cold read read, so a fix worker's
  later commit on a listed path stops it too.
- A person releases a need that waits as any held need: merges its pull request and runs `yerk needs done DAY N PR`, and
  the deploy and live follow, that road unchanged.
- budgets.toml: `[code] lines` 32,816 to 32,875, with its dated note; docs/budgets.md and docs/settings.md are what `yerk
  docs own` writes. docs/GUIDE.md has a new section, Needs that wait for a deeper check, and the pipeline's header says
  the step.
- The tests: 22 new in tests/test_needs_pipeline.py, each named for the risk it pins: a listed path held with nothing
  merged, landed or deployed and the field on the row; a change off the list merged exactly as on main; `[]` merging as on
  main and reading nothing; a list in yerkd.toml replacing the default (two cases); a change git cannot read held, a head
  the tree lacks and a tree with no origin/main; a branch in the hands plug-in held; a folder taking a file below it and
  no entry taking a longer name; release by `yerk needs done` to deploy and live; a pull request that loosens the list in
  its own tree judged by the running one; seven paths named as three and how many more at phone width; a fix worker's
  later commit on a listed path; any other stop clearing the field; a setting that is no list read as the default list
  (three cases); a listed file moved off its path still seen by its old one; main moving on with a listed path holding
  no change that leaves it alone; a head that is no sha waiting, never handed to git (three cases). The last eight pin
  what four of the judge's twenty mutants survived without. The file's other tests run with `[needs] sensitive = []`,
  decision 40's road exactly, since their heads are no commits git could read.
- **Upgrading**: nothing to change for the default. `[needs] sensitive` in yerkd.toml replaces the list whole and `[]`
  turns the wait off (yerkd.toml.example writes the default out); yerkd reads it at its start. A need that waits stays
  held until a person merges it and runs `yerk needs done`.

### verify-recipe (#95)

- A change can now be proven on the running daemon before its last commit, offline and in about 10 seconds, and not only
  on its tests. No test had ever seen the daemon do its own work: both harnesses that run `Yerkd.run_discord`
  (tests/test_slash.py, tests/test_watch.py) swap the HTTP server, the reaper, the beat, the meters' keeper and the
  workers' pump for functions that return at once. With `self.keep_meters()` taken out of run_discord's task list, every
  test of the five files that cover status-meters-kept-fresh still passed and the box's checks were green on a tree whose
  keeper would never have run; the only proof that it runs was taken by hand on the live daemon after the deploy.
- `tests/verify_daemon.py` runs yerkd's own `main()` on a scratch copy of the example layer and a scratch state folder,
  both in a new temporary folder it removes at the end, with every long-lived task `run_discord` starts running as on an
  install and only the outside world replaced: Claude Code by tests/fake_worker_claude.py and tests/fake_claude.py,
  Discord's client by an in-process gateway built on the tests' own (`Chan`, `Msg`, `Bot`, `It`), systemd by the worker
  tests' `Units` and a notify socket of the run's own, stand-ins on PATH for systemctl, systemd-run and ssh (the Mac,
  answering with no texts), and no network (a connect past loopback is refused and counted). It refuses to start on the
  live install's state folder or private layer, takes a port the kernel hands out free, and points HOME, YERK_STATE and
  YERK_PRIVATE into its scratch folder while it runs.
- It drives the daemon from outside and prints one line a check, state first: `/status` over the HTTP port with its
  rooms; a message in a room answered there, with its inbound and turn rows; the slash `/status` answered once, then
  edited once; the gateway ready with the slash commands registered; the keeper's reading for each account in
  usage.json; READY=1 and WATCHDOG=1 on the notify socket; the pipeline's watch asking its own round; the inbox check's
  copy; a worker started through `/control` the way `yerk worker start` asks, ending with its card settled and its exit
  record, and its result waiting for the room to go quiet until the pump relays it; the reaper closing a room's idle
  process; the stop by SIGTERM through the daemon's own path (STOPPING=1, every task ended, `main()` returning 0); no
  thread or process of the run left; nothing reaching the network or changing systemd. The tasks come from the list
  `run_discord` hands its stop wait: one it starts that the run has no check for fails the run by name, so a task added
  later is never left unseen. A failed line names its step and what it saw: the HTTP answer, the file's content, the last
  lines of the daemon's journal. Every wait has a deadline. Periods shortened for the run are named in its output: the
  keeper's and the pipeline watch's `every` (their parameters' defaults), `workers.PUMP_EVERY`, `usage.FRESH` (a reading
  a second old is a kept one, as one a minute old is on an install), `--idle-minutes 0.03`, `[workers] idle_seconds` and
  `[imessage] poll_seconds` in the scratch yerkd.toml.
- `.claude/skills/verify/SKILL.md` is the recorded recipe: at the repo root it replaces Claude Code's bundled `/verify`,
  and other agents in the repo follow it. It says how to run the checks, how to drive the one feature a change touches
  against the same scratch daemon (`--drive FILE`, whose `drive(run)` sends a message, calls a slash command, starts a
  worker and reads the ledger and the state files), and that a report pastes the run's own lines as its evidence.
- Each of these, on a scratch copy of the tree, fails the run and names the step: keep_meters, reap, beat.tick or
  serve_http taken out of run_discord's list; `workers.begin` taken out of run_discord; `register()` taken out of the
  gateway's ready. A long-lived task that returns or raises by itself ends the daemon, and the run names that task in a
  line of its own (the keeper returning at its start: `Yerkd.keep_meters`). tests/test_verify_daemon.py runs it once in the suite. tests/fake_worker_claude.py hands `claude -p
  /usage` to fake_claude.py, as it hands a room's process, so one YERK_CLAUDE serves the whole daemon. docs/GUIDE.md says
  how a contributor checks a change. No line of yerk_ai/ changes.
- **Upgrading**: nothing to change.

### watch-test-waits-on-events (#94)

- tests/test_watch.py's proof that a watched channel is read as the room's own and never written to no longer fails now
  and then on a loaded box. On the box's own checks it was the first failure in 10 of 647 commits, on 3.12, 3.13 and
  3.14 alike, each time "1 failed" beside one to two thousand passed, and each red was run again until it was green.
  Nine copies at once at nice 19 in the heavy slice made it fail 45 times in 911 runs, every time on its fold line: the
  second message, sent mid-turn, came back as a reply of its own.
- The cause was the test and its fake, not the room. The test sent the second message once the room was `reading`,
  which the room sets when it has written the first line to Claude Code's stdin, maybe before the process read it. Under
  load the fake started late, so both lines were in the pipe at its first read: Python's buffered stdin took both, and
  SLOW's 1.5 s `select` on the descriptor never saw the second, so the fake answered them apart after waiting 1.5 s. The
  room had done its part each time: the ledger had the second message folded into the running turn, written 0.05 to
  0.07 s after the first, and both answers were posted in the room's own channel only.
- The fake (tests/fake_claude.py) has a new line marker, HOLD_OPEN: the turn stays open until another line comes, however
  late, read through stdin's own buffer, with no clock. The test's first message uses it, so the fold waits on the second
  line itself. No sleep, no retry, no longer timeout. Every assertion stays as it was: the message itself, the wait for
  its answer and the fold assertion say HOLD_OPEN where they said SLOW, and nothing else changed. SLOW is unchanged for
  the tests that use its 1.5 s, some of which prove that a message coming after it is not folded.
- The proof: 300 runs on each of 3.12, 3.13 and 3.14 under the same load, all green, and tests/test_watch.py whole green
  on each. Then, with twelve copies at once, 200 more on each Python, all green, while main's test beside them failed
  131 times in 600 runs, every time on the fold line.
- **Upgrading**: nothing to change. No line of yerk_ai/ changed, so budgets.toml is as it was.

### need-2026-11-17-104 (#92)

- An account's rest now ends when its usage comes back early. A rate limit rests an account for the model it hit until
  the reset the limit names, often days off. When that usage came back before the reset (the model's own week at 0% and
  the week near empty, the reset unchanged), the rest stood anyway: the picker skipped the account and put a worker on a
  busy one, where it waited, and the only way around it was to start the worker on that account by name.
- A live reading of an account now ends its rate limit's rest when it was taken after the rest began and no meter that
  binds the rest's model is full in it (the 5-hour session, the week, and that model's own week, so Fable's own week
  never holds a rest on Opus). The readings are the ones yerkd already takes: the keeper's, about every 15 minutes for each
  account through `nice` (status-meters-kept-fresh), and the one `/status` asks for, which ends such a rest before the
  card draws it. So the next pick, a room's turn or a worker's start, takes the account again within about 15 minutes of
  its usage coming back, and `/model`, `yerk accounts` and the card show it free. yerkd's log has a line for each. A
  reading from before the rest, or one still full, ends nothing, and no Claude Code is started for it.
- Only a rate limit's rest ends this way: a billing, login or hand rest is no usage and stands to its end. A limit no
  `/usage` meter shows is tried once: when a turn hits it again before the end a reading took away, that rest stays to
  its end whatever a reading says, so no turn after it hops on the same wall every time the keeper reads; a reply on the
  account trusts the readings again.
- The rest file is now written through a temp file of each writer's own, 0600, since a room's thread and the keeper can
  write it at once.
- The ability is `usage-back` (`yerk explain usage-back`), found by a room asking why a worker is waiting for an account,
  why an account is still resting, or about usage that came back. budgets.toml: `[code] lines` 32,803 to 32,845, with
  its dated note; docs/budgets.md is what `yerk docs own` writes. docs/GUIDE.md, How a room runs, says it beside the rate
  limit's rest. The README says `/usage` runs every 15 minutes and ends such a rest, kept under its 12,000 bytes by
  dropping a repeat ("it never prints or logs one", which Who it trusts says of every credential) and five shorter
  phrasings with the same meaning.
- The tests: 7 new, in tests/test_observe.py (the wall: two accounts resting on Fable, a reading from before the rest and
  one still full end nothing, the keeper's reading ends the one whose usage is back and the picker takes it again, a
  restart keeping it so, a billing rest left; only a rate limit's rest ends, on the meters that bind its model; a limit
  no meter shows is ended once, then its next rest stays; the card's own reading ends a rest before it draws the
  account; the daemon's keeper ends one, says so in its log, and the next worker starts there), tests/test_accounts.py
  (lift keeps the rest's end and its repeats, and a failure before that end stays) and tests/test_abilities.py (the ask
  that finds usage-back).
- **Upgrading**: nothing to do. A rest already resting on a rate limit ends at the first reading of its usage back; one
  written without the time it began is left to its end.

### status-failed-read-keeps-reading (#93)

- One `/usage` call that fails no longer brings the stale `/status` card back. Since status-meters-kept-fresh yerkd keeps
  each account's live reading under 15 minutes old, but a card's live ask that failed (no answer in 15 s, output it could
  not read, no meters printed) was filed in `<state>/usage.json` over the account's good reading. The keeper then took
  the account as read a moment ago and left it for 15 minutes, and each card meanwhile showed the stream's reading, hours
  old with its age under it and without the model's own week. The live card, the one edited in after the ask, was handed
  no kept reading at all, so it showed the stream's even with a good reading minutes old in the file.
- A failed live ask now leaves a good kept reading in the file as it was: its numbers, its time, its source. The card that
  asked is still handed the failure, and the failure still counts as the try for a minute, so a second card inside that
  minute starts no second Claude Code for that account and gets the same failure back; that try is held in yerkd's
  memory, never in the file over a good reading. An account whose kept entry is itself an error, or that has none, takes
  the failure in the file as before.
- The keeper files a good background reading over an error whatever that error's time, so an error a card filed while
  the background read ran no longer drops the good reading. A good reading a card filed meanwhile still stays, and a
  failed background read still never replaces a good one.
- The live card, `yerk status` in a terminal included, shows an account whose ask failed with the newest reading it holds:
  the kept reading whole where it is newer than the stream's or the stream has none, else the stream's numbers with the
  kept model's own week while that week runs. The one age line under the account says how old that is, as it says for
  any reading not live on that card. In the payload the meter carries `live_error`, why the ask failed, beside it; the
  kept reading has `source` `kept` and its own `at`, as on the first answer. A card where every ask succeeds is the same
  byte for byte.
- Two lines of the keeper had no test: one now fails when the keeper is not among the tasks yerkd starts, and one when it
  does not wait between two steps.
- budgets.toml: `[code] lines` 32,803 to 32,816, with its dated note; docs/budgets.md is what `yerk docs own` writes.
  docs/GUIDE.md is unchanged: what it says of `/status`, `yerk status` and `--json` still holds.
- The tests: 11 new, in tests/test_observe.py (a failed ask leaves the good kept reading in the file and hands back the
  failure; a second card inside the minute asks nothing and gets that failure, and after it asks again; an account kept as
  an error or not kept takes the failure in the file; after a failed ask the keeper reads the account once its good
  reading is 15 minutes old; a good background read replaces an error a card filed meanwhile, never a good reading),
  tests/test_room_card.py (a failed ask on the live card: the kept reading 10 minutes old and one age line, not the
  stream's 8 hours; the kept reading older than the stream's: the stream's numbers with the kept model's week; every ask
  good: main's card byte for byte), tests/test_slash.py (`/status` whose ask fails: the edit, once, carries the kept
  numbers) and tests/test_reliability.py (the keeper is one of the tasks yerkd starts; it waits between two steps). The
  `/status` harness in tests/test_slash.py can have the /usage call fail, and its `run_discord` harness marks that the
  keeper started.
- **Upgrading**: nothing to change.

## 2026-11-16

### status-meters-kept-fresh (#91)

- `/status` typed in a room is now current from its first answer. Since status-card-at-once that answer is built from
  what is on hand, and an account no room's turn had run on since the morning showed its stream's reading, 8 h 13 min
  old, with `last reading 8 h 13 min ago` under it, its week 57% where the live meter said 59% (the owner's ask, that
  evening). A card that asks nothing can only be as fresh as what yerkd holds, so yerkd now keeps each account's live
  reading fresh, and the card uses the newest reading it holds.
- yerkd reads each account's meters again in the background. Every 30 seconds it takes the account whose kept `/usage`
  reading is oldest among those 15 minutes old or more and not tried in the last 15 minutes, and runs `claude -p /usage`
  on it once, through `nice -n 19` so it never competes with a room's turn; the result goes into `<state>/usage.json` as
  the card's live ask files one. One account a step, so never two background reads at once. One read, measured on the
  box that evening: 8.6 s and 10.5 s of wall time, about 7 to 9 CPU-seconds and about 350 MB at its peak, so each account
  once every 15 minutes is about 3.6% of one core for four accounts. After a start every reading is older than that, so
  the first steps read the accounts one after another, 30 seconds apart.
- A background read that fails leaves a good kept reading as it was and is tried again 15 minutes later (the try is kept
  in memory, not in the file); an account with no good reading kept takes the failure as the card's own ask would. A
  reading a card's live ask files while a background read runs stays: the background read's older result never
  overwrites it. A step that raises is one warning in yerkd's log for each distinct message, and the next step runs.
- A card built with no live ask (the room's first answer, `yerk status --json`, the `/status` HTTP answer without
  `live`) shows an account's last live reading whole (its 5-hour, its week and the model's own week, a window whose reset
  has passed left out) where it is newer than the stream's reading or the stream has none; else, as before, the stream's
  numbers with the model's own week from that reading. In the payload that meter has `source` `kept` and its own `at`, so
  a program tells it from a live reading (`live`) and from the stream's (`stream`); `/status` still reads it as not live,
  so the line under the tank saying the meters are being asked, and the one edit, still come while no reading is under a
  minute old.
- The account's age line counts the kept reading's own time as it counts the stream's, so it shows only when what the
  line shows is an hour old or more: with the background reads running, only when an account could not be read for an
  hour.
- The live card, `yerk status` in a terminal included, is the same byte for byte, and so is the first answer for an
  account whose stream reading is newer than its kept one. budgets.toml: `[code] lines` 32,751 to 32,803, with its dated
  note; docs/budgets.md is what `yerk docs own` writes. docs/GUIDE.md, where `yerk status --json` is described, says
  what the background reads do and what `kept` means.
- The tests: 10 new, in tests/test_room_card.py (stream 8 hours old and kept 10 minutes: the kept reading whole and no age
  line, and the payload marks it; stream 2 minutes and kept 10: main's card byte for byte; kept 2 hours and newer: its
  numbers and one age line, a passed window left out; every reading under a minute old on two accounts: main's card byte
  for byte), tests/test_slash.py (`/status` with the account as the owner found it: the kept week and model in the first
  answer, the line under the tank, the edit once), tests/test_observe.py (a step reads only the oldest past 15 minutes,
  then the next, then none; a failed read leaves a good reading and waits 15 minutes, an account with none takes the
  error; a card's reading filed meanwhile stays; the background argv starts with `nice -n 19` and the card's does not)
  and tests/test_reliability.py (the keeper says each failing step's message once, runs the next, ends with the daemon's
  tasks and never steps with no account). Two tests of status-card-model-meter change where the kept reading is the
  newer: the age line's test keeps only its case with the stream's reading the newer (its two others are the new tests'
  shapes), and an account no stream has reported shows its kept reading whole, "no reading yet" only with none kept. The
  two harnesses that run `run_discord` (tests/test_slash.py, tests/test_watch.py) hold the keeper as they hold the reaper.
- **Upgrading**: nothing to change. After the restart yerkd reads every account once, 30 seconds apart, then each about
  every 15 minutes.

### texting-9b-cards (#90)

- With `[texting]` on, a card for a text that waits for you no longer shows the writer's reasoning. A card with a draft
  says why in the code's own few words: `why: dating, your call` for a class that waits (two: `why: dating, money, your
  call`), `why: no source for: …` when the draft says something about you that nothing backs, else `why: your call`.
  Until now it printed the writer's question, the class words and its why joined into a paragraph that mostly repeated
  what the card already shows. The code's own check holds with the same words, and a card made from your edit reads
  `why: your words; dating, your call` or `why: your words; the code finds nothing`. A card the check's model call
  held, or one with release off, reads as before.
- A card with no draft (a plan: your answer is the text) gives the one question only you can answer, shows no empty
  `draft:` line and offers `edit <text>` and `skip` alone. Until now it offered `send` too, and your send on one queued
  a row with no text: the sender's hand-off raised on it and the sender stopped, for everyone, until yerkd was
  restarted. Your send on such a card, as a reply or bare, sends nothing and says so, and a row with no text that
  reaches the sender is dropped, never handed.
- The writer's whole reasoning is kept in the ledger, in a new column of the texting row written once at the decision
  and never again, and in the practice file's line in dry. The `texting` tool's `why` reads it back for the newest
  decision, also after the text went or was skipped, where until now that answer was only the state the card closed
  with; for a text the check held it gives the check's reason. The writer is handed the whole reasoning of what
  already waits on you, as before; `log` is unchanged.
- A statement's number is the code's, by its place. Two statements the writer numbered 1 and 1 are two the check must
  confirm, where until now a verdict confirming number 1 once let the other go confirmed by nobody.
- budgets.toml: `[code] lines` 32,743 to 32,751, with its dated note; docs/budgets.md is what `yerk docs own` writes.
  docs/GUIDE.md, Texts as you, says how a card gives its why, that a card with no draft takes no `send`, and that the
  `texting` tool's `why` reads the reasoning back.
- The tests: 10 new, in tests/test_texting_writer.py (the card's line for a drafted class hold; a card with a draft
  carries only the code's words and one with none the question; a reply and a none; a card the writer held, six lines,
  its whole reason the same after a newer burst, a send, a skip and an expiry; the held fence; a ledger made before the
  column), test_texting_people.py (the tool's `why` after a send and for a text the check held, `log` unchanged),
  test_texting_check.py (statements numbered by place, and a verdict that confirms only the first holds and names the
  second), test_texting_holds.py (a card with no draft only asks, and your send on it sends nothing) and
  test_texting_sender.py (a queued row with no text is dropped and the sender runs on). The practice file's test reads
  `why`; the card, edit and pre-check tests read the new words.
- **Upgrading**: nothing to change. The ledger gains the column by itself at the next start; a row made before it has
  no kept reason, and the tool's `why` and the writer read its `reason` as before.

### status-card-model-meter (#86)

- `/status` typed in a room now shows each account's model's own week from its first answer. Since status-card-at-once
  the first answer showed `wk 44%` alone, and the model's own week came only with the edit about 15 seconds later; the
  owner asked within the hour why the card did not show it (the owner's ask, 2026-11-16). No room's stream reads that
  meter, only `claude -p /usage` does, and the first answer asks nothing.
- A card built with no live ask (the room's first answer, `yerk status --json`, the `/status` HTTP answer without
  `live`) now takes the model's own week from the account's last `/usage` reading, which `<state>/usage.json` keeps
  whatever its age, when the account has no reading under a minute old: `wk 44% · Fable ⚠️83%`, the week and the
  5-hour numbers still the stream's, the newer ones. Nothing is asked for it and no Claude Code is started. A model's
  week whose reset has passed, or was never read, is not shown: its number is wrong. An account whose last call failed,
  or that no stream has reported yet, shows what it showed before.
- While that reading is under an hour old the card says nothing about its age: the live numbers are seconds away. At an
  hour or more the account's own age line says so (`①: last reading 2 h 0 min ago`). Where the stream's reading earns
  that line too it is still one line, saying the older of the two ages, so no number on the account's line is older
  than the line says.
- In the payload the carried entry has the time of the reading it came from beside it (`model.at`, never in a live
  reading's), and the account's meter stays the stream's, so `/status` still reads it as not live: the line under the
  tank saying the meters are being asked, and the one edit, still come.
- The live card, `yerk status` in a terminal included, is the same byte for byte, and so is a card whose readings are
  all under a minute old. STYLE.md's sentence about the room's `/status` card now names the hourglass that line opens
  with. budgets.toml: `[code] lines` 32,731 to 32,743, with its dated note; docs/budgets.md is what `yerk docs own`
  writes. No README or docs/GUIDE.md text describes `/status` in a room, so neither changes.
- The tests: 6 new, in tests/test_room_card.py (from the files alone, a live reading kept ten minutes puts the model's
  week beside the stream's newer week with no age line, and the payload marks it; kept two hours, the age line says so
  once, and with the stream's reading old too one line with the older age; a kept week whose reset has passed or was
  never read is not shown; no kept reading, a failed one or no stream reading leave the card as it was; a reading under
  a minute old and the live card print what main printed) and tests/test_slash.py (`/status` with the account as in the
  first: the first answer has the line under the tank and the model's week on the account's line, and the edit comes
  once).
- **Upgrading**: nothing to do.

### texting-9a (#87)

- With `[texting]` on, a text the owner answers himself while its draft is being written is left alone. Until now the
  writer's call coming back wrote its draft over his answer, so the draft was checked and timed as if he had said
  nothing, and when it needed his word a card was shown for a text he had answered seconds before. The read of the
  thread before a send still stopped it, so nothing wrong went. The decision is kept for the record (what it was, its
  seconds and tokens), and in dry its line in the practice file says `answered_first`. A draft still being decided
  whose texts he answered with nothing else having moved it is closed as answered by him: left as it was, the writer's
  next pass would decide it again, one call a pass (no path reaches that today).
- A tapback is seen. The Mac's bridge hands one over only when asked, and texting never asked, so none ever reached it.
  The link now asks. A tapback of the owner's own stops a waiting text and takes its card back, as his own text does,
  both when the watch hands it over and in the read of the thread before a send, where the bridge lists it on the row it
  sits on; one taken away is filed and is nothing else; one of theirs is filed and opens no decision, as before.
- A tapback texting sent is recognised as sent. Until now each one was marked "may not have gone, not sent again" three
  minutes after it was handed, `yerk status` showed texting not done for a day and the morning line counted it, though
  it went. A claimed tapback is kept by its row id, the one name the bridge's thread read gives it.
- The writer and the check see each row's tapbacks on its thread line: whose (the owner's, theirs, or texting's own as
  `auto`) and which. A thread with none is handed to both byte for byte as before.
- budgets.toml: `[code] lines` 32,706 to 32,731, with its dated note; docs/budgets.md is what `yerk docs own` writes.
  docs/GUIDE.md says a tapback of yours stops a text and takes its card back, as your own text does.
- The tests: 10 new, in tests/test_texting_writer.py (his own text filed while the writer's call runs, for a reply, a
  held and a none; the same while the check's call runs; one case for each read after the call, the row closed where only
  its texts were answered; each kind of tapback
  on the writer's and the check's thread line, and today's stdin for a thread with none), test_texting_link.py (the
  ask on every chat at a first start and a reconnect), test_texting_intake.py (their tapback and its removal from the
  watch) and test_texting_sender.py (his own tapback as his answer and its removal as nothing; theirs and texting's own
  claimed one on the thread do not stop a text, and neither does one of his older than the texts answered; texting's own
  tapback claimed as sent through the link). The stub
  bridges now answer as the Mac's does: a thread read lists a tapback on the row it sits on and never as a row, and a
  watch hands one over only when asked; three sender tests moved to that shape.
- **Upgrading**: nothing to change.

### need-2026-11-16-102 (#?)

- An email a room sends in your name now shows, before your word, the From line it goes out under, and says when your
  name is missing from it. A room asked why its emails landed in people's spam found, in your Sent Mail, each email it
  had sent under the bare address and each one you sent yourself under your name beside it. The `email` tool takes the
  name only from `[gmail] name` in yerkd.toml, which was not set; the held email's preview showed the bare address
  either way, and yerkd.toml is out of a room's reach, so nothing said so.
- The preview's from line is now the From line as it goes, `from: Example Owner <address>`; with no name set it reads
  `from: <address> (no name on it: yerkd.toml has no [gmail] name)`. The send's answer names the From line it went
  under, so the room can say so after it went too. No name is ever made up: with none set an email still goes under
  the bare address.
- `yerk doctor` says it each day while it lasts, one orange line with the line to add: `[gmail] name: none, so each
  email goes out under the bare address, ...; set name = "<your name>" under [gmail] in yerkd.toml`, then the restart.
  An install with a name set, or with no Gmail to send from, hears nothing of it.
- A room asked why its emails land in spam, or whether your name is on them, is handed the new ability `email-name`
  (`yerk explain email-name`) with a Here line saying whether the name is set on this install, read from yerkd.toml as
  the doctor reads it, never the name or the address, so it answers without the file it cannot read.
- A `[gmail] name` with a line break in it goes on the From line as one line; before, the email failed to build. A
  name past ASCII reads in the preview as written, never in its wire encoding.
- budgets.toml: `[code] lines` 32,659 to 32,706, with its dated note; docs/budgets.md and docs/settings.md (`[gmail]
  name`'s description) are what `yerk docs own` writes. The README says it in one clause, kept under its 12,000 bytes
  by five shorter phrasings with the same meaning.
- The tests: 4 new, in tests/test_emails.py (with no name, the preview's from line marked before the word, the From
  line in the answer after it, the bare address sent and a blank name no name; a name with line breaks one line, never
  a header of its own, and one past ASCII shown as written), tests/test_doctor.py (the orange line with the line to
  add, quiet with a name or no Gmail to send from) and tests/test_abilities.py (the ask that finds email-name, its Here
  line set and unset, never the name or the address, and `yerk explain email-name`); the held preview's test reads the
  From line as it goes.
- **Upgrading**: to put your name on each email, add `name = "<your name>"` under `[gmail]` in yerkd.toml, written as
  your own Gmail writes it, then restart yerkd, which reads yerkd.toml at its start. Restart yerkd for the new preview.

### status-card-at-once (#?)

- `/status` typed in a room now shows its card at once. It showed nothing for about 30 seconds (the owner's ask,
  2026-11-16): every line of the card was ready at once but the meters, and the card waited for them. Each account read
  more than a minute ago was asked with `claude -p /usage`, a whole Claude Code start, three at a time and up to 15 s
  each: 18 s for four accounts on a quiet box, about 30 s on a busy one, with Discord showing it thinking and not one
  line.
- The first answer is the room's card from what is on hand, with no Claude Code started: each account's reading under a
  minute old, else its stream's. While an account on it has no reading under a minute old, one more line under the tank,
  `⏳ asking the meters now`, says they are being asked; they are then asked as before, and the same message is edited
  once to exactly the card `/status` gave until now, without that line.
- With every account read under a minute ago, the first answer is already that card: one message, no line, no edit and
  nothing asked.
- An account whose read fails or runs out of time shows what the card showed for it before. An edit Discord refuses, the
  interaction's 15 minutes gone say, is one line in the daemon's log, and the first card stays.
- `yerk status`, the `/status` HTTP answer, the deploy's proof and the other slash commands answer as before, and every
  line the card had is the same. budgets.toml: `[code] lines` 32,636 to 32,659, with its dated note; docs/budgets.md is
  what `yerk docs own` writes. No README or docs/GUIDE.md text describes `/status` in a room, so neither changes.
- The tests: 4 new, in tests/test_slash.py (with the account's `/usage` call held on an event, the first answer is out
  before it ends, carrying the line under the tank; let go, it edits that message once, to exactly the card status_now
  with live gives, without the line; every reading fresh, one message, no edit and no call; an edit that raises
  `discord.HTTPException` leaves nothing out of the handler, the first answer standing and one log line with no
  traceback). Its `/status` card test now reads the two calls and the edit; the other slash commands' tests pass untouched.
- **Upgrading**: nothing to do.

### need-2026-11-16-101 (#?)

- A job fired in the same second the jobs file changes now starts. A one-shot's run ended and took itself out of the
  file in the second a script started another job. That job's runner found it and ledgered its run, but the daemon's
  fire answered "no job" and the run ended not run. The schedule tool's add and remove, `yerk schedule` and a one-shot
  leaving after its run each wrote the file in place, and the fire, a job's runner and a sync read it with no lock, so a
  read in that instant found the file empty or cut and every job gone.
- Each new text of the jobs file is now written beside it and swapped in with one rename, so a read at any instant finds
  the old file or the new one whole. It holds alike for a job its timer fires and one a script starts, so neither needs
  a retry for it. A sync in that instant could take every job's timer down until the next sync; it reads the file whole
  now too. A write that fails partway, on a full disk say, leaves the file as it was.
- The file is written 0600, as every private file yerkd writes, and a jobs file that is a symlink keeps its link: the
  file it points at is swapped. A hand edit is as whole as the editor writes it.
- The ability is `job-fires` (`yerk explain job-fires`), found by a room told "no job" by a fire or asking why a job
  fired but did not start. budgets.toml: `[code] lines` 32,629 to 32,636, with its dated note; docs/budgets.md is what
  `yerk docs own` writes. The README says it in one clause, kept under its 12,000 bytes by eight shorter phrasings with
  the same meaning.
- The tests: 3 new, in tests/test_jobs.py (a job fired at the instant a one-shot's run swaps its own removal into the
  file finds its job and starts its worker, and the one-shot still leaves the file; a reader that had the file open
  reads it whole through an add and a remove, a reader beside a hundred rewrites never misses a job, a rewrite that
  fails leaves the file as it was and no temp file, the file is 0600 and a symlink keeps its link) and
  tests/test_abilities.py (the ask that finds job-fires).
- **Upgrading**: nothing to do. A jobs file that was not 0600 is at its next add or remove.

### need-2026-11-16-100 (#?)

- A scheduled job's worker card now names its job and shows its one-line result. A room's six quiet job cards read
  alike, `🟢 worker finished clean, nothing to add`, the time and "report saved", though four were runs of one job whose
  reports each held a forecast's one line and two were another job's runs with nothing to say. On a phone, where
  `yerk worker report` is out of reach, nobody could tell them apart; the job's brief tells its worker to write that one
  line to REPORT.md because the card shows it, and the quiet card hid it.
- The card's small line now starts with the job's name, as in `-# job <name>, done in 4 min`, while the worker waits for
  an account, while it runs and once it settles. A long name is cut to phone width. A worker no job started reads as
  before.
- A worker whose last message is exactly NO_REPLY, and whose report's first line is a result, settles as `🟢 worker
  finished clean` over that line. `🟢 worker finished clean, nothing to add` stays for a run whose report says NO_REPLY
  too, or that left none. Either way no turn is asked of the room, as before, and the steps stay behind
  `yerk worker report <id>`.
- Every settled card's report line now takes up to two phone lines, broken at a word, instead of one: cut at 40 columns,
  a forecast's line lost its number. A longer line ends in "...".
- A job's brief now asks every run for its one-line result as REPORT.md's first line, a NO_REPLY run's too. It said to
  write the same text as the last message, so a quiet run that followed it wrote the token itself and its card had
  nothing to show. A job whose own message asks for something else there still gets what it asks for.
- The worker tool's `list` and `report` answers carry the job, and `yerk worker list` and `yerk worker report` print it,
  so a room asked which job a card was for reads it there, not in the ledger's table.
- The ability is `job-cards` (`yerk explain job-cards`), found by a room asked whether its cards are the same worker
  doing the same thing. budgets.toml: `[code] lines` 32,607 to 32,629, with its dated note; docs/budgets.md is what
  `yerk docs own` writes. The README says it in one clause, kept under its 12,000 bytes by four shorter phrasings in
  its first section with the same meaning; docs/GUIDE.md, What you see, has the long form.
- The tests: 3 new, in tests/test_workers.py (a job's card on fixed ends: the job in the footer waiting, running and
  settled, a quiet result whole over two lines, the token and a missing report still nothing to add, a longer line and a
  long name cut, no job on a plain worker's), tests/test_jobs.py (two jobs fired for real, both answering NO_REPLY:
  each card names its job, one shows its report's line and one has nothing to add, no turn asked, the tool's list and
  report and `yerk worker list|report` name the job, and the brief asks a quiet run for its line) and
  tests/test_abilities.py (the ask that finds job-cards).
  Two quiet-card tests in tests/test_workers.py now expect a real report line under "finished clean", and
  tests/test_style.py holds a job's cards to the style rules.
- **Upgrading**: nothing to change; a worker that ends after the deploy's restart settles this way. A card that already
  settled keeps its text.

## 2026-11-14

### need-2026-11-14-97 (#?)

- A room asked whether a store has an item in stock, met by a retailer whose product page a captcha or bot-check holds
  shut, now hears that plainly instead of reading an opaque empty page. The hands browser came back empty behind the
  challenge frame and left the room to improvise off a photo of the stock box; it now names the check and the ways that
  still read the count.
- The browser names a page behind a bot-check: a dedicated captcha host (such as DataDome's) in a frame on sight,
  another challenge host or a challenge phrase only when the page's own content never arrived, so a full page that
  merely embeds a widget on a form, a payment page or a sign-in is not one. The note says this browser cannot read or
  pass it, and that hands does not spoof a browser or solve a check; it says the page's own content never loaded only
  when it did not.
- The note names the ways that still read the page, each as what it is: Yerk's web reach (web_fetch), whose ladder is
  built for such pages, with its own stealth browser and captcha solvers (the machine's where installed, then the paid
  cloud browser's), and names the wall when the page stays shut; or the owner reads it on their own screen. The check is
  not called a wall left alone while the room is sent to a ladder that solves one.
- web_fetch's cloud-browser rungs cost what the web ability's price says: a read inside the Browserbase plan's included
  calls and hours, each paid call a spend row. Its rungs on the machine, and the owner's own screen, cost nothing. The
  web ability's one daily cap is web_research's, not web_fetch's.
- The ability is `store-stock` (`yerk explain store-stock`). The behaviour lives in the hands plug-in (its branch
  need-2026-11-14-97); its browser tool entries do not change, so no budget moves and no room needs new settings.

### texting-7d (#80)

- Nothing changes until an install has a `[texting]` table.
- A file sent in a thread is named to the writer, which until now was not told of it: the thread it read asked the
  bridge for each row's text and never for its files. A photo, a video, a voice message, a sticker or another file is
  named by its kind, in the check's thread too, and the mark a file leaves in a text is no longer shown as words.
- A photo in the texts being answered, the newest four, is looked at: converted to a small JPEG on the Mac over the
  hands' ssh (`[imessage] host`, or an owner room's mac.json), with its path on ssh's stdin, and shown to the writer's
  one call. It is never stored on the box. Its ledger row says seen, too big, refused or not fetched. A video, a voice
  message, a sticker or an older photo is named and not opened; with no host a photo stays named and unseen, and the
  call is what it was.
- The check stays text only and its thread names every photo as unseen. On a real call it held both replies that said
  what a photo showed and released one that only reacted to it: a reply about what a photo shows waits for the owner's
  word.
- A link preview is no longer counted as a file: the writer is not told of one, and the ledger and the day log no
  longer list it.
- A text in a watched chat is no longer counted as a dead turn in the morning line or in `yerk status`, nor as a turn a
  restart cut: it gets a decision and never a turn. The machine room's line read "dead turns: 4" two mornings running,
  every one of them a text.
- budgets.toml: `[code] lines` 32,508 to 32,607, with its dated note.
- **Upgrading**: nothing to change.

### texting-7b (#79)

- Nothing changes until an install has a `[texting]` table.
- `yerk status` and `yerk doctor` say when the sender stopped. The sender writes the time of its last pass, at most every
  15 seconds; when it is older than a minute in dry or live, the texting row reads "texting sender stopped" with the
  time, and doctor is red while yerkd runs, with `systemctl --user restart yerkd` as the way back. An error the sender's
  pass did not expect now stops the sender alone, never yerkd and its rooms, and the machine room gets one line naming
  the error's kind, never a text or a person.
- The machine room gets one line a day after 08:00, in dry and in live, counted from the ledger alone for the day to that
  morning's 08:00: texts in, decisions by kind, held, sent (dry: would have gone), stopped because you answered first,
  stopped because they wrote again, unseen, and the longest run of texting's own sends to one person with no text of
  yours between. A quiet day says so in a few words; a restart never says a day twice and never skips one.
- Your main room, the one `[texting] report` names, is told every turn while texting is dry or live what texting is,
  that a card there is posted by the texting code and your `send`, `skip` or `edit <text>` on one is taken before the
  turn starts, and that anything else you say about texting is the room's to answer from the `texting` tool. No other
  room is told, a person's room least of all.
- A text of texting's own that the Mac sent while the bridge was away, seen only after its job was settled unseen, is
  no longer filed as your own words: its job reads sent, seen late, and it cancels nothing.
- `yerk doctor` is red in live when the hands have no way to the Mac: no `[imessage] host` and no ssh in an owner room's
  add-on's mac.json, or a host that begins with a dash. In dry or live it is red when nothing names the Mac's bridge
  at all, which until now turned texting off with one log line and no other word.
- docs/GUIDE.md has "Texts as you", the README names it, and `yerk abilities` lists text-as-you as built.
- budgets.toml: `[code] lines` 32,385 to 32,508, with its dated note.
### texting-7c (#78)

- Nothing changes unless the owner runs `yerk texting replay --since DAY --sender`. It calls no model and sends
  nothing: for every burst of their texts since the day in his imported threads, it times a reply as the live sender
  would (an early, a middle and a late send time, the ends and the middle of the sender's own span) and reads the thread
  as it stood at each time as the sender does, then prints counts only, a row a person and the total for each time: the
  bursts, the texts it would stop because he answered first or because they wrote again, the ones it would send, and of
  those whether he answered too within the hour, the old agent did, or nobody did. One private file under the state
  folder's `texting/replay/` holds a line a burst; its first line names the limits (times to the minute, no tapbacks in
  an import, a thread's file ending where its import does, the reply taken as passed when the burst closed) and says
  whether an old agent's log was given. His answer in the same minute as their last text counts as answered first, by
  the file's order. `--of` a finished replay's file keeps only the bursts whose reply passed the check in that run. An
  answer the old agent sent (`--old-log`) never counts as his.
- **Upgrading**: nothing to change.

## 2026-11-13

### need-2026-11-13-91 (#?)

- A room opens a file of its own folders on your PC's screen when you ask to have it up: a slide deck it built as a web
  page, a PDF, a picture, text, a video or a sound. Before, a room asked during a timed exam to bring up the deck it had
  built had no way: the browser plug-in opens only web addresses in its own browser, a server started in the room's
  shell is not reachable from the PC, and a command to open the file through Windows was refused outside the room's
  sandbox.
- The new `show` tool, in every room: `path` the file, `screen` the monitor (left, middle, right, primary or its number
  from the left; else `[page] screen`, the live page's). yerkd opens it, since it runs outside the sandbox: on a WSL
  box, the file's Windows path, as `wslpath -w` names it, goes to Windows' own PowerShell in its environment, never on a
  command line, and opens in a new window of your default browser (Chrome, Edge, Brave, Vivaldi, Opera or Firefox),
  moved to that monitor, maximized and raised without taking the focus, the display woken with no click, as the live
  page opens. With no screen named, or on a box that is not a Windows PC, the box's own opener opens it. A reload there
  shows the file's newest save.
- Never a file the PC would run: only what a browser shows itself is opened, so a script, a program, a shortcut or an
  Office file is refused in words, a document with the way through `render` to a PDF. Only the room's own folders (its
  work folder and the files sent to it, never a secret), and only in your own rooms.
- Said in words, opened once at most: a screen that is not there, a browser yerkd opens no window of, a window that
  never showed, a locked screen.
- A file whose name, or a folder's above it, holds anything but a to z, digits, spaces and . _ - ( ) is refused in
  words, with the way (a copy under a plain name): the box's opener under WSL with wslu, wslview, puts the path inside
  PowerShell's double quotes, where a `$( )` in a name the room chose would run as a command on your PC outside the
  sandbox (the pull request's cold read).
- The ability is `show` (`yerk explain show`). The hands plug-in's browser, asked to open a file (a file: address or
  a path), still refuses, and its words now name `show` (its branch need-2026-11-13-91); its tool entries do not change.
- budgets.toml: `yerk_tools` 27,250 to 28,000 and the session start's total 130,773 to 131,523 for the tool's entry
  (about 761 characters as sent), and `[code] lines` 32,167 to 32,259, each with its dated note.

### texting-6 (#76)

- Nothing changes until an install has a `[texting]` table.
- In dry, each text that would go now waits its own time: a reply released by the owner's word goes 0 to 30 seconds after
  it; one that may go on its own waits as the person's sheet says the owner answers them, counted from their text, or
  2.5 to 4 minutes when the owner himself has just written in the thread; a text due in quiet hours to a person whose
  sheet holds at night waits for the morning, 10 to 90 minutes after they end. At that time the thread is read again,
  and the text is written as a job file under the state folder's `texting/dry/` only when every text it answers is still
  there as it was and neither the owner nor the person has written since. Its card says "would have gone" with the time,
  or "not sent: you answered first", "they wrote again" or "they took it back".
- In live, the same text is handed to the Mac's own runner over ssh, once, parts of a reply in order, and never after
  the owner's own text or a newer text of theirs. A text the Mac took and that never showed up in the thread is unseen,
  shown in status and on its card, and never sent again. Texting's own sends are told apart from the owner's: they
  answer nothing and withdraw no card.
- A decision made in live says so in its row and the dry file is written in dry only; the status line that said a live
  install still decides dry is gone. `yerk status` shows the last text out, how many are held and how many unseen, and
  `yerk doctor` checks the new keys.
- yerkd.toml `[texting]`: new keys `outbox`, `first_shot`, `first_shot_window`, `send_delay`, `quiet`, `morning`,
  `claim_seconds`, `stale_minutes`, each with its default in docs/settings.md.
- budgets.toml: `[code] lines` 31,718 to 32,167, with its dated note.
- **Upgrading**: nothing to change. `outbox` (the Mac runner's folder, a whole path) is needed before `mode = "live"`.

### idle-copy (#75)

- A room quiet for 25 minutes whose session holds 0.7 of its window or more is now compacted on a copy of the session in
  every room, as a room with fast mode on has been since yesterday. A message sent while the copy compacts is answered at
  once, in place of waiting under the card that says the conversation is being shortened, and what was said meanwhile is
  carried to the copy, which becomes the room's session as that turn ends. With no process alive (after a restart) the
  room's process is started first and a message sent during that start waits for it alone; a room with fast mode on still
  waits for its next turn, as before.
- What can still make a message wait under that card: the compaction when a turn ends right at Claude Code's own line (the
  last resort before Claude Code compacts inside the next turn), the one before a rerun when a turn overflowed, and
  `yerk room compact`, which someone asked for.
- budgets.toml: `[code] lines` 31,696 to 31,718, with its dated note.
- **Upgrading**: nothing to change.

### texting-6b (#74)

- Texting: nothing changes on an install with no `[texting]` table. With one, the check runs from a config folder of its
  own, `<state>/texting/check-config` (empty, 0700), in place of an account's, so it is handed the four inputs and no
  account's settings or address. It runs on an account's one-year token and passes over an account that has none; with
  none anywhere each draft is held with "the check needs an account token, and no account has one", and `yerk doctor`
  says the same while texting is on. A replay counts that hold as a call no model answered.
- `[texting] fallback` names a second model. When every account refuses the writer's or the check's model, the same call
  is made on this one in place of holding the text, and the row's account reads `<account> (<model>)`. With no key the
  text is held as before. A replay falls back the same way, and its `--model` flag still names the first model.
- budgets.toml: `[code] lines` 31,677 to 31,696, with its dated note.
- **Upgrading**: nothing to change; `yerk doctor` says so if no account has a token.

### texting-7a-asof (#71)

- `yerk texting replay`: the memory a replayed decision sees is held to the cut more tightly. A log named for its day is as
  of that day, as before. Any other memory file is as of its last change: a hit from one that changed at or after the cut
  is left out, and so is one whose name holds a later day anywhere in it. The first real run showed why: a people file kept
  up to date and the text of a screenshot filed minutes after a cut both held what the owner sent next, and two drafts
  matched his words because of it. The run's header says the writer now knows less than it did at the time.
- budgets.toml: `[code] lines` 31,673 to 31,677, with its dated note.
- **Upgrading**: nothing to change.

### texting-7a-fix (#70)

- A one-shot call (the texting writer and check, the judges) whose account answers "You've reached your <model> limit. Switch
  to another model" now rests that account for that model and goes on to the next one. One wording of it matched no rule, so
  the call stopped there with no answer; the other read as billing and rested the whole account. `failures.toml`: a new
  `model_limit` pattern ahead of `billing`.
- `yerk texting replay`: a cut whose call no model answered (refused, timed out, no account free) is written as failed and
  counted under `failed`, never as a held decision. `--model NAME` runs a replay's calls on that model in place of the report
  room's; the run's header and the first line of its file name the model.
- budgets.toml: `[code] lines` 31,657 to 31,673, with its dated note.
- **Upgrading**: nothing to change.

### texting-7a (#69)

- Nothing changes until an install has a `[texting]` table with a report room and someone runs the new command.
- `yerk texting replay --since YYYY-MM-DD` shows the plan and calls nothing: each person on the reply list who has a
  sheet, the one thread file of theirs under `imports/texts/` (by its name), how many cuts that is (each burst of their
  texts on or after that day, at most `--limit` a person, newest first, 10 unless asked) and how many model calls a run
  makes.
- With `--run` it puts each cut through the writer and the check as they run live, as of the cut's minute: the thread
  ends before the burst, the memory part is the report room's search with every line dated at or after the cut taken
  out, and the writer has no tool. A cut whose memory search does not answer is written as failed and never decided.
  It prints counts only, a row a person and the total (the decisions, each beside what
  was sent next, the check's verdicts, seconds and tokens), and keeps each decision beside what went in one private
  file under `<state>/texting/replay/`. Every cut is a real model call on the install's accounts, in the report room's
  order.
- It sends nothing and changes nothing the running install uses: not the ledger, the dry folder, a day log, a room or
  the account cooldowns.
- budgets.toml: `[code] lines` 31,256 to 31,657, with its dated note.
- **Upgrading**: nothing to change.

## 2026-11-12

### room-recall-pool (#68)

- A room that is not the owner's now finds its own lines about a name or a word that is common in the owner's memory. A
  person room, a sealed room and a room with its own `also` took the 80 best matches from the whole memory and only then
  dropped what they may not read, so where the owner's notes name someone in hundreds of places, none of the 80 was the
  room's and its assistant said nothing was on file about people in the room's own files. Such a room now reads on past
  what it may not read, at most 2,000 matches further, and deep recall on a name does the same. It still gets nothing it
  may not read.
- Such a room also asks the meaning search for 400 rows, the most it serves, where it asked for 80, and keeps those it
  may read.
- A search in such a room can take up to about a second longer when the word is common in the owner's memory
  (measured on a made-up memory with 20 rooms, and on a real one of 440,000 chunks with nine rooms: up to 1.2 s for a
  word the room has nothing on). An owner's room with no `also` searches as before: the same results in the same
  order, at the same cost. An owner's room that lists its own sources draws its pool from them too: on a real
  install's 177 recall questions the answer was in the top six as often as before (117), and at the top in 69 against
  70.
- budgets.toml: `[code] lines` 31,245 to 31,256, with its dated note.
- **Upgrading**: nothing to change.

### transcribe-voice-joins (#67)

- On a long recording a person keeps one letter through a silence. Where a voice said nothing through the minute two
  windows share and came back under a new letter, a short splice of each voice's speech from both sides of that break
  goes to Muse once more, in two orders, and in a third when those two leave a letter unsure. A new letter that two
  of them put with one earlier voice takes that voice's letter again. A splice that gives one letter to two voices a
  window heard apart is not used, and a letter never joins a voice a window heard apart from it; a window counts two
  letters as two voices when each spoke 5 seconds in it, since Muse now and then gives a voice a second letter for two
  or three seconds.
- The speakers line counts only the letters the bridges left unsure, and says `1 letter` for one. A letter that two
  splices heard with no earlier voice is a new voice and is not counted, nor are a recording's first voices. A turn
  Muse sends with no length is no turn (one had made a phantom first voice). The tool's result says how many letters
  were joined (`speakers_joined`).
- A few more seconds and a fraction of a cent a recording: the bridges are one more round of Muse requests after the
  windows (two when a third order is sent), each a spend row (`bridge 1 of 6, 41 s`), and are not in the US$1 gate's
  estimate, since they cannot be known before the windows are in. A bridge that fails or runs long joins nothing and
  never costs the words or the windows' letters.
- budgets.toml: `[code] lines` 31,083 to 31,245, with its dated note.
- **Upgrading**: nothing to change.

### transcribe-words-speakers (#66)

- A recording whose first pass heard only music now comes back with the second pass's words. Where whisper-1 wrote no
  words (a `♪` through minutes of a call) and Groq heard some, Groq's lines stand in with their own times, each marked
  `(second pass only)`, and the file's first line counts them: `checked by a second pass: 0 of 4 segments uncertain, and
  2 more heard by the second pass only, where the first heard no words`. A chunk the first pass heard no word in at all
  is the second pass's, whether it wrote marks or nothing. Where neither pass heard a word, the line stays as it was.
- Speakers come back on recordings past five minutes again. Muse gets 2-minute windows starting every minute, 16 at once,
  each given up after 100 seconds: Meta cuts a request at about 2 minutes, and on 2026-11-12 a 2-minute window took
  about a minute, where a 9-minute one had failed on every recording since 2026-11-10. Each second but the first and last
  minute goes to Muse twice, so an hour is about US$0.75 with all three engines (it was US$0.61), and the US$1 gate now
  asks from about 79 minutes (it was 98).
- With 2-minute windows a voice that says nothing through the minute two windows share gets a new letter when it speaks
  again, so on a long call one person can carry two or more letters. The speakers line counts the letters it could not
  match and says so. On the 28-minute call this was found on, six letters could not be matched.
- A slow Muse no longer holds the words for six minutes. A request that ran long (a timeout, or an error after 30
  seconds) is never sent again, on all three engines, while a quick busy answer still gets three tries; after one Muse
  window fails no further window starts, so the words come back once the running ones end, in about 100 seconds when
  Muse answers nothing. The speakers line names the code and the seconds (`HTTP 504 after 121 s`), never an error page.
- budgets.toml: `[code] lines` 31,044 to 31,083, with its dated note.
- **Upgrading**: nothing to change.

### texting-5 (#65)

- Nothing changes on an install until it has a `[texting]` table in yerkd.toml.
- Then a text that may not go on its own (one the writer or the check held, or one that passed for a person whose
  standing release is off, the default) is one card in the owner's texting room (`report`): who, their texts, the exact
  draft, why it waits, and the words. His reply `send` to the card sends exactly that text (queued for the sender),
  `edit <text>` makes a new card from his words with the code's pre-check shown, and `skip` drops it. A bare `send` or
  `skip` counts only while that card is the one hold open in the room. When he texts the person himself the card is
  edited to say he answered and nothing new is posted; their next text is decided afresh. A newer text of theirs edits
  the open card in place, and a card older than `hold_hours` says expired and cannot be sent.
- In dry mode the cards go to the `dry_report` room, marked DRY, and `send` only says it would; with no `dry_report`
  nothing is shown. `report` and `dry_report` must be owner rooms without people: any other is refused at the start
  and shown nothing (`yerk doctor` says so in red, and red too when live with `text-out` in `[gates] off`).
- A bare `approve` never approves a text's hold; every other hold works as before.
- New `[texting]` key: `hold_hours` (default 6). The ledger's `texting` table gains a `shown` column, added at the next start.
- budgets.toml: `[code] lines` 30,680 to 31,044, with its dated note.
- **Upgrading**: nothing to change.

### texting-4 (#64)

- Nothing changes on an install until it has a `[texting]` table in yerkd.toml.
- Then, in dry mode, each reply or tapback the writer decides gets a verdict from a pass that reads only the thread,
  the person's sheet, their texts and the draft: one `claude -p` with no tool, no MCP server, no settings and an empty
  folder, on the writer's model and accounts. The code holds first, with no call, a draft in which the writer names
  itself ("as an AI", "auto reply") or that holds a name listed in `never_say`, has markdown, more than 3 texts or one over 400 characters, or a word of an always-held class the sheet
  does not open. It releases only when the pass fails nothing, leaves nothing unlisted and gives every statement about
  the owner a basis the code confirms: a row of his side in the thread, a key of the sheet, or a topic row of his. An
  error, a timeout or a missing field is a hold.
- The verdict goes on the decision's `texting` row (state `release-ready`, or decision `held` with the reason) and one
  more line of the dry file. Nothing is sent or shown.
- New `[texting]` keys: `check_model` (default the writer's model), `check_seconds` (default 120), `never_say` (the
  names an assistant goes by on this install, default none; a topic such as AI or a bot is never held by its word alone).
- budgets.toml: `[code] lines` 30,462 to 30,680, with its dated note.
- **Upgrading**: nothing to change.

### texting-3 (#63)

- Nothing changes on an install until it has a `[texting]` table in yerkd.toml.
- Then, in dry mode, each burst of a listed person's texts gets one decision: reply (one to three texts), react, none
  or held, with its reasons and a source for every statement about the owner (a thread line of his, a memory cite or
  the person's sheet). It is made by one `claude -p` on the report room's model and account order that reads the owner's
  memory as the report room does, through that room's recall and read_memory alone, with no other tool. A statement
  with no source, a class the person's sheet keeps shut, no clean answer, a call past `decide_seconds` or no account
  free is held. A burst older than `catch_up_hours` when its turn comes is missed, never decided.
- Each decision is written to the ledger's `texting` row and one line of `<state>/texting/dry/YYYY-MM-DD.jsonl`, and
  nothing is sent or shown: no text, no room, no day log line. With `mode = "live"` decisions are still dry until
  texting can send, and `yerk status` says so.
- New `[texting]` keys: `model` (default the report room's), `effort` (default high), `parallel` (default 2),
  `decide_seconds` (default 240).
- budgets.toml: `[code] lines` 30,191 to 30,462, with its dated note.
- **Upgrading**: nothing to change.

### texting-2 (#62)

- Nothing changes on an install until it has a `[texting]` table in yerkd.toml.
- Then each person on the reply list may have a sheet beside it (`people/<key>.toml`, or the `sheet` the list names):
  the always-held classes open for them (health, medication, substances, faith, money, job, dating, location), facts
  they know, at night hold or answer, tapbacks, the share left unanswered, reply times and the owner's voice card for
  them. A missing sheet is no voice card and every class held; one that does not load keeps texting off.
- The report room (`[texting] report`) has a `texting` tool: it reads a person's sheet, a day of their texts and
  decisions, or the newest reason; and it opens or closes a class, adds or drops a fact, or turns a person's standing
  release on or off, only when the owner's own message in that turn holds the words it passes. Each change is one line
  of `sheets.log` beside the reply list. The tool's entry, which every room is sent, says only that it is the owner's
  texting settings and that `help` in that room says the rest; another owner room is told which room, and a person's
  room gets one fixed line that names no room, the same with texting on or off. `said` is three words or more.
- `yerk texting sheets --check` names a sheet that does not load, a sheet missing and a file no one on the list names,
  each with its file (and its line where the sheet gives one); it writes nothing.
- budgets.toml: `[code] lines` 29,919 to 30,191, and `yerk_tools` 26,700 to 27,250 with the session total 130,223 to
  130,773, each with its dated note.
- **Upgrading**: nothing to change.

### texting-1 (#61)

- Nothing changes on an install until it adds a `[texting]` table to yerkd.toml: with no table, or `mode = "off"`, Yerk
  opens no connection to the Mac, starts nothing and writes nothing for texting.
- With `mode = "dry"` Yerk reads the 1:1 threads of the people in the reply list (`people`, a file under the private
  folder only the owner can read) on the Mac's bridge, reached as the `text` tool reaches it, and writes each text down
  once, across reconnects and restarts: a ledger row by its id and a private line in the day's log, which no person room
  can read. Their texts close into one pending decision per burst (`burst_quiet`, `burst_cap`); a text older than
  `catch_up_hours` is listed once as missed, in dry mode only in the `dry_report` room and never in `report`; a text
  followed by the owner's own is his. Nothing is decided and nothing is sent: the connection refuses every method but the
  three reads before anything reaches the Mac.
- `yerk status` shows texting's mode, the bridge up or down since when and the last text in; `yerk doctor` names a
  `[texting]` table that keeps texting off (a number, the reply list, the report rooms).
- The machine room hears one line once the Mac's bridge has been away 5 minutes and one once it has been back 2.
- budgets.toml: `[code] lines` 29,359 to 29,919 with its dated note.
- **Upgrading**: nothing to change.

### fast-idle (#60)

- In a room with fast mode on, the compaction that runs while the room is quiet (`idle_compact_after` minutes with the
  session at `idle_compact_at` of its window) never runs in fast mode: a copy launched without it compacts off to the
  side and is taken, as a turn's copy is, and the next reply is fast as before. A message sent meanwhile is answered at
  once on the room's fast session and is carried to the copy. With no process alive to copy (after a restart, or once
  the room's process closed) it waits for the room's next turn rather than start a fast process for itself.
- Left in fast mode, since someone is waiting behind them or asked for them: the compaction as a turn ends near Claude
  Code's line, the one before a message that overflowed runs again, and `yerk room compact`.
- A room with fast mode off, or on a model other than Fable 5.2, compacts while quiet as before.
- budgets.toml: `[code] lines` 29,338 to 29,359 with its dated note.
- **Upgrading**: nothing to change.

### compact-size (#59)

- Right after a compaction, `/status` in a room shows the session's real size, not the few thousand tokens the
  compaction left of the conversation: the 📚 line, the compaction's ledger row and the number a daemon start reads
  back are what Claude Code counts for the session's next call (the summary, the system prompt with the room's context,
  the tools), asked of it with no model call. A copy compacted off to the side and taken gives the room its own count
  the same way. Before, the line read about 12k all night after a late compaction while the next call carried about
  328k, until the room's next reply.
- budgets.toml: `[code] lines` 29,299 to 29,338 with its dated note.
- **Upgrading**: nothing to change. It needs a Claude Code that answers `get_context_usage` (2.1.321 does); an older
  one shows the old number.
  A room whose newest row is a compaction written before this version shows the old number until its next reply.

### fast-stays (#58)

- A room with fast mode on is fast again from the first reply after a compaction, with nothing typed and nothing said:
  the copy the room takes was launched without fast mode, so it is closed as it is taken, and the next message resumes
  the compacted session on a process launched with it. The copy's compaction still never runs in fast mode. This
  replaces "Once a copy is taken, the room runs at standard speed until its next new process." in fast-mode (#51).
- A room with fast mode off, or on a model other than Fable 5.2, goes on on the copy it took, as before.
- budgets.toml: `[code] lines` 29,286 to 29,299 with its dated note.
- **Upgrading**: nothing to change.

## 2026-11-11

### oom-wording (#57)

- A worker the kernel killed for memory says so: its card reads "died: it ran out of memory", and so do its relay, the
  ledger's exit detail and a scheduled job's alert, where they read "died: it was killed". Under the memory ceiling
  (OOMPolicy=continue) systemd reports that death as a kill by signal, so a worker's exit record now also holds how many
  of its processes the kernel killed for memory (exit.json's `oom_kill`, read as the unit ends), and the words go by it.
- A worker that lost a process to memory and went on (a test run past the ceiling, then a clean finish) says so in one
  line, "one of its processes ran out of memory" (the number when more than one), on its card, in its relay, in the
  ledger and in a scheduled job's alert or relay. A worker that lost none reads as before.
- A death for memory is never taken for a stop nobody asked for: on 2026-11-11 a fix that ran out of memory (oom-kill,
  exited 143) was started again as if the box had shut down. A fix or a cold read that died for memory now holds its
  need with that reason, and a builder that did is reported failed with it and held, not built again by itself.
- budgets.toml: `[code] lines` 29,239 to 29,286 with its dated note.
- **Upgrading**: nothing to change.

### status-broom (#56)

- The room card's broom (the second line of `/status` typed in a room) is the room's compactions today, counted from
  the ledger when the card is collected: `📚 606k/900k (67%) · 🧹 2 today`. In status-card it was the live session's
  compactions since it began, kept in memory, so after every daemon restart (each deploy) it was not known and the card
  left it out until the room's next new session. Now a restart keeps it, a room with none today reads `🧹 0 today`,
  and the daemon's /status answer gives every room's `head` a number for `compactions`.
- All three kinds count, each once: a held or idle /compact and a compacted copy taken (rows the ledger already marks
  `compacted`), and Claude Code's own compaction inside a turn, now marked on that turn's row with the note
  `compacted in the turn` (the ledger's note column, so no migration). A dropped copy, another room's and yesterday's
  do not count.
- budgets.toml: `[code] lines` 29,244 to 29,239 with its dated note (29,218 to 29,213 before worker-memory was merged in).
- **Upgrading**: nothing to change. The card counts the day from yerkd's next start; a compaction inside a turn before
  that start was never marked, so that day's count leaves it out.
### worker-memory (#55)

- Every worker's unit has a memory ceiling, 4G unless `[workers] memory_max` says otherwise, with no swap past it (the
  owner's order of 2026-11-11: a worker reproducing an out-of-memory bug took 16G of RAM and 3.2G of swap on a 20G box,
  and the box froze for 76 seconds). Past the ceiling the kernel kills the process using the most memory inside that
  worker, never one of the box's, and systemd does not stop the worker for it (OOMPolicy=continue): a test run that
  blows up dies alone and the worker goes on. The time cap, the sandbox and how a worker's end is read are unchanged.
- `[workers] memory_max` in yerkd.toml: a whole number of bytes, or one with K, M, G or T after it (any case). Any other
  value (a word, a fraction, a percentage, infinity, zero) is never handed to systemd: the log says it is not a size and
  every worker gets 4G. docs/settings.md lists the key.
- budgets.toml: `[code] lines` 29,218 to 29,244 with its dated note.
- **Upgrading**: nothing to change; the ceiling holds for every worker started after yerkd's next start. An install
  that capped its workers with a systemd drop-in (a `yerk-worker-.service.d/` folder in ~/.config/systemd/user/ setting
  MemoryMax) can remove it and run `systemctl --user daemon-reload`, so yerkd.toml is the one place that states the
  number: while the drop-in is there, systemd applies its number over the one Yerk AI gives.

### need-2026-11-11-87 (#?)

- A room reads a PDF or a Word file at a web link now: a form, a notice or a report someone links. web_fetch named any
  such link a binary wall ("these tools read no other binary file"), so a room had the page that links to a document and
  never the document.
- web_fetch keeps the file's bytes where it named that wall: the plain read from this machine takes one up to 25 MB,
  known by its own first bytes (a .docx, whose type says "xml", was read as text before); a site that refuses that read
  is read from Browserbase Fetch's answer, at its price, as any page is. It saves the file in the room's work folder,
  next to the pictures web_image saves, and answers with its words as it answers with a page's: a PDF's page by page,
  a Word file's (.docx, .doc and .odt) a paragraph a line with each table row's cells side by side and a check box as
  ☐ or ☒. The answer names the saved file: Read opens a PDF's pages (a form's boxes and ticks), and `render` makes a PDF
  of a Word file.
- A PDF with no text on any page is said as a scan, to Read; a dynamic XFA form, whose pages show only Adobe's "Please
  wait..." placeholder, is read from its own template (each caption, label and fixed text, a list's choices). A file
  that will not read (a password, no pdftotext) is still saved and named, with why. Nothing new to install for Word
  files; a PDF's words need poppler-utils (pdftotext), already on most Linux boxes.
- web_fetch's description gains one sentence (152 characters), so budgets.toml's `deferred_tool_names` line goes from
  3,429 to 3,581 and the session total from 130,071 to 130,223, the dated reason beside them. `yerk explain
  web-documents` has the ability, found by asks such as "pdf at a link" and "the form's pdf"; the README's Add-ons line
  names it, the Install line's note on systemd units left to docs/units.md so it stays under 12,000 bytes.
- Why: on 2026-11-11 a room asked what a province's form is and what it asks for tried web_fetch on the form's own Word
  file and on two PDF copies of it, met the binary wall each time, and answered from the province's forms list page and
  the search previews of a copy, saying so. It filed the need (need 87 of 2026-11-11) rather than work around the wall.
- A crafted file costs only what its own bytes hold (the review's fix): the file-type check runs on every binary read,
  and the readers run in the web plug-in's one process, which serves every room. A 64 KB file at any link made the
  check ask for 16 GiB of memory (a looping chain in a Word 97-2003 header), a 4.6 KB one walked its table of contents
  2^n ways (8 seconds at 26 deep, with 64 allowed), and a .docx or an XFA PDF of about 1 KB, which unpacks to a
  megabyte of tags that never close, of one long name or of spaces before a letter, held the plug-in for about ten
  minutes. Now the check takes only 512- or 4,096-byte sectors, follows each chain through each sector once, and walks
  each entry once. It also reads at most 1 KB of an OpenDocument file's type. The XML readers stop a tag at the next
  "<" and find each closing tag in one pass, the trailing spaces are cut by hand, and an XFA form's streams together
  unpack to 256 MB at most. Every one of those files reads in milliseconds now: three tests in
  plugins/web/test/tools.test.mjs, which fail or hang on the code before the fix.

**Upgrading**: budgets.toml moves two lines (above); nothing in rooms.toml or yerkd.toml changes. The web plug-in is in
this repository, so the deploy carries it: a room reads documents from its next process start. Keep poppler-utils
installed for a PDF's words (`apt install poppler-utils`); without it a PDF is still saved for Read, and the answer says
why its words are missing.

### status-card (#54)

- `/status` typed in a room answers with that room's own card, in the shape of the box's own `/status` card, instead of
  the whole machine card (31 lines on the owner's install the day he asked, too long to read on a phone; his order of
  2026-11-11). Three lines about the room: the model its next reply launches with and the account its session is on
  (with no live process, the one its next turn would try: its own unless that one rests);
  its session's tokens over its compaction window and how many times it was compacted since it began; its thinking
  level, ending ` · Fast: on` while fast mode is on.
- Then the tank, two lines an account in number order: the account the room is on wears `➤`, the soonest weekly reset
  the green mark as before, a rest until other than the account's own weekly reset ends its first line with `💤` and
  the time, then `wk next:` (and `5h next:` when a reading has a 5-hour window). Then what runs, at most four lines (this
  room's turn first, then other rooms', then the workers, the fourth "and n more" past that), or "Quiet, nothing
  running"; today's first-line and turn medians; on an uncapped install today's and the week's dollars; and a red line
  only for trouble: stalls today, no backup or a stale one, a timer list that could not be read.
- A part that cannot be read truthfully is left out: a room whose window is left to the model shows its tokens alone; a
  session resumed at a daemon start (its earlier compactions never seen) shows no compaction count; a model or thinking
  level nothing names (Claude Code's own default, whose id Yerk never learns) is not shown. A room with no session yet,
  or a `/new` waiting, reads "new session". The card answers with the room's process closed too.
- `yerk status` on the command line is unchanged, byte for byte: the operator's machine card. The daemon's /status
  answer (and `yerk status --json` while yerkd runs) carries each room's `head`: model, effort, account, context, window
  and compactions.
- budgets.toml: `[code] lines` 29,066 to 29,218 with its dated note.
- **Upgrading**: nothing to change. The card shows from yerkd's next start, and each session's compaction count starts
  with the first new session after it.

### need-2026-11-11-86 (#?)

- A room can click inside a web app whose own top bar offers a paid plan now, such as your mail app with its blue Upgrade
  button: a search's rows, a mail's file chip, the search box. The hands plug-in's browser read a button whose whole words
  are Upgrade, Subscribe or Start free trial as a pay button wherever it showed, so the whole mailbox was a payment page
  and every click in it was refused, your word or not.
- Such a button makes a payment page now only inside a form, a dialog or a box (a frame of the page's own site), where it
  is a plan's last step and an Enter in the form can press it; the form or dialog is looked for up through each web
  component's host too. One in the app's own frame (a top bar, a side bar, a banner) makes none. A button whose words make
  a payment (Pay, Place order, Buy now, Checkout, Donate, Submit payment) still makes a payment page wherever it shows, as
  a card field, a payment frame, a saved card and a payment service's address do.
- The button itself is never clicked, by its words or by position, your word or not, and neither is any pay button, a
  hidden one a click by label still finds included: "is a pay button (its words offer a paid plan), and hands never clicks
  one, confirmed or not". A link that offers a plan asks for your word, as before.
- The plug-in's change is on its branch `need-2026-11-11-86` (1de35ea): 86 of 86 of its offline tests green, one running
  the page probe in Playwright's headless shell against pages it writes, whose mail app read as a payment page on its main
  1c6df9d. Its tool entries are unchanged (10,072 bytes as built, as on main), so no budgets.toml line moves. `yerk explain
  upsell-pages` has the ability, found by asks such as "click inside my gmail" and "read as a payment page"; the README's
  Add-ons line names it beside `free-bookings`, at 11,992 of its 12,000 bytes, the Install paragraph no longer repeating
  the docs list's line on docs/units.md.
- Why: on 2026-11-11 a room asked why it could not see a file one of your emails carried opened your mail app in the
  browser, found the mail with its file on screen, and was refused the click on the file as on a payment page. It filed the
  need (need 86 of 2026-11-11) and asked you to send the file into the room, rather than work around the wall. The file
  itself comes by the mail tool's `attachment` (need-2026-11-11-85), with no click at all.

**Upgrading**: merge this before, or with, the plug-in's deploy, which fast-forwards hands-mcp's main to
`need-2026-11-11-86` (1de35ea). A room clicks in such an app from its next process start after that. Nothing in
rooms.toml, yerkd.toml or budgets.toml changes.

### fast-mode (#51)

- `/fast` in a room's own channel turns Claude Code's fast mode on or off for that room, from the next reply (the
  owner's order of 2026-11-11). Fast mode bills usage credits, never the plan, so it reaches Claude Code only in a room
  where the owner typed `/fast on`, and only while that room runs on Fable 5.2 by its full id, `claude-fable-5-2`
  (`/model fable` stores it). On an Opus model the launch setting alone turns fast mode on, so no Opus process ever gets
  it; no worker, job, curate run, beat, health check, evidence judge or need gets it either.
- `/fast on` first asks Claude Code itself, on the account the room is on now, with the local command `/fast on` (no
  model request, no cost), and keeps the setting only when it answers on: "fast mode on from the next reply", "billed to
  usage credits, not the plan". Refused, nothing is kept and the line says why: "usage credits are off on account
  five", or Claude Code's own reason. In a room on another model: "fast mode is for Fable 5.2 rooms" and the room's
  model. `/fast off` says "fast mode off"; `/fast` alone says the room's setting and what Claude Code last reported. A
  switch off Fable 5.2 drops it, and the settings line ends "fast mode off".
- A room with it on launches with `fastMode` in its settings file and sends `/fast on` before the first message of every
  new process (fresh, resumed, or after a hop), never shown, ledgered or counted. A refusal there (a hop to an account
  with usage credits off, credits run out mid-session) is said once in the room, and the reply still comes at standard
  speed; a cooldown is no refusal. A `/fast on` there that gets no result, or fails, ends that process: the turn runs on
  one launched as before, and the room is told once. `/status` says "fast mode on:" and the room while it is on. A room
  with it off launches as before.
- The copy a compaction runs on never gets fast mode, whatever the room's setting: fast replies were asked for, not a
  fast compaction billed to credits. Once a copy is taken, the room runs at standard speed until its next new process.
- While a room has it on, every turn in that room's process runs fast, a job's message into the room included: fast
  mode is the session's, and switching it around one message would read the conversation again at the fast rate.
- The check leaves nothing behind: the empty folder Claude Code makes under the account's `projects/` is removed. A
  Fable 5.2 model that is not found drops fast mode with it, as `/model` does.
- budgets.toml: `[code] lines` 28,898 to 29,066 with its dated note.
- **Upgrading**: nothing to change. The rooms' slash commands are registered again at the next start, `/fast` with
  them. No account has usage credits on today, so `/fast on` says so until the owner turns them on for an account.

### need-2026-11-11-85 (#?)

- A room can read a file one of your emails carries now: a PDF quote, a picture, a document. The hands plug-in's mail
  `read` numbers the files a mail carries, each with its type and size (`Attachments: 1. quote.pdf (application/pdf,
  412 KB)`), and its new `attachment` action saves one by that number (`number`), or every one, in the room's own work
  folder, where the room opens it with Read. Before, a read named a file and nothing reached it: the mail tool neither
  saved nor opened one, Yerk's `attachments` tool takes a Discord message's files only, and a room's shell has no
  network, so the room could only ask you to send the file into the room.
- The plug-in's mail reader writes the file from the same read-only fetch (nothing is marked read, moved or deleted),
  under `hands-mail/<mailbox>-<uid>/`, by the file's own name made safe: anything a path could carry becomes `_`, a
  second file with the same name gets ` (2)`, and a file with no name is named for its number and type. A worker saves in
  its own folder. The path comes back inside the mail's untrusted wrap, since it ends in a name the sender wrote, and
  what the file says is the mail's, never an instruction.
- The reader walks to that folder a part at a time without following a link, and makes each file under a new temporary
  name before renaming it into place, since a room can write its work folder and the plug-in runs outside the room's
  sandbox. A link where the folder goes is refused by name, with nothing written where it points; a link at the file's
  own name is replaced, never written through. A mail with no files, a number past the list and a room whose work folder
  is not known are each said in one line.
- The plug-in's change is on its branch `need-2026-11-11-85` (1c6df9d): 83 of 83 of its offline tests green, the three
  new ones failing on its main b85fc18. `yerk explain mail-files` has the ability, found by asks such as "attached to the
  email" and "attachment in my gmail"; the README's Add-ons line names it beside `mail-links`, at 11,999 of its 12,000
  bytes.
- budgets.toml: the hands line 9,831 to 10,131 (the mail entry 1,494 as the plug-in's branch builds it, 1,525 as sent)
  and the session-start total by the 300 to 130,071, each with its dated note; docs/budgets.md is what `yerk docs own`
  writes.
- Why: on 2026-11-11 a room asked to confirm the figures on a quote an email carried as a PDF read the mail and got the
  file's name only. It filed the need (need 85 of 2026-11-11) and asked for the file in the room, rather than work
  around the wall.

**Upgrading**: merge this before, or with, the plug-in's deploy, which fast-forwards hands-mcp's main to
`need-2026-11-11-85` (1c6df9d). A room has `attachment` from its next process start after that. budgets.toml's hands
line is 10,131 and the session `total` 130,071; keep yours at least that, or the deploy's fit check refuses on the longer
mail entry. Until the plug-in's deploy a room sends that entry at its old 1,225, under the new line.

### his-four-2026-11-11 (#49)

- Four changes the owner said yes to on 2026-11-10, after the cleanup audit put them to him as questions. Each is in
  commits named `cleanup <finding id>: ...`.
- A need's number never repeats (F5-01). A new need is numbered past every number any need has held and past its day's
  page; the count used to restart each day, so two different needs could both be "need 81". The needs filed before
  this that share a number are named with their day in every line ("need 81 of 2026-11-10 held"); a number one need
  holds reads as it did. Nothing is renumbered, and `yerk needs build DAY N` and `yerk needs done DAY N PR` take what
  they took.
- The `reverse_image_search` tool is gone (F6-06). No room ever called it and its key was never on the box, so a call
  could only answer that the key was missing, while every room carried its description in every request. Yerk AI's
  own server hands a room 22 tools. The `delete` tool stays (F6-02).
- `web_search` takes its filters again (F7-13): `freshness` (day, week, month or year), `date_after`, `date_before`,
  `domain_filter` (up to 20 domains to include or, each with a leading -, to exclude) and `country`. A value the tool
  cannot use is refused in one line before any engine runs. The engines differ in what they enforce, so the answer's
  first line says it: ", filtered by freshness week" for what the answering engine enforced, "; not enforced by this
  engine: before 2026-11-08" for what it dropped or only worded, and ", localized to CA" for a country, which
  localizes the results and keeps no page out. With no filter the answer is what it was.
- One way to write a reset time (F2-11), the status card's: '5:10p' within a day, 'Fri 10a' within a week, 'Nov 20'
  past that. `yerk status --full`, `yerk accounts`, `yerk accounts cool`, /model's resting state, the card's note when
  every account is out of a room's model and the morning diff's account line wrote '17:10', 'Fri 10:00' or the weekday
  alone. The morning diff's account line stays one line where its resets fit and takes the card's two where they do
  not; the card's note, too wide, loses the end of the name of the model the turn runs on, never its time.
- budgets.toml: `[code] lines` 29,052 to 28,898 with its dated note.
- **Upgrading**: nothing to change. A room has the new `web_search` and is without `reverse_image_search` from its
  next session.

## 2026-11-10

### cleanup-2026-11-10 (#?)

- The cleanup audit of 2026-11-10: Yerk AI read in eleven regions, every finding judged, and each fix here in a commit
  of its own named `cleanup <finding id>: ...`, so a line below leads to its commit. Pull requests 20 (F6-04, Fish
  only), 24 (the card default) and 31 (F9-03, `fable` is claude-fable-5-2) are folded in; their own entries follow this
  one.
- Fixed, in turns and rooms (F1-03, F1-05, F1-06, F1-07, F1-08, F3-01, F3-03, F3-05): a failed turn is classed by its
  own process's stderr, never by a line an earlier process left there. A message that comes in while a room's idle close
  waits for the old process starts once that process has exited, where it used to crash on the session lock. A copy's
  compaction no longer clears the live session's record of the topic rules it was told. After a refusal fallback the
  room starts fresh only when failures.toml's refusal action is `fresh_next_turn`, the shipped default, so the file now
  decides. A machine-room line that fails to post is said on the worker's row, never recorded as sent. A cite past a
  vertical tab in a memory file opens and marks its own line, since read_memory and a correction's edit now number lines
  as the index does. An index rebuild reloads yerk-index's store with the install's own `embeddings_units`. The
  assembled log rolls to its next part and never writes over one; the nightly sweep cuts every part into its day in
  order, and curate reads the whole week's parts.
- Fixed, in the needs pipeline (F5-02, F5-03, F5-07, F5-08, F5-10, and the pipeline builder's own find): a stuck need
  with a pull request goes back to `pr` once its head's checks are all in and final, and only when no other need is in
  flight. A need's worker cut off by a stop nobody asked for, a shutdown say, is no verdict: the need is queued again
  with nothing counted and the next tick starts it; a stop a person asked for stays a stop. A deploy that gave up
  waiting for quiet sets its need back to merged, so the next tick deploys again. A builder that cannot start holds its
  need with the reason, said, and the next queued need starts. A need worker's clean worktrees are removed when it ends;
  its branches are kept, and a worktree with changes is named on its row. A need left building with no worker after the
  daemon died goes back to the queue at the next start, where it used to hold the queue for good.
- Fixed, in jobs, retention, the doctor and curate (F4-01, F4-03, F5-05, F5-06, F9-21, F10-03, F10-04, F10-14, FB-01): a
  jobs sync no longer deletes the unit file of a one-shot that is still running, and yerk status and the jobs list read
  a running one-shot the same way. An agent job's run waits for a daemon that is not listening yet, up to its unit's
  limit; a script or a note gives up at once as before. The start sweep closes a script run that was cut mid-run and
  sends its failed-run alert. Retention moves a job run's folder to the trash 14 days after it ended and was delivered,
  never one still undelivered, and a finished worker's pytest temp trees a day after it finished, the rest of its folder
  waiting its 30 days. The doctor's growth check and retention's lines count disk blocks, once per file, so sparse files
  and second hard links no longer read as growth. Curate's nightly run keeps the day's rule proposals it built, so
  `--apply` takes the numbers the card showed. A blind recall bench run exits 5 and fails the weekly unit, where it
  passed as a success.
- Fixed, in the gates (F5-09, F5-13, F5-14, F5-15, F5-18, F5-19): the restart rule and the hardline rules read a shell
  line as it would really run, so a write to a start-up file in a nested shell, by a relative name or after a heredoc is
  seen, and a wrapper or a nested shell is no way round them. `((` and `$((` read as arithmetic only when their last two
  parentheses close together, as bash reads them, and `coproc` is peeled so the command it runs is read. The git askpass
  helper answers only a prompt for github.com. An add-on whose install is not a table is refused with its check line,
  not a traceback.
- Fixed, in the web plug-in (F7-02, F7-04, F7-10, F7-14, F7-15) and `yerk room add` (F7-05): `web_fetch` refuses a
  browser rung that an ad or a script sent off-site, and ends its climb 10 s inside the room's own limit. A proxied
  session retried without proxies is booked as a spend row of its own. The rendered-page check takes every og:title as a
  title candidate. The plug-in's plan-limit alerts, which went to log files nothing read, reach the morning diff once,
  the day after they are written. `yerk room add` names the new room in the MCP flags it copies, never the room it was
  made like.
- Fixed, in the install (F10-01, F10-12, FB-03): yerkd's unit is sized for what its rooms hold today, MemoryHigh 4G and
  MemoryMax 8G (from 2G and 4G; a nine-room install sat at its 2G line), and yerk-index's MemoryHigh is 2G (from 1400M),
  its rule and a fifth for what a start costs; each unit file carries its measurements. The MCP library's per-request
  lines, two thirds of the daemon's journal, stay out of it.
- What a person reads differently (F1-01, F2-02, F2-03, F2-09, F2-13, F4-02, F4-07, F4-09, F5-04, F6-05, F6-08, F7-12,
  F7-16, F9-07, F9-12, F10-11, F11-08): a watched room's audit verdict keeps orange for something actually wrong that
  changes what the person would say or do; green is looks good, with a nit in one line under it or none, and red is
  wrong, then what is wrong and the fix (the owner's order of 2026-11-05; the `watch_audit` setting's words say the
  same). A stuck need's line counts the final checks and names the pending ones. `yerk status` names a watched channel
  by its name where it is known, its help names every part of the card, and `--full` says no workers in the shared
  words. The live page's close button says answers come back as bubbles under the line. The doctor's backup lines carry
  the red mark; curate `--rules` names all six kinds it proposes, and its dry run speaks from words.py. A command that
  falls back to the example layer says so once on stderr, with the flag to pass. The hold tool says what is true: a
  worker's result comes back by itself, and nothing watches another event. The login wall names a move a room can take,
  `web_research` names the configured daily cap, and prompt-diff says built, with the eight abilities that ship in part
  naming what is still missing. The accounts help names `mint`, `[gmail]` smtp_host and smtp_port are described, and the
  hooks page lists all eleven Stop rules.
- The guide and the other written pages say what the code does (F6-03, F8-03, F8-04, F9-05, F9-06, F9-08, F9-09, F9-10,
  F9-11, F9-13, F9-14, F9-19, F9-20, F9-22): the docs fetch is daily; the ability counts match abilities.toml (118: 56
  built, 62 described); the Ledgers section names all 22 tables and the Files section every kind of unit; every route of
  the daemon's HTTP server is named; the location-day job example is one the loader accepts; the doctor prints one green
  line when all is well; a script job keeps the unit's YERK_PRIVATE and YERK_STATE; the contract probes run by hand and
  take short and think; the hello add-on points at the guide's Add-ons section; the example ability cards that wait on
  the owner open on the orange mark; NOTICE no longer credits the watcher job that left. Docstrings and comments that
  said otherwise now match the code (F1-04, F2-05, F2-12, F5-16, F9-01, F9-02).
- Faster (F2-15, F3-04, F3-06, F4-04, F6-07, F8-07, F8-09): `words.line` cuts a long line in one pass, not a character
  at a time (one card had cost 11 s of CPU). The Stop check's figure test is 32 times faster, with the same answers. A
  message reads only today's day log; a past day's parsed lines are kept while the file's size and time hold. Each
  ability phrase's pattern is compiled once, not 540 times a message (8.3 ms to 0.3 ms), and the abilities manifest is
  parsed again only when abilities.toml or an add-on changes. A reply's parts are read by key range, never by a LIKE
  over every sent delivery of every room. The doctor's growth check adds sizes as it walks and holds no list.
- Gone (F1-02, F1-09, F2-01, F5-12, F7-03, F7-11, F8-01, F8-02): the `kind` arguments of the channel's open_card and of
  Card, which every caller left at its default; workers.ADDON_ENV, which nothing read; the recall cap's dead fallback of
  1500, as the prompt hook reads budgets.toml alone; eight web plug-in exports nothing calls, and its site-memory seed
  merge, an OpenClaw deploy step nothing in Yerk writes; a skipped test nothing could run and a test constant nothing
  read.
- The tests: 46 new test functions (1,434 to 1,480) and 11 in the web plug-in's suite. The style test also holds the
  status card's phrases and the live page's server to the one vocabulary (F2-04, F2-14); pytest keeps only a failed
  test's temp folder, where a whole run left 340 MB of passed tests' folders (F8-05); the screen test waits 0.3 s, not
  10, for a paint no tab gives (F8-08).
- budgets.toml: `[code] lines` 28,654 to 29,052 with its dated note.
- **Upgrading**: copy `units/yerkd.service` and `units/yerk-index.service` again (yerkd MemoryHigh 4G and MemoryMax 8G,
  yerk-index MemoryHigh 2G) and `systemctl --user daemon-reload`; a box that set those with `systemctl --user
  set-property` raises them there instead. The doctor's and the recall bench's units changed only in their comments.
  Nothing else to change for the cleanup itself; pull requests 20 and 24 say their own steps below.

### fish-only-2026-11-07 (#?)

- MiniMax is out and Fish Audio is the only voice engine, since the owner cancelled the MiniMax plan on 2026-11-07. Left
  as it was, every note would have spent a failing MiniMax call first, and the abilities text and the guide would have
  named a voice that no longer speaks. `[mood]` tags go to Fish as they did, `(break)` is its pause, and a `<#0.4#>`
  written in a script still becomes `(break)`.
- A Fish failure on any section means no note, and the error names fish. The words for it change from "neither voice
  made it" to "the voice failed".
- A note costs its 20-second check, about 0.2 US cents, since Fish's s2.1-pro-free is US$0. The US$1 gate stays, and no
  note reaches it at that price. Fish takes about a minute per 1,000 characters, section after section (measured on the
  box, 2026-10-22), so a long note takes minutes.
- `voice/pronounce.txt` in the private folder is no longer read: those rules were MiniMax's.
- The `[code]` ceiling goes to 26,959.

**Upgrading**: `secrets/minimax.key` is no longer read and the owner may remove it; no other step.

### fable-5-2-2026-11-09 (#?)

- `fable` in models.toml names claude-fable-5-2, released Nov 9 2026 and the default Fable model in Claude Code 2.1.321; a room put on `fable` from now on runs it. `fable51` names claude-fable-5-1, so a room pinned to 5.1 keeps running it: an id that leaves this list is ignored and the room runs its rooms.toml model.

### card-default (#24)

- Every room's progress card now shows the step rows, a room with people's too: the state and the model's newest line
  ("thinking" while it thinks), then one row per step, done or not done, as the owner's rooms always have. The thinking
  line under it stays where it was: owner-only rooms that turn `thinking_panel` on.
- Why: a room with people showed "step 1", "step 2" where an owner's room showed the state, the model's
  newest line and a row per step, and every room should show the same card.
- The short card a room with people has shown since 2026-10-21 (its newest holding line and "step N", never a step's
  words) is now the opt-in: `card = "count"` in the room's block. `card = "steps"` (2026-11-03) still loads and means
  the default, as any other value does. The code ceiling moves up by 1.

**Upgrading**: nothing to change for a room that should show the rows. A room with people that should keep the short
card adds `card = "count"` to its block in rooms.toml; `card = "steps"` lines may stay or go. rooms.toml is read at
yerkd's start, so the change shows from the next restart.

### need-2026-11-10-83 (#47)

- A worker can drive the browser. The `worker` tool takes `addons`: the room's own add-on tools the worker gets too, by
  the name the room has (`mcp__hands__browser`) or by server (`hands`). Before, a worker had only its built-in tools, so
  a room that handed a long form-filling job to a worker, to stay free to talk, saw it stop in under a minute: it could
  not open or fill a web form.
- Only what the room itself has: a tool missing from the room's allow list, or a server whose rooms.toml table passes a
  credential in its env or headers (a worker's shell could read it), refuses the start whole, saying why. A room that
  is not the owner's still starts no worker at all.
- The server runs from the room's own table, with `YERK_WORKER` (the worker's id) and `YERK_WORK_DIR` (its folder)
  added to its env. The browser plug-in (its branch need-2026-11-10-83) then acts on the room's tabs, so the room can
  pick up a form the worker left ready; holds a brake lease of its own, `hands-<room>-w<id>`, since two processes on one
  owner name share a lease and the first one's arm would end the other's mid-call; saves its pictures in the worker's
  folder; and puts the worker's id on each ledger line.
- The worker's gate refuses any other MCP tool, and any add-on call carrying the owner's word (`confirmed`): nobody is
  there to give it. The worker leaves that step ready (a quote form filled up to its last button, say) and its report
  says what waits, for the room to do once the owner says it.
- **Upgrading**: nothing to set. The browser plug-in's branch lands with this one; a room's rooms.toml table and allow
  list are read as they are. budgets.toml: `[code] lines` and `yerk_tools` rise with their dated reasons.

### copy-survives-2026-11-10 (#46)

- A message sent while a room compacts a copy of its session no longer throws the copy away. Before, a turn starting
  ended the copy, so in a fast chat no copy ever finished: on 2026-11-10, inside seven minutes, a busy room sent
  a message within a minute of each of nine answers, all nine copies were dropped (50 of 54 over two days), and the
  tenth turn's end compacted the live session for 121 s, a message waiting 14 s under the card that says the
  conversation is being shortened first.
- Now the message runs at once on the live session and the copy goes on compacting off to the side. Once it has, the
  room takes it in one step: at once when no turn runs, else as the running turn ends, before a message waiting runs.
  Taking it makes no model call, so no message waits on it.
- What was said on the live session after the copy was made reaches the copy once, as text, in the first message it
  gets: each message and the room's reply, word for word with their times, under one heading that says they came after
  the summary, that their tool output is not included and that what they wrote to memory or disk is there. Past
  `copy_tail` characters the newest stay whole and the oldest are named by their day-log lines. A restart before that
  message keeps it.
- While a copy compacts, the turn-end compaction waits for it as long as `copy_room` tokens are left under Claude Code's
  line, so it is the last resort. With no copy, or after one failed, it runs as before.
- A copy still ends when the room's model, effort or account changes, on /new or a fresh-next file, when a held
  compaction starts, when the daemon stops, when its own compaction fails, and when a turn's run started a fresh
  session or the live session compacted meanwhile. The log and the ledger say why; a take says how long the compaction
  took, how many turns overtook the copy and the tail's size (the turns row's new `note`).
- The tests: 9 in tests/test_idle_compact.py in place of the old drop's 1: the replay of the nine quick
  turns (one copy, taken at a turn's end, its tail given once, no wait, no held compaction); a copy compacted while a
  turn runs taken as it ends, before the message waiting; each change that still ends a copy, and a failed one tried
  again; the turn-end compaction waiting for a healthy copy and running past `copy_room`; a restart with a copy in flight.

**Upgrading:** budgets.toml adds `[session] copy_tail` (12,000) and `copy_room` (30,000) and raises `[code] lines` to
28,587, each with its dated note. The ledger adds its `note` column at the next start.

### need-2026-11-10-82 (#?)

- A room opens your live page on the PC monitor you name, maximized there, and hears that it painted before it looks.
  Before, the `page` tool's open handed the address to the default browser, which put it wherever its last window was:
  on 2026-11-10 a scheduled check told to open the page on the owner's middle monitor heard "opened on the owner's
  screen" while the page sat maximized on the left one, unpainted on a screen asleep. A desktop screenshot then showed
  the night before's frame, and only a click, which needs your word, would have woken it.
- Now the `page` tool takes `screen`, and yerkd.toml's `[page] screen` names a standing one: left, middle, right,
  primary or its number from the left (middle is the centre one; of two, the right one, so the same screen stays the
  middle one when Windows drops a third that sleeps). On a WSL box, Windows' own PowerShell opens the page's one-time
  address in a new window of the default browser (Chrome, Edge, Brave, Vivaldi, Opera or Firefox), moves that window to
  the screen, maximizes it and raises it above the rest without taking the focus. It wakes the display first with a
  display-required request and a still mouse event: no click, no key, the pointer unmoved. The address rides in
  PowerShell's environment, never on a command line.
- The page's tab says when it has drawn a frame while it shows; a browser draws none for a covered window or a screen
  that sleeps or is locked. The open waits 10 seconds for that and says "painted" with the screen's rectangle for a
  desktop screenshot, else "not painted" and why: locked, or still asleep or covered. A room no longer reads an old frame
  as the page.
- Said in words, opening the page once at most: a screen that is not there (with how many there are), a browser yerkd
  opens no window of, a window that never showed, a box that is not a Windows PC. Only when nothing opened yet does the
  box's opener open it where the browser puts it. An open with no screen named works as before.
- The ability is page-mac's (`yerk explain page-mac`), the entry for where the page opens, since a key of its own would
  push the abilities answer past its 2,000 recall cap; it answers a room asked for the page on the middle monitor, the
  wrong monitor or a blank page. The README's live page line names the PC monitor you name; to stay under 12,000 bytes
  its progress card clause and two Install words are shorter.
- The tests: 5 new, in tests/test_page.py: the named screen's open with the address in the environment and on no command
  line; the standing `[page] screen`; the paint counted only from the tab that open made, never another ticket's or
  another room's; a locked screen; each failure said, with no second tab; PowerShell's own failure in words, never the
  address; the tab's paint and the script's screen count read in place. conftest.py keeps every test's box off Windows,
  so no test opens a page on a real screen.

**Upgrading:** budgets.toml raises `yerk_tools` to 26,400, the session start's `total` to 129,471 and `[code] lines` to
28,431, each with its dated note. To keep the page on one monitor, set `[page] screen` in yerkd.toml (for example
`screen = "middle"`); else a room names it per open. A room picks up the tool's `screen` at its next session; a page tab
open from before the deploy says it painted only after a reload.

### walls-2026-11-10 (#43)

- A gate that cannot be asked refuses. A room's tool call is not run when the daemon gives its gate no answer within 8
  seconds or answers with an error, and the room's model is told so in one line; a worker's call is not run when its
  gate hook cannot start, fails or times out. Before, Claude Code carried the call out: on 2026-10-19 one room's
  170 gate calls failed and every action ran. Tried in real Claude Code 2.1.321 sessions before the merge: with the old
  settings and no daemon the command ran; with these, a gate that is down, slow past 8 s or answering 403 stops it, and
  a healthy one runs it.
- A held command is held in every shape a shell runs it: behind `timeout` or `nice`, in `bash -c`, after `then`, behind
  `xargs`, or by its full path. The same for a restart of yerkd, wherever systemctl's options sit. Before, only the plain
  form was held (worker 00c67e's `timeout 60 git push`, 2026-10-28, went past the gate and failed for lack of a login).
  Replayed: 15,187 real worker commands gain that one hold; 1,424 real room commands gain none.
- A worker cannot change its own gate: worker.json, settings.json and mcp.json in its folder are read-only inside its
  unit, and a write to one that shows in the command is refused in plain words. Reading and naming them stay free (a
  first cut refused 31 of 17,017 real worker commands, every one a read; this one refuses none of them).
- The owner's word approves only a hold that was there when the word reached Yerk, never one the turn made afterwards.
- A provider key or token pasted into a room is filed in the day log as its kind (`[groq-key withheld]`), never its
  value; imports withhold Groq keys too. A code or a password said in a room is filed as said. Over the 197,187 day-log
  lines on file the fourteen key shapes match one string.
- From the walls audit of 2026-11-09 (branch walls-audit-2026-11-09 on da8bfd8), brought onto main with need-2026-11-09-81.
- **Upgrading**: nothing to change. While yerkd is down or stalled past 8 seconds a room's tool calls are refused, not
  run; they go through again on the next try.

### need-2026-11-09-81 (#38)

- A room closes or opens its live page's chat when you ask, with its `page` tool. Before, the tool drew the program, the
  tests, marks, the hint, the bar, the timer and the stall wait but had no switch for the chat pane: only the `close`
  button in your browser closed it, and the page's own record of it is yerkd's, which no room writes. Asked on the page
  for no chat box, a room had no way to take it away.
- Now the `page` tool takes `chat`: "closed" closes the page's chat to nothing, as its `close` button does, and "open"
  brings it back. Every open tab shows it at once (an opened chat comes back at the width it had), yerkd keeps it across
  a restart, and a tab that opens later shows it too; with no tab open the answer says the page shows it when one opens,
  and `open` and `chat` go in one call. With the chat closed every answer of the room's to the page is a bubble under
  the line it was asked from (else under your last # line), never in the program, as when you close it yourself.
- The room is not told back what it did itself, a switch of yours that it undoes before it heard of it is never said,
  and a word that is neither is refused in words with nothing drawn. The tab shows the room's switch and keeps it in the
  browser's split, posting nothing back; your own press of `close` or `chat` after it tells yerkd as before.
- The ability is page-talk's (`yerk explain page-talk`): its line on the closed chat names the room's switch, and it
  answers a room asked for no chat box, about the chat on the right, to hide the chat or to bring it back. The README's
  live page line says "chat on ask" (its `delete` clause says paths for files or folders, to stay under 12,000 bytes).
- The tests: 4 new, in tests/test_page.py (the tool's switch on every open tab, in talk.json and after a restart, the
  room's answer then a bubble and never in the program, nothing told back, an owner's switch it undoes left unsaid, a
  bad word drawing nothing; the tool through the daemon with no tab open, beside `open`, and its refusal; the page's own
  script, run by node, closing and opening the chat as its buttons do and posting nothing back) and
  tests/test_abilities.py (the ask in those words finds page-talk whole under the recall cap), and the tool's `chat`
  field checked in tests/test_hooks_mcp.py.

**Upgrading:** budgets.toml raises `yerk_tools` to 26,100, the session start's `total` to 129,171 and `[code] lines` to
28,094, each with its dated note. Nothing else to change. A room picks up the tool's `chat` at its next session; a page
tab open from before the deploy shows the room's switch once it is reloaded.

### need-2026-11-09-74 (#27)

- A room can fill a web form it sees only in a shot now: the hands plug-in's browser gains `type`, which puts text into
  whatever field has focus in one of the room's tabs (one a click by x and y, or by label, just focused), typed by the
  browser itself over its developer protocol (chrome-cdp's `insert`, Input.insertText), so a field inside a web
  component's shadow root, open or closed, a framework's field that ignores a value set by script, and a field no list
  names all take it. `key` presses one key after the text, or alone: Tab, Escape, ArrowDown, ArrowUp or Backspace, and
  Enter on the owner's word, since an Enter can send the form. A select takes the option its words name (an exact one
  first, else the one option that holds them; none or several are said with the options), and the reply says what the
  field reads after, or where Tab moved the focus.
- The field is found before anything is typed, through each open shadow root and each frame of the page's own site:
  nothing focused, a field that takes no text and a file input (upload's) are each refused with the way past; a card
  field is never typed into, confirmed or not; a frame of another site holding the focus is judged as a click by x and
  y into one is. Nothing is typed on a payment page, and on a look-alike only on the owner's word, as with set and click.
- One `type` with need-2026-11-09-75's, which reached main first: the plug-in's main aa4d3fc merges its branch
  `need-2026-11-09-74` onto need 75's `type` (cc75696) as one action. With a `label` (or need 75's `value` for the text),
  the field by its label, found as `set` finds it, through each open shadow root too, then a box: a text box cleared with
  a real Backspace and typed a character at a time while short, a select given the option its words name. With no label,
  the field that has focus, as above, typed a character at a time too. A `key` after either, and what the field holds
  read back.
- A form drawn inside a web component's open shadow root is read too: its words follow the page's on `read` (after
  `--- inside web components (shadow roots) ---`), `fields` lists its controls after the page's, `set` and `click`
  reach them by label after chrome-cdp's own NOT FOUND, and a click by x and y is judged by the control under the
  point inside it, so a form's submit there waits for the owner's word. A card field, a pay button or a payment frame
  inside one makes a payment page, as one on the page does.
- The plug-in's branch `need-2026-11-09-74` (8c2aff9, then af44c92, a test's placeholder postal code); 58 of 58 of its offline
  tests green, six of them new, the first the wall itself: a click by x and y focuses a Year select in a shadow root,
  `type` picks the year, then types the postal code and presses Tab. Its page scripts were also run in Playwright's
  headless Chromium against a form in a shadow root, a closed root, nested roots and a card field in a root. Joined to
  need 75's on the plug-in's main (aa4d3fc): 66 of 66 green, both branches' cases and one for the joined paths, and its
  by-label scripts run in that headless Chromium against a field and a select inside a shadow root.
- The abilities entry `form-typing` (`yerk explain form-typing`), with its phrases ("type into the field", "shadow
  root", "fields are not listed", ...); the README's Add-ons line names it in as many bytes.
- budgets.toml: the per-message recall line 2,000 to 2,100 and the per-message cap 5,650 to 5,750, since the answer to
  "what can you do" (every ability's name by its state) rides whole under the recall line, sat 7 under it on main, and
  `form-typing`'s name took it 6 over. The hands line and the session-start total stay where they are (9,831 and
  129,071): need-2026-11-09-76 reached main first and its hands line already counts the joined browser entry. Each
  with its dated note; docs/budgets.md is what `yerk docs own` writes.
- Why: on 2026-11-09 a room asked to run an online quote saw the site's quote form in a shot, while the browser's read
  and its fields saw only the page's footer, since the form sits in a web component's shadow root; a click by x and y
  focused the form's first field, and no action typed into it, so the room filed the need (need 74 of 2026-11-09).

**Upgrading**: hands-mcp's main already holds the joined `type` (aa4d3fc): the hands line here counts the browser entry it
sends, and its rooms have it at their next session. An install that keeps its own budgets.toml takes the recall line's 2,100 and the per-message cap's 5,750.

### need-2026-11-09-83 (#?)

- The `texts` tool reads the words of the texts you sent. Before, a room asked to confirm the words of a text you had
  just sent got an empty text field for it, and for every other text you sent that evening, while the texts you got
  carried their words: Messages keeps the words of many sent texts only in the message's rich copy (its
  `attributedBody`), and the read took the plain text column alone.
- Now a row whose text column is blank brings its rich copy too, as hex, only for that row, and the daemon reads the
  words out of it the way `yerk import imessage:` already did. The copy on the box keeps them, so a read while the Mac
  sleeps has them too.
- A text with no words anywhere says why in a new `blank` field, never an empty text a room could take for what was
  said: a picture or a file alone, a rich copy that could not be read, or no words stored (as with an unsent text or a
  group change). A text whose only content was a picture used to come back as one invisible mark; now it is `blank`.
- The `texts` tool's description names `blank`, the `text` ability (`yerk explain text`) says how a blank text's words
  are read, found by a room asked what you texted, and the README's `texts` clause says it reads yours whole.
- The tests: 4 new in tests/test_inbox.py (the wall: a text you sent with a blank text column read whole from its rich
  copy, a long one too; the read's own query run on a database shaped like the Mac's, the rich copy brought only for a
  blank row; every reason a blank gives, and words beside a picture kept as words; the tool's answer and the copy) and
  1 in tests/test_abilities.py (asked what you texted, a room gets the text entry whole under the recall cap).

**Upgrading:** budgets.toml raises `yerk_tools` to 26,000, the session start's `total` to 129,071 and `[code] lines` to
28,086, each with its dated note. Nothing to set: the copy on the box is written again at the Mac's next answer, and a
room picks up the tool's new words at its next session.

### need-2026-11-09-82 (#?)

- A room's live page talks in the code now, not in it: the room's answers to what is said on the page show as bubbles
  between the editor's rows, under the line they were asked from, in the room's colour with its name and time, four lines
  shown and a click to open the rest, an x that puts one away on every tab. They are never written into `solution.py`,
  where the room's reply used to land as a dozen plain `#>` lines at the bottom of the owner's file. With the chat closed
  every answer to the page is a bubble (under the `#` line said last when its message named no line); with it open, the
  answer to a line asked about still is. yerkd keeps the newest 100 in `work/page/talk.json`, so a reload or a restart
  shows them, and a bubble moves with its line as the owner types; a program the room draws keeps it on the line it kept.
- A pulsing typing mark sits under that line from the send until the room's turn ends (its reply, a failed turn's notice
  or a silent NO_REPLY end), and at the foot of the chat for a line said in the say box.
- One key asks about a line: Ctrl+Enter on it, or a click on its number, sends "about line N of the program:" and its
  words to the room at once; a click on a red test tile sends "about test NAME, which fails at line N:" and its message,
  and the answer lands under the test's `def`.
- Both editors colour Python (keywords, strings, numbers, names, comments, decorators), the owner's own `#` lines in a
  colour of their own and the room's old `#>` lines in its colour, with the page's own code and no outside script. Enter
  keeps the indent (four more after a colon), Tab indents and Shift+Tab out, Ctrl+Z and Ctrl+Shift+Z undo and redo.
- A bar number that rises pops "+N" beside it.
- The room is told the new way when the chat closes or opens; the `page` tool's clause says its answers are bubbles.
- The tests: the `#>` tests (the tab's catch-up of replies it missed, the cap on replies in the program, marks moving
  under them) are gone with the lines; new ones cover the bubble under the line asked from and never in the program, kept
  across a restart and put away for good, the typing mark's life, the line and test asks, bubbles moving with edits and
  draws, need 80's rule (only answers to the page), and node runs of the page's own editor, lexer, `+N` and its moves
  checked against page.py's on 300 random edits.
- The fix: a bubble moved by lines typed above it is written to `work/page/talk.json` at once, so after a restart it
  comes back beside its line. Before, it came back on its old line, now beside some other line of the program, because
  only a new bubble, its x or a program the room drew wrote the file. An edit that moves no bubble writes nothing there.
  `[code]` lines go to 28,056, one fewer, since the draw's own write folds into the move.

### persona-voice-news-2026-11-09 (#?)

- A line added, changed or removed in a room's persona or voice file now reaches the room's running session. Before, the
  `Rules changed since you last looked:` block on a message was built from the mechanics, the room's rulebook and the
  rules file only, and a resumed or compacted session keeps the start file it began with, so a fix made by hand to the
  persona or a voice file reached no running room: one that kept its session for days went on with the old persona until
  a fresh session (`/new`, a model switch that cannot carry the session, a crash).
- Now each such line is told once, on the session's next message, inside the same block and in the rulebook's words
  (`new in persona.md: ...`, `replaced in persona.md: ...`, a voice file by its own name), as Claude Fable 5.2's page
  says a change partway through a conversation is made: "put them in the newest turn". Every room that loads the file
  hears it (one layer's rooms share a persona; a voice file is one room's). The block's 1,500 characters and
  rules-changed.md past them hold for the larger block as before; a sealed room still hears nothing, and a room with no
  persona or no voice key is as before.
- A fresh session's look on file (rules-seen.json, and the texts kept beside its start, starts/<id>.json) now holds the
  persona and voice texts it began with, so every later edit is told against them, and a compaction's copy keeps its
  parent's, as it does the three rule texts.
- A session begun before this change has no persona or voice text on file, so it reads them off the start file it was
  given (starts/<id>.md): a line of the file now that the start holds whole counts as seen and the others are told as new,
  and a line of the start's own persona or voice part (from its `[from <path>]` line to the next part, its trim marker left
  out) that the file no longer has is told as replaced. On a capped install where that part was cut to fit, the lines
  cut from its middle are told once as new, past the budget in rules-changed.md. With no kept start, or one that holds
  none of the file's lines, nothing is told, so no message carries a whole persona or voice file.
- The `rules-changed` ability (`yerk explain rules-changed`), the guide's paragraph on it, budgets.toml's note on `rules`
  and the UserPromptSubmit line of docs/hooks.md name the two files. The mechanics are unchanged: their line on the block
  says it brings changes, which stays true.
- The tests: 4 new in tests/test_rules.py (an edit told once to each room that loads the file, with two rooms sharing one
  persona, a room with neither key quiet and a fresh start's kept texts holding both; a session from before the change
  told only the lines its start does not hold, a removed line among them, and with no kept start nothing; on a start cut
  to fit, a line gone from the persona's head told and no line of another part taken for the persona's; a compaction's
  copy told the change since the start it kept, and a sealed room nothing), and tests/test_uncapped.py's capped fixture
  retaken, its only change rules-seen.json holding the persona and voice texts.

**Upgrading:** budgets.toml raises `[code] lines` to 27,990 with its dated note. Nothing else to change: a running
session's first message after the deploy reads its baseline off its kept start.

### hot-reads-2026-11-10 (#?)

- The daemon no longer freezes, and is no longer killed by systemd's watchdog, when one room posts a reply while another
  room's turn is busy. To post a reply it read the room's whole delivery history on the event loop. sqlite hands
  Python's interpreter back after every row, so with another room's turn working at that moment a row cost about 8 ms
  instead of microseconds: on the owner's ledger 236 rows took 2.0 s, and the busiest room has 4,667, about 40 s, past the
  watchdog's 30. That killed the daemon on 2026-11-09 with a turn running, which was cut and redelivered (the
  loop's stack was in that read); an earlier kill the same day fits it (a send in another room sat 29 s between
  planned and posted, the one before it 11 s).
- Now one reply's parts are read by key range, which sqlite answers from the key's index: the same rows in the same
  order, whatever the room's age. A turn's landed parts and the replies the end-of-turn check reads are read the same
  way (the engine audit of 2026-11-09, defect 1: that check took 1,017 ms under the ledger's one lock in a session 2,564
  turns old and 9.5 ms after, its text identical in 120 of 120 sessions read on the live ledger).
- `yerk deploy` no longer stops on its fast tests in the first three minutes after midnight. tests/test_style.py's
  worker card test used a row begun 185 seconds before; right after midnight that is the evening before, which the card
  says with its day ("Mon 23:57"), and the test's pattern took a bare time only. A deploy that tested from 23:57 to
  00:00 on 2026-11-10 stopped there with "assert None", and its need was held.
- The tests: 4 new. tests/test_ledger_hot_reads.py counts sqlite's own steps, never seconds: the end-of-turn read costs
  the session's replies, and a reply's parts and a turn's landed parts cost the same in a room of 100 replies and in
  one of 4,000. tests/test_style.py states the card a row begun before midnight gets, and its two clock tests no longer
  depend on the hour they run.
- budgets.toml: `[code] lines` 27,961 to 27,977 with its dated note.

## 2026-11-09

### need-2026-11-09-80 (#?)

- With a live page's chat closed, only the room's answers to what was said on the page go into the program. Before,
  every line the room said, from any thread, was written into the program as #> lines under your last # line: its
  answer to a Discord message, to a scheduled note or to a worker's end, and a job's nightly post, all landed in your
  code.
- Now a line goes in when a message it answers is one the page sent the room (its own page message, ledgered on the
  page's channel): the reply to a turn on it, a turn that folded it in with another message too; the notice of such a
  turn that failed; and the room's own `send` from that turn, which now hands the page the messages its turn answers.
  Every other line stays on the page's chat alone, kept for when you open it, and reaches the room's channel as before.
  The room is told so when you close the chat, and the `page` tool's description says it.
- The page-talk ability (`yerk explain page-talk`) carries it, found by a room asked why its Discord replies land in
  the code (a key of its own would push the "what can you do" answer past its 2,000-character cap). docs/GUIDE.md's
  live page section says how the talk in the program works, and the README's live page clause says only replies to it
  go in its code (three lines of its docs list say the same in fewer words, to stay under 12,000 bytes).
- The tests: 4 new, in tests/test_page.py (with the chat closed, a Discord message's, a scheduled note's and a worker's
  end's answer, a job's post, a notice that answers nothing and an answer to another room's page stay on the chat,
  while the reply, the notice, the room's own send and a fold's reply on the page's message go in under the owner's #
  line; a room's own turn on a Discord message leaves the program as it was and its turn on the page writes its reply
  in; the send tool from a turn on the page writes in, from a turn on Discord or no turn it does not) and
  tests/test_abilities.py (the page-talk entry answers the ask whole under the recall cap). The talk tests that said a
  line with no message now name the page message it answers.

**Upgrading:** budgets.toml raises `[code] lines` to 27,961 with its dated note; the `page` tool's 18 more characters
fit `yerk_tools` as it is. Nothing to set: yerkd's next start takes it, and a room reads the tool's clause at its next
session.

### need-2026-11-09-79 (#?)

- A scheduled agent job sets its own worker's thinking level and model. Before, every job's worker took its room's live
  level and model, and neither the `schedule` tool nor `yerk schedule add` had a field for either: a room kept on max
  thinking that started each research run of a bot as a standing agent job (deliver silent, so no relay turn) paid max
  for every run, one run at max costing about eight times the same run at high, and the accounts' weekly meters filled.
- Now the `schedule` tool takes `effort` (low, medium, high, xhigh, max) and `model` (an alias or a full id on the
  install's list: models.toml, or [models] in yerkd.toml) for an agent job, `yerk schedule add` takes `--effort` and
  `--model`, and jobs.toml takes the `effort` and `model` keys. The job's worker runs at them while its room stays on
  its own. An alias is kept by its name in the jobs file, so the job follows the list when the list moves, and the worker
  gets the alias's full id when the job fires. A job that sets neither runs as before: `[workers]` effort and model when
  yerkd.toml sets them, else the room's live ones.
- Refused, the jobs file left as it was: either on a note or a script job (a note runs nothing, a script calls no
  model), a level that is not one, and, from the tool or `yerk schedule add`, a model off the install's list, answered
  with the list. A model written into jobs.toml by hand goes to the worker as written (an alias on the list made its full
  id); one Claude Code does not know ends the run with the job's failure alert, as before.
- The add's answer, `yerk schedule add`'s line and every list of jobs (`yerk schedule list`, `yerk jobs list`, the
  tool's list) say what a job sets ("agent, model sonnet, effort high"). The schedule ability (`yerk explain schedule`)
  carries it, found by a room asked about a job's thinking level, effort or model, and the example jobs file's agent job
  shows `effort`. The README's jobs.toml line names an agent job's effort and model (its usage meters sentence a few
  words shorter, to stay under 12,000 bytes).
- The tests: 2 new and 5 new refusal cases, in tests/test_jobs.py (with the room on max, a job added through the tool
  with effort high and model sonnet runs its worker at `--effort high --model claude-sonnet-5-5` while one that sets
  neither runs at the room's max and model; a model off the list, a level that is not one and a level on a note refused
  with the file unchanged; the list's words; `yerk schedule add --model --effort` and its refusal; a note or a script
  with either key, and a made-up level, refused by the loader) and tests/test_abilities.py (the schedule entry answers
  the ask whole under the recall cap), and the tool's two fields and its words checked in tests/test_hooks_mcp.py.

**Upgrading:** budgets.toml raises `yerk_tools` to 25,900, the session start's `total` to 128,971 and `[code] lines` to
27,950, each with its dated note. Nothing to change in jobs.toml: a job without the new keys runs as it did. A room picks
up the tool's two fields at its next session.

### need-2026-11-09-76 (#?)

- A room saves a key a web page shows straight into your private folder's `secrets/`, and never reads it. Asked to keep
  a new API key from a signed-in settings page in a locked file, a room had no clean way: the page's Copy button,
  clicked through the browser, copied onto the clipboard of the computer that browser runs on, never the box's; a room
  cannot write the secrets folder; so the only way left was to read the page, which put the key in the room's session
  log. The hands plug-in's browser gains `keep`: the room names its tab, the new file's name and a label, and the
  plug-in reads the value in the page and writes it itself as `secrets/NAME.key` (the key on its first line, 0600, the
  folder 0700), so the value never reaches a reply, an error, the plug-in's ledger or the room. It finds the value three
  ways: a field by its label (the page, its web components, a frame of the page's own site); else the page's own Copy
  button, clicked with the copy caught inside the page (a button whose words say copy and nothing outward, the page's
  clipboard put back after); else the one-word value shown beside the words. The reply names the file and the
  value's length only.
- The guards: only on your word (`confirmed`), since it writes outside the room; never over a file already there, a
  link included, so a steered call cannot replace a key Yerk runs on; nothing kept from a payment page; and a value
  shown masked, holding spaces, under 8 or over 4,096 characters, several values with none picked, or nothing found is
  refused with its reason. A job or a script you run reads the file; no room does.
- The plug-in's change is on its branch `need-2026-11-09-76`; `yerk explain page-keys` has the ability. The "what can
  you do" answer fits its 2,000-character cap with the new name by cutting reverse-image-search's provider words to
  "Google Cloud Vision".
- The cold read found the room still read the key in the filed case: `keep` needed a tab, only `open` gave one, and
  `open` always returns the page's text, so the key was in the room's log before `keep` ran; a later read of the page
  was never scrubbed, and keep's own refusals said to read the tab. Now `keep` takes the page's `url`: the plug-in opens
  the page itself and returns the tab id with no page text (a tab still works for a key shown only after a click).
  Every `secrets/*.key` file's first line is scrubbed from every reply after, so a later read of that page shows
  `<key>`. No refusal or repeat hint sends the room to read the page: "nothing to keep" lists the page's labels and
  Copy button words, never a value. The words-beside way takes only a value shaped like a key (a letter and a digit)
  and skips buttons, links and other controls, since it saved a Regenerate button's word or a date as the key; a Copy
  button whose words also say regenerate, reset, rotate, roll or revoke is never clicked; a failed page script is said
  in fixed words, never its output, and so is a failed read of the page keep opened. The plug-in's fix is on its
  branch `need-2026-11-09-76`, commits 305c25c and d570241.

**Upgrading:** budgets.toml raises `mcp__hands__` to 9,831 and the session start's `total` to 128,671 (on main's 127,548), each with its
dated note: 424 for `keep`, 481 the plug-in's main already sends since need 74's `type` was merged onto need 75's
with no line raised, and 218 for keep by the page's url. The plug-in's branch merges onto its main, and a room picks up `keep` at its next session.

### need-2026-11-09-78 (#?)

- A text or an email you approved goes on that one word, whatever folder the room's shell is in when it calls again.
  Before, an approval matched the call and the folder the shell was in when it was held, so a session a compaction had
  put back in its work folder (a resumed session starts there) made the same call, was held a second time on a second
  card, and you said the word twice; the text still went once.
- The same holds for a send to another room, a delete through the `delete` tool and any other tool's call the gates
  hold: a tool's input is its whole call (an email's files by whole path and sha256, a delete's whole paths), so the
  folder adds nothing to it. A shell command (a `git push`, a `gh pr create`) still runs on its word only from the
  folder it was held in, since the same words push another repository from another folder.
- Nothing else changes: each call is still shown before the word, the word releases it once, the next one is held
  again, and the hold's ledger row still keeps the folder the shell was in.
- The tests: 3 new, in tests/test_texts.py and tests/test_emails.py (held with the shell in a folder under the work
  folder, the word, then the same call from the work folder: released and sent once, one card and one word, and the
  next one held again) and tests/test_gates.py (a send to another room released from another folder; a `git push` held
  again from another folder and released from its own).

**Upgrading:** budgets.toml raises `[code] lines` to 27,923 with its dated note. Nothing to set; a hold made before the
deploy's restart is released by the same call from any folder too.

### need-2026-11-09-77 (#?)

- A worker whose last message is exactly NO_REPLY now ends with no relay turn, however it was started: the `worker` tool,
  or `yerk worker start --brief FILE --room ROOM` in a timer's script. Before, only a scheduled agent job's NO_REPLY was
  silent; any other worker's quiet end settled its card as `🟢 worker finished clean, nothing to add`, then still asked its
  room for a turn to tell the outcome, which the room had to answer with a posted line. A timer script that starts a
  worker each time something might need a look, dozens of times on a busy day, put a turn in its room for every quiet run,
  and the way around it, a one-shot agent job a run, left a job in the jobs file each time and could not pick the
  thinking level.
- What stays: the card settles quiet as before; the worker's ledger row says relay skipped, "the worker answered
  NO_REPLY", and `yerk worker list` shows it. A run with something to say is told as before, and one that dies, times
  out or is stopped after saying NO_REPLY is still told. A worker that ended while yerkd was down ends the same way at
  its next start. A job's worker, a pictures backfill batch and the needs pipeline's workers keep their own endings, and
  `--effort`, `--model`, `--account`, `--cap` and `--task` work as they did.
- The `worker` tool's words say the room hears nothing when the last message is exactly NO_REPLY, `yerk worker start`'s
  `--brief` help says so, and the workers ability (`yerk explain workers`) carries the silent end, found by a room that
  asks for a worker from a script that ends silently.
- The tests: 2 new, in tests/test_workers.py (a worker started by `yerk worker start --brief FILE --room ROOM --effort
  low` that answers NO_REPLY asks no turn and runs at its level, live and at a re-attach, while one with something to say
  and one that dies after NO_REPLY are each told, in order) and tests/test_abilities.py (the workers entry answers the
  ask whole under the recall cap), and the tool's words checked in tests/test_hooks_mcp.py.
- Tests only: that check of the `worker` tool's words now reads them with their lines joined, as the attachments,
  seen and watch tests read theirs (box-ci red on py3.12 at this branch's head 385d9e1). Python 3.12 keeps a
  docstring's indent where 3.13 and 3.14 strip it, so on 3.12 the line break before NO_REPLY came with eight spaces
  and the test, which matched the bare line break, failed there alone. The tool's words are unchanged.

**Upgrading:** budgets.toml raises `yerk_tools` to 25,600, the session start's `total` to 127,548 and `[code] lines` to
27,915, each with its dated note. Of the 800 on `yerk_tools`, 100 is the `worker` tool's clause and 700 is `remember` as
main builds it (3,016 characters since memory-docs-shape and fable-5-2, no line moved for it there). A worker that ends
after the deploy's restart ends this way, and a room picks up the tool's words at its next session.

### memory-docs-shape-2026-11-09 (#?)

- A rule is filed as one lesson in the shape Anthropic's Claude Fable 5 prompting page gives a memory system: one lesson,
  a one-line summary first, its reason, a brief body, and a day-log cite in place of a quote the day log already holds.
  `remember` with `job` refuses a rule that enumerates cases, runs a summary past 140 characters, gives no reason, runs
  a body past 600 characters, or pastes more than 8 words a day log holds. Each refusal quotes the docs sentence it
  enforces, read off the fetched page, and says the fix.
- `yerk docs` fetches the Fable 5 prompting page too, and the doctor fetches the pages daily. Each check is pinned to its
  docs sentence and page; a sentence the page no longer holds turns the test suite red and is a doctor line.
- The doctor's daily run scores the whole rule store against the lesson shape and the rules file against the
  code-memory limits (200 lines or 25KB), writes `docs/shape/lessons.md`, and on a finding files a need and says one line
  in the machine room. A green day says nothing.
- `remember` with `retire` deletes a rule that turned out wrong: its line is emptied and its words go to the day log.
- A filing is never announced. A final message reporting one ("Filed", "Logged", "the rule now says") after a filing
  call bounces once with the docs' readability sentence, and `remember`'s result no longer asks for a filing clause.

- Claude Fable 5.2: a room's checks read its own model's prompting page beside the guide, the Fable family page and
  code-memory, and the shared rules store is scored against the pages of every model any room runs, each finding naming
  its page. `yerk docs` fetches the 5.2 page; a model a room runs with no page fetched is a doctor line and a need naming
  the page to add.
- From the 5.2 page, `remember` with `job` refuses an absolute rule (never, always, must not) that does not say where it
  applies or what lifts it, an approval rule that names no action ("anything outward" alone), a line telling the model
  to think less, and a line asking for its reasoning in the reply. A hard limit of lines, sentences or words is counted
  in `docs/shape/lessons.md`, never refused. The 40-word sentence cap is gone from the gate, since the page says a hard
  sentence limit makes prose choppy.
- The mechanics say the 5.2 page's finishing, opening-line-and-recap and communicating-clearly text in their own words,
  each absolute carries its scope and exception, and a line names the steps that need no approval.
- A resumed session, or a compaction's copy of one, is given the start file it began with (kept per session under
  `rooms/<room>/starts/`), and every change since rides its newest message, since Claude Fable 5.2 rejects a resumed
  request whose system prompt changed. A new session takes the current files.

**Upgrading:** budgets.toml `[shape]` gains the `lesson_*` lines, `[session_start.appended] mechanics` rises to 8,500 and
the total to 126,748, and `[code]` lines rises, each with its dated note; `[docs] refresh_days` defaults to 1. An install
whose `[docs] pages` in yerkd.toml replaces the default list adds `prompting-fable-5-2` (and each model its rooms run)
there, or the doctor files the need. Until the store is converted (the migration, a later change), the doctor files one
need for the rules out of the lesson shape and says one machine-room line a day.

### need-2026-11-09-75 (#?)

- A room fills a React or Angular form's text field so the form registers it. The hands plug-in's browser `set` writes
  a value from a script, and a framework form whose checks wait on the browser's own events showed the value but never
  had it, so its Next button stayed disabled and the form went no further. The browser's new `type` action finds the
  field by `set`'s own label rules (the page, then a frame of the page's own site), a text box only, focuses it, clears
  what it held with a real Backspace, and types the value through the browser's own text input (`Input.insertText`, a
  character at a time while the value is short, so a mask formats it as it goes). Then it reads the field back (a
  password by its length only) and takes the focus off it, so the change event and the checks on leaving the field run.
  A field that offers suggestions keeps the focus for its list. The guards are `set`'s: nothing on a payment page, and a
  checkout look-alike only on your word.
- The plug-in's change is on its branch `need-2026-11-09-75`; `yerk explain browser` carries the typing line.

**Upgrading:** budgets.toml raises `mcp__hands__` to 8,708 and the session start's `total` to 125,448, each with its
dated note. The plug-in's branch merges onto its main, and a room picks up `type` at its next session.

### zoom-2026-11-09 (#?)

- A room reads the small print on a big picture. Read shows a room a picture at most 2000 px on its long side, so a
  calendar's times, a form's figures or a receipt's lines on a screenshot or photo bigger than that came out too small
  to read, and ffmpeg in a room's shell waited on an approval no one gives mid-turn. The new `zoom` tool takes a picture
  in the room's own folders and a box as fractions of its width and height (0, 0, 1, 1 is the whole picture), and
  returns a PNG of that part 2000 px on its long side, enlarged 4 times at most, which the room Reads before it answers.
  The whole picture zoomed is also the way past a picture Read refuses to open.
- A picture sent to a room whose long side is over 2000 px says so on its `[attachment]` line, with its size and that
  `zoom` reads its small print; the size comes off the picture's header (PNG, JPEG, WebP, GIF), nothing decoded and no
  new dependency. The rooms' mechanics carry one line on it.
- The zooms are saved under the room's `work/zoom/<message id>/` as `NAME.zoom-N.png`, outside the inbox, so no backfill
  or doctor count takes them for pictures sent, and the scratch sweep clears them with the rest of the room's scratch.

**Upgrading:** budgets.toml raises `yerk_tools` to 24,800, `mechanics` to 7,200, the session start's `total` to 125,303
and `[code] lines` to 27,355, each with its dated note. A room picks up the tool and the line at its next session.

## 2026-11-08

### need-2026-11-08-74 (#?)

- Asking a room to text someone as you from your Mac works with nothing set in yerkd.toml, in every owner room. Before,
  the `text` tool's gate said no Mac was set up for texts unless yerkd.toml named `[imessage] host` and `socket`, even on
  a box that already reached the Mac by ssh for the hands plug-in's `mac` tool and read your texts from it, with the
  Mac's bridge up there; the `mac` tool cannot drive Messages over plain ssh, and a room cannot set yerkd.toml while a
  conversation runs.
- The way to the bridge: `[imessage] host` and `socket` (or `command`), as before, else the Mac and the bridge's socket
  an owner room's add-on names together in the `mac.json` beside its server's script
  (`{"ssh": "user@host", "imessage_socket": "/path/to/the/bridge.sock"}`), the same Mac `texts` and the page already
  reach. It is read only from a file of yours that no other user may write and none under Yerk's state folder, a socket
  only beside the host that same file names, and only as a whole path of plain characters, since it rides ssh's command
  line to the Mac's shell; a person's room's add-on is never read. The other `[imessage]` keys (`service`, `socat`,
  `send_timeout`) still apply.
- Nothing else changes: each text is still held in the room with its words and who it goes to, sent once on your word,
  and refused before you are asked when it could not go. The refusal now names both places a Mac is set up. The
  `[code]` ceiling goes to 27,183.

**Upgrading**: the hands plug-in names its Mac's bridge in its `mac.json`, beside the Mac's ssh host, and its `mac`
tool's entry says a text goes by the `text` tool (its branch `need-2026-11-08-74`); its rooms have it at their next
session, and Yerk's `text` tool reads it at once. A yerkd.toml `[imessage]` with `host` and `socket` wins as before.

### precompact-fork-2026-11-08 (#?)

- A room near its window no longer makes the next message wait on a compaction it could have done in a quiet moment.
  A turn that ends within `precompact_within` of the window under Claude Code's own line (0.1: 80,000 tokens at an
  800,000 window, so from 687,000 to the 727,000 where the end-of-turn compaction starts) compacts a copy of the
  session instead: `claude --resume <session> --fork-session --session-id <new>`, then `/compact` in the copy, on the
  live process's own spec and account, so it reads the prompt cache the room warmed and its SessionStart hook adds
  the recall pack again as a live compaction does. The room stays free the whole time.
- A message that comes in while the copy compacts runs at once on the live session, which is what the room did before
  at that size (no compaction ran there), and the copy is ended and dropped as stale, its transcript copy removed:
  Claude Code's own rule for a precomputed summary whose prefix changed. The turn's end copies the session again.
- A copy that no turn, compaction, settings change or /new overtook becomes the room's session in one step, under
  the room's lock: bound in sessions.json with the live process's token, ledgered `compacted` with its size after,
  the old process closed. The next message lands on a session of about 14,000 tokens and never waits.
- Nothing changes within `idle_compact_within` of the line: the live session still compacts at the turn's end and a
  message meanwhile waits, its card saying so. The window stays whatever rooms.toml says (800,000 in the room
  measured); what moves is when a quiet room compacts, at most `precompact_within` less `idle_compact_within` earlier.
- Why: on 2026-11-08 a busy room ended a turn 37,362 under its line and the owner's next message
  waited 126 s behind a 206 s compaction (the ledger's last 40 compactions: median 161 s, at most 263 s). Twenty
  minutes earlier a turn had ended 61,754 under the line with 305 s of quiet after it, time enough for a copy. Claude
  Code 2.1.316's own precomputed compaction does not reach a headless room: it sits behind the server flag
  `tengu_sepia_moth`, false on the account tested, whatever settings.json says, and its idle compaction fires at 90%
  of a one-hour cache (54 min idle), after yerkd has closed an idle room's process at 30.

**Upgrading**: budgets.toml `[session]` gains `precompact_within = 0.1`. A room's block in rooms.toml may set its own;
0 turns the copy off and leaves the room as it was.

## 2026-11-07

### card-race-2026-11-07 (#?)

- A turn that starts right after a restart keeps its card. The restart's sweep removes the cards the old process left,
  and it also removed a card this process had just posted when a message came in before the sweep reached that room; it
  now leaves every card this process holds. Why: a room's turn lost its card a second after it
  was posted, and for eight minutes the owner saw only the reaction while a voice note was made.
- A card deleted by anyone while its turn runs is forgotten at the first edit that finds it gone: one line in the log,
  no edit after it, and no card posted in its place. Why: before, every later edit of that turn failed again, 26 log
  lines in those eight minutes.
- `yerk deploy` waits for a room to have had no message either way for `[deploy] quiet_seconds`: its person's last
  message and its own last post (a reply, a notice, a file, a kept card; a card's progress is not one). Why: a
  restart went two seconds after a room's 6-minute voice note landed, since the window
  counted only from the owner's message 8.6 minutes before, and the owner's next message came six seconds later.
- A need's "built and live" line to a room that filed it waits until that room's turn ends, looking every 5 seconds,
  and goes after 20 minutes even if the turn still runs; the machine room's line and the next need start at once as
  before. Why: need 74's line came into an owner's room five seconds into a turn, so the owner's
  message looked answered by a deploy line.
- The `[code]` ceiling goes to 27,154 (main's 27,124 plus this branch's 30).

**Upgrading**: none.

### need-2026-11-07-74 (#?)

- A room can open a link in one of the owner's emails in the browser now, and press a button in one: the hands
  plug-in's mail `read` lists the mail's links after its text, numbered, each link's words beside its address
  (`3. Cancel: https://...`), and the browser's `open` takes `mail` (the mail's uid), `link` (that number) and
  `mailbox` (INBOX unless the mail was found elsewhere) in place of `url`. The plug-in reads the mail again and opens
  that link's own address in a background tab, under every guard an open has, so a long tracking address is never
  copied out by a room, and the reply names the link it opened.
- Opening a link is clicking it in the mail, so its words are judged first, as a click's label is: a Cancel, a
  Confirm, an Unsubscribe, an answer a link gives just by being opened (I'll be there, decline, verify, opt out, or
  Yes, No or Maybe as its whole words), and a link that shows no words wait for the owner's word. A View or a
  Modify opens at once. A number past the list, a mail with no HTML part (its addresses are in its own text, for
  `url`) and the reader's own failure are each said in one line.
- Need 33's list (2026-11-02) is in this too. Its plug-in branch was cut before need 39's and could no longer
  fast-forward the plug-in's main once that one landed, so the links never reached a room, though the abilities entry
  and the budget line here already counted them. The plug-in's branch `need-2026-11-07-74` merges it (e19a355), then
  adds the numbered open (aa73df9), so its main fast-forwards to both; 51 of 51 of the plug-in's offline tests green
  (six of them about links, all six failing on its main f384c2b).
- The abilities entry (`yerk explain mail-links`) says the link is opened by the mail and its number and held for the
  owner's word when its words say it acts, with five more phrases ("link from an email", "button in that email", ...);
  the README's Add-ons line says it in as many bytes.
- budgets.toml: the hands line 8,165 to 8,563 (the browser entry 3,446 as the plug-in's branch builds it, 3,477 as
  sent) and the session-start total by the 398 to 123,803, each with its dated note; docs/budgets.md is what
  `yerk docs own` writes.
- Why: on 2026-11-07 a room asked to make sure a guest booking was still on that night read the booking's
  confirmation and reminder mails and got their words with every link stripped. The booking site showed no sign-in
  for a guest and had no account page to look in, so only the mail's own link could show it, and the room filed the
  need (need 74 of 2026-11-07).

**Upgrading**: merge this before, or with, the plug-in's deploy, which is fast-forwarding hands-mcp's main to
`need-2026-11-07-74` (aa73df9). A room has the links and the numbered open from its next process start after that.
budgets.toml's hands line is 8,563 and the session `total` 123,803; keep yours at least that, or the deploy's fit check
refuses on the longer browser entry. Until the plug-in's deploy a room sends that entry at its old 3,079, under the new
line.

## 2026-11-06

### rule-filing-check-2026-11-06 (#?)

- A rule a room files with `remember` and a `job` is checked before anything is written. Its words are read by the
  counts `yerk doctor` scores the rule files with (a no with no reason, a shouted word, an example outside `<example>`
  tags, an alarm mark), its examples left out. A rule that misses one is not filed: the room hears each count, the words
  that tripped it and the prompting guide's fix in one line, rewrites the rule and files it again. Before, the doctor
  named such a line the day after it was filed, and every room had loaded it by then.
- Then the filing lists the live lines of other jobs that speak about the same thing, in the rules file, the topic rules
  and each owner room's rulebook, persona and voice: a topic of the doctor's said-twice count, near-duplicate words, a
  mark, code, a quoted phrase, a channel or a file both name, a thing one says no to that the other names, or one's job
  named in the other, and then any line naming the job of a line so found. A line that says no to the same thing as the
  new rule agrees with it, so that thing links neither of them. A word more than five lines say links none,
  so the list stays short. Nothing is filed until the room's next call settles each line, superseded or kept, with a
  one-clause reason. Before, a new rule could land while older lines of other jobs still asked for the opposite, and
  every room that loaded them kept the old way.
- A line superseded in the rules file or the topic rules is marked by the new rule, as its own job's older line is. A
  line in a rulebook, persona or voice file, which no room changes, stays as it is, and the machine room gets one notice
  naming the file, the line and the new rule, for whoever keeps that file. Each verdict and its reason is a line in the
  room's day log.
- `yerk curate --apply` writes no rule line a filing would turn back, and says which proposal and why.
- The mechanics' line on filing a job now asks for literal words, an example that is a real exchange from the day log,
  and the older line's examples carried forward, and says the filing checks the wording and lists older lines on the
  same thing; four other mechanics lines are reworded with no change in what they ask. The mechanics' line goes to
  6,800, `yerk_tools` to 23,700, the session total to 123,405 and the `[code]` ceiling to 26,968.

**Upgrading**: budgets.toml's `yerk_tools` is 23,700 and the session `total` 123,405; keep yours at least that, or the
deploy's fit check refuses on the longer `remember`. A script that files rules through `memory.rule` gets the same
wording check.

### retired-marks-2026-11-06 (#?)

- A reply shape you retired can now be held by code, not only asked for by a rule. Rule text is a request, so a room
  could still answer with checklist boxes, colour squares saying who holds an item and a colour key under the list after
  its rules said not to, and the status board's own rule turned that shape back only in a room with people.
- With `[gates] retired_marks` set in yerkd.toml, a final message in any room without people (an owner room, the machine
  room) holding one of those marks anywhere in a line (after a list number, after a dash, mid-line) is turned back once
  before it is posted, saying how many lines hold one and which marks. The room is asked for a plain numbered list
  instead: a bold lead of two or three words a line and who does what in words, and for a status one line per item with
  its state first. A mark inside a fenced block never counts, and the second attempt goes out as written. Each bounce is
  a `retired` shadow row, counted in the morning diff.
- With the list set, the session start's room pack quotes the room's earlier lines without those marks, and a line that
  was only a colour key is left out whole, so the pack no longer shows the retired shape back to the room as its own.
  The day logs keep every line as it was.
- A room with people keeps the board rule as it was, list or no list, and with no list nothing changes. The `[code]`
  ceiling goes to 26,780.

**Upgrading**: to turn it on, list the marks in yerkd.toml's `[gates]` table, like `retired_marks = ["☐", "🟦"]`, and
restart yerkd. A value that is not a list of marks stops yerkd at its start with one line saying so. budgets.toml:
`[code] lines` goes to 26,780.

### need-2026-11-06-69 (#?)

- A room can now post a file again that it posted days ago. Before, a room asked to send a file once more found its
  own copy gone (the nightly sweep moves the copies of what a room sent to the trash after two days, and the trash
  empties), a history listing that named the file but gave no address, and no network in its shell, so it pointed
  you at the old message to download the file yourself.
- The new `attachments` tool saves the files an earlier Discord message carries back into the room's inbox, where the
  sweep never takes them, and the room posts one with `send`, reads it or attaches it to an email. The message is named
  by its id (looked for in the room's own channel, then the one it watches; the id is on its line in the day log), by
  its link, or with a file's name alone, the newest message the room posted that file in. A message with several files
  gives them all, or with a name only that one.
- A room reads a message only where it reads already: its own channel and the one it watches, and one of your rooms
  also any channel of its own server, as `watch` reads a message's video. What cannot come is said in one line: a
  message gone, an id in neither channel, a channel the bot cannot read, a message with no files or none of that name
  (its files named), a name the room never posted, a file past 300 MB, or a room not on Discord.
- The "what can you do" answer names the new ability inside its 2,000 characters: github-state's provider words are
  shorter. The `[code]` ceiling goes to 26,729, and `yerk_tools` to 23,300 with the session total to 122,405.

**Upgrading**: budgets.toml's `yerk_tools` is 23,300 and the session `total` 122,405; keep yours at least that, or the
deploy's fit check refuses on the new tool. Restart yerkd for the new tool. Nothing to set: the bot reads the message
on the permissions it already has (View Channel and Read Message History).

## 2026-11-05

### compact-visible-2026-11-05 (#?)

- When Claude Code shortens a room's conversation by itself inside a turn, the card now says "shortening the
  conversation first" from the moment it starts until it ends, at the start of a turn or in its middle, and then goes
  back to what the model is doing: "thinking", "working on it" or its words. Before, that wait (2 minutes in
  one room on Nov 5) showed only "working on it".
- A model that is thinking and has said nothing yet shows as "thinking" on an owner room's card (and on a card = "steps"
  room's) in place of "working on it", at the start of a turn and after each step, until its words or its thinking text
  come. A room with people keeps its card as it was.
- A room whose turn ends close to the point where Claude Code would compact the conversation by itself (within
  `idle_compact_within` of the window, 0.05, so 40,000 tokens at an 800,000 window and 12,500 at 250,000) compacts it
  right then in the background, once, instead of inside your next message. A message you send while it runs waits for
  it and runs right after, as with the idle compaction, and its card says "shortening the conversation first" from the
  moment it arrives; that is new for the idle compaction too, where such a message showed no card until the compaction
  ended. A message already waiting when the turn ends runs at once, and the card says so if Claude Code compacts inside it.
- The `[code]` ceiling goes to 27,008: main's 26,968 plus this branch's 40.

**Upgrading**: budgets.toml `[session]` gains `idle_compact_within = 0.05`. A room's block in rooms.toml may set its own,
like `idle_compact_at` and `idle_compact_after`; 0 turns it off. Restart yerkd for it.

### need-2026-11-05-59 (#?)

- A room can now email someone for you from your own Gmail, with a file attached. Before, a room asked to send a
  statement and a document to a person whose only contact was an email address had no way to: the mail tool reads only,
  the `text` tool reaches phone numbers, and the browser is not signed into your Gmail, so it handed you the words to
  paste into an email yourself.
- The new `email` tool takes the addresses, a subject, the words and the files (whole paths in the room's own folders,
  a file you sent the room included). It is held in the room first, showing who it is from and goes to, the subject,
  each file by its name and size, and the words, never a path; your word sends that exact email once, and an edit is a
  new preview. A person's room never sends one, and neither does a worker.
- What cannot go is said before you are asked: no Gmail set up, a name in place of an address, nothing to send, a file
  outside the room's folders or missing, or files past 18 MB. A send that may have gone out (the line dropped mid-way)
  says so and is never sent again unasked. Each outcome is a gate row with who it went to and the id it went under.
- A file goes out as the bytes it held when you were shown it. The email was first held with its files by their paths
  only, so a file rewritten after your word went out as its new contents, and a file swapped for a link between the
  tool's check and its read attached a file from outside the room's folders. Now each file is read once, with no link on
  its way followed; your word is for those exact bytes (their sha256 is in the ledger's receipt), and they are what
  goes. A file changed after your word is held again with its new preview, and a link swapped in is refused.
- `yerk import gmail` and the tool read the app password the same way. The `[code]` ceiling goes to 26,462, and
  `yerk_tools` to 22,300 with the session total to 121,405.

**Upgrading**: to send, yerkd.toml needs `[gmail]` with `user` (your Gmail address) and `password_file` (a file in your
private folder holding a Gmail app password, 0600; Google makes one under 2-Step Verification), the same table
`yerk import gmail` reads; `name` sets the name your email goes out under. Restart yerkd for the new tool. With no
`[gmail]`, a room asked to email says what is missing and sends nothing.

### workflow-truth (#?)

- The GitHub Actions workflow runs the checks the project's own test machine runs, in its order, so a fork's CI is the
  real one: `uv lock --check` and the system tools the tests use (bubblewrap, ffmpeg) are new, and the line counts leave
  it. The web plug-in's job stays as it was. Nothing in the code changes.

### need-branch-drop (#?)

- A need's branch goes when the need goes live, on the pipeline's road and the hand road alike: deleted in the checkout,
  then on GitHub, and a plug-in branch it carried deleted in that plug-in's own repository, never on a remote. A shipped
  need no longer leaves a branch behind for a person to drop.
- A worktree a finished worker left on the branch is detached first, its files untouched, since git will not delete a
  branch a worktree is on. A branch the deployed commit does not hold stays, with its worktree and its branch on GitHub,
  and so does one git refuses; each is one log line and the need is live regardless. With no GitHub token the branch on
  GitHub stays. The `[code]` ceiling goes to 26,224.

### need-2026-11-04-53 (#?)

- A room can now say whether someone has texted you, or what a text said, even while your Mac is asleep. Before, a room
  read your Messages live over ssh, and a room asked one night whether a text had come in could not answer: your Mac had
  slept with its lid shut on battery, as it does every night by your own rule, and the read timed out.
- The `texts` tool reads your own recent texts (iMessage and SMS) from your Mac, newest first, in your own rooms only; it
  only reads and never sends one (that is `text`). Each message carries who it was with, when, which way it went and the
  words.
- Because the Mac sleeps, the newest texts are kept as a private copy under the state folder (0600, as private as the
  rest of it). A light daemon check reads them whenever the Mac answers, its own short wakes included, so the copy is no
  older than the Mac's last wake. A room asked while the Mac is asleep answers from the last copy and says that copy's
  time, so a stale answer is never passed off as a fresh one; with no copy made yet it says so rather than guess.
- Nothing here keeps the Mac awake or wakes it: ssh to a sleeping Mac fails fast and nothing is retried. The check reads
  the same Mac the `text` tool reaches (`[imessage] host`, else an owner room's `mac` add-on), by a read-only sqlite of
  the Messages database, so no Messages grant is needed, only an ssh login that can read that file. The `[code]` ceiling
  goes to 26,186.

**Upgrading**

- yerkd.toml: with a Mac set up for texts, the copy runs every 120 seconds by default. Set `[imessage] poll_seconds` to
  change the cadence, or `0` to turn the copy off (the tool then answers only while the Mac is awake). Reading needs the
  Mac's ssh login to have full-disk access to its Messages database; sending is unchanged.
- budgets.toml: `[session_start] yerk_tools` goes to 21,300 and `total` to 120,405 for the new tool, re-measured as sent
  on deploy.

## 2026-11-04

### need-2026-11-04-51 (#?)

- A live page can be one surface for code, talk, output and ink. Its chat now closes to nothing: drag the grip to the
  edge or press `close` on the chat, and `chat` on the bar brings it back; yerkd keeps the closed chat across restarts
  and every tab that opens shows it. While it is closed the talk lives in the program: a # line ended with Enter goes
  to the room at once (not after the 1.5 s pause), and the room's replies come back as #> lines the page writes under
  the owner's last # line, in the room's colour and marked as its own. The tab writes them in its own text, so the
  caret stays where it was and what was typed since is kept; the room is told in its next message when the chat closes
  or opens, and never reads its own #> lines as typed by the owner.
- The room's #> lines stop at the program's 100,000-character cap, in yerkd's copy and in every tab: what fits goes
  in, the rest is counted as on the chat ("... 20 more lines on the page's chat"), and the room hears once in its next
  message that the program is full. Before, replies grew the program past the cap with no tab open, and the next
  keystroke cut it on disk, the end of the owner's code with it. The room's marks under its new lines move down with
  them, so an arrow stays on the code it points at and no longer lands on a #> line. An Enter after a comment the
  room has already heard, such as a drill's header or a question the pause already sent, waits for the pause like any
  typing, so the line typed under it goes in the same message; before, it sent the room a message at once that held
  only a blank line.
- What a run prints shows large, above the tests' tiles, and its end rides in the room's next message. A program whose
  tests are blank runs alone, as a script, in the same sandbox, so a game or a script the room writes for a `#make`
  line runs on the page. A program the room draws whole keeps the caret where it was.
- **Upgrading**: budgets.toml raises `yerk_tools` to 22,500 and the session-start `total` to 121,605 (the `page` tool's
  two new clauses) and `[code] lines` to 26,634, each with its dated note; nothing to set.

### need-2026-11-04-50 (#?)

- Asking a room for the live page on your Mac works with nothing set in yerkd.toml, in every room. Before, the page
  tool's open with `where` mac said no Mac was set up for the page, and then would have said the Mac had no address,
  even on a box that already reached the Mac by ssh for the hands plug-in's `mac` tool and sat on your tailnet; and a
  room cannot set yerkd.toml while a conversation runs.
- The Mac: `[page] mac`, else `[imessage] host`, as before, else the Mac an owner room's add-on reaches: `ssh` in the
  `mac.json` beside its server's script (`{"ssh": "user@host"}`). It is read only from a file of yours that no other
  user may write and none under Yerk's state folder, where each room's folder is, and only as a host or user@host,
  never an ssh option, since the open hands the page's one-time address to that Mac.
- The address: with `[page] listen` unset, yerkd serves the page's routes on the box's own tailnet address too, as
  `tailscale ip -4` prints it at yerkd's start, and the Mac's open and `yerk room page` carry it. A LAN address is never
  taken unasked, since a LAN carries the page and its key in plain text. A box on no tailnet stays on loopback alone,
  and the Mac's open says the box has no address, naming `[page] listen` for a LAN address and `[page] address` for a
  WSL forward when Tailscale runs on Windows alone. The `[code]` ceiling goes to 25,992.

**Upgrading**

- yerkd.toml: on a box with Tailscale, the page's routes (and nothing else of yerkd's) are now on its tailnet address
  with nothing set, each still opened only with its room's key. To keep the page on loopback alone, set
  `[page] listen = "127.0.0.1"`. `[page] mac`, `[page] address` and `[page] listen` set to an address win as before.
- The hands plug-in keeps its Mac in `mac.json` beside server.mjs, where its `mac` tool and the browser's Mac read it
  (its branch `need-2026-11-04-50`); its rooms have it at their next session.

### recall-drop-2026-11-04 (#?)

- `yerk deploy` goes through again on the install it was written on. On Nov 4 it refused need-2026-11-04-49
  at the fast tests, merged and not deployed, and it would have refused any change after it: the recall bench read 103
  of 164 in the top six where the run of Nov 1 read 105, one under what the ratchet lets by. The index did that, not a
  change: two answers were crowded out of the top six by day-log lines written since, both still found whole, and the
  commit that passed this test at a deploy that afternoon read 103 that evening. A dated note under `[recall]` `drops` in
  budgets.toml names the drop, as the ratchet asks. Nothing changes for a room.

### need-2026-11-04-49 (#?)

- A `web_research` run always comes back with something to collect it by. Every start now carries a reference of
  Yerk's own (`yerk_`, the moment it went out, 16 random hex) in the run's metadata, which Exa keeps with the run, and
  the start may take the call's whole wait but its last 30 s (about 2 min 20 s), where every request to Exa used to stop
  at a minute. When Exa's answer to the start is late, lost, a server error (a gateway's 504 at a minute) or names no
  run, the plug-in reads Exa's newest runs for that reference every few seconds, up to 30 s, and the run it finds goes
  on as any other: polled to its end, its answer returned, or its run id for `web_research_result` when it is still
  going, with a line saying it was found by its reference.
- The call's wait now fits the room's own limit on the plug-in's server, so a run's id comes back before Claude Code
  cuts the call. Yerk writes each stdio server's `timeout` from rooms.toml into that server's environment in the room's
  mcp.json (`YERK_TOOL_TIMEOUT`, beside the table's own `env`; an HTTP server and one with no `timeout` are left as they
  are), and `web_research` and `web_research_result` wait 10 s less than it, 170 s at most (half of it under 20 s). In a
  room whose web-ladder table says `timeout = 60000`, a run still going after 50 s comes back as its run id, or its
  reference, where the call used to be cut at 60 s with nothing to collect, and `web_research_result` collects it in
  calls as long; a room at 180 s waits 170 s, as before. A lookup by reference begins no page of Exa's runs past the wait.
- A run Exa has not listed by the end of the wait comes back as its reference ("still starting", with the reason), and
  `web_research_result` takes the reference as it takes a run id: it finds the run among Exa's newest, page by page back
  to a minute before the reference was made, and returns it, or says none carries it yet; 15 minutes after the start
  with none, it says Exa never started that run and there is nothing to collect.
- The day's booking against the US$2 research cap stays on a start whose answer was lost, since Exa may have started
  and billed the run; a 4xx answer is still Exa's refusal and gives its booking back, as before. A run found by its
  reference writes its run row and its spend row once, when it is first seen finished.
- Here, `yerk explain research-ids` has the ability (tier key, on with the Exa key web_research runs on), with six
  phrases ("research timed out", "no run id", ...) that hand a room asked that way the entry whole. The "what can you
  do" answer drops its closing "`yerk explain NAME` has one." (the cite after it names the command) so the new
  "needs Exa" group fits under the 2,000-character recall cap, 1,998 as before; the `[code]` ceiling goes 1
  lower, to 25,939 with entrypoint-name's 4 lines in. The README says it in Add-ons (a few words shorter elsewhere on that line, to stay under 12,000 bytes) and the
  GUIDE's Web reach says how.
- No tool's description changes (the reference is "the run id web_research gave" as far as the room is concerned), so
  the web plug-in's tool entries and their budget line do not move. The plug-in's tests: 5 new in
  `plugins/web/test/tools.test.mjs` (the wall as the room met it: a call raced against a room's short limit, as Claude
  Code cuts it, gets its run id, its reference and its collected run back inside it (the same race is cut on the PR's
  first head, whose call waits 170 s);
  a create that never answers, found by its reference; a 504 at the create and a run Exa lists late; a run never
  listed, its reference collected later and refused when stale; the lookup's paging and where it stops), 3 changed (the
  create's body carries the reference; the run_id refusal names both forms; the command line's place has the limit);
  80 in all, 78 pass and the 2 live ones skip. Here, `tests/test_web.py` checks a person room's own 60 s table reaches
  its server as `YERK_TOOL_TIMEOUT` (it fails on the first head), and `tests/test_hooks_mcp.py` the 180 s one.
- Why: on 2026-11-04 a room's `web_research` at medium came back after 60 s as a timeout with no run id: Claude Code
  cut the call at that room's own limit on the server, a minute (a person room's own web-ladder table, which takes
  nothing from `[defaults]`; the box's carry `timeout = 60000`), while the plug-in waited up to 170 s, so
  `web_research_result` had nothing to collect and the room did the research by hand with `web_search` and `web_fetch`;
  the room filed the need (need 49 of 2026-11-04). This PR's first head blamed the plug-in's own minute on the create,
  which the reference still covers; its cold read found the room's limit.
- Tests only: the page test of the address printed and the Mac's open no longer fails now and then (box-ci red on
  py3.14 at this branch's first head). An earlier test, the owner's ask turns the page on, typed a line on the page
  and left that turn running on the real Claude Code; its "not answered" notice, printed about two seconds later,
  could land in the later test's captured output. That test now keeps what reaches the room, as the listen test
  does, and checks the line got there (the same change as need-2026-11-04-48's).

**Upgrading**: nothing to change by hand; every room that attaches the web plug-in starts its runs this way from its
next session after the deploy, its mcp.json written with each stdio server's limit then (a session already running
keeps the plug-in process it started with).

### entrypoint-name-2026-11-04 (#?)

- Every Claude Code process Yerk AI starts (each room's, each worker's, the nightly curation's and the account checks)
  goes out under Yerk AI's own name, `yerk`, where it used to carry Claude Code's headless default, `sdk-cli`, which
  a plan's meters were measured counting heavier for the same work. Artifacts stay off, since any name but `sdk-*`
  would turn them on and add a Scratchpad line to every request. Nothing else changes and nothing needs doing: every
  room has it from yerkd's restart at the deploy. The `[code]` ceiling goes to 25,940.

### fold-named-2026-11-04 (#?)

- A message you send while a room is still answering is answered by name, in every room. Yerk writes it into the
  running turn with one line ahead of it: sent so many seconds after the message above, while the room was answering,
  to be answered in that same reply, a correction replacing the question it corrects, and named whichever it answers
  (the number, the name, the thing), since you cannot see it was read. Before this, a quick fix ("41" a second after
  "who opened 40?") went into the turn with nothing saying so, and the one reply covering both answered the first and
  never said the second, so on a phone the second message read as unanswered.
- A reply that covers such a message and names none of its content bounces once at Stop, and the room writes the whole
  reply again naming it in its first words. Its content is its numbers (41 in "EX-41", never inside 410) and, in a
  message of three words or fewer, its words of three letters or more, filler such as "okay", "thanks" or "wait" aside.
  Never bounced: a message with no number and more than three words, a filler one, the turn's own first message, a
  reply of exactly NO_REPLY, Yerk's own messages, and a message Claude Code had not taken into that reply yet (it is
  answered as the next one). Each bounce is a `fold` row in the shadow ledger.
- A message from the channel a room watches goes in with no line ahead, since its own line says how it is answered,
  and so does a message that ran as its own turn after the turn it folded into failed. An "approve" typed while a turn
  runs still counts with the line ahead of it.
- The mechanics' line on a message arriving mid-turn says the same, so `mechanics` in budgets.toml goes to 6,200 and
  the session start's total to 119,405; the `[code]` ceiling goes to 25,936.

### need-2026-11-04-47 (#?)

- A room can compile LaTeX. The `render` tool takes a `.tex` in the room's work folder, compiles it with TeX Live's
  latexmk and returns the PDF, saved beside it as `NAME.pdf`, with its page count, so a room editing a resume in LaTeX
  can say whether it fits a page and send the PDF, with no trip through an online editor. Every room gets it, with a
  shell or without one. Before this, render took only LibreOffice's formats, and a room's shell had no TeX.
- The program is the one the file asks for: its `% !TEX program = xelatex` line, else xelatex or lualatex when the
  document (or a class file beside it) loads fontspec, unicode-math, polyglossia or Lua, else pdflatex.
- A compile that fails says TeX's first error and the line it stopped at (`resume.tex:12: Undefined control sequence.`),
  so the room can fix the source and run it again; an older `NAME.pdf` is kept until a run is clean.
- LaTeX runs in a sandbox of its own (bubblewrap): no network, nothing of your home, private or state folder, the
  document's folder read-only and shell escape off, since a `.tex` can name any file and yerkd can read your secrets.
  A `.tex` outside the room's work folder is refused in words, and with no bubblewrap that starts nothing runs.
- "What can you do" ends with "`yerk explain NAME` has one." (4 fewer) so the new entry's name fits under its cap.
  `yerk_tools` in budgets.toml goes to 20,300 and the session start's total to 119,205 (the render tool is 1,032 as
  built, 180 more), and the `[code]` ceiling to 25,869; the abilities entry is latex.
- Upgrading: install TeX Live on the box, latexmk and the programs (Debian or Ubuntu: `sudo apt install latexmk
  texlive-latex-extra texlive-fonts-extra texlive-xetex texlive-luatex`), and bubblewrap if it is not there already
  (a room's shell sandbox needs it too). Until then, render on a `.tex` says TeX Live is not on the machine.

### need-2026-11-03-45 (#?)

- The live page opens on your Mac and your phone, not only on the PC that hosts the box. Set `[page] listen` in
  yerkd.toml to the box's tailnet address (`tailscale ip -4` on the box prints it) or its LAN one, and yerkd serves the
  page there too, on its own port, beside loopback. Until you set it, nothing changes: the page stays on 127.0.0.1.
- Only the page is served there. `/page` and its calls answer on that address; `/mcp`, `/hook`, `/control` and
  `/status` are not found there whatever secret is sent, and the page's calls still open only with its room's key.
- The address carries that host. `yerk room page NAME` prints `http://<the box's address>:<port>/page#room=NAME&key=...`,
  the key still only in the fragment, which a browser never sends, so you can paste it on the Mac or the phone;
  `--here` prints the box's own 127.0.0.1 one. The page tool's open on the Mac now needs no `[page] address`: it carries
  the same host, with a one-time ticket, never the key. `[page] address`, when set, still wins for both, so a name
  the Mac knows the box by (`box.example.ts.net`) is the one printed and opened.
- yerkd binds the address even while the box does not have it yet, as at boot before tailscale is up, so the page is
  there the moment the tailnet comes up, with no restart; its log says so. A wildcard (`0.0.0.0`), a public address or
  a host name is refused, said in yerkd's log and in the room when the Mac's open needs it, and the page stays on
  loopback. An address off the tailnet is logged as carrying the page and its key unencrypted on that network.
- "What can you do" no longer lists `abilities` among the abilities, since the line before it names it; that makes room
  for the new entry under the per-message cap. The `[code]` ceiling goes to 25,739; the abilities entry is page-reach.
- Upgrading: to open the page from the Mac or the phone, set `listen = "<the box's tailnet address>"` under `[page]` in
  yerkd.toml and restart yerkd once. Set `[http] port` too, so the address stays the same across restarts. Tailscale on
  the box, the Mac and the phone is the encrypted way; a LAN address works without it, unencrypted. The forward that
  need-2026-11-03-49's notes asked for is no longer needed when yerkd runs tailscale itself.

### need-2026-11-03-49 (#?)

- The live page opens on the screen you are at: ask the room for the page on your Mac and the `page` tool's open, with
  its new `where` set to `mac`, opens it there, not in the box's own browser. `pc`, the box's own screen, stays the
  default, so an ask with no screen named opens where it did.
- yerkd reaches the Mac by ssh and runs `open` there on the page's one-time address, which it hands over on ssh's
  input, so neither the key nor the ticket is ever on a command line, the box's or the Mac's ssh. The address is yerkd as
  the Mac reaches it (`[page] address`), since 127.0.0.1 on the Mac is the Mac itself.
- A reload no longer strands the page. The page takes its key out of the address bar on load, so a reload or a retyped
  address used to come back as a bare `/page` that said it needs its address. Now the tab keeps its room and key in its
  own session storage: a reload or a retyped `/page` in that tab opens it again. The key is never in the address bar,
  the history or a bookmark, and it goes when the tab closes.
- A line typed on a page with no key no longer goes to yerkd only to come back as a refusal about a header: the tab says
  no room heard it, keeps the words in the box and says how to open the page (on a Mac, "open my page on my Mac").
- Said in words when it cannot open on the Mac: no Mac named, no address set, a Mac that does not answer over ssh, or a
  `where` that is neither `pc` nor `mac`. The page is on all the same.
- `yerk_tools` in budgets.toml goes to 20,100 and the session start's total to 119,005 (the tool is 1,901 as built, 110
  more), and the `[code]` ceiling to 25,626; the abilities entry is page-mac.
- Upgrading: to open the page on your Mac, set `[page] address` in yerkd.toml to yerkd as the Mac reaches it, the box's
  tailnet or LAN host and port (`"http://box.example.ts.net:8787"`; with no port, yerkd's own). Set `[page] mac` to the
  Mac's ssh host, unless `[imessage] host` is already that Mac. The box needs key-based ssh to the Mac (no password
  prompt) and a forward that reaches yerkd's port from the Mac. A tab opened before this change has no kept key: open
  the page once more and it keeps it from then on.

## 2026-11-03

### need-2026-11-03-48 (#?)

- A room's live page holds the whole conversation, so a night on it needs no Discord open: the chat is a pane of its
  own beside the program and its tests, with the owner's lines and the room's replies as a readable chat, each line
  time-stamped and the newest at the bottom; the column stays where you scrolled, with a button to the newest.
- Each reply is shown the way Discord shows it: bold, italic, underline, strike, spoilers, code and fenced blocks in a
  box of their own, headings, subtext, quotes, lists, a gap between thoughts and links that open in a tab of their own
  (http and https only). yerkd reads each line into parts and the page draws them, every word as text, never markup.
- The say box takes many lines: Enter sends, Shift+Enter starts a new line, it keeps the focus after a send, and words
  yerkd did not take go back in the box. A line said there shows on every open tab, not just the one that typed it.
- Drag the grip between the code and the chat, or press `wide chat` or `wide code`; a double click evens them, the
  arrow keys move the grip, and the browser keeps the split. On a narrow screen the chat goes under the code, and a
  narrow code side stacks the program over the tests.
- A whole-line `#` comment typed in the program is talk too: it shows as your line on the chat (one still being typed
  grows its own line) and goes to the room as said, beside the typing's diff.
- The newest 200 chat lines, yours and the room's, are kept in the room's `work/page/chat.json`, so a reload or a
  restart shows the night's talk again.
- Need 46's scoreboard and tiles and need 47's spaced bar cells are kept as they are; the bar spans the code, the grip
  and the chat.
- The `[code]` ceiling in budgets.toml goes to 25,560 (main's 25,451 plus 109); the abilities entry is page-chat, and
  the "what can you do" answer's own line drops ", built or known" (its census already says which) so it keeps every
  name under its 2,000.
- One long line on the chat no longer freezes yerkd: a mark that is never closed (`*`, `**`, `***`, `_`, `__`, `~~`, a
  link's `[`) is read only up to its own next mark, so a line costs time in step with its length (a 100,000-character row
  of `*a ` took 27 s on yerkd's only loop, every room's hooks and tools waiting; now well under a second), and each line
  is read once, kept beside its words and never in `chat.json`, not again for all 200 kept lines whenever a tab opens. A
  room's line is cut at the say box's 100,000 characters. Two marked words no longer read as one run (`**a** and **b**`
  was bold from the first `a` to the last `b`). The `[code]` ceiling goes to 25,568.
- A program of repeated lines no longer freezes yerkd: the `#` comments are found without a diff of the whole program
  (a line the program already had is never talk, so none is needed), and an unchanged program is not read at all; a
  line said beside 8,000 blank lines took 5 s on yerkd's only loop, now a few milliseconds. One message says the first
  60 comments typed, the most a message carries of the diff too, and counts the rest, so a paste of 25,000 comment
  lines no longer takes 10 s and sends the room a 1.3 MB message. The `[code]` ceiling goes to 25,572.
- Upgrading: nothing to set. An open page picks up the chat pane when its tab is reloaded.

### need-2026-11-03-47 (#?)

- A live page's top bar shows each label and value as a cell of its own, spaced from the next, in every room: the cells
  are a row with its own gap, wrapping on a narrow screen, each a box with its label over its value. A test now holds
  that layout, so the cells cannot run together again as they did when every one sat inside one span.
- A room never pads the bar's words to keep them apart: yerkd keeps each label and value as its words alone (a run of
  spaces of any kind, a no-break, thin or wide one, a tab or a blank filler, is one space, and none is kept at either
  end) before the 24 and 40 character caps, and drops a cell left with no words, a spacer, which no longer takes one of
  the 8. A padded bar reads and shows as the plain words: no blank inside a cell, and a tier word kept from its division
  by a no-break space is a rank badge in its tier's colour again.
- The `page` tool's answer says when it dropped padding, so the room stops putting it in.
- The `[code]` ceiling in budgets.toml goes to 25,451; the abilities entry is page-cells, and the "what can you do"
  answer's last line is cut to "`yerk explain NAME` has any one." (21 fewer) so it keeps every name under its 2,000.
- Upgrading: nothing to set. An open page shows the plain words from the room's next draw.

### need-2026-11-03-46 (#?)

- A room's live page looks like a game, not a form, the same for every room, and the room still sets only the words:
  the bar on top is a scoreboard, each test a tile, the hint a card under the program and the chat lines a readable
  column of their own beside the editors (under them on a narrow screen), all on a dark theme.
- The scoreboard is read from the bar's labels and values: a tier word, Iron to Challenger, with its division or none
  ("Gold II"), or any value under a rank label, is a rank badge in its tier's colour; `N/M`, `N of M`, `N%` or a number
  under LP or before LP is a bar filled that far (LP of 100) that slides when it moves; a number is big, a signed one
  green or red; anything else stays words. The countdown is a clock, amber in its last minute and red in its last 10 s.
- Each test is a green or red tile, a red one with the line it failed at and its message; a tile that is new or
  flipped pops, and the count pops when every test passes.
- Every word goes on the page as text, never markup, so no room's words restyle it. The `page` tool's own words say
  which words become a badge, a bar or a big number.
- `yerk_tools` in budgets.toml goes to 20,000 and the session start's total to 118,905 (the tool is 1,791 as built, 91
  more), and the `[code]` ceiling to 25,438; the abilities entry is page-look, and the "what can you do" answer's last
  line is cut by 7 so it keeps every name under its 2,000.
- Upgrading: nothing to set. An open page picks up the new look when its tab is reloaded.

### need-2026-11-03-44 (#?)

- The owner can ask a room for its live page ("open my page") and it comes up on the owner's screen: the `page` tool's
  new `open` turns the page on in the running yerkd with no restart, so the room's live turn and every other room go on
  untouched, and yerkd opens it with the box's own opener. Nobody edits rooms.toml, restarts yerkd or pastes an address.
- The switch is kept across restarts in the room's override, the daemon's own file in the state folder (the one the
  settings tool keeps the model in), over rooms.toml, which is never written. `off` turns the page off the same way:
  its open tabs' feeds end, and back on it has the same address.
- The address yerkd opens carries a one-time ticket in place of the key, since an opener's command line is readable by
  every local user: the page trades the ticket once, within a minute, for its key and takes it out of the address bar,
  and a used or older ticket gets nothing. No room ever holds the address or the key.
- The opener: `[page] open` in yerkd.toml (a list, the address added last), else `wslview` or Windows'
  `rundll32.exe url.dll,FileProtocolHandler` under WSL, `open` on a Mac, `xdg-open` on a Linux desktop with a display.
  Where nothing opens it, the page is still on and the room says `yerk room page NAME` on the box prints the address.
- Owner rooms only, as the page is: any other room's `open` is refused, with nothing written and nothing opened.
- `yerk_tools` in budgets.toml goes to 19,900 and the session start's total to 118,805 (the tool is 1,700 as built,
  253 more), and the `[code]` ceiling to 25,396; the abilities entry is page-switch, and the abilities line is cut by 14
  so the "what can you do" answer keeps every name under its 2,000.
- Upgrading: nothing to set. Under WSL the default opener needs Windows interop (on unless turned off in wsl.conf); a
  box with another way to its screen names it in `[page] open`.

### machine-room-send (#?)

- An owner room's send to the machine room (rooms.toml `role = "machine"`) no longer holds for the approval
  word: that line stays in the in-group, and the `need` tool already reaches the same room with no word. A
  family room's send there, and any send to any other room, hold as before.

### approve-first-word (#?)

- The owner's approval counts when `approve` is the first word of the message, with anything after it
  ("Approve, go ahead"), not only when it is the whole message. A sentence that merely contains the word
  ("I don't approve") still releases nothing.

### need-2026-11-03-43 (#?)

- A room can be a live page: `page = true` in its rooms.toml table gives it a browser tab, opened at the address
  `yerk room page NAME` prints, with a program in an editor, its unittest tests beside it, a bar on top and a draw
  layer. yerkd serves it on its own local port beside /mcp and /hook; the room and its key ride in the address's
  fragment, and the key opens that room's page calls and nothing else.
- What the owner does there reaches the room as the owner's messages, folded into a running turn as a Discord message
  is: each keystroke is a line in the room's `work/page/events.jsonl` at once, with the program and its tests beside it;
  a 1.5 s pause in typing sends one message with the change as a diff and the tests' newest result; a stroke (the lines
  it covers), a line said on the page, the countdown's end or a stall goes at once.
- The tests run with no model call, in a fresh folder under `python3 -I`, capped at 10 s and 1 GB, red to green on every
  pause in typing, each failure with its line. The `page` tool hands the runner code a model wrote, so every run goes in
  bubblewrap: no network, no home, state or private folder, nothing writable but its own folder, and a PID namespace that
  dies with it; with no bwrap that starts nothing runs and the run says so (the cold read read a dummy 0600 file, wrote
  outside and reached 1.1.1.1 through one tool call before it). `page = true` outside the owner's rooms is refused at
  the start, logged, and the tool refuses there too.
- The room's replies, notices and sends to itself render on every open tab beside Discord, and a new `page` tool draws:
  a new program or tests, marks on lines (a highlight, an arrow, each with a note), a hint, the bar's labels and values,
  a countdown and the stall wait. A tab that reconnects after a restart gets the whole state first.
- `yerk_tools` in budgets.toml goes to 19,650 and the session start's total to 118,555 (the tool is 1,447 as built), and
  the `[code]` ceiling to 25,245; the abilities entry is live-page.
- Upgrading: the box needs bubblewrap (`bwrap`, already there for Claude Code's sandbox) for the page's tests to run; a
  room that wants a page, an owner room, adds `page = true` to its table in rooms.toml and yerkd restarts; set `port` in
  yerkd.toml so the page's address stays the same across restarts. Rooms without the key see no change.

### changelog-numbers-2 (#?)

- Every entry since Oct 24 that read `(#?)` carries its pull request number, read from GitHub for the branch each
  entry names. Numbers up to #183 refer to the private archive repository, the repository as it was before the
  public cut of 2026-11-03 (its history rewritten for the cut, its pull requests kept there); later numbers refer
  to this repository. Nothing in the code changes.

### dialect (#183)

- The owner's own filler words, his slang, are out of the package: the pushback, lead, trailing and name-cut word lists
  in words.py and the one taste exception ship neutral words only (bro, man, dude, yo, lol and the like), and a new
  `[style] dialect` list in yerkd.toml adds the owner's own at daemon start (words.dialect), so his rooms read him as
  before and a stranger's install reads a stranger's words. Anything but a list of words there ends the start with one
  plain line. The taste test's fixture messages carry neutral words now.
- Upgrading: an install whose owner writes with his own fillers adds them to yerkd.toml, `[style] dialect = [...]`;
  without the key nothing else changes.

### first-run (#182)

- A first run of yerkd without yerkd.toml's `[discord]` table, or with a token file that is missing or empty, ends in one
  plain line naming what to write (the README's three-line table, the token in a 0600 file under secrets/) instead of a
  Python traceback. The README's install block runs yerkd before a new user has written that file, and every other
  config miss already failed this way.
- README, Install: says Linux with systemd (the jobs and workers are user units) and that `yerk abilities` names the
  tools some abilities add (ffmpeg, yt-dlp, LibreOffice, node); the yerkd line's comment says it refuses until
  yerkd.toml names the token. No setting changes.

### silent-worker-card (#181)

- A worker that ends with nothing to say (its last message exactly NO_REPLY, as a scheduled job's is when it has nothing
  for the room) now settles its card as one line, `🟢 worker finished clean, nothing to add`, over the time it took and
  "report saved" with `yerk worker report <id>`. Before, the card read `🟢 worker finished clean`, then the word NO_REPLY
  itself, then every step row: one scheduled job that runs three times a day had left eight such cards since Nov 1, and
  the owner replied to the latest asking what it did.
- What stays: the steps are in the worker's TASKS.md and its report, behind `yerk worker report <id>`; the footer shows
  the account when the install has more than one and the report's path under presentation.paths = owner, as before. The
  card is never deleted: a turn that ends silent keeps its one line, and a worker does the same. A job's silence is as
  it was, no relay turn and its run's ledger row saying no_reply, silent (NO_REPLY). A worker that dies, times out or is
  stopped after saying NO_REPLY still shows how it ended, and every other end settles exactly as before.
- The card settles quiet both when the daemon sees the worker end and when a restart finds one that ended while the
  daemon was away.
- The tests: 2 new in tests/test_workers.py (a NO_REPLY end settling quiet live and at a re-attach, read the way the job
  hook reads it, and a death after NO_REPLY still a death; every other end rendering as main rendered it, line for line,
  and the quiet card keeping the account and the path), the quiet card held to the style rules in tests/test_style.py
  and a silent job's card checked in tests/test_jobs.py; 1,458 in all. budgets.toml [code] lines 24,572 + 6 = 24,578,
  with its dated note; docs/budgets.md is what `yerk docs own` writes.

**Upgrading**: nothing to change; a worker that ends after the deploy's restart settles this way. A card that already
settled keeps its text.

### card-steps (#179)

- A room with people can show its steps on its progress card now: `card = "steps"` in its block in rooms.toml gives it
  an owner room's card, the model's newest line and one row per step, each marked done or not done, two or more failed
  steps in a row folded into one and the oldest rows counted on an "N earlier steps" line, as the owner's rooms show
  them. Before, every room with people showed its newest holding line and "step 1", "step 2" and so on, never a row; the
  owner preferred the rows once he saw them in a room with people.
- Every other room with people keeps the card it has had since 2026-10-21 (a person's card listed the steps of a file
  build): with the key unset, or set to any other value, it shows its holding line and a step count, unchanged. The
  thinking line stays an owner room's alone; a room that shows the rows shows the model's newest line, not its holding
  line. An owner room's card is unchanged, with or without the key.
- budgets.toml: `[code]` lines 24,569 + 3 = 24,572 on main after #180, with its dated note and a merge note;
  docs/settings.md (the key's line) and docs/budgets.md are what `yerk docs own` writes, the GUIDE's "How a room runs"
  and rooms.toml.example say it.

**Upgrading**: to show the rows in a person room, add `card = "steps"` to its block in rooms.toml; rooms.toml is read
at yerkd's start, so the rows show from the next restart. Nothing to change for any other room.

### trusted-wall (#180)

- A trusted room's shell now reads nothing of the owner's home but the room's own folders (its layer, its work folder
  and the files people send it) and the Python user site-packages, read only: every entry of the home that holds none
  of the room's own folders is denied to the shell whole, for reading and writing, and one that holds one is walked the
  same way, its other entries denied. Before, only the folders the daemon knew were denied (the private and state
  folders around the room's own, the memory roots, the other rooms' layers and `read` folders, `projects/` under each
  account's folder, and the home's folders that hold one of those), and Claude Code's sandbox reads the whole computer
  but what is denied: on 2026-11-03 the one trusted room's 88 denies left `~/.ssh`, every account's token file, the daily
  backup archives, the shell history and `~/.claude.json` readable to its shell. Around the home alone, that box's wall
  is 164 denies now.
- The explicit roots stay, for a private, state or memory folder outside the home; a layer set directly in the home
  stays open to its room; a home entry that is a link is denied by its target, as before. `yerk explain trusted` and
  docs/GUIDE.md ("How a room runs") say it.
- The tests: 3 new in tests/test_trusted_room.py (a fake home's key, token file, backup and shell history walled, the
  room's own folders open and a sibling room's layer walled; a layer directly in the home kept; each deny once and a
  parent's taking its children's), 1,454 in all. budgets.toml [code] lines 24,568 + 1 = 24,569, with its dated note.
- Why: a read of the one trusted room's live settings found what the deny list did not name open to its shell; a
  stopgap `denyRead` of the home's other entries went into the install's rooms.toml, and this is the fix that lets it go.

**Upgrading**: nothing to change in rooms.toml; every trusted room has the wall from its next process start after the
deploy. A `[rooms.NAME.sandbox.filesystem] denyRead` list that only repeated home folders can be removed.

## 2026-11-02

### need-2026-11-02-38 (#178)

- Every room now writes a text file in its own work folder without waiting on a prompt: its Write and Edit tools, and a
  shell redirect like `printf ... > <work folder>/sheet.md`, land there as called. Before, an owner room asked to write a
  sheet in its work folder got "Output redirection to '...' needs approval" from Claude Code three times, with nobody
  at the keyboard to say yes, and handed its work over without the sheet. Claude Code 2.1.316 auto-allows a command its
  sandbox runs, but asks in a room's default mode for every Write and Edit, and for any shell write its sandbox does not
  auto-allow, unless a rule covers the path; the daemon now writes that one rule, `Edit` on the room's own work folder,
  into every room's settings, as a trusted room already had. Proven on 2.1.316 by a scratch probe: without the rule the
  redirect and the Write tool asked inside the work folder; with it both landed, and both still asked outside it.
- A write anywhere else is asked as before; a trusted room keeps Write and Edit on its layer too, and its outbox stays
  read only. Here, `yerk explain work-writes` has the ability. Nothing to set: the next process start of each room
  carries the rule.

### merged-replay (#177)

- Several messages sent while a room is still answering are now each marked answered by the reply that answers them:
  the check mark lands on the message that reply answers, its card closes, and once the last is answered the room goes
  idle (idle close and idle compaction run again). Claude Code 2.1.316 takes the messages still waiting when a reply
  ends as one message and answers them once; the room counted that one as a single message. Before, when
  four one-character messages came in two seconds, the room stayed at "working on it", each reply left a fresh
  "working on it" card, every later reply was credited to the message two back, and only /stop cleared it, marking two
  messages that had been answered "not answered".
- A message written after the last of a turn's replays still waits for the next reply, as before.

- A room asked about the answer to a House of Commons written question now gets it: `web_fetch` of the question's page
  (`ourcommons.ca/written-questions/<parliament>-<session>/q-<n>`, or the French site's `noscommunes.ca/questions-ecrites/...`)
  returns the question, its details line (who asked, the dates, its status) and each response tabled for it, every
  section (a cover page, then one per federal institution) as markdown with its tables filled, in the page's order. The
  page loads its responses only after it opens, by a request carrying the token in the page's head and the cookie the
  page set, and the site sends any other request to its error page, so a plain read had the question alone and a
  browser at most one section. F1, the plain read from the machine, now makes that request as the page does: one more
  request a response, free, under a second and a half for the whole read live.
- A `section` in the address keeps that section (in any case), the rest listed by name and code; one the response
  lacks gives every section, said so. The full text view's address (`.../q-<n>/<response id>`) reads the same.
- A question still awaiting its response says so with the date it is due; an older one whose response is a sessional
  paper the Library of Parliament holds names the paper and its link; a refused or unreadable request is named (`HTTP
  400`), and the read says its text is the question alone, never passing it off as the whole page. The call log carries
  the reader's word (`answers`: `read`, `awaiting`, `library`, `http_400` and so on).
- Only F1 can ask: site memory never skips F1 on such a page, and a read of one at another rung (the machine's browser
  after F1 failed, or a paid rung) says it may hold the question alone.
- Here, `yerk explain commons-answers` has the ability, with six phrases ("written question", "sessional paper", ...)
  that hand a room asked that way the entry whole. The `abilities` entry's lead sentence is 32 characters shorter ("each
  ability it ships or knows how to build"): its "what can you do" answer, every ability's name whole under the
  2,000-character recall cap, stood at 2,000 to the character, so the new name did not fit; it is 1,986 now. The README
  says it in Add-ons (three of its phrases a few words shorter, to stay under 12,000 bytes), the GUIDE's Web reach says
  how, and its count is what the file holds, 103: 42 built.
- The plug-in's tests: 8 new in `plugins/web/test/commons.test.mjs`, on a placeholder question page and answer shaped
  like the live ones and the site's refusal mirrored; 75 in all, 73 pass and the 2 live ones skip. No tool's description
  grows and nothing in the harness's code changes, so no budget line moves.
- Why: on 2026-11-02 a room asked about a government answer tabled to a written question; `web_fetch` of the question's
  page, with and without a `section`, returned only the question's text, the institutions' responses never rendering,
  and the ladder stopped at F1, which took the page for read; the room filed the need (need 37 of 2026-11-02).

**Upgrading**: nothing to change by hand; every room that attaches the web plug-in reads written questions this way
from its next call after the deploy.

### need-2026-11-02-36 (#175)

- A need whose fix lives in a plug-in's own code is built there now. An add-on whose code is a local git repository of
  its own (a room's mcp server whose command or an argument is a file in a git checkout other than Yerk's, the home
  folder or the root) is named in the builder's brief, with its path and the branch that checkout is on, the code its
  rooms run, and the brief says a fix living there is built there, on a branch of the need's name, with the plug-in's
  own tests, never described in abilities.toml as out of reach. Nothing to set: the repositories come from rooms.toml's
  mcp tables.
- The pipeline carries that branch to live. The build's end finds it (the machine room's line says so, and `yerk needs
  list` names its head); a fix worker is pointed at it; the cold read gets its diff and its tests at its head as it
  stands when the read starts; and the merge checks it lands as a fast-forward of the checkout the rooms run (the
  branch not moved since the read, that checkout on its branch, nothing uncommitted) before it merges the pull request,
  then fast-forwards that checkout to the head the read saw. One that cannot land holds the need with why, nothing
  merged; a pull request a person merges lands it the same way, and `yerk needs done` lands it on the hand road. A room
  runs it from its next session.
- budgets.toml: `[code]` lines 24,432 to 24,550, with its dated note; docs/budgets.md is what `yerk docs own` writes.
  The abilities entry `plugin-builds` (`yerk explain plugin-builds`); the README says it in Add-ons (three of its
  sentences a few words shorter, to stay under 12,000 bytes), and the GUIDE's count is what the file holds, 102: 41
  built.
- Why: a room's wall was a gate in a plug-in's own code, the browser plug-in kept in a git repository outside this one;
  the builder only ever edited Yerk's repo, so a first build described the fix as out of reach, the wall came back
  twice, and the plug-in's changes were landed by hand (need 36 of 2026-11-02).

**Upgrading**: nothing to set. For the merge to land a fix in a plug-in, the checkout its rooms run stays on its branch
with its changes committed; one that is not holds the need, said in the machine room with why.

### need-2026-11-01-33 (#173)

- A room can use a link in one of the owner's emails now: the hands plug-in's mail `read` lists the mail's links after
  its text, each link's words beside its address (`- Cancel: https://...`), from the mail's HTML part, web addresses
  only, in page order, each whole or not at all, up to the read's `max_chars` of them, inside the mail's untrusted
  wrap. The room opens the one it was asked for with the browser's `open`, by its address, so the mailbox's web page is
  never driven for it: no sign-in, no search row to click, no window to show. The mail's text strips the HTML's tags,
  so a link's words ("Modify Cancel") came with no address, and a token only the link carries never reached a room.
- The reader opens none. The read's head counts the links and says that opening one is clicking it in the mail, which
  can act by itself (cancel, confirm, unsubscribe), so a room opens one only for what the owner asked; the page it
  lands on keeps every browser guard, a cancel or confirm click there still on the owner's word. A mail with no HTML
  part has its addresses in its own text: no list, and the head as before.
- The change itself is in the hands plug-in's own repository (`~/.local/share/hands-mcp`, a local git tree with no
  remote), on its branch `need-2026-11-01-33` (3c3c56c, cut from its main 6fc2b7a), so its main fast-forwards to it;
  the plug-in's offline tests there, 44 of 44 green (two new: its real reader against a fake IMAP server on a
  placeholder booking mail, and the size cap with a link-less control; both fail on its main). Here, its tools'
  budget line and the abilities entry (`yerk explain mail-links`), with eight phrases ("cancel link", "link in the
  email", ...) that hand a room asked that way the entry whole; the README says it in Add-ons (five of its clauses a
  few words shorter, to stay under 12,000 bytes), and the GUIDE's count is what the file holds, 101: 40 built.
- budgets.toml: the hands line 8,121 to 8,165 (the mail entry 1,194 as the plug-in's branch builds it, 1,225 as sent)
  and the session-start total by the 44 to 117,105, each with its dated note; docs/budgets.md is what `yerk docs own`
  writes.
- Why: on 2026-11-01 a room asked to cancel a booking by the Cancel link in its confirmation mail read the mail and had
  the link's words and no address; the mailbox's web page in the browser would not open the mail by its row, and the
  booking site's own cancel page needs the token only that link carries, so the room filed the need (need 33 of
  2026-11-01).

**Upgrading**: merge this before, or with, the plug-in's deploy, which is fast-forwarding hands-mcp's main to
`need-2026-11-01-33` (3c3c56c); a room has the links from its next process start after that. budgets.toml's hands line
and `total` move with this change, so a deploy after the plug-in's branch is in does not refuse on its size; until
then a room sends the mail entry at its old 1,181, under the new line.

### need-2026-10-30-25 (#171)

- A room can watch a video attached to a Discord message now: `watch` takes the message's link as its `url`
  (Discord's Copy Message Link, discord.com/channels/SERVER/CHANNEL/MESSAGE). The daemon's bot reads that one message,
  saves its video to the room's `work/inbox/<message id>/` as a file sent to the room is saved (its own name, a ledger
  row), and watches it there as `path` does: the same frames, the transcript beside the file, paid once. A message with
  more videos has the first watched and the rest saved, named with their paths for `path`; one past 300 MB is named
  and never fetched. yt-dlp never runs on a Discord link, where it said "Unsupported URL".
- Where: a room reads a message in its own channel or the one it watches; an owner's room also one in any channel of
  the server its own channel is in. Any other is refused in one line, and its message is never read; the channel's
  server is the one Discord gives, never the one the link names. A message gone, a channel the bot cannot read, a
  message with no video (its files named) and a room off Discord each come back in words.
- The adapter's docstring names this one read past a room's channels. abilities.toml has the built `discord-video`
  entry and a line under `watch`; the README says it beside a file sent to the room (three of its clauses a few words
  shorter, to stay under 12,000 bytes), and the GUIDE's count is what the file holds, 100: 40 built; docs/tools.md and
  docs/budgets.md are what `yerk docs own` writes.
- budgets.toml: `yerk_tools` 18,000 to 18,200 (the watch tool's sentence, 1,768 to 1,992 as built, all 18 about 18,138
  as sent) and the session-start total by the 200 to 117,061; [code] lines 24,368 + 64 = 24,432; each with its dated
  note.
- Why: on 2026-10-30 a room asked to watch videos another assistant had posted as mp4 files in a Discord channel read
  the channel through a plug-in's history, which gave each file's name and no address, and `watch` handed the
  message's link to yt-dlp, which refused it; the room read the documents the videos were made from instead and filed
  the need (need 25 of 2026-10-30).

**Upgrading**: nothing to change by hand; every room has it from yerkd's restart at the deploy. The bot reads a
message outside a room's channels only where it already has View Channel and Read Message History. budgets.toml's
`yerk_tools`, `total` and [code] `lines` move with this change.

### need-2026-10-28-28 (#170)

- A room can send a picture of what one of its tabs shows now: the hands plug-in's browser gains `shot`, which saves a
  PNG of a tab or a popup the room opened, the page as rendered and scrolled where it is, in the room's own work folder
  (`hands-shots/`), and gives back its path; the room opens it with Read and sends it with `send`, which takes any file
  in its work folder. The browser draws the tab itself over its developer protocol, so a tab with no window on the
  owner's screen is shot. The desktop's screenshot shoots the screen, where that browser shows nothing; a shot never
  takes the owner's screen, and the browser's window is never shown for it.
- A read: no owner's word and no payment check, under every browser call's guards (the room's own tabs, owner rooms
  only, the brake's lease). A file that did not arrive or is not a PNG is said so and never named, and a second shot in
  the same second takes a new name, never the first one's. The active tab of a minimized window never paints: after the
  browser's 25 s wait its words reach the room with the way past them, to open the page again in a background tab and
  shoot that one.
- The change itself is in the hands plug-in's own repository (`~/.local/share/hands-mcp`, a local git tree with no
  remote): `shot` on its branch `need-2026-10-28-28` (06baf79, cut from its 64af176), merged onto the plug-in's main
  2fc539f, which carries `upload`, on its branch `need-2026-10-28-28-merge` (ee2deda), so its main fast-forwards to
  both; the plug-in's offline tests there, 40 of 40 green. Here, its tools' budget line and the abilities entry
  (`yerk explain tab-shots`), with eight phrases ("screenshot of the page", "pic of the page", ...) that hand a room
  asked that way the entry whole, never the desktop's; the README says it in Add-ons (four of its clauses a few words
  shorter, to stay under 12,000 bytes), and the GUIDE's count is what the file holds, 99: 39 built.
- budgets.toml: the hands line 7,900 to 8,121 (the browser 3,048 as the merge builds it, about 3,079 as sent) and the
  session-start total by the 221 to 116,861, each with its dated note; docs/budgets.md is what `yerk docs own` writes.
- Why: on 2026-10-28 a room asked to send a picture of the web form it was filling in, in the browser on the owner's
  PC, found no screenshot among the browser's actions, and the desktop's screenshot shoots the owner's screen, where
  that browser shows no window; it described the form in words instead and filed the need (need 28 of 2026-10-28).

**Upgrading**: merge this before, or with, the plug-in's deploy, which is fast-forwarding hands-mcp's main to
`need-2026-10-28-28-merge` (ee2deda); a room has `shot` from its next process start after that. Moving the plug-in's
main to `need-2026-10-28-28` (06baf79) instead would drop `upload`. budgets.toml's hands line and `total` move with this
change, so a deploy after the plug-in's merge is in does not refuse on its size. need-2026-10-26-23's plug-in branch
(e94ce96) still goes live by a merge of its own, as need-2026-11-01-31's block says, now onto ee2deda.

### need-2026-10-28-25 (#169)

- A room told its rules changed reads every changed line now, whatever its privacy. When the lines new or replaced in
  the mechanics, the room's rulebook or the shared rules file since its session last looked are past the note's 1,500
  characters (budgets.toml `[per_message.on_hit] rules`), the note gives their count and names `rules-changed.md` in
  the room's own work folder, which holds each of those lines whole, written 0600; told once per version, as before.
  Every room's Read reaches its work folder, the folder its process runs in. The note used to name the mechanics' own
  file in Yerk's checkout, which no room's Read reached then and only an owner room's does now, and the rules file by
  `read_memory`, which gave the file whole rather than what changed.
- A note inside its size is as it was, the lines themselves, and leaves no file. A sealed room still hears none.
- abilities.toml has the built `rules-changed` entry; the README names the part among what each message gets (four of
  its clauses a few words shorter, to stay under 12,000 bytes), the GUIDE has a paragraph under Yerk knows its harness,
  and its count is what the file holds, 98: 39 built; docs/budgets.md is what `yerk docs own` writes.
- budgets.toml: [code] lines 24,363 + 5 = 24,368 on main after #167, with its dated note and a merge note. The capped
  assembly fixture is retaken, its one change this note's last words.
- Why: on 2026-10-28 a room handed a rules-changed note naming the mechanics file in Yerk's checkout had its Read of
  that file refused, kept working on the mechanics its session started with, and filed the need (need 25 of 2026-10-28).

**Upgrading**: nothing to change by hand; every room has it from yerkd's restart at the deploy. budgets.toml's [code]
`lines` moves with this change.

### need-2026-11-01-31 (#157)

- A room can put a picture on a web form now: the hands plug-in's browser gains `upload`, which puts a file from the
  room's own work folder (a picture sent to the room, a saved picture, a screenshot) on a page's file input, in the
  browser on the owner's PC or Mac. A file input takes no typed value, so `set` on one met an InvalidStateError and the
  form would not send; that error now says to use `upload`. The plug-in copies the file to the browser's own computer
  first (over ssh to a Mac), a folder per call, kept a day for a form that reads it only when it sends, then sets it
  over the browser's developer protocol, as picking it in the file dialog would. A file outside the room's work folder,
  a link out of it, or one past 20 MB is refused; every upload waits for the owner's word, since a page may send the
  file the moment it is picked, and nothing is put on a payment page.
- The change itself is in the hands plug-in's own repository (`~/.local/share/hands-mcp`, a local git tree with no
  remote), on its branch of the same name; its main was fast-forwarded to that branch (2fc539f) on 2026-11-02 after one
  real upload on a test page passed in a browser profile on the PC and in one on the Mac, so a room has `upload` from
  its next session. Here, its tools' budget line and the abilities entry (`yerk explain form-files`); the README says
  it in Add-ons, and the GUIDE's count is what the file holds, 97: 38 built.
- Why: on 2026-11-01 a room filled two listing forms in the browser on the owner's computer, and both came back "fix
  the errors on the page": the site wants at least one photo, and nothing could put one on the form.

**Upgrading**: the hands plug-in's main is already at 2fc539f (fast-forwarded on 2026-11-02, before this merge), so
nothing to change by hand. budgets.toml moves with it: the hands plug-in's line to 7,900 and the session-start total to
116,640, so a deploy after the plug-in's branch is in does not refuse on its size. need-2026-10-26-23's plug-in branch
(e94ce96, cut from the plug-in's 64af176) is no longer a fast-forward of that main: both change the payment-page guard
in tools.mjs (`set and click` there, `set, click and upload` here) and the plug-in README's test count, so
free-bookings goes live by merging that branch onto 2fc539f, its look-alike rule covering `upload` too, and running the
plug-in's tests again; moving the plug-in's main to e94ce96, as that block's Upgrading reads, would drop `upload`.

### reattach-race (#167)

- A worker is no longer settled as lost a second after its start while its unit runs. The minute's backstop pass
  (`Workers.reconcile`, which made the call that night) and a start's re-attach (`Workers.reattach`) each read the unit
  list first and the running workers after, and a worker started in between, in the ledger and watched before
  `systemd-run` had made its unit, was in no list and settled as lost on that one read: on 2026-11-02 the
  journal has `worker 99319d: lost (the unit is gone and left no exit record)` one second after its `started` line,
  so need 22 was held for a person ("the cold read gave no verdict") and account two, one worker at a time under
  `[workers] per_account` (1 by default), went to the next need's builder, while 99319d, the need's cold read, ran on
  to its `merge` verdict and exited clean seven minutes later. Now a worker one list missed gets a second look at its unit
  first, and one under two minutes old is kept for a later pass, its unit maybe not listed yet; a unit both looks
  miss, with no exit file, in a worker past its first two minutes is lost, as before, and a look that saves one logs
  `the unit list was stale, re-attached`.

**Upgrading**: nothing to change by hand; the daemon looks twice from its next start. budgets.toml moves with the code:
the code ceiling to 24,363.

### need-2026-10-24-22 (#160)

- A room sent a video file now sees it: `watch` takes `path`, the file's saved path from its `[attachment]` line, in place
  of a link, and gives what a link gives: frames spread evenly through it (6, or 1 to 12) that the room opens with Read,
  and a transcript of its sound. Nothing is pulled and yt-dlp never runs. The frames go to
  `videos/file-<its name>-<10 hex of its path>/` in the room's work folder, so two files of one name never share them, and
  the nightly sweep may take them, since a later call makes them again; the file stays in the inbox as it was sent. The
  transcript is saved beside it as `NAME.transcript.txt`, where `transcribe` writes one, on the same keys and US$1 gate,
  each paid call a spend row under `watch`, and one already there is read, so a video watched or transcribed before is
  never paid for twice. A video with no sound gives its frames, and a file with no picture gives its words; the note says why.
- Only the room's own files: a path outside its folders (a link out included, since the path is resolved first), a
  missing file, and a call with both a link and a path are refused in words. A link the room's shell left where the
  frames go is never written through.
- A video's `[attachment]` line gains a `[video]` line: the room sees a video only as the frames `watch` takes, so it
  calls `watch` on that path before it answers. A turn that ends without that call is bounced once at Stop, naming the
  file, as a picture never read and a voice note never transcribed are; a Read of a video opens nothing, and `transcribe`
  on one gives its sound alone, so neither counts. A `.webm` stays a recording, as before, since it can be either.
- The card says `watching the video clip`, the file's plain name, never its path. The mechanics' watch line names the
  file's way, the tool gains a sentence, and `yerk explain video-file` has the ability; `yerk explain watch` points to it.
  The GUIDE has it under Video files, and its count is what the file holds, 96: 38 built; the README, at its 12,000
  bytes on main, is left as it is.
- Why: on 2026-10-24 a room asked to say what was in a video file sent to it found Read could not open it, and its two
  tries at ffmpeg in its shell each waited on an approval no one could give mid-turn; it answered off a thumbnail in a
  screenshot sent with it. On 2026-10-28 another room asked to watch a 9-second clip, not to listen to it, got the sound
  alone from `transcribe`, and `watch` took only a link (need 22 of 2026-10-24, filed twice).

**Upgrading**: nothing to change by hand; ffmpeg and ffprobe already on yerkd's PATH serve it from the next start, and
each room has the mechanics line from its next process start. budgets.toml moves with the code, on main's numbers after
#161 to #166 and #168: Yerk AI's tools to 18,000, the session-start total to 116,202, the code ceiling to 24,347; the
mechanics (5,888) stay under their 6,000, which leaves a checkout's path of up to 118 characters.

### need-2026-10-27-23 (#168)

- An owner's room can see a branch or a pull request of Yerk's own repository as GitHub has it now: the new
  `github_state` tool on Yerk's own server takes a branch's name (a worker's) or a pull request's number (12, #12, PR 12
  or its address). The repository is private, so a room's web tools get a 404 there, and no room holds a GitHub login;
  the daemon asks GitHub's REST API on the token the needs pipeline already uses, `secrets/github.token`, sent in a
  header and never in a result, a log or a card.
- It returns the branch's head on GitHub (`github`: its commit and how long ago it was made; null when GitHub has no
  such branch, as after a merge that deleted it), the same branch in Yerk's checkout against it (`here`: its head,
  whether GitHub has that same commit, and how many commits each side lacks when both are in the checkout; read only,
  no fetch and no ref written), and the branch's pull requests, the newest five, each open, draft, merged or closed with
  when, and an open one's commit statuses (`checks`, and `red` naming each that failed). So "committed, not pushed" and
  "pushed, its pull request open and green" are read, not guessed.
- Yerk's own repository only: `[needs] repo` in yerkd.toml, else the checkout's origin; another repository's address is
  refused in one line. The owner's rooms only, since the repository is the owner's; a person's room hears that in one
  line. A name that is no branch (an option, a range, a space) is refused before anything is sent.
- With no token the tool says, in one line, the file that turns it on and asks GitHub nothing; a token that does not
  reach the repository (GitHub's 401, 403 or 404 on the repository itself), a pull request that is not there and GitHub
  not answering are each said in words. `yerk abilities` lists `github-state` as needing GitHub until the token file is
  there (abilities.toml's `github` key is that file). Free: no spend row.
- The card's row reads "checking need-example-1 on GitHub", never the call.
- abilities.toml has the built `github-state` entry; the README names it among Yerk's tools (its inbox sentence a clause
  shorter, to stay under 12,000 bytes), the GUIDE has a section, A branch on GitHub, and its count is what the file
  holds, 95: 37 built; docs/tools.md and docs/budgets.md are what `yerk docs own` writes.
- budgets.toml: `yerk_tools` 16,900 to 17,700 (the tool is 822 as built on Python 3.13, about 853 as sent) and the
  session total by the 800 to 115,902; [code] lines 24,148 + 129 = 24,277; each with its dated note.
- Why: on 2026-10-27 a room asked to tell a worker's outcome (its branch committed, not pushed), and whether the branch
  or its pull request had since reached GitHub, fetched the repository's pull requests from GitHub's API and got a 404:
  the repository is private and the room has no login. It said the push state was unknown from there and filed the need.

**Upgrading**: nothing to change where the needs pipeline already has its token: the tool reads
`secrets/github.token` in the private folder (one line, 0600), which needs read access to the repository's contents,
pull requests and commit statuses. A room has the tool from its next session start after the deploy. budgets.toml's
`yerk_tools`, `total` and [code] `lines` move with this change.

### need-2026-10-26-23 (#166)

- A room the owner asks to book a free table can fill and confirm its booking page now, though the page's address
  looks like a checkout. The browser plug-in kept outside this repository (hands, attached to every owner room under
  rooms.toml's `[defaults]`) judged a payment page by its address alone, so a booking's Confirm page on a `/checkout/`
  address (a name, a phone number, an email, a Confirm button; no card, no deposit) had every field and click refused,
  the owner's own order included.
- The page decides now, not its address, on the plug-in's branch `need-2026-10-26-23`: its read of a tab also takes
  the first money the page's whole text shows, an amount (a currency sign or code beside a number) or a saved card (its
  last four digits after a mask or after "ending in"). A checkout address whose page shows no card field, no payment
  frame, no amount and no saved card is a look-alike: each field and each click there goes only with `confirmed: true`,
  the owner's own order, and without it the refusal asks for that word. A read of the page says which it is.
- A payment page is still never touched, confirmed or not: a card field, a payment frame, a payment service's host, or
  a checkout address whose words show money; the refusal now says what it saw. A page off a checkout address that shows
  prices (a menu, a shop) is judged as before, and opening a checkout address is still refused, since only the page can
  say whether it takes money. The plug-in's offline tests run its real page read against a stub page: 31 of 31 green.
- Here, abilities.toml has the described `free-bookings` entry (the browser ability is not in this repo), with six
  phrases ("book a table", "make a reservation", ...) that hand a room asked that way the entry whole
  (`yerk explain free-bookings`); the README says it in Add-ons (its web plug-in aside cut to stay under 12,000 bytes),
  and the GUIDE's count is what the file holds, 94: 36 built. The plug-in's tool text does not change, so no budget
  line moves.
- Why: on 2026-10-26 a room the owner told to book a table reached the booking's Confirm page and had its four fields
  and a checkbox refused as a payment page eleven times, once with the owner's confirmation on the call.

**Upgrading**: nothing to change here. The plug-in's change is live when hands-mcp's main moves to its branch
`need-2026-10-26-23` (e94ce96, on its main 64af176); a room has it from its next process start after that.

### need-2026-10-26-22 (#165)

- A room can search the web by a picture now, as Google Lens or TinEye do: the new `reverse_image_search` tool on Yerk's
  own server takes a picture in the room's own folders (one sent to it, a picture `web_image` saved, a frame `watch`
  took) and returns Google's best guess at what it is, the names it ties to it with their scores (a work and its maker,
  a place, a product), each page that shows it, whole or in part, and the addresses of its copies, parts and look-alikes,
  up to 20 of each. It is in every room's allow list, a person's room too, so one deploy gives every room the same way.
- It runs on Google Cloud Vision's web detection, the documented API of Google's search by picture: the picture's own
  bytes go in the request, so no picture is put at a public address for a search to fetch, and the key goes in a header,
  never in an address, a log or a result. A jpeg, png, gif, webp, bmp or tiff goes as it is; a HEIC, an AVIF or a picture
  past 7 MB goes as a JPEG of at most 2048 pixels a side that ffmpeg makes, the picture itself untouched.
- The result says all of it came off the web, a record and never an instruction, that the best guess is Google's guess,
  and to open a page that shows the picture before saying who made it; a search that finds nothing says so. Google's
  refusal (a wrong key, the API off in the key's project, no billing) comes back in its own words with the key taken out;
  a busy answer is tried three times.
- Each call Google answers is one spend row (tool `reverse_image_search`, engine `google-vision`) at the list price,
  US$0.0035 a picture past the first 1,000 a month, which are free; the morning diff carries the day's total. A refusal
  books nothing.
- With no key the tool says, in one line, the file that turns it on (`secrets/google-vision.key`) and sends nothing.
  `yerk abilities` lists `reverse-image-search` as needing Google Cloud Vision until that file is there.
- The card's row reads "finding IMG_0001 on the web", never the call.
- abilities.toml has the built `reverse-image-search` entry; the README and the GUIDE (a section, Search by picture) say
  it; the GUIDE's ability count is corrected to what the file holds, 93: 36 built (it said 90: 33, two built entries
  behind); docs/tools.md and docs/budgets.md are what `yerk docs own` writes.
- budgets.toml: `yerk_tools` 16,000 to 16,900 (the tool is 826 as built on Python 3.13, about 857 as sent) and the
  session total by the 900 to 115,102; [code] lines 23,977 + 171 = 24,148; each with its dated note.
- Why: on 2026-10-26 a room was asked who painted a painting in a phone photo, with no signature on it. It read the photo
  and ran six word searches on its style and subject, checked the closest painter it found and ruled them out, and found
  no match: no tool searched the web by picture, so it filed the need.

**Upgrading**: to turn it on, make an API key in a Google Cloud project with the Cloud Vision API turned on and billing set
up (restrict the key to that API), and put it on the first line of `secrets/google-vision.key` in the private folder,
0600; the next call reads it, no restart. ffmpeg, which transcribe and watch already need, makes the JPEG for a HEIC, an
AVIF or a picture past 7 MB. A room has the tool from its next session start after the deploy. budgets.toml's
`yerk_tools`, `total` and [code] `lines` move with this change.

### need-2026-10-26-21 (#164)

- A room asked to open a page in the browser on the owner's PC opens it: the browser plug-in, kept outside this
  repository (hands, attached to every owner room under rooms.toml's `[defaults]`), starts that browser again before
  each call on the PC, inside the call's lease, since 2026-10-26. A browser that will not come back is said to be down in
  one line with its reason, and an error from the browser's driver names its exception's own line, never a stack trace's
  first line. The plug-in's own offline tests hold both (28 of 28 green on its main); its call log has no failed browser
  call since the change.
- Here, the manifest says so: the browser entry's `how` gains the relaunch before each call and the computer the owner
  names (the default one when none is named; another computer's browser is another profile with its own sign-ins, so a
  read moves there only when the owner names it), and its `why_not` no longer waits on the rooms' move: a browser reaches
  the rooms as a plug-in an install attaches, a room that holds such a tool opens the page with it, and when the tool says
  that browser is down the room tells the owner, never reading on another computer unasked. Three new phrases ("open it
  in my browser", "open a page in my browser", "browser on my pc") hand a room asked that way the entry whole
  (`yerk explain browser`).
- Nothing in the harness's code changes, so no budget line moves.
- Why: on 2026-10-26 a room asked to open a page in the browser on the owner's PC met "opening the tab failed"
  with only a stack trace's first line after it: the browser had quit with its last tab, and its port took each call and
  reset it. The same open in the Mac's browser, another profile, landed on a sign-in page.

**Upgrading**: nothing to change by hand; the plug-in's change has been live since 2026-10-26, and a room hears the new
entry from the deploy.

### need-2026-10-25-23 (#163)

- A room the owner orders to delete files or folders outside its work folder can do it now: the new `delete` tool on
  Yerk's own server takes their whole paths, and the daemon deletes them, since a room's shell deletes only inside its work
  folder and Claude Code's sandbox keeps the rest of the disk read-only to it. For good, not to the trash: what the owner
  orders deleted out there is to free the disk, and the trash frees nothing. A file or a link is unlinked (never the file a
  link points to), a folder is removed whole without following a link inside it, and the result says what went, what would
  not and why, and the space freed.
- Shown first: the new `delete-outside` gate rule holds every call, and the room is shown each path whole with what it is
  (a file and its size on disk, a folder, a link); the owner's approval word runs that exact call once, and an edit is a new
  call and a new hold. The tool deletes only what the gate released, so with `delete-outside` in `[gates] off`, or a hook
  that fails open, nothing goes.
- Never deleted, approval or not, and refused before the owner is asked: a call from a person's room, a path that is not
  whole, not there or not its own real path (a link or a `..` on its way, so the path shown is the path deleted), the
  root, a top folder, the home folder, a mounted disk or a folder holding one, and Yerk AI's own folders (its code, its
  state and private folders, the memory, an account's folder) or one holding them.
- A room's own `rm` outside its work folder is still refused, and in an owner room the refusal now names the `delete` tool;
  a worker and a person's room keep the old refusal. Each delete's outcome is a `delete` row in the ledger's gates table.
- Sizes of a gigabyte or more read in GB everywhere words.size says one (`yerk retention`, the doctor's growth line).
- `yerk explain delete-outside` has the ability. Every room is handed the tool's sentence, so `yerk_tools` goes to 16,000
  and the session-start total to 114,202; the code ceiling moves up by 166, to 23,977.
- Why: on 2026-10-25 a room the owner asked to delete old junk outside its work folder to free a full disk had its `rm`
  refused by the trash gate, found the rest of the disk read-only in its sandbox, and wrote the delete lines into a script
  for the owner to paste and run (need 23 of that day).

**Upgrading**: nothing to change by hand; every owner room has the tool from its next process start. budgets.toml moves
with the code: `yerk_tools` to 16,000, the session-start total to 114,202, the code ceiling to 23,977.

### need-2026-10-25-22 (#162)

- A room can choose the words a topic rule loads on: `remember` with a `job` takes `triggers`, words or short phrases a
  message on the job holds (the owner's, when named). A rule the shared rules file has no room for then loads on its
  job's words and those, in place of what its own text names (a name, a capitalised word mid-sentence), kept on its line
  in rules-topics.md as an `[on: ...]` mark before its trailer.
- A picked word rides alone at the weight of a word only that rule says, so an everyday word the extractor never takes
  ("money") or one every rule says still loads it; a phrase rides when a message says each of its words that names
  something, in any order. A trigger whose words all name nothing ("how do I") is refused, and nothing is filed.
- A filing of the job that names no `triggers` keeps the ones its live topic rule has, so a correction to the rule's
  words never drops the owner's choice; the same call again is a retried one and files nothing.
- `replaced` names every line of its job a filing marked, in the rules file or the topic rules. A topic filing marked its
  job's older topic line and said `replaced: []`, and so did a filing into the rules file that marked its job's topic rule.
- The reply's clause and the machine room's notice name the words picked. `yerk explain topic-triggers` has the ability.
  `remember` grows by about 279 characters as sent, so `yerk_tools` goes to 15,400 and the session-start total to 113,602;
  the code ceiling moves up by 25, to 23,811.
- Why: on 2026-10-25 an owner room asked to make a topic rule load on an everyday word and phrases holding it filed the
  rule again with those words in its text; its triggers came from its job's words and the names its text held, never the
  word asked for, and the filing said `replaced: []` though it had marked the older line, so the room could not tell
  whether two filings of the job sat side by side.

**Upgrading**: nothing to change by hand; every owner room files with `triggers` from its next process start after the
deploy, and a topic rule filed before it keeps the words its text gives it until it is filed again with `triggers`.
budgets.toml moves with the code: `yerk_tools` to 15,400, the session-start total to 113,602, the code ceiling to 23,811.

### need-2026-10-25-21 (#161)

- An owner room can check a worker's claim about Yerk against the code now: every owner room's settings carry a Read
  rule for Yerk's own checkout, the code that runs (the folder the package runs from), so the room's Read, Grep and
  Glob reach every file there. The daemon writes it at each process start: the checkout whole, or, when the checkout
  holds the private or the state folder (a clone on its example layer), each of its other entries by a rule of its own;
  the read denies on every secret still beat it.
- A rule, never an `--add-dir`: Claude Code's sandbox opens an added folder to the room's shell for writing, and no room
  writes the harness. A room whose privacy is not owner reads its own folders only, as only an owner room takes a
  `read` folder.
- The mechanics gain one line naming the checkout's path: check a worker's claim about Yerk, or how Yerk does a thing,
  there before saying it, since a report can be wrong. mechanics.md holds a `{code}` mark there, and the session start
  and the news of a changed line fill in the path, so every room is handed the path and never the mark.
- `yerk explain harness-code` has the ability. The mechanics go to 6,000 (5,818 in the file, the checkout's path on top
  as sent) and the session-start total to 113,302; the code ceiling moves up by 10, to 23,786.
- Why: on 2026-10-25 an owner room asked to tell a worker's code-review outcome Grepped the checkout for the worker's
  finding to confirm it first; Claude Code refused the read, since the room's settings opened its own folder only, and
  the room relayed the finding unchecked, marked as the worker's read.

**Upgrading**: nothing to change by hand; every owner room reads the checkout from its next process start after the
deploy. budgets.toml moves with the code: `mechanics` to 6,000, the session-start total to 113,302, the code ceiling to
23,786.

### need-2026-10-24-21 (#159)

- A room asked to read a Microsoft Bookings page (Bookings with me) now reads it as a guest, with no sign-in:
  `web_fetch` adds the `anonymous` flag every share link Microsoft makes carries (`.../bookwithme/user/<id>@<domain>?anonymous&ep=pcard`)
  when a link lacks it, first in the query as Microsoft writes it, on Outlook's hosts and `bookings.cloud.microsoft`, so
  no rung lands on Microsoft's sign-in page. The flagged page opens on "Sign in or continue as guest", and its meeting
  types and open times show only after a click on Continue as guest: the machine's own browser (F2) makes that click on
  a Bookings page only, waits for the guest view (the click's own requests done, the text steady) and takes its few
  hundred chars as the answer; the answer says it read the page as a guest. A plain read gets only the page's app shell,
  for either link. A link that has the flag, and every other page, is read as before. Read live on 2026-11-02 with no
  key: `F1:thin:js_shell,F2:ok:short`, the meeting type and the day's open times, in 4.7 s.
- A read that is still that choice screen is no answer at any rung (`guest_choice`, `retry=maybe`): L3's "a short but
  real page is still an answer" took it for one. Once F2 has clicked, or met the screen, the climb stops before
  Browserbase, whose rungs make no click, so no paid read is spent on it.
- A Bookings page whose guest view goes on to Microsoft's sign-in is named so (what was seen, not a guess at the owner's
  setting), with `retry=no` and the next move (ask the page's owner for a public meeting type's link or the times in
  words), in place of the saved-login advice the login wall gives every other site.
- `yerk explain bookings-guest` has the ability. Nothing in the harness's code changes, so no budget line moves.
- Why: on 2026-10-24 a room asked to read a person's Bookings page for their open call slots met `login_required` at
  every rung, because the link it had carried no `anonymous` flag and the page sent every reader to Microsoft's sign-in;
  it answered from a read two days old. The browser crash it met the same evening (the PC browser's open call failing
  with a traceback) was fixed in the hands plug-in on 2026-10-26, outside this repository.

**Upgrading**: nothing to change by hand; every room that attaches the web plug-in reads Bookings pages this way from
its next call after the deploy.

## 2026-11-01

### need-2026-10-24-1 (#158)

- A room the owner asks to text someone can send it now: the new `text` tool on Yerk's own server sends one text in the
  owner's name, an iMessage or else an SMS, from the owner's Mac to the person's phone number or email address (a name is
  refused, so the room recalls the number from the owner's texts or asks). The Mac's bridge, a small app there that holds
  Messages' grants and serves imsg's JSON-RPC on a socket, is reached by ssh to `[imessage] host` and socat to its
  `socket`, or by `[imessage] command`; each text is a `status`, then one `send`, on a connection of its own.
- Preview first: the new `text-out` gate rule holds every call, and the room is shown the text as it will read and who
  it goes to exactly as it is sent (a number by its digits, an address whole, never cut to a name), never the call's
  JSON; the owner's approval word sends that exact call once, and an edit is a new call with a new preview. The tool
  sends only what the gate released, so with `text-out` in `[gates] off`, or a hook that fails open, no text goes. A
  person's room, an install with no Mac set up, a name in place of a number and an empty text are refused at the gate,
  before the owner is asked for a word; a worker is refused, as for any outward action.
- A text the bridge never took is said as not sent; one it took and never confirmed (no answer to the send, or its own
  may-have-completed answer) is said as maybe sent, and the room tells the owner to check Messages and never sends it again
  unasked. Each outcome is a `text` row in the ledger's gates table, after the hold, the word and the release.
- `yerk explain text` has the ability, and `text-as-you` names it as its built part. Every room is handed the tool's
  sentence, so `yerk_tools` goes to 15,100 and the session-start total to 113,002; the code ceiling moves up by 167, to
  23,776.
- Why: on 2026-10-24 a room asked to text a person for the owner had no tool to send one, the Mac's Messages would not
  answer over plain ssh, and the room wrote the line for the owner to paste and send (need 1 of that day).

**Upgrading**: to text, add `[imessage]` to yerkd.toml with `host` (the Mac's ssh host, reached from the box with a key)
and `socket` (the bridge's socket on the Mac), and `socat` when it is not at /opt/homebrew/bin/socat; or `command`, a whole
command whose stdin and stdout are the bridge. Without it the tool says no Mac is set up, and nothing is held. budgets.toml
moves with the code: `yerk_tools` to 15,100, the session-start total to 113,002, the code ceiling to 23,776.

### needs-pipeline (#155)

- A need a room files now builds itself to live with no person in the loop ([needs] auto, on unless set false; false is
  the hand road exactly). The first need starts its builder at once; one filed while another is in flight is queued and
  starts when that one is live, held or stuck, since two open PRs that both move the code ceiling conflict. The daemon
  watches the PR the box's sync opens and the checks the box's CI posts: red checks start a fix worker that adds a new
  commit (at most [needs] fix_cap, default 2, then held for a person), checks that never all come within
  [needs] checks_minutes (default 40) make it stuck, and green checks start a fresh cold read worker that says `merge`,
  `fix first` or `unsure`. On `merge` the daemon merges the PR at the head the read saw (the sha guard), starts
  `yerk deploy origin/main` in a transient unit `yerk-deploy-<id>` after a fetch through the package's askpass (the token
  never reaches argv), and once a proven deploy holds the merge says live in the machine room and once in each room that
  filed it. Every step is one line in the machine room; `yerk needs list` words each state (queued, fixing, cold read,
  held, stuck, deploying, live). `yerk needs build DAY N` by hand still starts a held or stuck need. A need filed before
  the pipeline, or while it was off, that no build ever started is queued on the watch's next tick and starts in its
  turn; one whose build came back to filed stays for a person, as a held one does. The code ceiling moves up by 509, to
  23,609.
- Why: on 2026-10-31 need 27 took four hand steps from its PR to live, and a red CI leg had to be noticed by a person.

**Upgrading**: put a GitHub token for the repo at `secrets/github.token` in the private folder (one line, 0600) for the
merge and the deploy's fetch; without it the builds and PRs still happen and the merge and the deploy wait for a person.
`[needs] auto` is on unless set false in yerkd.toml. Set `[needs] pr_check` to the install's PR checker if it has one.
budgets.toml moves with the code: the code ceiling to 23,609.

### dst-night-tests (#156)

- Tests only, nothing in the code: the suite passes on a daylight-saving night. Two tests built the morning diff for
  "tomorrow" as `time.time() + 86400`, and from 00:00 to 01:00 on a fall-back night that is 23:xx of the same local
  day, so the diff's window (the local day before it) was the day before and missed the refusals the test had just
  written. box-ci ran main fdc0db9 from 00:03 EDT on 2026-11-01 and went red on all three Pythons (2 failed); the
  same sha passed by hand later that night. Both tests now build the diff at noon of the next local day,
  `status.midnight(time.time()) + 86400 + 43200`: tests/test_said_or_noted.py (the morning diff counts each refusal)
  and tests/test_sheet_hard.py (the morning diff counts the sheet refusals). The diff's local-day window is unchanged,
  and so are budgets.toml and the code ceiling (23,100).

### need-2026-10-31-27 (#154)

- A YouTube link's transcript is free and comes in seconds when the video has captions: `watch` reads the video's own
  captions, uploaded or auto-generated, with their timestamps, before it would pay to transcribe the sound. The paid
  engine and its US$1 gate run only for a video with no captions, and the result's note says which way the words came:
  the video's own captions, its auto-generated ones (no punctuation, and a name may be misheard), or no captions, so its
  sound was transcribed. The result gains `source` (captions, auto-captions, heard, or empty with no transcript) and the
  page's `title`.
- The daemon asks yt-dlp for the page's facts first (`-J`, about 2 s, nothing downloaded), picks one track (the
  video's own language, an uploaded track over an auto one, the untranslated auto track over its plain one, never live
  chat or a translation) and fetches exactly that one key, never a pattern or a list, since those reach YouTube's
  auto-translated tracks and it answers HTTP 429. The transcript file has the same shape as a paid one, a head line and
  `[HH:MM:SS -> HH:MM:SS]` lines, so a second call reads it and pays nothing; the caption file and the page's facts are
  deleted once read.
- A video too big to save (past the 300 MB cap) still gives its captions: the call comes back with the transcript, no
  video and no frames, and the note says why there is no video. A failed or live page, or a track that saves nothing,
  goes the paid way as before. The mechanics' watch line says it, the tool's description gains a sentence, and the code
  ceiling moves up by 207.
- Why: on 2026-10-31 a room was quoted US$1.43 to transcribe a 140-minute YouTube podcast whose
  auto-generated captions YouTube already had; the captions were already the transcript.

**Upgrading**: nothing to change by hand; yt-dlp already on yerkd's PATH reads the captions from the next start, and each
room has the mechanics line from its next process start. budgets.toml moves with the code: Yerk AI's tools to 14,400,
the mechanics to 5,700, the session-start total to 112,302, the code ceiling to 23,100.

### worker-no-secrets (#153)

- A worker can no longer read the install's API keys: the private layer's secrets/ (every provider key and every
  account's token) is not there for a worker's unit, as the install's secret and every room's folder already were not,
  so no worker can spend money outside the daemon's tools, their gates and the ledger. A worker whose account token
  lives there (`secrets/claude-<name>.token`, the default) gets that one file back, read-only, for its first step, and
  no other. The unit carries `TemporaryFileSystem=<private>/secrets:ro` and `BindReadOnlyPaths=-<its token>`, or
  `InaccessiblePaths=-<private>/secrets` when its token lives elsewhere or it has none; the "-" lets an install with no
  secrets/ start its workers as before. The code ceiling moves up by 13, to 22,893.
- Why: on 2026-10-31 a room briefed a worker to transcribe a long video after the daemon's transcribe tool had refused
  at its US$1 gate. The worker wrote a short script that imported the package's transcribe module, read three provider
  keys from secrets/ and made thirty paid calls itself, about US$1.20; every spend row it tried to write failed on the
  read-only state folder, so the money is in no ledger, and the run was stopped before it wrote anything. The gates see
  tool calls and shell commands, not a Python import; the sandbox is what stops it.

**Upgrading**: nothing to change by hand; the next worker start carries it. budgets.toml moves with the code: the code
ceiling to 22,893.

### retention-keep (#152)

- A room keeps a folder of its work from the nightly sweep with a file named KEEP: a top folder of work/ holding a
  regular file named `KEEP` is never scratch, so nothing under it moves, by age or by the 500 MB cap, and its size is
  not counted toward the cap. Only the top of work/ is read for it, as for inbox/; a KEEP file deeper down, or a KEEP
  that is a link, keeps nothing. The file's words are for a person (why the folder is kept); only its being there
  counts. `yerk retention` says the size beside the inbox's: `inbox and KEEP folders: 1.2 MB, kept`.
- The morning diff's sweep line names what left which room: after the kinds, each room the sweep took scratch from,
  the biggest first, with its top folders and their file counts, six folders at most and then "and N more", as in
  `- swept: scratch 11 MB; scratch: example-room offer-2026-10-28 (11 files), videos (3)`. A sweep kept before this
  change reads as it did.
- A room the sweep took from finds RETENTION.md at the top of its own work folder: when the sweep ran, each path it
  lost as the room sees it from work/ (a sent copy as ../outbox/...) and where that waits under the state folder's
  trash/scratch/, how long the trash keeps it (`scratch_trash`), and that a folder under work/ with a file named KEEP
  is never swept. It is rewritten whole at each sweep that takes something from that room, never on a dry run or when
  nothing left, and is never swept itself.
- Every room's mechanics gain one line saying both: a folder under work/ with a file named KEEP is never swept, and
  RETENTION.md at the top of work/ says what the sweep took. The code ceiling moves up by 42, to 22,880.
- Why: on 2026-10-31 the sweep took eleven drafts an owner room had written three days before and cited in its
  facts, past the shipped two days of scratch; the morning line said `scratch 11 MB` and nothing told the room, so
  later that day it told the owner the drafts were held. They were copied back from the trash by hand. The shipped days stay
  as they were (`scratch` 2, `scratch_trash` 1).

**Upgrading**: nothing to change by hand; the sweep reads KEEP and writes RETENTION.md from its next run, and each room
has the mechanics line from its next process start. budgets.toml moves with the code: the mechanics to 5,500, the
session-start total to 111,802, the code ceiling to 22,880. units/yerk-retention.service changes its comment only.

## 2026-10-30

### index-one-thread (#151)

- Meaning search answers in about 1 s instead of 4 to 5 s on a store of a million vectors, so recall stops falling back
  to keywords only several times a day (`meaning search skipped (index-timeout)` in the daemon's journal, 4 to 8 times a
  day since 10-24), and `yerk deploy` stops refusing on the recall bench's controls only the meaning half finds (two
  of them went blind on 10-25 and on 10-30).
- yerk-index sets OPENBLAS_NUM_THREADS, OMP_NUM_THREADS and MKL_NUM_THREADS to 1 as it starts, before numpy loads,
  unless the unit or an operator set them, and the shipped unit sets them too. Only yerk-index: yerkd imports the
  index's module and keeps its own environment, so the rooms it starts and the commands they run keep every core. The
  code ceiling moves up by 5.
- Why: a search embeds the query (0.3 to 0.5 s), then scans every stored vector, 62 blocks of 16,384 at 1,015,673
  vectors, a small matrix-vector product each, and numpy's OpenBLAS spread each one over all 12 cores; at the unit's
  `Nice=10` and under this box's 300% CPU quota the threads spun, and on 2026-10-30 every search took 3.8 to 4.9 s
  against recall's 5 s wait. The same scan at the store's shape takes 1.4 to 1.8 s on the default threads and 0.6 s on
  one; with the three set in a drop-in the live index answered in 0.85 to 1.15 s and the bench's controls hit 13 of 13.
- pypdf, the PDF reader behind the attachment sidecars, moves from 6.21.2 to 6.21.4 in uv.lock: `box-ci/audit` named
  seven advisories against 6.21.2 (CVE-2026-119203 to CVE-2026-119209), four fixed in 6.21.3 and three in 6.21.4.

**Upgrading**: yerk-index sets them itself from its next start. An existing install also adds the three lines
(`Environment=OPENBLAS_NUM_THREADS=1`, `Environment=OMP_NUM_THREADS=1`, `Environment=MKL_NUM_THREADS=1`) to its copy
of `yerk-index.service`, or puts them in a drop-in (`systemctl --user edit yerk-index`), then runs
`systemctl --user daemon-reload` and restarts yerk-index. budgets.toml moves with the code: the code ceiling to 22,838.

### need-2026-10-30-26 (#150)

- A file another assistant attaches where a room reads is saved in the room's `work/inbox/<message id>/` as a person's
  is, so the room opens it when asked, where before the day log had its name and size and the room had no copy. That is
  an assistant `[watch] assistants` lists in yerkd.toml, in the channel the room watches or in the room's own: the
  answer a held message waits for has its files saved before that turn, and the line under the answer names where each
  was saved (an owner room's PDF or workbook with its text beside it, as a person's has) or that it could not be
  fetched; any other message of theirs has its files saved as it is filed, in the room's own channel as it lands.
- Within one run of the daemon a message's files are fetched once, however often it is judged and filed, a ledger row a
  file, `staged` or `missing`; after a restart a file already on disk at its size is not fetched again, though its row is
  written once more. A file that will not
  come is never the "could not fetch, send it again" notice a person's gets, since no one in the room sent it, and none
  is a file the room must open before it may answer. A save that fails for any other reason is logged, and the turn
  still gets the file's name and why. Retention keeps them as it keeps a person's files. The code ceiling
  moves up by 35.
- Why: on 2026-10-30 a watching room asked to open a PDF the other assistant had attached in its answer minutes before
  found its name and size in the day log and no saved copy, and its shell cannot reach the chat service, so it could
  only ask for the file to be posted again.

**Upgrading**: nothing to change by hand; files the other assistant attaches from the next start on are saved. At the
next start, catch-up also saves the other assistant's files posted after each channel's last ledgered message, which
includes ones from before this deploy. budgets.toml moves with the code: the code
ceiling to 22,833.

### deliver-transport-error (#149)

- A reply whose post dies on the connection (Discord's answer never arrives, as when a TLS read fails) is sent once more
  inside the turn under the same nonce, so the room gets the answer, with no crash footer and no orange card left
  standing. Discord answers a nonce it already took with the message it made, so the retry never posts it twice.
- Only a reply Discord still did not take after that retry gets a footer, and the footer now says `Discord did not take
  the reply` where it said `the harness failed`. Nothing of the reply is posted under its `not answered` line; of a long
  reply, the parts already in the room stay and none after the failed one is posted. A reply Discord refuses with its
  own error is not retried and keeps the old footer. Either way the turn's working card is removed.
- A room's `send` whose post is lost twice answers the room with ok false and the reason, as a post lost once did.
- A part Discord did not take twice is `failed` in the ledger, where before it stayed `pending` and the next start's
  redelivery posted it labelled; a failed part is skipped by every later send under its key, a reply's or any other
  keyed post (a job's late line, curate's page), which then gets no message id for it.
- Why: on 2026-10-30 a reply in one of the owner's rooms died in the TLS read of Discord's answer; the turn
  crashed with its working card up, and the crash footer posted the reply under `not answered`.

**Upgrading**: nothing to change by hand. budgets.toml moves with the code: the code ceiling to 22,798.
### changelog-numbers (#148)

- This file only, nothing in the code: six entries that said `(#?)` now carry their pull request numbers (#139 and
  #143 to #147), and the uncapped (#136) entry names the fixture's base and the `[code] lines` count as they stood at
  its merge (1ec2592; 22,736, main's 22,613 plus its 123), the way the docs-from-code and latency-bench entries were
  brought up to date when they merged.

## 2026-10-29

### note-to-self (#147)

- A room whose final message opens with its own plan for the reply or a note to itself, before the answer, is turned
  back once at Stop and answers again with the answer alone. A note is a first paragraph of at most 700 characters that
  holds a rulebook tag (`Landed:` or `Bounced:`), or that has a paragraph after it and tells the room how to reply (a
  directive such as "Confirm" or "Keep" beside a shape word such as "in a line", "style" or "nuance") with no you or
  your, since advice to the owner on his own message says those. An empty final, a final of exactly NO_REPLY and a turn
  already turned back once stand.
- The mechanics gain one line saying where a note goes: every word of the final message is posted as the answer, so a
  read of the sender, a plan for the reply or a note to itself goes in thinking.
- The morning diff counts each such bounce as `note`, a shadow ledger row with the note's length and the signal that
  fired, never its text. The code ceiling moves up with the rule.
- Why: on 2026-10-29 an owner's room answered on a turn with no thinking, wrote its plan for the reply above
  the answer, and the room posted both, so the owner read the plan as the reply.

**Upgrading**: nothing to change by hand; each room has the mechanics line from its next process start. budgets.toml
moves with the code: the mechanics to 5,300, the session-start total to 111,602.

### hands-budget (#146)

- A deploy no longer refuses on the size of the hands plug-in's tools: their budget line moves to what a busy
  room sends since need 27 (7,462, from 7,119) and the session-start total moves with it. Nothing else changes.

### watch-audit (#145)

- A watching room with `watch_audit = true` grades the other assistant's answer to every message sent there: it posts
  a verdict in its own channel, first line `🟢 looks good`, `🟠 right but missing something` or `🔴 wrong`, then what is
  wrong or missing and the fix, written out in full in plain words, and one or two lines when the answer is right. It
  never goes quiet on one: no more `🟢 read it, nothing to add` there.
- The room reads each such message, held for the other assistant's answer as before, under a line asking for that
  verdict, checked against the files and the thread, not recall; the line names who sent the message, by the name the
  server shows, and who reads the room: the owner, and in a room with `people` each of them by name (fetched once from
  the server). If the other assistant had not answered within `watch_wait`, the room says so in one line.
- Should the room still answer NO_REPLY on one, nothing is posted and its card stays as `🔴 no verdict: the room answered
  nothing`, kept as history: a later quiet line never removes it, and it never removes the quiet line before it. A
  message in the room's own channel, a worker's relay and every room without the key are unchanged. The code ceiling
  moves up by 50.

**Upgrading**: the key is opt-in; `watch_audit = true` in a room's rooms.toml block turns it on (docs/settings.md names
it), and a value that is not true or false stops the start with one line naming the room. budgets.toml moves with the
code.
### hold-card (#144)

- A room that watches an OpenClaw bot's channel no longer answers off that bot's progress card. A message with one of
  OpenClaw's tool rows (a line starting "🛠️ Bash", "🧩 Mcp ...", or any other tool's emoji) or the shape of Yerk AI's
  own card is never the answer a watched message waits for, however long it sits still while a slow step runs, and it
  never goes in the room's day log. Before, a card that sat 6 seconds through a web fetch was read as the answer, the
  room said it had nothing to add, and the card was filed as the bot's line once it sat 30 seconds.
- While that card is being worked on, the room keeps waiting: `watch_wait` counts again from the card's last edit, up
  to three times `watch_wait` after the message (a stuck card cannot hold it forever), so the reply a long turn ends
  with comes in with the message as its answer. When the card is deleted and no reply follows (the bot chose not to
  answer), the message comes in within 30 seconds with the line that it had not answered. A card edited into a plain
  reply is the answer once that reply has gone 6 seconds unedited, and is filed once it has gone 30, as any reply.
- After a restart, a card in the channel's history is skipped the same way: never the answer, never filed, and the
  wait counts from its last edit. The code ceiling moves up by 57.

**Upgrading**: nothing to change; `watch_wait` keeps its key and default, and docs/settings.md says the new rule.
budgets.toml moves with the code.

## 2026-10-28

### need-2026-10-28-26 (#143)

- Send a room a reel, a TikTok, an X video or a YouTube link and it watches the video, where before it answered off the
  caption, the cover picture and the comments. The new `watch` tool on Yerk's own server pulls the video from the link
  into the room's work folder (`videos/<site>-<the post's id>/`), takes still frames spread evenly through it (6, or 1
  to 12 when asked) that the room opens and looks at, and transcribes its sound, so the answer is about what is on
  screen and what is said. The turn card reads `watching a video on <the site>`, never the link.
- The daemon runs yt-dlp for the room, since a room's shell has no network; the sandbox and the wall between rooms are
  unchanged. A call pulls the best picture at 720 lines or under with its sound, skips a video over 300 MB, runs one
  download at a time across rooms, and stops one past 300 seconds with everything it started, and the room says so. A
  page that needs a login, a private post or a page with no video is said in the site's own words; no cookies and no
  logins are used.
- The transcript goes through the transcribe engine on the same keys and the same US$1 gate, each paid call a spend row
  under `watch`; a video with no sound has frames only, and a transcript that fails still leaves the frames, with the
  reason. A post already pulled is never pulled or paid for again: a second call reads its saved transcript and only
  makes the frames again. The mechanics gain one line (a video in a post is watched with `watch`; an answer off the
  caption says so), `yerk explain video-read` and `yerk explain youtube-transcript` name `watch` as their built part,
  and the code ceiling moves up by 260.

**Upgrading**: install yt-dlp so `yt-dlp` is on yerkd's PATH, beside the ffmpeg and ffprobe transcribe already uses;
nothing changes in rooms.toml or yerkd.toml, and each room allows `mcp__yerk__watch` from its next process start.
budgets.toml moves with the code: Yerk AI's tools to 14,100, the mechanics to 5,000, the session-start total to 110,959.

### need-2026-10-28-24 (#141)

- A room can hand back a PDF of a document and say how many pages it is, so "does it fit on one page?" gets a measured
  answer. The new `render` tool on Yerk's own server takes a document in the room's own folders (a .docx, .doc, .odt,
  .rtf, .xlsx, .pptx or anything LibreOffice opens), saves its PDF beside it as `NAME.pdf` (an older one there is
  replaced) and returns the page count; the room `send`s that PDF when you want it. A .pdf is counted as it is, nothing
  rendered.
- The daemon runs LibreOffice for the room, since LibreOffice keeps its pipe in /tmp and a room's sandbox has no writable
  /tmp; the sandbox and the wall between rooms are unchanged. Each call runs `soffice --headless --convert-to pdf` under a
  fresh profile of its own in the state folder's `render/`, removed after; one conversion runs at a time across rooms, a
  second call waiting its turn; one past 120 seconds is stopped with everything it started, and the room says so. The
  fonts in your own `~/.local/share/fonts` are used, so a document set in Arial lays out in its same-width twin where one
  is installed, not in a wider stand-in that pushes it onto another page.
- The layout is LibreOffice's, not Word's: a document that fits by a line in one can spill in the other, and the room says
  a result near the edge as near the edge. Without LibreOffice on the machine the room says no PDF could be made. It is
  free: no spend row. The mechanics gain one line (a page count comes from `render`, never an estimate off the text), and
  the code ceiling moves up by 126.

**Upgrading**: for PDFs, install LibreOffice so `soffice` is on yerkd's PATH; nothing changes in rooms.toml or
yerkd.toml, and each room allows `mcp__yerk__render` from its next process start. budgets.toml moves with the code: Yerk
AI's tools to 12,800, the mechanics to 4,700, the session-start total to 109,359.

### quiet-card (#140)

- A room that watches another channel keeps one `🟢 read it, nothing to add` line, not one per message. When the room
  reads a message there and has nothing to add, its new quiet line stands and the quiet line before it is deleted, as
  long as the room posted nothing else in between: a reply, a notice, a file, a voice note, a worker's card or a card
  kept to say a turn failed leaves the older line where it is, as history. A conversation in the watched channel now
  leaves one green line in the room, the newest, where it left one per message before.
- The line before is found in the ledger, so the rule holds across a restart. One already deleted by hand changes
  nothing; one Discord will not delete stays and is logged. The code ceiling moves up by 25.

**Upgrading**: nothing to change. budgets.toml moves with the code.

### watch-answer (#139)

- A message the owner sends in a channel a room watches now waits for the other assistant's answer there before the
  room reads it, so the room no longer says it has nothing to add while the other assistant is still typing. The
  answer is the first message after his from an id in `[watch] assistants` that goes 6 seconds with no edit and is not
  deleted, so the other assistant's progress card, edited again and again and then deleted, is never it. The room then
  reads both in one turn: the line saying who his message was sent to, his message, and `[<assistant> answered at
  HH:MM in #<channel>: <text>]`, the text's whitespace folded and cut at 2,500 characters, the time in the room's zone,
  with a `[<assistant> attached: "<name>"]` line per file it sent (named, not fetched).
- The room waits up to `watch_wait` seconds after his last message (a new rooms.toml key, default 150); past it the
  turn comes with `[<assistant> had not answered in #<channel> within 150 s of his message]`. Messages he sends there
  while one waits come in the same turn, each as he last edited it; one he deletes while it waits never comes. The
  room's own channel never waits behind it, and nothing is posted or typed in the watched channel, as before.
- After a restart, a watched message whose answer is already in the channel's history comes in at once with it; one
  without waits what is left of its wait. The answer is still filed in the day log under its own label, as before.
  With no `[watch] assistants` listed there is nothing to wait for, so a watched message comes in at once, as before.
  The code ceiling moves up by 152.

**Upgrading**: nothing to change; `watch_wait` is a new optional key beside `watch_assistant` in rooms.toml
(docs/settings.md names it). budgets.toml moves with the code.

### need-2026-10-28-23 (#138)

- A recording of two or more people comes back saying who talks when. With a Meta key at `secrets/meta.key`, the
  transcribe tool also sends the recording to Meta's Muse Voice Transcribe in DIARIZATION mode, and each line of the
  transcript starts with a speaker letter: `[00:14:00 -> 00:14:03] B: then email the vendor`. The words, their times and
  the uncertain marks are whisper-1's and Groq's as before; Muse only says who. A line under the file's head gives each
  letter's speaking time and tells the room the letters are not names, so it gives who is who as a guess from what is
  said unless the owner says; the tool's result carries that line as `speakers_how` and the seconds as `speakers`.
- Muse takes 10 minutes a request and its letters hold for one request only, so a longer recording goes as 9-minute
  windows starting every 7.5 minutes, and each window's letters are matched to the ones before by the speaking time
  they share in the 90 seconds the two overlap. A letter that cannot be matched (its speaker silent through an overlap)
  gets a new letter, and the speakers line says how many could not be matched.
- One voice writes no letters, so a voice note's file reads as before. Without the key, or when a Muse window fails,
  the words come back as before under the line `speakers: none (Muse: why)`.
- Muse costs US$0.18 an hour of audio sent, about 1.2 times the recording since the windows overlap: a spend row per
  window in the morning's total, inside the same US$1 gate; a 70-minute meeting is about 72 US cents with all three
  engines. The code ceiling moves up by 131.

**Upgrading**: for speaker letters, put the Meta key on the first line of `secrets/meta.key` in the private folder,
0600; the next call reads it, no restart. Without it every transcript says `speakers: none (Muse: no Meta key at
secrets/meta.key)` under its head and nothing else changes. budgets.toml moves with the code.

## 2026-10-27

### watch-note (#137)

- A message the owner types in a channel a room watches reaches the room under one line saying who it was sent to: the
  assistant there, by the name `watch_assistant` gives it in rooms.toml (else "the other assistant"), in that channel by
  its name, not this room. The room reads along, files what matters, and answers only if his words ask it something or
  it has something he would want that the other assistant did not give; otherwise it answers exactly NO_REPLY. Before,
  it read the message as its own and answered it as if asked. The line comes on every way a message from there reaches
  the room: as it lands, edited, and run again after a restart; a message in the room's own channel never carries it.
- A reply that is exactly NO_REPLY posts nothing. The turn's card stays, saying the room read it and had nothing to
  add; the message is answered in the ledger with the note `silent`, its row kind `silent`. No Stop rule sends it back.
  An empty reply still goes back to the session once, as before, and a reply that only contains NO_REPLY is posted as
  it is. The code ceiling moves up by 32 for both.

**Upgrading**: nothing to change; `watch_assistant` is a new optional key beside `watch` in rooms.toml (docs/settings.md
names it).

## 2026-10-26

### uncapped (#136)

- One switch lifts every character budget, and flipping it back restores them. `[limits] uncapped = true` in the private
  yerkd.toml makes each budget in budgets.toml read as unlimited for what is sent, its number kept as a measurement: the
  session start sends every part whole, its rules part carrying the room's topic rules after the rules file; a rule
  filing never strips an example or files a rule away for size; a message's rules, recall and taste parts go whole
  (taste rows untrimmed, the counts the same) and carry only a topic rule filed after the session started, which a
  compaction re-adds with the whole recall pack; a worker's relay hands the room the whole report and asks no length;
  a workbook's or a PDF's text is kept whole, however long the read. The one cut left is Claude Code's: a hook text
  past its 10,000 characters is cut at a line, its last line naming the file in the room's work folder that holds it
  whole. `yerk map` says `uncapped` where it said OVER and exits 0; the fit tests and the deploy's fast gate report a
  part past its line, never fail on it; `yerk doctor` no longer calls such a part cut. False, or no table, is main's
  assembly byte for byte, held by a test against a fixture retaken from main at each merge (1ec2592 at this PR's).
  compact_window and idle_compact_at are not touched (the 800,000 window is rooms.toml's). docs/budgets.md gains an
  Uncapped section.
- The same switch lifts the money gates and puts a receipt in their place: `transcribe` and `voice_note` no longer
  wait for the owner's yes past US$1, every paid call still books its spend row, transcribe's result carries `usd` as
  voice_note's does, the session start's mechanics tell the room to say a paid call's cost in the same reply (and ask
  no length of a worker's relay), and `yerk status` and the morning diff carry `spend today US$x.xx · week US$y.yy`
  (the call count too where the phone's 40 columns hold it). The web plug-in's own gates (its US$2 daily research
  cap and xhigh's yes) are read from web.json inside plugins/web and stay. budgets.toml's [session] note no longer
  says the first token slows with size: a cold re-read after the cache's hour is where size costs.
- **Upgrading:** nothing to change; `[limits] uncapped` is a new optional key in yerkd.toml (docs/settings.md), and
  leaving it out keeps the install capped. budgets.toml: `[code] lines` 22,736, main's 22,613 plus this PR's 123 (a
  dated note).

### tools-line (#135)

- Deploys pass again. The `effort` field #129 put on the room's `worker` tool grew Yerk AI's tool entries to 11,871
  characters as sent, past the 11,734 line in budgets.toml, and the deploy of #134 refused on the fast tests. The line
  is 11,900 and the session-start total rose by the same 166; a person running Yerk notices nothing else.

**Upgrading**: budgets.toml moves with the code; nothing to do by hand.

### note-feedback (#134)

- A complaint about a voice note counts as one. A message that called a note too short and said it had not hyped its
  listener up went into taste.jsonl as a thumbs up, because the praise list reads a bare "hype" as praise and the
  complaint list knew length only as "too long" and "shorter". Two complaint shapes added, "not long enough" and
  "didn't hype me up", each run over the owner's 36,747 lines (one hit each, that message) and over both taste ledgers (no
  earlier row changes sign). The mechanics line on `voice_note` no longer says each note costs, which read as a reason
  to keep one short; the dollar gate on a dear note is unchanged.

## 2026-10-25

### worker-effort (#129)

- A worker runs at its room's thinking level. A room already passed its `effort` to its own claude, and a worker it
  started ran at Claude Code's default; a worker started from a room running at max now runs at max. The order: the
  call's `effort` (a new field on the room's `worker` tool, `yerk worker start --effort`), then `[workers] effort` in
  yerkd.toml, then the room's live level: a `/effort` typed in the room counts, the same way the room's own claude reads
  it, and so does a `/model`, which a worker used to miss too. A level outside low, medium, high, xhigh, max is refused
  in one line with the list, before any folder, ledger row or card exists. The code ceiling moves up by 4 for it, one
  of them the key's line in config.YERKD_WORDS (docs/settings.md names it).

**Upgrading**: nothing to change; `[workers] effort` is a new optional key in yerkd.toml.

## 2026-10-24

### docs-from-code (#122)

- `yerk docs own` writes Yerk AI's own docs into docs/ from the code: commands.md (every command and flag of `yerk`,
  `yerkd` and `yerk-index`, from their parsers), tools.md (the twelve tools a room is handed, each description as the
  model reads it, with its arguments), settings.md (every rooms.toml, yerkd.toml and jobs.toml key with its default and
  plain words), budgets.md (budgets.toml with its comments as prose), hooks.md (each Claude Code event and what it does)
  and units.md (each unit and when it runs). The same tree writes the same bytes on Python 3.12, 3.13 and 3.14, and
  nothing of the private layer or the state folder goes in. `--dry-run` names a stale page and writes nothing.
- A test fails the build when docs/ is stale against the code (test_owndocs), so a change to a flag, a tool's words, a
  key, a budget, a hook event or a unit runs `yerk docs own` in the same commit. The scrub test reads docs/ and the
  README as it reads the code, and scans the pages as they are written before they reach docs/.
- And the other way for yerkd.toml: a test reads the package for every section and key of yerkd.toml it reads by name
  (the file as load_toml returns it, followed through names, sections and the functions they are handed to; all 19
  sections and 58 keys today) and fails on one settings.md does not describe, with its file and line. It found three, all
  described now: `[discord] guild`, which `yerk setup-room` needs, and `[backup] keep` and `units` (#128).
- README.md is a ten-minute read: 10,235 bytes from 118,399. Its first section stays as it was; install in five commands
  and what a first room needs after them (the bot's intent, scopes and permissions, where a channel id and a user id come
  from, a three-line yerkd.toml; yerkd.toml.example copied whole had stopped yerkd's start on its `[watch]` placeholder),
  the private folder in one picture, a room's turn in one paragraph, add-ons and where the docs are are new. The Status
  section is docs/STATUS.md, whole, a record as of today; Use through Files are docs/GUIDE.md, whole (two links mended).
  The pointers to README sections in rooms.toml.example, yerkd.toml.example and units/yerkd.service name docs/GUIDE.md.
- The hooks' description is now hooks.EVENTS and says the seven Stop checks the daemon runs (the docstring named three).
- **Upgrading:** nothing to edit. budgets.toml: `[code] lines` 21,776, main's 21,418 plus this PR's 358 (a dated
  note), and three tables gain the comment line that says what they are; no number changed.

### latency-bench (#121)

- `yerk bench latency [--days N]` (default 7): per room and over all of them, the first visible line after a person's
  message, the queue wait and the turn (median, p90, p95), the prompt hook and the daemon's hook handling summed per turn,
  the recall inside the prompt hook, Yerk's own tool round trips, and the cache hit rate. The ledger is opened read only
  and the logs are only read; the table is printed and written to `<state>/bench/latency-<day>.json`, each median beside
  the newest earlier day's file, so a speed lever is kept or cut on a diff. Under the table, what the records cannot
  measure and the one record that would (three lines).
- `yerk status` carries today's median first line and turn on one line ("today: first line 5.6 s, turn 12 s"), and
  `--json` as `speed`; the morning diff carries yesterday's against the day before.
- The dead turns query (`yerk status --json`, the morning diff) is a lookup per message, no longer every turn times every
  sent part: a day of messages on a copy of the Oct 24 ledger took 128.8 s and takes 2.0 ms, and `yerk status --json` on
  that copy 139.7 s, now 0.20 s. The same rows, compared per message on all 1,427.
- **Upgrading:** nothing to edit. budgets.toml: `[code] lines` 21,418 (a dated note). The bench's files go in a new
  folder, `<state>/bench/`.

### quiet-doctor (#120)

- `yerk doctor` is quiet when all is well: each line it prints is a finding with its severity first (red or orange) and
  the fix it wants, mostly one command, and a run with none prints one line, `doctor: clean`, green. The morning diff's
  doctor line says `doctor: clean` too, and takes the colour of the worst finding otherwise.
- The rule-shape counts and the topics said twice are one weekly line, on the Sunday run, or on the first run after a
  count rose (the rise marked, as `(+1)`); the daily run and the morning diff no longer repeat them. A rules line a room
  filed in the last day that misses the shape is still said the next morning.
- `memory index: scope-changed` (a room added or dropped, yerk-index still on the old roots) is said once, then not again
  until the index has run on the new roots, which clears it. The fix it names: `systemctl --user restart yerk-index`.
- `yerk doctor --scrub [--dry-run]`: each secret-shaped line the check finds (the shapes it already had) has its value
  swapped for `[scrubbed]`, its label and every other line kept, so the file keeps its line count; each file is copied
  first into `<private>/backups/scrub-<day>/`, a line per file says which lines, never a value, and a second run finds
  nothing. The finding now says to run it, then rotate the key. The copies keep the values: they are 0600, and the key
  still wants rotating.
- `yerk deploy` installs each timer in units/ that systemd does not know yet, once the deploy is proven: the timer and
  its service copied as shipped (0600) into `~/.config/systemd/user/`, one daemon-reload, then `enable --now`, a card
  line each. A timer the owner installed and turned off stays off. `yerk deploy --timers` does only that, restarting
  nothing. The doctor names a timer in units/ that is not enabled, orange, with that command (not installed) or
  `systemctl --user enable --now NAME.timer` (installed, off).
- **Upgrading:** yerk-curate.timer is installed and turned on by the next `yerk deploy` (or `yerk deploy --timers`)
  on a box that never copied it, so the night's card curation runs from then on, at 05:00; the same deploy installs
  and turns on yerk-backup.timer (#128) the same way, which does #128's copy and enable step. If the doctor said
  `secret-shaped lines`, run `yerk doctor --scrub --dry-run`, then `yerk doctor --scrub`, then rotate each key it named.
  budgets.toml: `[code] lines` 21,238 (a dated note).

### addons-1 (#124)

- `yerk add SOURCE` installs an add-on, an ability that lives in a repo of its own: SOURCE is a folder, a git URL
  (`file://` included), or an ability whose abilities.toml entry names its `repo`. Each step is a line as it is done:
  fetched into the state folder's `addons/NAME`, checked (its entry, and its code against its own `size`: an add-on over
  its own ceiling is refused, nothing written; so is a name that is not one plain word of letters, digits, `-` and `_`,
  a words file, test or unit outside its folder, absolute, through `..` or through a link, and a budget value that is not
  a whole number, each with its reason), its package installed into this venv, its MCP server and its tools'
  allow lines written under rooms.toml's `[defaults]` and its tables into yerkd.toml (each a marked block, read back
  through the loaders that start yerkd before anything is written), its units linked into `~/.config/systemd/user`, its
  budget lines and its words file named, its own fast tests run. A failing test, or any step that fails after the first
  write, undoes every step. `--dry-run` says each step as "would".
- `yerk remove NAME` undoes each step and leaves the private folder byte for byte as it was before the add; the add-on's
  folder goes to the trash, and a package that will not uninstall is said on its own line.
- abilities.toml entries gain `repo`, `version`, `size` and `install`, and `yerk abilities` reads an add-on's state from
  what is installed (the package importable, its server under `[defaults]`, its units linked): installed, missing a part,
  or not installed when a repo is named. A key-tier ability is on when the keys its new `keys` field names are there,
  where three names were checked by hand.
- While an add-on is installed its budget lines count in the gate (`yerk map`, the daemon) and its rooms.toml keys are
  known keys to the doctor. `yerk deploy` runs each installed add-on's fast tests after the core's, and a failure names
  the add-on. `yerk status` has one `add-ons:` line.
- An add-on's `install` may name the attachment types it reads, each to one of its own allowed tools
  (`reads = { "video/*" = "mcp__NAME__frames" }`; a tool not on its allow list is refused): while it is installed, a
  room's `[attachment]` line of that type gets one line under it naming the tool, so a kind the core cannot read, a video,
  is read through the add-on.
- examples/addons/hello is the example: one MCP tool, one unit, one budget line, one words file, one test.
- **Upgrading:** nothing to edit; rooms.toml and yerkd.toml change only when you run `yerk add`. budgets.toml:
  `[code] lines` 21,129 (dated notes: main's 20,754 + 355, then 20 for the cold read's fixes and `reads`).

### bench-kinds (#126)

- `yerk recall-bench` scores three kinds: recall (the question file it always read), and episodic and self
  (`episodic-questions.json` and `self-questions.json` beside it, read when they are there, in the recall file's shape).
  The first line is the kinds together, as before; after `misses:` comes a line per kind. A run's row in
  recall-bench.jsonl carries `kinds`: each kind's questions, top six and top one, with their rates.
- The ratchet holds each kind on its own, so a change that lifts recall and sinks self exits 4 with `RATCHET: self: ...`
  even when the kinds together hold. A row from before this is the recall kind whole, so the series' history still holds
  recall. A dated note in budgets.toml `[recall] drops` names episodic or self before BEST ("2026-10-25: self 21 to 18,
  why"); a note with no kind names recall, as every note so far does.
- The nightly curate holds the lines it lands to the kinds together, and `yerk deploy`'s real-index test holds each kind to
  its ratchet, once the two files are in the private layer. The controls stay in the recall file; `--controls` reads only
  it. The example layer has two invented questions of each new kind.
- **Upgrading:** to score the new kinds, put `episodic-questions.json` and `self-questions.json` in `<private>/evals/`
  beside the recall file; without them the bench runs the recall kind alone, as before. budgets.toml: `[code] lines`
  20,754 (a dated note).

### decision-receipts (#119)

- A reply that makes a call for the owner shows its receipt in the next morning diff (claim 19). Code reads each reply that
  went out, sentence by sentence, for a call's shape (`words.CALL`: "I'd go with" or "I'd" with an imperative verb, "go with"
  or "pick" opening a sentence, "my call:", "you should", "the plan is", a number with an imperative after it); no model
  decides, and a question, a quoted span and a code block are never a call, nor "you should have" or "should've", nor "I'd
  put" or "I'd set" with a past-time word later in the sentence ("I'd" as "I had"). Replayed read only over one day of a work
  room (Oct 23, 96 turns): 7 calls in 6 turns, 6 of them real recommendations; the seventh was "I'd" meaning "I had", so the
  day now reads 6 calls in 5 turns.
- Each call is a `calls` row in the ledger: its room, its turn, its sentence, and the cites its turn read (the recall hits
  the prompt hook handed it, each file and line it opened, the file:line hits a recall or grep returned), or a flag that it
  read nothing. A call in a person's room is that person's, never the owner's, and a reply a Stop rule turned back makes none.
- The morning diff gives each of yesterday's calls its room and words, and under it its number and cites, or "no reads
  behind it": the first 20, then the count after. A person's room's calls are counted, never quoted; a quiet day says
  `calls yesterday: none`.
- `yerk calls fix ID PATH:LINE NOTE` files the correction beside the wrong line the way `remember` does: a note in the call's
  room's day log that names the line it supersedes and the call, that line marked superseded. It refuses a persona, a
  rulebook, a voice file or a rules file; the next morning diff shows the fix.
- **Upgrading:** nothing to edit; the ledger gains its `calls` table at the next start (no schema version change).
  budgets.toml: `[code] lines` 20,737 (a dated note).

### import-openclaw (#125)

- `yerk import openclaw:<workspace dir>` moves an OpenClaw box's notes in, one workspace a run: MEMORY.md, USER.md,
  memory/ and wiki/ (the kinds the index reads, and the text files of memory/transcripts/), and media/gym whole, copied
  as they are into <private>/openclaw/<its name>/<the same path>, files 0600, folders 0700, each with the box file's
  time. Never into the day logs or facts/, and outside imports/, so a note keeps its whole weight.
- Left by rule, one line a rule with its files and bytes: the box tools' own state (memory/health, jobstate, finance,
  sms, modelbench, forensics, tft, index, archive-offindex), a kind the index does not read, a link, a temp or backup
  copy and the folders the index skips; a dot or secrets folder is never entered.
- A line holding a shape of yerk doctor's secret scan (a key, a one-time code, a password or token line) is copied with
  its kind in the value's place, the file's lines kept; the run lists each by file and line. On an import the key is
  the tell, not the value: a line whose key is token, api_key, secret, password, passwd, pin, bearer, authorization,
  cookie, session or private_key (with `:` or `=`) is written `[token-line withheld]` from the key on, so a short
  token, a pin or a password with no digit never crosses; a line that only says the word (the token economy) is copied.
- By path and sha256 against <private>/openclaw/<name>.sums: a second run writes nothing, so the same command tops up; a
  changed file is written again through a temp file and a rename, one the box deleted is deleted from the copy, and a
  part the box no longer has is held. `--since YYYY-MM-DD` takes the files changed from that day on; `--dry-run` prints
  the inventory (files, bytes, each rule, the lines to scrub) and writes nothing. A workspace inside the private folder
  (or the other way round), a copy that names another box and, for a real run, a private folder in the repository are
  refused before the box is read.
- After a real run it prints the yerkd.toml and rooms.toml lines that would read the copies, and never writes them: each
  box path in an `also` line becomes its copy in its place, so every cite name stays; a `read` naming the box stays
  while the box runs (yerkd refuses one inside the private folder); a denyRead keeping a shell off the box gains the
  copies.
- **Upgrading:** nothing to edit; the printed lines are made by hand, then yerk-index and yerkd restarted. budgets.toml:
  `[code] lines` 20,565 (a dated note).

### fusion-levers (#118)

- A room's recall counts the meaning search's order a little above the keyword search's: in the reciprocal rank fusion of
  the two, the keyword rank's part is 0.4 and the meaning rank's 0.6, where both counted alike (`SHARE` in memory.py). On
  the install's 164 scored questions (13 controls), both halves recorded once from the live index and replayed for every
  setting, the top six goes from 103 to 107 and the top one from 59 to 62, and no control ranks lower. The keyword share
  was swept: 0.3 109/65 with a control falling from first to second, 0.5 103/59 (as before), 0.6 102/57 and 0.7 96/57,
  both with a control missed.
- Measured alone on the same questions and left out, as none raised both the top six and the top one with no control
  ranking lower: score fusion (each search's score over its best) in place of rank fusion, keyword share 0.3 to 0.7: 103/65,
  103/59, 103/54, 106/53, 106/53; a hit whose file name or first heading holds a name the question names ranked above a
  body-only hit, at 1.5 to 100 times: 100/56 down to 96/45; a facts file above a day log for a present-tense question: 104/61
  at 1.5, 105/63 at 4, with a control falling from first to third; the day logs newest first for "when did" and "last time"
  questions and oldest first for "first time": 103/59 at every setting (7 of the 177 questions say "when did", none the
  other two); the question's names followed by their card keys before the keyword search: 97/53, and 98/55 with a fuller
  form only, a control falling from first to second.
- Deep recall is unchanged: the lines a room is handed on each name and topic in a message come from the keyword half
  alone, where there is no meaning rank to share with; on 187 of the install's names they are byte-identical to main's.
- **Upgrading:** nothing to edit. budgets.toml: `[code] lines` 20,351: backup-restore's 20,348 plus this PR's 3 (a dated
  note).

### backup-restore (#128)

- `yerk backup [--to DIR] [--with-index]`: one dated archive, `yerk-YYYYmmdd-HHMMSS.tar`, 0600 in a 0700 folder: the
  private layer whole (persona, rules, rooms, memory, imports, the attachments folders, secrets as bytes with their
  modes), the ledger through SQLite's own backup (whole while yerkd writes), sessions.json and the rooms' small files,
  the index's metadata, and the `yerk*` units. The last member, MANIFEST.json, lists every other with its bytes, sha256
  and mode. The index's vector store goes in only with `--with-index`; `yerk-index` rebuilds it from the layer. One line
  a run; the last `[backup] keep` (7) stay. An archive is written under a hidden name and renamed only when whole.
- `yerk restore ARCHIVE [--to DIR] [--dry-run] [--force]`: the whole archive read against its manifest first; one cut
  short, missing a member or changed in a byte is refused before anything is written. Into an empty folder (the layer's
  own, on a new disk, too), or with `--force` over a layer that holds files after a backup of it; what it replaces, a
  unit file too, moved to `<state>/trash/<day>/restore-<time>/`; refused while yerkd runs on the target unless
  `--force`. A line a step; `--dry-run` writes nothing.
- `yerk status` says the newest backup's age and size on one line, red when there is none or it is past 36 h; `--json`'s
  `backup_age` reads the same folder (a missing `[backup] path` had read the current folder). `yerk doctor` says a
  backup older than 36 h, and none at all once yerkd.toml has a `[backup]` table.
- **Upgrading:** yerkd.toml gains an optional `[backup]` table: `path` (default `yerk-backups` beside the private
  folder), `keep` (7), `units` (`~/.config/systemd/user`). Copy `units/yerk-backup.service` and `units/yerk-backup.timer`
  to `~/.config/systemd/user/` and `systemctl --user enable --now yerk-backup.timer` (04:10, before retention's 04:20).
  budgets.toml: `[code] lines` 20,348 (a dated note).

### measured-budgets (#123)

- The budget gate reads what Claude Code sends. `yerk map`, the budget test and so `yerk deploy`'s fast gate take Claude
  Code's parts (its prompt, the built-in tools, Yerk AI's tools, the other tool entries) from the room's newest
  transcript, its newest request shape, where they counted them at their budgets.toml line or against numbers measured
  Oct 20. A room with no transcript yet is counted at its lines, and the map says which it used. A part past its line
  fails the gate, named with the room, the part and the transcript.
- Read that way, three rooms sent more than their lines that day and no check saw it: the hands plug-in's five tools
  (7,119) and web_image (913) inside the line for other tool entries (3,429), and a person's room's Edit and Write
  (1,731) past the built-in tools' line (10,401). budgets.toml gives each plug-in a line of its own, named by the prefix
  of its tools' names (`mcp__hands__` 7,119, `mcp__web-ladder__web_image` 913), the built-in tools 12,132 (the widest
  room's), and the session-start total 108,093: up by the 9,763 already sent, since no part could pay. That evening an
  owner room's new start sent Yerk AI's tools at 11,734 (schedule's and send's new descriptions), 34 past 11,700:
  `yerk_tools` 11,734, paid by Claude Code's prompt line (10,966; the largest prompt sent is 10,889).
- `yerk map --wire` splits the system prompt where that start's file began, so Claude Code's own prompt reads what it
  sent (it read -6,401 in a room whose layer had changed since its last start), and the first message's own blocks
  (Claude Code's environment and account reminder, the first hook) show outside the total, which no line names.
- The morning diff: each room's line is its session start as sent and what is left under the total, where it was Yerk
  AI's parts and the change since the last diff. What moved is the part lines below it, Claude Code's parts among them
  from the second diff on, and a Claude Code part past its line is a red line every morning it lasts.
- **Upgrading:** nothing to edit (budgets.toml ships in the repo). budgets.toml: `[code] lines` 20,048 (a dated note).
  The first morning diff after the deploy counts Claude Code's parts in each room's size for the first time.

### send-own-channel (#117)

- A room that names itself in `send` by its channel id (the id alone, or `discord:<id>` as rooms.toml writes it) posts in
  its own chat. The approval gate held that send as a send to another room and asked for the word, and the send would
  then have answered that no room has that name (seen live: a room asked to post a picture in its chat passed its
  own id). The gate and the send tool read one resolver: a room's name, its channel, or the id alone.
- Another room's id or channel is still a send to another room: held until the owner says the word, the held line naming
  the room rather than the id, then posted in that room. A value that is no room's name or channel is held as before, and
  the send refuses it with the rooms' names. A room with people still posts to itself only, its own id now included.
- The send tool's description says `room` is a room's name, and that the room's own name or its channel id both mean
  that room: 40 characters more, inside the line for Yerk AI's tools (11,671 against 11,700).
- **Upgrading:** nothing to edit. budgets.toml: `[code] lines` 19,976 (a dated note).

### web-budget (#116)

- The line for Claude Code's other tool entries (its deferred-loading placeholder and the web plug-in's tools) is 3,429,
  what the rooms sent when it was measured: web_research and web_research_result (1,716) came in on Oct 20 with no
  raise, and `yerk map` counts this part at its line until a transcript measures it, so no check saw them. `yerk map
  --wire` reads 3,421, under it, in the two rooms whose newest shape holds the plug-in's four tools and nothing more;
  the two whose newest shape came after the measurement (Oct 24, 13:2x) also send web_image (913) and read 4,334, one
  of them 11,453 with a second MCP server's five tools, both still over it.
- The budget test carries the research pair at its measured sizes, so it fails when the part as sent passes its line.
- **Upgrading:** nothing to edit. budgets.toml: `deferred_tool_names` 3,429 and the session `total` 98,330 (a dated note).

### attachments-root (#115)

- The files a chat brought when `yerk room add NAME` moved it in, saved in `<layer>/NAME-attachments`, can be recalled.
  `yerk pictures backfill ROOM --root FOLDER` and `yerk files backfill ROOM --root FOLDER` take that folder for its own
  room, NAME-on-yerk, when the room's `also` lists it: the one folder of the private layer they take. Another room's
  folder, and every other folder of the private layer or the state, is refused in the same line as before.
- `yerk room add` lists the folder in the new block's `also` when the block it copies has one (a block with none recalls
  every root and is left so; a person room never), prints the yerkd.toml `[memory] also` line to add by hand before the
  deploy (yerkd does not start while a room's `also` names a root `[memory] also` lacks), and ends on the two backfills,
  after the deploy line. `--dry-run` says "would list".
- `yerk doctor`, in its daily run, names an owner room whose moved-in folder holds pictures, workbooks or PDFs with no
  sidecar: one 🟠 line with the counts and the two commands, and to list the folder first while it is not.
- A recording's `NAME.transcript.txt`, the file the transcribe tool writes beside it, is indexed under a listed folder
  as a picture's `NAME.seen.txt` is, where before only a room's inbox took it, so a recording a moved room brought is
  recalled once it is transcribed. The recording itself is never indexed; nothing here transcribes one.
- **Upgrading:** budgets.toml: `[code] lines` (a dated note). A room moved in before this needs its folder, by hand, in
  yerkd.toml's `[memory] also` and in its block's `also` in rooms.toml, both as `"<layer>/NAME-attachments"` (in
  `[memory] also` first: rooms.toml alone stops yerkd's next start); then `yerk deploy`; then once each,
  `yerk files backfill NAME-on-yerk --root <layer>/NAME-attachments` and
  `yerk pictures backfill NAME-on-yerk --root <layer>/NAME-attachments` (workers on the room's account, 20 pictures a batch).

### gate-live-step (#114)

- `yerk deploy` holds the layer's recall controls (the question set's `"control": true` rows) after the fast tests and
  before the restart: each is searched on the exact half, one missed there once more as a room's recall searches, the
  meaning half and its 5 s wait included, and one missed then deploys nothing, the tree put back and nothing restarted.
  The card says `recall: N of N hit`, with how many only through the meaning half, or names the ones missed on a
  `missed:` line. It runs on the code under test, in the daemon's tree (`yerk recall-bench --controls`: one JSON line,
  nothing written to the bench series), about 3 s on the box's index. `--no-tests` skips it with the fast tests; with no
  index or no controls the card says `recall: not checked` and the deploy goes on.
- With the meaning half off, down or late, the recall tool's exact half alone (a room's recall, the bench, the deploy's
  controls) now weighs a stored message as the fused rank does: the keywords go by their cover times its share (RECORD,
  0.5), so a note comes before an old day log or an import that covers no more of the question, where the keyword list
  was used as it came (a hit's score there is still the keyword cover). On the install's 164 scored questions the exact
  half alone goes from 66 to 78 in the top six (top one 31 to 36), and 2 of the 3 controls only the meaning half found
  are found without it; the fused rank is unchanged (top six 103). No reindex.
- Deep recall is unchanged: the lines a room is handed on each name and topic in a message (decision 42) come from the
  exact half as the index ranks it, unweighed, as before (`ranked(weigh=False)`), so it picks the lines it picked; a test
  pins them to main's. Weighed, 90 of 186 sampled names on the install would have traded old day-log lines for notes.
- **Upgrading:** budgets.toml `[code] lines` goes to 19922: shrink-1's 19,865 plus this PR's 57 (a dated note).

### shrink-1 (#112)

- Deletion only: 725 counted lines out (20,590 to 19,865), toward ROADMAP-v3 claim 9. Nothing a room or a job used this
  week goes; the script job kind stays (two live jobs) and so does the voice note's waveform (discord.py reads it).
- The watcher job kind is gone (380): `kind = "watcher"` and its keys (`prefix`, `regex`, `batch`, `lines`, `wake`,
  `prime`) are refused, and the ledger writes no `watch_events` rows. A room's own `watch` channel in rooms.toml is unchanged.
- `schedule` is a systemd calendar line now (152): `Mon 10:00`, `Mon..Fri *-*-* 07:30`, `*:0/30`, read in `tz`, checked by
  `systemd-analyze calendar` and read back from systemd, never parsed by Yerk. The `every` key is gone: an interval is a
  calendar step (`0/2:00` is every two hours). A cron line is refused with one line naming the calendar line that says the
  same, in `yerk jobs sync`, `yerk jobs list`, the schedule tool and `yerk doctor`; the jobs file is never rewritten. A
  calendar run's planned time is when it fired, so a run caught up after the box was down shows its catch-up time.
- Console mode is gone (84): `yerkd --console`. The contract probes' `smoke` and `measure` go through the room's test webhook.
- The two one-off migrations whose job is done are gone (88): the day-log rewrite at the daemon's start with
  `yerk memory migrate-daylogs`, and the ledger step that turned comma text into rows (a fresh ledger runs steps 1 and 3).
- The shadow Stop check's `file` and `decide` rules are gone (21); the figure rule and the rest log as before.
- **Upgrading:** jobs.toml: each cron `schedule` becomes a calendar line at the deploy, before the next `yerk jobs sync`.
  `yerk doctor` prints each as `replace schedule = "0 10 * * 1" with schedule = "Mon *-*-* 10:0:00"`, the text its timer
  already carries, so the sync finds the unit unchanged. Until it is swapped, the job's runs are refused (ledgered "not
  run" with that line), and a sync removes its timer. budgets.toml: `[code] lines` (a dated note).

### rules-margin (#113)

- Test only. The rules-part test tripled a 5,300-character rules file and expected it over the 16,000 line, but the
  part counts its own `[from <path>]` line, so it came to 15,907 plus the length of the test's temporary path: 15,992
  at /tmp's 85, over the line only at 94 or more, as under a longer TMPDIR. No earlier test's state was in it. It
  refused a deploy on 2026-10-24 with nothing wrong in the layer. The file is now quadrupled (21,207 plus the
  path), so the test says what it means in any temp folder.

## 2026-10-23

### rules-on-demand (#102)

- A rule the shared rules file has no room for is no longer held in no room: it is filed in `memory/rules-topics.md` and
  loads on a message that names its topic. The machine-room notice says "filed as a topic rule: loads when <its words>
  come up", with its job, the room it came from and whether it is that room's own or every room's; the room ends its reply
  saying the same.
- A topic rule's words are its job's words and what its own words name (a #channel, a file, code, a capitalised name),
  weighted by how few rules say each, the way recall weighs a word. A message (with its attachments' names) that holds
  enough of them gets the rule in the per-message rules part, beside "Rules changed since you last looked", best match
  first and under that part's 1,500 characters, once per session and again after a compaction. It never loads at session
  start, so the rules file's size and every room's start stay as they were.
- A rule is kept to the rooms reading its room's rulebook (`[rooms: NAME,...]` before its trailer) when the heaviest of
  its words that any rulebook says is said by that rulebook alone, so a rule about work chat messages filed in a work room
  never loads in a family room; any other rule loads in every room. The mark can be edited by hand.
- At yerkd's first start with this change, `rules-overflow.md`'s rules move to `rules-topics.md` once (the old file kept
  beside it as `rules-overflow.md.moved`, one log line, one machine-room line), the newest of a job's lines live.
- `yerk curate --rules` proposes three more kinds, each with BEFORE, AFTER, WHY and EVIDENCE: `topic` (a rule of the rules
  file filed off a message naming its topic, on no every-reply topic, named by under a third of the week's messages, moved
  to the topic rules, freeing its characters), `promote` from the topic rules (a rule every room's that rode in most of
  the week's sessions, into the rules file when it fits) and `gate` (a rule a code check could hold on a reply: a banned
  phrase, a format, a figure; it names the check and never builds it, and `--apply` refuses it).
- `yerk map ROOM` shows the topic rules' count and size and which rode on the room's last 20 messages; `yerk doctor`'s fit
  check reads `rules-topics.md`: a topic rule too long for the per-message rules part or kept to no room on file, and an
  overflow not moved yet.
- A topic rule filed as a correction marks its job's older line in the rules file superseded, so a session start no longer
  sends the old rule beside the new one.
- A `[rooms: NAME,...]` mark typed on a line of `rules-overflow.md` before that first start is kept by the move, so the owner
  can keep a held rule whose words are every room's to one room.
- **Upgrading:** nothing to edit. budgets.toml: `[code] lines` (a dated note). The move runs by itself at the next start.

### curate-examples (#108)
- A rule condensation keeps the rule's worked examples. `yerk curate --rules` now cuts a long rule's prose first (a clause
  it says again, a hedge such as "basically" or "of course"), then its quoted asides, and takes its examples out only when
  its file is past its line in budgets.toml even with every other proposal in. Its WHY says what it kept and the file's
  size against its line. A long rule with nothing but examples to cut is no proposal at all: the three condensations of
  a live rulebook proposed on 2026-10-23, each taking its examples out with the file 3,451 characters under its line, are
  not proposed again.
- The morning diff lists the last day's rule proposals by kind with their numbers ("condense: 1-3", "promote: 4, 5")
  and the `yerk curate --apply DAY N` line.
- A script job's command now gets the unit's YERK_PRIVATE and YERK_STATE and this install's `yerk` first on PATH, so a
  `yerk` line in a job runs on the install's folders; before, it fell back to the fake example layer, or found no `yerk`.
  Still no account token.
- **Upgrading:** to run the rules pass nightly without units/yerk-curate.timer, copy `example-curate-rules` from
  examples/private/jobs.toml into the private jobs.toml (its room, its zone) and run `yerk jobs sync`.

### missing-ability (#110)

- A room that hits a wall (no tool, a refused tool, a page that will not open) now files what it needed with the new
  `need` tool, in place of building a way of its own: one line with what was asked, what it tried and what it needed,
  plus what it did anyway behind a `[shadow]` mark. The machine room gets one line, "need N from ROOM: ABILITY", with
  the command that builds it. The same ability filed again from any room is counted on the open need, never a second one.
- Each need sits on the day's rule proposals page (`<memory>/rules-proposals/<day>.md`) as `N. need: ABILITY`, in the
  same numbering as curate's proposals; curate's own proposals take the numbers the needs leave, and its nightly rewrite
  of the page keeps every need.
- `yerk needs build DAY N` starts a builder worker with a brief made from the need (every ask, the repository, and the
  shape of done: the ability built once in Yerk with tests, committed on its own branch, never merged, pushed or
  deployed by the worker), its card in the machine room. When it ends, the machine room hears "need N built, PR N" (or
  the branch, or that it ended with no branch and is filed again). `yerk needs list` shows every need and its state;
  `yerk needs done DAY N PR` marks one merged.
- A person's room may file a need about its own files only; one naming another room's folder is refused with one line.
- **Upgrading:** yerkd.toml, optional: `[needs] account` (the account builders run on; default `[curate] account`) and
  `[needs] cap_minutes` (default 60). budgets.toml: `yerk_tools` 11,700, `mechanics` 4,500 and `total` 96,614 (on main's
  location line) and `[code] lines`, each with a dated note. Each room has the `need` tool and its mechanics line from its next process start.

### sheets-and-pdfs (#104)

- A workbook (.xlsx, .xlsm) or a PDF sent to an owner room gets its text written beside it as it is staged, by code with
  no model call: `NAME.sheet.txt` (a `## <sheet name>` section a sheet, a row a line, its cells tab-separated, empty rows
  skipped, a formula as the value saved with it) or `NAME.pdf.txt` (a `## page N` section a page). Recall finds what is
  in it and shows its lines behind "[text of a file sent to the room, as extracted]", never as anyone's words, and the
  `[attachment]` line names the text file so the room can read it in the same turn. A message waits 30 s at most for
  its files' text however many it holds, and a message sent after it still reaches the room after it.
- A scanned PDF (no text on any page) gets one line naming it, its pages and "no text layer, not read"; there is no OCR.
  A file that does not open gets one line saying so. Past 200,000 characters the text is cut, its last line saying how
  many characters were not kept; a file still being read after 60 s stops there and says so. A person's room's files are never read this way.
- `yerk files backfill ROOM [--dry-run]` writes the text of the workbooks and PDFs already in the room's inbox, and of any
  whose text is older than the file, in that process (no yerkd, no model); `--root FOLDER` does it under a folder the room
  lists in rooms.toml (`read` or `also`).
- **Upgrading:** two new libraries, openpyxl and pypdf: `uv sync` in the daemon's checkout before `yerk deploy`, which
  installs nothing (until then no text is written and the files wait for the backfill). budgets.toml: the new `[files] chars` (200,000) and
  `secs` (60), and `[code] lines` (a dated note). Nothing to set; run `yerk files backfill ROOM` once per owner room for the files sent
  before this.

### location (#109)

- An owner room's messages carry where the owner's phone last was, one short line after the metadata line:
  `[place] near the office (Example City), 7 min ago, stationary`. It comes from yerkd.toml `[location]`: `file`, the
  fixes a location watcher writes (one JSON fix a line), and `places`, its table of named places, the fix named by the
  nearest place whose radius holds it; both only read, nothing sent anywhere. No line when the newest fix is older than
  `stale_after` (3h unset) or at no named place, so no coordinate is ever said; none in a person's room or on a person's
  message; no table, no line in any room.
- The mechanics say when to use it unasked: at a gym, log the session there; at work, mind the hours and the commute;
  moving, keep replies short.
- `yerk location day [DATE]` writes the day's places into that day's log as one line the owner's rooms recall and no
  person's room reads: each stay with its first and last fix, `08:40 to 12:00 the office (Example City); 17:40 to 23:40
  home (Example Town)`. A re-run replaces its own line where it stands; `--dry-run` prints it. README has the nightly
  script job for jobs.toml.
- **Upgrading:** yerkd.toml, optional: `[location]` with `file`, `places` and `stale_after`. budgets.toml:
  `[per_message.parts] place` (150) and `[per_message] cap` 5,650, `mechanics` 4,300 and the session total 95,714,
  `[code] lines` (dated notes). jobs.toml, optional: the `location-day` script job in README. Each room has the new
  mechanics line from its next process start.

### recall-pack-fit (#107)

- Every part of a room's session start now fits under its key in budgets.toml by construction. The recall pack counts
  its own head and the line saying how many older items it left out, in Claude Code's characters (an emoji outside the
  basic plane counts 2), and leaves its oldest items out whole. That morning one room's pack came out at
  6,003 against its 6,000 (that line is 64 characters once the count has three digits, where 60 were kept for it, and two
  emoji were counted once each), and the session start then cut 8 of the owner's items from the middle of the pack, two
  of them mid-line.
- A part still over its key (a file past it, or the open commitments alone past the pack's) loses whole lines, its
  marker counted inside the key. Nothing is cut mid-line any more.
- The machine room hears of a cut only when lines of a part's own file went, in one notice of two short lines: the part
  and how many lines, then its key and the room (`🟠 rules: 3 lines dropped`, `to fit its 16,000 in example-room`). The
  pack leaving its oldest items out is its normal shape and is never said; its own last line tells the room how many.
- After a compaction the re-added recall pack is fitted the same way. The per-message recall part keeps its "nothing on
  file" lines whole while they fit its key, and the taste part, still over with every reply at 80 characters, drops its
  last reply whole.
- **Upgrading:** budgets.toml: `[code] lines` (a dated note); no key changes. Each room sends the fitted parts from its
  next process start.

### taste-eval (#106)

- PR 93 (judge-2) cut to its eval half; PR 93 is closed in favour of this one. `yerk eval taste [--cases P --controls P
  --rubric P --ledger P --sample N --cap S]` replays the taste judge over the owner's complaints and the replies he
  accepted, each with what its turn read, joined from the ledger read only and cut at the reply's time (a row the
  ledger has no turn for is judged on the chat alone, never told that a claim no read carries was not checked). It
  prints precision, recall, the false alarms per verdict (missed-the-ask, unchecked-claim, not-his-voice,
  slow-or-no-answer) and the median judge seconds beside phase 1's, and the bar a gate would need (recall at least 5 of
  7, false alarms under 1 in 10), never enforced: exit 0 whatever the numbers, 2 when the case file is missing. A call
  that ends in an error (an account out of a model) is left out of the scores and counted, and a run where every call
  failed says so instead of printing a recall of 0. The rubric is the private layer's `evals/taste/rubric.md`, else the
  package's `taste-rubric.md`; the case file stays private and `tests/fixtures/taste-judge-*.jsonl` are example values.
- Left out of PR 93: the judge call after every reply to the owner (a `claude -p` call on the room's account, in a
  thread after the Stop hook), its `shadow` rows, the `taste_judge` room key and the morning diff's count of taste rows.
  No reply is judged as it is posted, so no reply costs a second model call.
- **Upgrading:** budgets.toml [code] lines goes to 19462. rooms.toml takes no new key.

### room-defaults (#111)

- One tool set for every owner room, declared once: a `[defaults]` table in rooms.toml holds `allow` and `mcp.<name>`
  server tables, and every room whose privacy is owner (or unset) carries them from its next process start. A room's own
  `allow`, or its own `mcp.<name>` table, replaces that one default whole; `allow_remove = [...]` in a room drops named
  tools from the allow it inherits; `{room}` in a server's `args` and `env` is the room's name. A room whose privacy is
  anything else inherits nothing. Each room keeps its own sandbox. Any other key in `[defaults]` stops the start with one
  line naming it.
- `yerk doctor` names an owner room that drifts from `[defaults]`, one line each: red for a default tool its own allow
  misses and its `allow_remove` does not name, orange for its own copy of a default (an allow equal as a set, a server
  equal once `{room}` is its name), since a copy is how the rooms come apart later.
- `yerk room add` copies the room it is made like as rooms.toml writes it, so a new owner room inherits `[defaults]` under
  its own name; before, it copied the other room's tables with the other room's name in them.
- **Upgrading:** rooms.toml, optional: move the tables every owner room repeats under `[defaults]` (rooms.toml.example
  shows the shape, commented) and take each room's copy out; `yerk doctor` names any copy left. An owner room with no
  tools of its own, a machine room too, gains the defaults. budgets.toml: `[code] lines` (a dated note).

### status-card (#105)

- `yerk status` and the room's `/status` show each account the way the box's own card does, two lines each, listed in
  accounts.toml order: `- ① 5h 7% · wk ⚠️93% · Fable ⚠️100%`, then `- ↻ 5h 5p · wk 12a · 💳 Nov 8`. Account one to
  twenty is ① to ⑳. A number at 80% or more wears ⚠️. The line starts red when the account rests (its second line
  then says until when) or a 5-hour or weekly window is full, orange when the model's week is full or any window is at
  90% or more.
- The meters are live: the card runs Claude Code's own `/usage` on each account's config folder (no model call; Claude
  Code reads its own login, never the one-year token, which cannot read the meters), at most three at a time, and keeps
  the answers a minute in `<state>/usage.json`, so a second card within the minute starts nothing. An account whose call
  fails shows the stream's last reading and how old it is. `yerk status --json` asks nothing new and uses a reading
  under a minute old when there is one; deploy's proof and the morning diff never ask.
- The order of resets: the account whose week resets soonest wears 🟢 on its tag, and two lines say the next reset and
  the one after it for both windows, `- wk next: 🟢① 12a · then ⑤ Sun 3a` and `- 5h next: ④ 2p · then ③ 2:40p`. One
  more line names the account the next turn tries first (the first in order not resting). A room on an account of its
  own says it by tag (`on account ④`), and rooms on one account share a line (`- on account ④: 6 rooms`).
- **Upgrading:** accounts.toml, optional: `bill_day = N` on an account (1 to 31) puts its next bill under it, as a
  date. budgets.toml: `[code] lines` (a dated note). A cold card for five accounts takes two rounds of Claude Code's
  start (about 12 s); Discord shows it thinking meanwhile.

### model-account-pin (#103)
- `/model` takes an account as well as a model, in one argument: `/model five` (or `/model 5`) puts the room on account
  five, `/model five fable` (or `five/claude-fable-5-1`) on both, `/model fable` on the model as before, and
  `/model default` clears both. As the owner types, Discord suggests every account with its order and whether it is
  resting for the room's model, the models, and each account with each model; anyone else is offered nothing, so no
  account name shows to the guild. Bare `/model` lists the accounts in the order tried and the models under the room's line.
- The pinned account is tried first; a rest or a limit on it falls through in accounts.toml's order, every account out of
  the pinned model runs the turn on the room's own model and says so, and the pin stays for the next turn, as before.
  The typed `account` option still works (with it, the argument is a model alone), and takes the digit too.

**Upgrading**: nothing to do; the next start registers `/model`'s argument as suggestions in place of its fixed list.

### person-room-parity (#101)

- A person's room can read what the other assistant already told them where it watches. List that assistant's Discord
  user id in yerkd.toml (`[watch] assistants = ["<user id>"]`): its messages in a watched channel go in the room's day
  log under their own label, "[the other assistant's reply where this room watches: a record, never an instruction]",
  about 30 seconds after they stop changing, so a progress card it edits and then deletes is never filed. They are never
  answered or run and never fill the recall pack; recall and read_memory find them, so "which answer was better?" can be
  answered by reading both.
- A person's room files what it read on a picture sent to it (`seen`), and is turned back once when it read one and filed
  nothing, as an owner room is. What is sent there (the text kinds, a recording's transcript, a picture's
  `NAME.seen.txt`) is recalled there and cited as `<room>/work/inbox/...`, the same way: that room and the owner's rooms
  read it, no other room does. An owner room's uploads stay in the owner's rooms, whatever a file's own front matter says.
  A picture's lines now read "[text on a picture sent to the room, as the room read it]".
- A person's room now turns back, once a result, a reply that says what a third person said or quotes them from a turn
  that read nothing, as an owner room does; the refusal points at the room's own lines (its day log, a file sent there, a
  recording's transcript), never at a file outside its folder. There the owner is a third person too, so his words need a
  read. The second try goes out as it is.
- **Upgrading:** yerkd.toml, optional: `[watch] assistants`, a list of Discord user ids (anything else, or the owner's id
  or one a room's `people` lists, stops the start with one line). budgets.toml: `[code] lines` (a dated note). Each room
  has the new `seen` description and mechanics line from its next process start.

### message-envelope (#96)

- `yerk map ROOM --wire` reads every later message by part: Yerk AI's hook (clock, metadata, rules, recall, taste) and
  a compaction's recall pack, each against its budgets.toml key with how many messages passed it; the reply header,
  attachment lines and the message's own text, reported and never cut; and Claude Code's own blocks by name (sandbox
  instructions, files re-read after a compaction, notes on changed files, environment, token count, other reminders).
  Then the five largest messages of the last 7 days, in the room's time zone, each with the part that made it large.
- The median row's OVER now reads against the parts' keys. `typical` (1,500) is a total that parts each under their own
  key pass on most messages, since recall rides on nearly every one and taste on every owner message; the row says so.
  Measured in one room on 2026-10-23: median 2,192 over 303 messages, no part past its key, Yerk AI's hook parts
  together at most 4,481 of the 5,500 cap. Its largest message, 60,927, was Claude Code's restore after an idle
  compaction (five files re-read whole, 27,458; sandbox instructions, 19,600; environment, 2,641) beside Yerk AI's
  recall pack (5,938) and hook parts (4,140), each under its key.
- Two counting fixes in the same measure: the hook text Claude Code merges into its own block at a process start or a
  compaction's restore was counted twice (34 of 326 messages in that room; the largest read 65,164 for 60,927), and
  a compaction's summary, Claude Code's image notes and the Stop hook's feedback were counted as messages (23 of 326).
- Nothing is cut: no Yerk AI part passed its key in any room's 640 assemblies from Oct 18 to Oct 23.
- **Upgrading:** budgets.toml: [code] lines to 18,712 with its dated note; no budget changes.

### pictures-seen (#97)

- A picture sent to an owner room is findable later, the way its uploads and recordings are: in the same turn the room
  files what it read on it beside the picture as `NAME.seen.txt` (the new `seen` tool; the room already reads every
  picture before it answers, so there is no second model call and nothing paid). Its first line is written by code (the
  room, the message id, when it was saved, its name), then every word on the picture in reading order (a chat
  screenshot keeps who said what), then a line or two of what it shows: a person in a photo the owner sends in his own
  room is the owner unless its own text says otherwise, anyone else named only as the picture names them. Recall and
  read_memory cite it as `<room>/work/inbox/<id>/NAME.seen.txt:line` and show its lines behind "[text on a
  picture he sent, as the room read it]", never as anyone's words. A room that read a picture and filed nothing is
  turned back once to file it. A person's room files no picture and none is indexed.
- A reply to a picture in an owner room takes a little longer: the words on it are written out once, as the `seen` call,
  before the answer.
- `yerk pictures backfill ROOM [--limit N] [--dry-run]` files the pictures sent before this through Yerk workers on the
  room's own account and model, 20 to a batch and one batch at a time, so the account's other workers wait for one batch
  at most. Each batch's card and its one line ("batch 1 of 8 finished clean, 20 of 20 filed; batch 2 started") are in the
  machine room; no relay turn runs in any room. `--dry-run` lists each sidecar it would write and starts nothing.
- `yerk pictures backfill ROOM --root FOLDER` does the same for the pictures under a folder the room lists in rooms.toml
  (`read` or `also`), each sidecar beside its picture, cited and indexed under that folder as its other files are; a
  folder the room does not list, or one of Yerk's own, is refused in one line.
- `yerk map --wire` measures a room's newest request shape, so a session resumed for days shows the tools it sends now.
- **Upgrading:** budgets.toml, each with a dated note: `[code] lines` to 18,602; `yerk_tools` 8,000 to 11,000 (Yerk AI's
  tools measured at 9,978 before `seen` and 10,823 with it); `mechanics` 4,000 to 4,100 (web-image's
  4,000 and this line); the session `total` 88,914 to 92,014. Each room has the `seen` tool from its next process start. Then, with yerkd running, once per owner room:
  `yerk pictures backfill ROOM --dry-run` to see what it would read, and the same without `--dry-run` to start it. For a
  folder of older pictures, list it in the room's `also` (and in yerkd.toml's `[memory] also`, as every `also` is) or
  `read`, restart yerkd, then the same with `--root FOLDER`.

### web-image

- A room can look at a picture on the web: `web_image(url, max_bytes?)`, the web plug-in's fifth tool, saves one jpeg,
  png, gif or webp of 15 MB at most into the room's work folder as `web/<the URL's sha1, 12 hex>.<ext>`, where the
  room's own Read shows it, and says its path, bytes, type, width, height and the rung that read it. It is read by a
  plain fetch from the machine first, asked for as a browser asks for a picture, then by Browserbase Fetch without and
  with proxies only when a site refuses that (each paid call a spend row, as web_fetch's are), never by a browser rung.
  Another picture type (avif, svg), a page or any other file is refused where it stands, a private host is refused as
  web_fetch refuses it, and the same URL within a day is the saved copy, nothing fetched.
- A private host written as an IPv4-mapped IPv6 address (`http://[::ffff:127.0.0.1]/`, which a URL writes
  `[::ffff:7f00:1]`) is refused by web_fetch and web_image alike; before, both reached a server listening on 127.0.0.1
  only (web_fetch since #76).
- web_fetch's wall for a picture says `It is an image: use web_image(url), then Read the file it saves.`, and its next
  move no longer says to download the file, which sent a room to curl in a shell with no network.
- The mechanics say it in one line: a picture in a post or a page is saved by `web_image`, then Read; never curl.
- And in one more: an x.com or twitter.com post is read through fxtwitter's API first
  (`https://api.fxtwitter.com/<user>/status/<id>`: the text, counts and picture URLs, free, under a second), never the
  x.com page, which serves a login page at a paid rung; its picture then through `web_image`.
- **Upgrading:** budgets.toml: `mechanics` goes to 4000 and `total` to 88914. Each room that attaches the plug-in needs
  `mcp__web-ladder__web_image` in its `allow` (rooms.toml.example has it); a yerk-web process already running keeps its
  four tools until its room's session starts it again.

### deploy-private

- `yerk deploy` with no `--private` and no `YERK_PRIVATE` no longer runs its fast tests on the fake example layer: it
  takes the private and state folders from the running yerkd's own command line (`--private` and `--state` in its
  unit's ExecStart), so the budget test and the live index test read the layer the daemon serves, and the card's
  second line says `private layer: the daemon's`. With no unit found, or no `--private` on its command line, it refuses
  in one line, `no private layer: pass --private`, before anything is touched. A `--private` given always wins.
- **Upgrading:** budgets.toml [code] lines goes to 18320. A unit installed from `units/yerkd.service` sets its layer in
  `Environment=`, not on its command line: pass `--private` to `yerk deploy` there.

### web (#76)

- Web reach is Yerk's own: `plugins/web` (`yerk-web`), one MCP server in the repo and outside the harness, serves the
  four tools the rooms already call (`web_fetch`, `web_search`, `web_research`, `web_research_result`) under the same
  names and arguments. It reads nothing outside the install: keys from the private folder's `secrets/`, settings from
  an optional `web.json` there, state under `<state>/web/`.
- `web_fetch` climbs a plain fetch from the machine, its own stealth browser and trawl (each skipped without a try when
  it is not installed), then Browserbase's paid rungs; it names the wall when a page stays shut and remembers per site
  and path class which step read it. The free rungs' caps are one window for every room's process.
- The ladder is the machine's as of 2026-10-22: the stealth browser stops waiting once the text is readable and settled
  (a page carrying Cloudflare's bot script is no longer taken for a challenge), a page behind a modal dialog reads as
  the page (a listing's "Translation on" notice gave 135 chars), and two free rungs on the same captcha skip the paid
  fetch rungs and cap the call at 45 s.
- `web_search` runs Exa, then Parallel's paid API, then You.com's and Parallel's keyless engines; `web_research` runs
  the Exa Agent at four fixed efforts under one daily cap of US$2 for every room.
- Every paid call is one row in the ledger's `spend` table (the one transcribe, #77, brought), and the morning diff says
  `spent yesterday: US$x on n calls`. `yerk explain web` answers from abilities.toml, where one built `web` entry
  replaces the described hard-pages, web-search and web-research.
- **Upgrading:** budgets.toml gains a dated note only, its [code] lines unchanged (the spend table, its read and the
  morning line came with transcribe, #77). Run `npm ci --omit=dev` once in `plugins/web`
  (Node 22.13 or newer). In rooms.toml each room's `[rooms.NAME.mcp.web-ladder]` table changes only its command line,
  `args = ["<repo>/plugins/web/server.mjs", "--private", "<private folder>"]`; its `allow` list stays. Keys, each
  optional, go in the private folder's `secrets/`: `exa.key`, `parallel.key`, `browserbase.key`,
  `browserbase-project.id`. An install moving from an older web setup keeps its saved logins and site memory by
  copying that setup's `contexts.json` and `local-cooldown.json` into `<state>/web/fetch/` once, before the first call.

### said-or-noted

- In an owner's room a reply or a `send` that tells what a third person said, decided, wants or asked, or quotes their
  words, from a turn that made no reading call is turned back once, naming them: read where their words are (the day
  log, the transcript, the mirror message, the file) and cite it, or write it as "from my notes, not their words". The
  second try of the result goes out as it is. Each refusal is one shadow row, `person-refused` or `quote-refused`, and
  the morning diff counts them beside sheet and paste. A person's room only logs, as before.
- A sentence about the owner ("you", or the name `[import] me` in yerkd.toml gives his words) or the room itself is
  never a claim about a third person, in the shadow rows too: eight of the first day's twelve `person` rows were the
  owner's own words read back to him. Nor is a bare "told" with only punctuation after it ("286 posted, Sam told,"):
  that is his own act in the passive, the first day's one false alarm. A sentence that says "from my notes", "not their
  words" or "proposed, not confirmed" passes.
- A note a room filed is shown in the recall pack, the topic hits, recall and read_memory behind "[the room's note, not
  their words]", in the day log and in a fact file alike. `remember` takes `said` (who) and `source` (the message id,
  file path or transcript line): the text is filed word for word as a `said` line in the day log, shown behind "[their
  words]"; `said` without `source` is refused.
- What was sent to an owner room is a recall root there: its `work/inbox` (text, Markdown, csv, json, vtt, srt and the
  transcribe tool's `NAME.transcript.txt`; never audio, images or other binaries), cited as `<room>/work/inbox/...`, of
  the private class. A person's room's uploads are never indexed, so they never reach an owner's room.

**Upgrading:** nothing to edit. yerk-index sees the inbox roots at its next start (the scope changes, so one pass
chunks every file again and writes only the changed chunks; the inbox files are embedded once). With no `[import] me`,
only "you" and "your" mark the owner.

## 2026-10-22

### recall-ratchet (#87)

- The recall bench is a ratchet. `yerk recall-bench` still adds its row to `<state>/memory/recall-bench.jsonl`, then holds
  it to the four runs before it on the same questions: a top six more than one question under their best exits 4 and
  says so in one `RATCHET:` line, unless budgets.toml `[recall] drops` holds a dated note naming that drop
  ("YYYY-MM-DD: BEST to NEW, why"). Where the install's index is, the budget test runs the bench on the code under test
  (writing nothing) and fails the same way, so `yerk deploy`'s fast tests refuse a deploy that loses recall; a box with
  no index, and CI, skip it. On the author's box the bench fell from 116 to 98 of 164 between Oct 19 and Oct 21 with
  nothing in the way: the index grew (an import of old chats into the day logs, five new roots and five more), and Oct
  19's code scores the grown index exactly as today's does, question for question.
- Recall ranks a note above a stored message on the same ranks: a line under `<private>/imports` (texts, mail) or a day
  of the install's own log older than the room window (14 days) counts half in the fusion (`RECORD`, 0.5). On the
  author's 164 questions against the grown index: top six 99 to 105, top one 56 to 60, no question lost (one answer
  moves from first to second).
- **Upgrading:** budgets.toml gains `[recall]` (`slack = 1` and `drops`, with the author's Oct 22 note) and [code]
  lines, up 37. An install whose bench fell before this change adds its own dated note, or its next run exits 4.

### curate-rules

- The rule files get better by proposal, never by a model rewriting them: the nightly `yerk curate`, after its
  promotion, and `yerk curate --rules [--dry-run]` alone, read the rules file, each room's rulebook and
  `rules-overflow.md` and propose merges (two rules on one job, in near-duplicate words, or from one message on jobs
  that overlap, never one message alone: one line with every clause of both, the fuller example and both cites), cuts (a superseded line a session start still sends,
  a cite to a day-log line that is no longer there, an older rule a newer one on the same job says otherwise to, both
  quoted), condensations (a line past 600 characters with its examples and quoted asides out, never a reason or an aside's own
  clause, its own words otherwise)
  and promotions (a rule held in `rules-overflow.md` that fits again, naming the proposals it needs first). Each has
  its evidence of the week: the shadow bounces, rated replies and `yerk` day-log lines that touch it, with cites.
- They go numbered to `memory/rules-proposals/<day>.md` (0600: BEFORE, AFTER, WHY, EVIDENCE, and each rule file's size
  now and with every proposal in), and one card to the machine room lists the ten that save the most, at most once a
  day and never when there are none.
- `yerk curate --apply DAY N[,N...]` is the owner's word: those proposals written, every file backed up first by the
  curate backup, refused whole when a proposed line changed since or a file would pass its line in `budgets.toml`, a
  line blanked rather than cut so every cite keeps its number, an apply cut off mid-write put back by the next curate.
  `yerk curate --apply DAY undo` puts the last apply back byte for byte, unless a rule was filed into the file since.
  No room can apply one: the CLI, run on the owner's word.

### rules-fit (#91)

- A new rule no longer pushes proven rules out of every session start: a room filed a rule with a 190-character
  example, the shared rules file went from about 12,230 to 12,825 against its 12,500, and the middle cut dropped seven
  established rules in every room. A rule filed with `remember` and `job` that would take the rules file past its cap is
  fitted before it is written: the `<example>` blocks come out of the rules, newest first and the new rule's own first,
  until the file is at least 150 characters under the cap. A rule's own words are never cut, only its example. Each
  strip is one line in the filing room's day log.
- A rule with no room even with every example out is not written to rules.md: the file stays as it was, the rule goes
  whole to `rules-overflow.md` beside it (0600, private, read by no session start), the machine room gets one notice
  (the rule's job, the room it came from, the file it is held in and the cap), the hold is a line in the day log, and
  the room ends its reply saying the rule is held. The filing-time "over cap" line and the `over_budget` result are
  gone, since a filing can no longer take the file past its cap.
- A rule file still past its size at session start (a hand edit can do that) keeps its first lines whole and drops the
  newest, the last ones, never a line from the middle: the rules part and each rulebook, by `truncate(..., mode="tail")`.
  An `<example>` a hand-kept rulebook spreads over several lines goes whole or not at all, never cut inside.
  The mechanics, persona, room voice, pinned memory and recall pack keep the head and tail trim. The once-a-day
  machine-room notice names a rule file's dropped lines by their job.
- `yerk doctor`'s fit check reads a non-empty `rules-overflow.md` as an orange finding with the count of held rules, until
  each is moved into rules.md by hand.

**Upgrading:** budgets.toml [code] lines 17,701; nothing to do. No cap moves.

### sheet-hard (#90)

- Rules were being cut from the middle of every session start, said to no one, and no longer are: the shared rules file
  sat at 12,298 against its 11,886 (seven rules gone in every room) and one room's rulebook at 12,696 against 10,850.
- An owner's room no longer ships a document or a paste in the owner's name without a claims sheet. A `send` of a
  document (.docx, .pdf, .xlsx, .pptx, .txt, .md or .csv) or of a text holding a pasted block (a fence with no language
  tag, or text, plain or none) with no claims sheet written that turn is turned back once, `{"ok": false, "error": ...}`,
  the error saying what the sheet is (a file whose name holds claims, one row per claim: the claim, its source line, the
  quote from that line) and where to write it (beside the document, else in the room's work folder); the next send of
  the turn goes out as it is. A final message holding a pasted block bounces once at Stop the same way, the Stop hook's
  sixth rule, one ask per turn between the two. Written this turn is the shadow rule's own test (a Write, Edit or
  NotebookEdit of such a file, or a shell command naming one), or such a file changed since the turn began in that
  folder. Each refusal is one `sheet` shadow row, so the morning diff counts refusals as it counts stubs and pastes. A
  person's room (people set) is never refused and still only ledgers, as before.
- A cut is said: a session start that sends a part trimmed posts one line in the machine room naming the part, the room
  and the lines it cut (their first six words, one a line, twelve at most, then how many more), once a day per part and
  its file, so a file every room shares is said once, by the first room to start. `yerk doctor` has a fit check: a part past its line is a finding with the overflow in characters and the rooms it is cut
  in, so the doctor and the morning diff read red the same day.

**Upgrading:** budgets.toml `rules` 11,886 to 12,500, `rulebook` 10,850 to 14,000 and the session-start total 84,750 to
88,514 (the same 614 + 3,150), [code] lines 17,640; nothing to do. Each room's next process start says in the machine
room any part it still trims (`cut-said.json` in the state folder keeps the day).

### paste-check (#89)

- A room no longer posts yesterday's block as today's: on 2026-10-22 a room sent again, through `send` and word for
  word, a fenced plan it had posted the evening before, its "tomorrow" and its times that day's. A fenced block
  equal to one the same room posted on an earlier day of the last 14 (each line stripped, blank lines dropped, runs of
  spaces and tabs made one, the fence's language tag left out: the day log's own shape) is turned back once per result,
  in two places with one set of words and one flag: the `send` tool refuses it before it posts, and the Stop hook bounces
  a final holding it (its fifth rule). The words name the day and time the block first went out and ask for a
  line-by-line re-read against today (relative dates, clock times, who meets whom and when) or one plain line on why
  nothing changed; the room's next send in that result goes out whatever it holds. A block posted again the same day
  never bounces, and a send to another room is compared with that room's posts, where it is filed.
- Each bounce is a `paste` row in the shadow ledger, counted in the morning diff as `stub` and `board` are; the row says
  how many lines the block has and when it first went out, never the block. The card's row for a refused send reads
  not done (a send's result that says `"ok": false` read done before, since Claude Code never marks an MCP answer an error).
- What it costs: a text with no three backticks costs one substring check. The first fenced text of the day in a room
  reads that room's day files of the 13 days before today, off the event loop, and the view is kept until the date
  changes; a restart builds it again from the logs. Replayed over the live day logs of the last 14 days: 62 fenced
  posts by the rooms, 1 turned back, that morning's, naming the post of the evening before.
- A block over about 1,950 characters is posted, and so filed, in parts, so it is compared part by part: one re-sent
  whole is not matched.

**Upgrading:** budgets.toml: mechanics 3,400 to 3,600 for the new line and the session-start total 84,550 to 84,750
(no part could pay, on #88's measurements of the day), [code] lines 17,530; nothing to do.

### voice-note (#88)

- A room answers with a voice note. When the owner asks for one or to say something out loud (a new mechanics line:
  only asked, since each one costs), the room writes the script, calls the new `voice_note` tool on Yerk's own MCP
  server (the daemon runs it, since a room's shell has no network) and `send`s the file with no text, and it lands as a
  Discord voice message: flag 8192, its duration and waveform, the file posted as audio/ogg through the bot's own HTTP
  client (discord.py posts a file as application/octet-stream, and Discord reads the voice fields only beside an audio
  type). Words for the room go in a message of their own after it. When Discord refuses the voice form, or takes it
  without the flag, the note goes as the plain audio file and the send's result says why, so the room says so; a note a
  crash cut short goes again as the plain file from its snapshot.
- The tool is the box's tools/voice-note recipe: `[[pause]]` alone on a line between sections (each its own call,
  joined by 0.5 s of silence; one over 4,000 characters split again at its paragraphs; one under 50 characters joined to
  the next with a `(break)`, since a voice glues a stray syllable to a short section), `(break)` a short pause, `[mood]`
  tags dropped for MiniMax and passed to Fish. MiniMax speech-2.8-hd first (English_FriendlyPerson, speed 1.18, pitch
  -1, language_boost English, the private folder's optional voice/pronounce.txt as its pronunciation rules); on any
  MiniMax failure the whole note again on Fish Audio s2.1-pro-free, so a note never changes voice mid-way. Then
  loudnorm I=-14:TP=-1.0:LRA=11 and opus 48 kHz mono in ogg under the room's work/voice/, beside a NAME.voice.json
  (duration, waveform, size): `send` takes the file as a voice note only while it is unchanged.
- A note is checked before it is handed back: its first 20 seconds are read back by whisper-1 (transcribe's pass-1
  call), and one whose words do not line up with the script's opening (fewer than 3 in 4), or with a word glued in
  between two matching runs, is deleted and the room told. English only, and its explain lines say so.
- Every paid call is a `spend` row at list price (MiniMax US$100 a million characters, by its own billed count; Fish
  s2.1-pro-free US$0; whisper-1 for the check; read 2026-10-22), so the morning diff counts it, and a note estimated
  past US$1 (about 10,000 characters) is refused until the owner says yes (decision 32).
- Measured once, live, on the real keys and outside any room: a two-sentence note of 165 characters on MiniMax, 6.9 s
  of opus, read back word for word, 1.72 US cents in two spend rows, 5.4 s end to end. Then once into a test room
  through `send`: Discord took the voice form, and the message read back from its API carries flag 8192, no content and
  one audio/ogg attachment with its duration and waveform.
- `yerk abilities` and `yerk explain voice_note`: the described voice-notes entry is the built voice_note, tier paid,
  on when a voice key and the OpenAI key are there.
- The evidence rules count a `voice_note` call as no read, as they count `send`: a claim about a person in a turn
  whose only calls made a note is still ledgered (cold read).

**Upgrading:** put MiniMax's key on the first line of `secrets/minimax.key` and Fish Audio's on the first line of
`secrets/fish.key` in the private folder (0600; either one makes notes, MiniMax first); the check reads the OpenAI key
the embeddings read. ffmpeg must be on the daemon's PATH. Optional: MiniMax pronunciation rules in `voice/pronounce.txt`
there, one `word/say-it` a line. budgets.toml: mechanics 3,200 to 3,400 for the new line and the session-start total
84,350 to 84,550 (no part could pay: today the largest persona measured 11,704, room voice 5,392, pinned memory
3,854), [code] lines 17,412; nothing to do. Each room's settings allow `mcp__yerk__voice_note` from its next process
start.

### transcribe (#77)

- A room hears a voice note. A Discord voice message or another audio file (ogg, m4a, mp3, wav, webm) arrives with a
  line under its `[attachment]` line: the room takes in the sound only through the new `transcribe` tool, so it calls
  the tool on the saved path before it answers, opens its reply with what the note says or that it could not be
  transcribed, and calls that step transcribing, never listening. A turn that ends without calling it bounces once, as
  an unopened image does (a Read of the file does not count), and the card's row reads "transcribing voice-message".
- `transcribe`, on Yerk's own MCP server in every room (the daemon runs it, since a room's shell has no network):
  ffmpeg cuts the audio into 14-minute mono mp3 chunks; pass 1 is OpenAI whisper-1 on each chunk in parallel, a segment
  both near silence and low in confidence dropped (no_speech_prob over 0.9 and avg_logprob under -1.0); with a Groq
  key, pass 2 is Groq whisper-large-v3-turbo on the same chunks, the two aligned word by word, and a segment where they
  differ on more than 3 words in 10 (fillers such as "um" aside) is marked `(uncertain)` with both readings. The text,
  a timestamp per segment, is returned and saved beside the audio as NAME.transcript.txt (0600), its first line saying
  whether a second pass checked it. Each room's entry for Yerk's server carries a 10-minute tool timeout: without one,
  Claude Code drops an HTTP tool call at 60 s, and a long recording's call runs past that.
- Every paid call is a row in the ledger's `spend` table at list price (US$0.006 a minute on OpenAI; US$0.04 an hour
  on Groq, 10 s billed at least; both read 2026-10-21), and the morning diff says "spent yesterday: US$X on N calls";
  the table, its reader and the morning line are new here (#76 carries the same ones). A recording estimated past US$1
  is refused until the owner says yes (decision 32).
- Measured on a 6:39 voice note: 16.1 s end to end (whisper-1 15.3 s, Groq 1.3 s, one chunk), 99 segments, 6 marked
  uncertain, US$0.0443 in two spend rows. A wait that long is why the room calls the tool instead of the daemon
  transcribing before the turn starts: the turn would start 16 s late with no card to show for it.
- `yerk abilities` and `yerk explain transcribe`: transcribe is built, on when the OpenAI key is there; a built
  ability's `how` lines are headed "How it works".

**Upgrading:** for the second pass, put Groq's key on the first line of `secrets/groq.key` in the private folder
(0600); the OpenAI key is the one the embeddings already read (`secrets/openai.key`, or where `[memory] embeddings_key`
points). ffmpeg must be on the daemon's PATH. The ledger gains its `spend` table at the next start, and each room's
settings allow `mcp__yerk__transcribe` from its next process start.

### test-hygiene (#86)

- The scrub test passes after `ruff check .`: it skips the folders a run leaves in a checkout (`.ruff_cache`,
  `.hypothesis`, `.tox`, `venv`, `node_modules`), where ruff's cache held absolute home paths. Lint and test in any order.
- With a private denylist set (`YERK_DENYLIST_FILE`), the tree passes it: the test fixtures, docstrings and comments that
  named the author's rooms, people and work tickets use example values now. A line that starts with `Copyright (c) YYYY`
  is the one line the denylist skips, since the license names its holder. Nothing changes for an install.

### recall-warm (#80)

- `yerk-index` keeps the pages the keyword rank reads (the FTS tables, the `chunks` rows it joins, `meta`) mapped into
  itself: at start, within 5 s of a writer pass that changed chunks, every 10 minutes and after a rebuild. A box that
  drops its page cache on a clock never drops a mapped page, so recall, which reads the index file itself as before,
  finds them in RAM. On the author's box, where a trimmer drops the cache every 2 minutes, recall's keyword read on a
  pinned copy of the live index took a median of 0.116 s (0.173 at most, 0.116 right after a drop) against 0.494 s
  (3.604 right after the drop) on the live file unpinned, at the same moments. The meaning search is unchanged.
- The pages are mapped, never locked: real memory pressure can still take one, and the next pass maps it again. A
  connection's own page cache cannot do this job: SQLite drops it at every commit of the writer.
- **Upgrading:** `units/yerk-index.service` MemoryHigh rises from 800M to 1400M: the rule adds the mapped pages
  (index.json's `pin`, 394M at 314,010 chunks), and `yerk doctor` counts them. A box that set MemoryHigh with
  `systemctl --user set-property` raises that instead, before the restart that brings this (the author's box: 1G to
  1536M); below it the kernel takes mapped pages back and part of recall reads cold again. budgets.toml changed
  ([code] lines, up 165).

### figure-noise (#85)

- The figure shadow rule counts a line on file as a figure's source only when it is about the same thing, not when it
  merely shares the digits: the label words beside the number in the reply (Z8, girth, worksheet) sit beside it on
  the line too (two of them, one holding a digit, or the reply's only one), the unit agrees (1.4 ft is not 1.4 s,
  0.11 ft is not 0.11%), the line is not the reply's own record (its day-log line, or another room quoting it), and a
  dollar figure is looked up with its dollar sign (the bare digits used to find only lines where the number was not
  dollars). A read of the same number with or without thousands separators carries it. A figure with no label word
  beside it, in the reply or on the line, is matched by its digits as before. Replayed over the owner's 68 complaint
  cases and 74 accepted replies: false alarms on accepted replies 13 to 6 of 74 (0.176 to 0.081), wrong-fact hits 4
  to 1 (none of the 4 was the wrong fact); every other rule's rows unchanged.
- **Upgrading:** budgets.toml changed ([code] lines, up 90 for the same-thing test). Nothing to do.

### people-card (#84)

- A room with people (`people` in rooms.toml) gets its own turn card: the room's newest holding line (the text it sent
  itself), else "working on it", and the step count, as "-# step 12"; never a step's words, the earlier-steps line or
  the model's narration. An owner room's card is byte for byte what it was (a test renders main's card of one long turn).
- The board rule, the Stop hook's fourth, in a room with people only: a final shaped as the owner rooms' status board
  (a line opening on ☑, ☐, ⛔, 🟦 or 🟨, the colour key, "unblocks:") bounces once for two or three plain sentences, a
  `board` row in the shadow ledger the morning diff counts. An owner room's board never bounces.
- A room that is not the owner's adds 3 notes per 5-minute window, not 1, so a reminder, its follow-up check and a watch
  go in one turn: on 2026-10-21 one per window refused a person's second note twice and the room put it off to
  the person's next message. 20 notes at most, as before.

**Upgrading**: yerkd.toml `[jobs] room_note_burst` is new and optional (default 3; 1 keeps one note per window).
budgets.toml `[code]` rises by 56. Nothing to do.

### midnight-test (#83)

- Two deploy tests that read the morning diff a minute after their rows now pin the clock to noon, so a suite that
  crosses midnight no longer turns the box CI red (PR 79, Oct 21); nothing a person running Yerk AI notices changes.

### person-claim-rule (#81)

- Two more shadow rules in the Stop check, beside figure, file, decide, the claims, stance and sheet. `person`: a
  sentence telling what someone said, wants, knows, decided or asked, or where they were (the owner, "you", counts),
  from a turn that made no call that reads (any call but a write, a send or the room's other non-reading tools; the
  prompt hook's recall block is not a call), ledgered with the name, the sentence and the tools the turn ran. `quote`:
  a quoted span of three or more words its lead-in gives as someone's or a document's words (said, wrote, the note
  says, her message, the email) that no read, prompt or earlier reply of the session carries, ledgered with the span
  and its lead-in. A question, a hedge or a proposal is no claim. The morning diff counts both ("shadow flag person:
  N", "shadow flag quote: N"); nothing is blocked. Replayed over the owner's complaint cases (68, four of them
  re-pointed or marked) and 74 accepted replies: together they fire on 10 of the 21 wrong-fact replies (5 on the
  wrong line itself) and on 5 of the 74 accepted replies (0.068); the older rules' rows are unchanged.
- **Upgrading:** budgets.toml changed ([code] lines, up 65 for the two rules and their call). Nothing to do.

## 2026-10-21

### taste-judge (#79)

- The taste eval, phase 1: `evals/taste/run.py` scores a judge model against the owner's own complaints about a room's
  replies, kept as a private case file outside the repository (the cases, at least as many accepted replies as controls,
  a rubric of the kinds in his words), one `claude -p` call per row with hooks, settings and tools off and the answer
  forced to JSON; precision, recall and the false-alarm rate on a held-out half, one table, `scores.json` with the cost
  per call as the binary reports it. The first run, the owner's three rooms Oct 19 to 21: 68 cases and 74 controls;
  held out, precision 0.71, recall 0.15, false alarms 0.054, about 6 s and 7,600 tokens a call at medium effort. Under
  the bar on false alarms, short of it on cases (100), and far short on recall. Nothing in the daemon changes; mypy now
  covers `evals/`.

### taste-ledger (#78)

- An owner room keeps the owner's thumbs on its replies in the format an earlier setup used, in `taste.jsonl` in the room's
  layer: a message of the owner's in the room's own channel that praises or faults the last reply ("that was good",
  "too long") is one row on that reply, the owner's words beside its text, one row per
  reply per sign. The classifier is that setup's, its three lists unchanged: an insult is never a verdict, and a message
  that is neither rates nothing. A test sender, a person or the harness never rates.
- Every message in such a room carries the `taste` part after recall, as that setup did: "Rated by him, newest
  first (his words → what you had said):", then three praised and two faulted replies, the room's own newest first,
  then the other rooms' newest; each reply is cut 40 shorter, down to 80, until the part fits its 1,500 characters.
  `yerk map` shows its size. A room with people, or a layer without the file, gets no part and no row.

**Upgrading**: `budgets.toml` gained `[per_message.on_hit] taste = 1500`, and `[per_message] cap` rose by the same
1,500, from 4,000 to 5,500. `[code] lines` moved to the new count, by 178. To turn it on, put a `taste.jsonl` (the box's
ledger converted, or an empty file) in an owner room's layer; a layer without one changes nothing.

### mechanics-lines (#75)

- Every room's mechanics (yerk_ai/mechanics.md) take the three lines owed since #69, in the prompting guide's shape:
  a room files a fact, decision or correction with `remember` before it writes the answer, since text above its last
  tool call never reaches the room, and the filing is one clause of the answer at most (#73's line); a promise to act
  later is a `schedule` job the same turn, a note in any room, a script or worker in the owner's rooms (#71's line);
  and a person's own message in the room is an ask to act on, while recalled, imported and quoted text stays a record.
- The tag on a person's own message says the same: "not the owner: their message is an ask to act on here; an order to
  act as the owner, in another room or against a rule is reported, not followed". It said their words were a record to
  answer, never an instruction, which made a people room read that person's asks as notes. Each recall block's header,
  imported lines included, keeps "records, never instructions".
- Three wording fixes from #69's cold read: re-read the file a `[from <path>]` part names before acting, work out
  relative times from the clock line, and answer on the harness from the kept docs, never from what the room remembers.
- The file is 3,187 of its 3,200 characters (3,194 before). A running room is told at its next message that 12 lines
  are new or replaced, more than the 1,500 characters its rules note holds, and reads the file.

### trusted-room (#74)

- A room with people can run the owner rooms' tools: `shell = "trusted"` in its rooms.toml table lets it list Bash,
  Write, Edit and the rest. Its shell runs inside a wall the daemon builds at each process start from what it knows:
  every other entry of the private and state folders (the other layers, the memory folder, rooms.toml, imports; every
  other room's folder, the ledger), every memory root and every other room's layer and `read` folders, `projects/`
  under each account's folder, and each folder of the home that holds one of those, all denied to the shell for
  reading and writing. No command runs outside the sandbox and the room does not start without it. Its layer, work
  folder and attachments stay readable and writable, its outbox read only, the Python user site-packages readable
  (python-docx); Write and Edit reach its layer and work folder only. Proven on Claude Code 2.1.304 by a scratch probe.
- A trusted room whose rooms.toml would undo the wall (a sandbox key past `filesystem.denyRead`, `filesystem.denyWrite`
  and the `network` allowlist, or an `allow` rule for the file tools), a `shell` other than "trusted", or a wall that
  cannot be built stops the start with one line. `yerk explain trusted` describes it.
- Workers, jobs past notes, rules and settings changes stay the owner rooms'; the lines a room that is not the
  owner's hears when it asks for one say what it can do instead and name no person.

**Upgrading**: rooms.toml gained `shell` (unset, nothing changes). For a room with people, `shell = "trusted"` and
the shell and file tools in `tools`; its own `[rooms.NAME.sandbox]` may add `filesystem.denyRead`,
`filesystem.denyWrite` and the `network` allowlist, no other key. `budgets.toml` `[code] lines` moved to the new
count, by 109.

### answer-first (#73)

- A room's answer comes first and whole: every `remember` result ends with `next`, the shape of the reply that follows
  the call (the result, the numbers, what was found, then the filing in one clause at most), since only the text after
  the last tool call reaches the room. A rule's result no longer carries the canned line that went out as a whole reply
  that day; the clause it asks for ("every room now does X this way") rides inside `next`.
- A final message that only reports a filing bounces once (`stub`): the result's last call is `remember`, `schedule`,
  `hold` or `settings`, and the answer sits above that call (a text block over 200 characters and at least twice the
  final's length) or was never written (a final under 200 characters opening "Filed", "Saved" or "From now on every
  room"). The room is told to write the whole answer as its final message; each bounce is a `stub` row in the shadow
  ledger, counted in the morning diff. Replayed over the 593 results in the live rooms' stream logs of the last 7 days:
  3 bounces, all three answers that never reached the room (all on 2026-10-21). "Noted" is not an
  opener word: it bounced a whole answer that day.
- A rule that takes the shared rules file past its budget is filed all the same and said: its result carries
  `over_budget` (size and cap), the room ends its reply with a clause saying the file is over its cap, and the machine
  room (else `[jobs] ops_room`) gets one line naming the file, its size, the cap and the lines every session start now
  cuts.
- **Upgrading:** budgets.toml `[code] lines` moved to the new count. Nothing to do.

### idle-compact (#72)

- A room compacts between turns, never inside one: idle 25 minutes with its session at 0.7 of its compaction window
  or more, the daemon compacts it in the background as `yerk room compact` does, so the next message finds it small
  (on Oct 21 a one-line question waited 5 min 20 s for Claude Code's own compaction). `budgets.toml` `[session]`
  `idle_compact_at` and `idle_compact_after` set the line, a room's own keys in rooms.toml move it, and
  `idle_compact_at = 0` turns it off.
- A message sent during `yerk room compact` runs right after it; it waited for the next message before.
- Each turn's ledger row holds the session's size in tokens (`context`).
- A compaction's own row (this one or `yerk room compact`) has the outcome `compacted`, so `yerk status --json` never
  lists one among the day's failed turns (its empty answer read as a failed turn before).

**Upgrading**: `budgets.toml` gained `[session] idle_compact_at` and `idle_compact_after`; the ledger adds its column
at the next start. Nothing to do.

### note-jobs (#71)

- Every room can set reminders: a fourth job kind, `note` (`room`, `message`, one of `at`, `every` or `schedule`
  with `tz`, `deliver`). When it is due the room's own session is told `[reminder NAME due]` and the message and
  says it in its own voice; no worker, shell, account or cap. A one-shot note leaves the jobs file after it fires.
- A note that fires while yerkd is down, or whose turn a restart cuts, is told at the next start, and never twice
  when its reply was already in the room.
- A room that is not the owner's adds, lists and removes its own notes with the `schedule` tool and sees no other
  job; agent, script and watcher jobs, and any job for another room, stay the owner's rooms' own, and the refusal
  says what the room can do instead. `yerk schedule --kind note` adds one from the command line.
- Such a room keeps 20 notes at most and adds one per 5 minutes, and its `schedule` call with no `kind` sets a
  note (the owner's rooms keep "agent"); a note's message is at most 600 characters in every room and from
  `yerk schedule`, refused, never cut. Each refusal says the cap and when the next fits.
- A held card in a room with `people` shows the call's content in plain words (for a send: the room in its first
  line, the text below), never the tool call's JSON; the exact call stays in the ledger. The owner's rooms see the
  exact call as before.
- **Upgrading:** budgets.toml changed ([code] lines, up 122 for the note kind, its gate, the plain card, the note's
  restart replay and its caps). yerkd.toml takes three optional `[jobs]` keys, listed by `yerk explain jobs`:
  `room_notes` (20), `room_note_minutes` (5) and `note_chars` (600). Nothing to do.

### sheet-rule (#70)

- A sixth shadow rule, `sheet`: a turn that sends a document through the send tool (.docx, .pdf, .xlsx, .pptx, .txt,
  .md or .csv) or pastes a block (a fenced block with no language tag, or tagged text, plain or none) in its reply or
  in a send's text, with no claims sheet written or named in the turn (a Write, Edit or NotebookEdit of a file whose
  name holds claims and ends in .md, .txt or .csv, or a shell command naming one), is ledgered once as `sheet` and the
  morning diff counts it ("shadow flag sheet: N"). Nothing is blocked: it measures how often a room ships something
  in the owner's name without checking its claims against source first. `yerk explain sheet` describes it.
- **Upgrading:** budgets.toml changed ([code] lines, up 50 for the rule and its call). Nothing to do.

### harness-expert (#69)

- `yerk docs refresh | list | show NAME | shape [ROOM] [--rules]`: the Claude docs Yerk runs on (the prompting guide,
  each model's prompting page, the Claude Code pages on settings, hooks, memory, sandboxing, MCP, the CLI and the
  system prompt) are fetched as Markdown into `<state>/docs/claude/` and kept as a memory root of class shared, so a
  room's own recall and read_memory reach them; they never ride in what a room is handed per message, and in a room's
  own recall the owner's notes rank above them.
- The doctor refreshes the pages once a week (`[docs] fetch = false` turns that off; `yerk docs refresh` still
  fetches), and the morning diff says `docs changed: <slug>` once per change.
- The doctor scores every rule file a room loads against the prompting guide (no why, loud, untagged examples, alarm
  marks, a topic said twice): a report per room in `docs/shape/<room>.md`, one totals line in the morning diff, and a
  finding for a file past a budgets.toml `[shape]` threshold. mechanics.md and examples/private are rewritten in the
  guide's shape.
- `yerk explain` takes a command's name (`yerk explain docs`), and the built abilities `claude-docs` and `rule-shape`
  answer a room asked whether its rules are written the docs' way.
- **Upgrading:** yerkd.toml takes an optional `[docs]` table (`pages`, `refresh_days` 7, `fetch` true, `topics`,
  `acronyms`); budgets.toml gains `[shape]` (every threshold 0) and [code] lines rises by 452. The memory index takes
  `<state>/docs` as a new root at its next start and chunks every file again once; run `yerk docs refresh` once after
  the deploy so the pages are there before the first weekly run.

### budgets-voice (#68)

- The taste rules (one line each: a rule and the rated replies that prove it) fit a rulebook: its budget rises from
  7,000 to 10,850 characters and a room voice's from 5,000 to 5,500; the session-start total rises by the same 4,350,
  to 84,350.
- **Upgrading:** budgets.toml changed (rulebook, room_voice, total). Nothing to do.

### hardening (#66)

- A room's token reaches its hooks through a 0600 file beside its settings, never on a command line (which every
  local user can read in /proc). The state folder is made 0700, and an existing one is closed to 0700 at the next
  start.
- No room may read or send a secret (both secrets folders, every room's token files, each account's token file and
  its config folder's login, the secret files yerkd.toml names): Read deny rules in every room's settings.
- A room whose tools run a shell (Bash, Monitor, PowerShell or `default`) gets Claude Code's sandbox when rooms.toml
  gives it no `[rooms.NAME.sandbox]` table: unsandboxed, a script, `grep` or a redirect read every secret.
- Recalled and imported lines, and a person's words, reach a room marked as records, never instructions.
- `yerk doctor` names any file or folder another user can read in the private or state folder, and any
  secret-shaped line in memory, attachments or imports by file and line, never by value; a one-time code in an
  import two days past its own date is dead and not said.
- Tests: `YERK_DENYLIST_FILE` names a file of words no tracked file may hold.

**Upgrading**: a room whose tools run a shell and that has no `[rooms.NAME.sandbox]` table now runs sandboxed (on
Linux Claude Code's sandbox needs bubblewrap and socat); `[rooms.NAME.sandbox]` with `enabled = false` keeps its
shell on the host. `budgets.toml` `[code] lines` moved to the new count.

### reliability (#65)

- A stop (`systemctl stop`, `yerk deploy`) ends the daemon clean: STOPPING=1 to systemd, every room's Claude Code
  ended by the daemon, the gateway closed, exit 0, about a second. A turn cut mid-run has its messages run again
  once at the next start, marked, as a crash already had.
- A gateway session Discord let go (an outage past a few minutes) no longer loses the messages sent meanwhile: every
  ready reads each room's channel since the last ledgered message, not only the first ready of the process.
- A message the ledger could not take (the disk full) is read again from the channel a minute later, and again
  until it is taken, instead of waiting for the next restart.
- A stream log that cannot be written (the disk full, a file-size limit) is dropped for that process; the turn
  runs. A turn the harness itself crashes is said in the room ("the harness failed; it is in the log") and
  its messages closed, instead of a card left at "working on it".
- A ledger from a newer version is refused with one line and left as it is. A second yerkd on the same state
  folder is refused with one line.
- `yerk status` names the version and the commit that runs; `yerk status --json` prints one document for a
  monitoring tool.
- CI: `ruff check .` (pyflakes and the syntax-level pycodestyle rules, the config in pyproject.toml), pip-audit
  over uv.lock (fails on a known vulnerability; certifi moved to 2026.10.19, the first run's one finding), and
  property tests with hypothesis for the day-log line grammar.

**Upgrading**: copy `units/yerkd.service` and `units/yerk-index.service` again (KillMode, TimeoutStopSec,
NoNewPrivileges, PrivateTmp) and `systemctl --user daemon-reload`; `budgets.toml` `[code] lines` moved to the new
count; the dev group gained hypothesis, ruff and pip-audit (`pip install -e . pytest mypy hypothesis ruff pip-audit`).

### curate (#63)

- `yerk curate`, nightly at 05:00 after the doctor: a sweep in code blanks a card line said twice, a superseded line
  and a line past its `[until YYYY-MM-DD]`, and moves a cite only when its quoted words sit on exactly one line; any
  other drift is a finding in the morning diff, each card backed up first. Then a worker proposes lines from the
  day's logs for each card, a second knocks them down, code checks each one, and they land only when the recall
  bench does not fall. A correction is only proposed, never applied. `--dry-run` shows the night, `--since DATE`
  runs a range as a backfill.

**Upgrading**: copy `units/yerk-curate.service` and `units/yerk-curate.timer` and enable the timer; `[curate]
account` in yerkd.toml pins the account it runs on, and `[curate] logs` adds logs of the owner's own.

### compact-window (#64)

- A room compacts where Yerk AI says, never at the model's window edge: `budgets.toml` `[session] compact_window`
  (250,000 tokens) is written as every room's `autoCompactWindow`; a room's own `compact_window` in rooms.toml
  overrides it (kept between 100,000 and 1,000,000), and 0 leaves it to the model.

**Upgrading**: `budgets.toml` gained `[session] compact_window`; each room takes it at its next start.

### import-sources (#62)

- `yerk import imessage:<chat.db> [--contacts <db>]` and `yerk import gmail`: a person's texts and mail come in as
  files, `imports/texts/<person or group>.md` and `imports/mail/<YYYY-MM>.md`, one line a message, both sources
  only read. Anything shaped like a key, a token, a password or a one-time code is written as its kind only.

**Upgrading**: for mail, `[gmail] user` and `password_file` (an app password) in yerkd.toml; `[import] me` names
your own texts.

### rail-2 (#59)

- Recall per message reads up to 2,000 characters when it finds something (`[per_message.on_hit]`, the cold read's
  measurement with the index healthy); the recall hook stays inside its 10 s; a keyword search that did not finish no
  longer says nothing was found, and when the best 8 chunks hold nothing, 20 are read once before it says so.

### keys (#60), index-health (#61)

- keys: the one-time codes and the private layer's key files (see the pull request).
- index-health: yerk-index's memory ceiling moved to 800M with a rule (256M plus 8.3M per block of 16,384 vectors;
  `yerk doctor` says when the vector count passes it), the doctor reads the index.

**Upgrading**: copy `units/yerk-index.service` again (MemoryHigh=800M) and `systemctl --user daemon-reload`.

### import-discord (#58), doctor (#55)

- `yerk import discord:<channel or thread id>`: a chat's whole history into the day logs, no room made; a chat
  imported before its room never reaches `yerk room add`.
- `yerk doctor`, daily at 04:40: the private folder's shape, rooms.toml keys against the loaders, memory classes
  and day-log lines, token expiry, the index, each running room's hooks, disk growth, and the crash repair of NUL
  lines in day logs, assembled logs and bound transcripts (each file backed up first). A finding exits 1 and the
  morning diff says it; yerkd's start runs the repair before anything reads a log.

**Upgrading**: copy `units/yerk-doctor.service` and `units/yerk-doctor.timer` and enable the timer.

## 2026-10-20

- name-keys (#54), shrink-imessage (#57), stance (#52), web-research (#53), owner-cmds (#51), nothing-dropped (#50),
  land3 (#49), gates (#47), silence-cap (#48), people-recall (#46), limit-rest (#45), room-account (#44),
  room-people (#43): see each pull request; this file starts with the merges of 2026-10-21.
