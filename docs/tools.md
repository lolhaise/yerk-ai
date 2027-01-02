# Tools

The 38 tools Yerk AI's own MCP server hands every room's Claude Code, preloaded, as mcp__yerk__NAME (a room whose rooms.toml block sets `yerk_tools`: the ones it names alone). Each one's description is the text the model reads, indentation dropped. A worker has a server of its own in place of them: problem, which every worker has and which records a broken brief or machine for the owner, and of the tools below only recall, read_memory, where [workers] yerk_tools in yerkd.toml names them.

Written by `yerk docs own` from yerk_ai/mcp_server.py (build), gates.ALWAYS and workers.WORKER_TOOLS; change those and run it again, never this page.

## send

```text
Post to a room now, before your reply: text, or a file (absolute path) with the text as its
caption; a voice_note file goes as a voice message. `room` is a room's name; this room's own name or its
channel id both mean this room. Returns the posted message ids. A file it refuses comes back with why.
```

- `room`: string, required
- `text`: string, default ""
- `file`: string, default ""

## unsend

```text
Takes back messages this room posted in its own channel, when asked to or when one should not have gone out:
deleted, or with `text` edited to read that instead (the rest kept, a part taken out). `messages`: each one's id, as
`send` returned it or the [m:] of its day-log line, or its link. Only Yerk's own posts there, never a person's message
or another channel's. Returns what was taken back and why any was not.
```

- `messages`: list of string, required
- `text`: string, default ""

## saved

```text
Shows the owner a card or a login he saved himself with /card or /login, to him alone: it posts a button in this
room, and when he taps it the detail appears where only he can see it and is gone in minutes. Call it when he asks
for one's detail (a card's number, expiry or security code; a login's user or password), with its `name` and the
`part` he asked for (empty: every part). It works only when every message of this turn is his own and this room is
his alone; the answer says what was offered, never the value, so never type a value yourself. Asked for a saved
secret, never say where it sits or that it exists without this tool's answer: "nothing is saved under that name" is
an answer, and /card or /login saves one. With no `name`: what is saved, by name, a card's brand and last four, a
login's site.
```

- `name`: string, default ""
- `part`: string, default ""

## hold

```text
End your turn while you wait on a worker or a named event. After this call write one short
line saying what you are waiting for, and make no more tool calls. A worker's result comes back to
the room by itself. Nothing watches any other event: the room hears of one only from the next
message, or from a job you schedule to check it.
```

- `wait_for`: string, required
- `reason`: string, required

## recall

```text
Search the owner's memory (daily logs, fact files, the curated file, open loops) by keywords
and, where the install has a provider key, by meaning too, so a paraphrase finds the line.
Each hit is the lines that carry the match and a `cite` (file:line). Cite every fact you use
by its `cite`; read_memory(cite) reads on from it. A call gives twelve hits (k, 1 through 20): the first six as before and six more
as one line each, read_memory(cite) to read on from one. A "timeout" status means busy, not down.
`since` and `until` (each YYYY-MM-DD, either alone) keep the search to files named for a day in that range, both ends in it.
Work them out from the clock line when the question names a day, a week, a month or a phrase like "last Sunday", and leave
them out when it names no time.
A range that reaches past today also returns `due`: the open dated lines due in it that this room may read, the soonest
twelve, whatever the query's words. That list is what answers "what is on that day" or "what do I have that week", and an
empty one means nothing on file is due then.
```

- `query`: string, required
- `k`: integer, default 12
- `since`: string, default ""
- `until`: string, default ""

## read_memory

```text
Exact lines of a memory file, `lines` of them (default 12; ask more, up to 400, or a later
`from_line` to read on). `path`: a recall `cite` (its line is the start) or a memory path.
```

- `path`: string, required
- `from_line`: integer, default 1
- `lines`: integer, default 12

## remember

```text
File in memory now, before you write the answer, what you were just told: a new fact, a decision, a correction,
or a thing on a day still to come (`due`), one line in plain words. `about`: for a fact, the person, place or thing it is about,
by the name the owner uses (it names the fact file). `replaces`: for a correction, each old line as
`cite | its words` (a hit's cite, then the old line's words); the one line from that cite through the
next 12 holding those words is marked superseded. A filed fact comes back with `older` when summary lines
on file speak of the same thing: if your fact ends what one says, call again with the same text and
`replaces` naming it; one that still holds needs nothing. Returns the new line's cite. `job`: when the owner
says how a job is done from now on, or corrects how it was done, the job's short name ("open web pages",
the rules' own name if it has one): `text` becomes its one rule in every room, the older one marked
replaced. A rule is one lesson in the Claude docs' shape, Store one lesson per file with a one-line summary at the top. Record corrections and confirmed approaches alike, including why they mattered. Don't save what the repo or chat history already records; update an existing note rather than creating a duplicate; delete notes that turn out to be wrong. So a rule opens with a one-line summary, gives its reason, keeps its body brief and cites an example by its day-log line (<example>Landed, daily/YYYY-MM-DD.md:N</example>) in place of pasting it. Use plain words, and write in clear, understandable full sentences.; one that is not comes back with each
fix and the docs sentence it misses, and so do live lines of other jobs on the same thing, settled in `older`:
`cite | superseded: why` or `cite | kept: why`. `retire`: a rule's cite that turned out wrong, `text` why;
its line is deleted and its words kept in the day log.
`triggers`, with `job`: words or short phrases a message on the job holds (the owner's, when
named); a topic rule loads on them and its job's words. `said`: when `text` is what a person said or
wrote, word for word, their name, with `source` (the message id, file path or transcript line holding
those words): it is filed as their words. Anything else about a person (what they decided or want, in
your words) is your note, and is shown as your note, never as their words. `due`: its day (YYYY-MM-DD, or
YYYY-MM-DDTHH:MM in the install's zone) when `text` is a thing to do, to attend or to wait for on a day still to come:
a plan, a meeting, a booking, a deadline, an answer someone waits for. File such a thing as a line of its own, also when
it came up in passing or sits inside words you file for another reason, and with several days offered take the earliest:
only a line filed with `due` is in front of you at a session start from a week before, and that is what answers "what is
coming up". `owes`, with it: who owes it to the owner, empty when the owner does. Give a day only when the words give
one or the clock line lets you work it out, and write that day in the line ("Monday, so Nov 30"): a `due` whose day the
line does not name is refused. A time goes in only when the words give the hour (a meeting's, a booking's): a thing with
a day and no hour is filed by its day, and a minute of your own choosing is never one. A line with an hour is a thing at
that hour: it is over when its day ends and is not shown as overdue after it, so a thing still owed after its day (a
deadline, a step, an answer) is filed by its day alone, its hour in the words. What might happen then (a call
someone may make) is not a thing due: it stays in the line's words. `event`, with a `due` by its day and no `owes`:
true when the thing takes place on that day and no hour was given (a day off, a holiday, a game, a meeting whose hour
nobody said): like a line with an hour, it is over when its day ends and is not shown as overdue after it. A thing
still to be done, sent or answered by that day is never an `event`: by its day alone it is shown as overdue after its
day until its outcome is filed, and so is a thing you are not sure of. Your own plan to act at a set time is a
`schedule` job. Clear a thing by filing its outcome with `replaces` naming its line.
`until`: the last day (YYYY-MM-DD) a state holds (away, an offer, a hold), never on a history ("worked there until ...");
from the day after, the line is no longer handed to you as current, then a fact file's line is removed.
```

- `text`: string, required
- `about`: string, default ""
- `replaces`: list of string or null, default null
- `job`: string, default ""
- `triggers`: list of string or null, default null
- `said`: string, default ""
- `source`: string, default ""
- `older`: list of string or null, default null
- `retire`: string, default ""
- `due`: string, default ""
- `owes`: string, default ""
- `until`: string, default ""
- `event`: boolean, default false

## worker

```text
Heavy work leaves the room: a worker is a headless run with its own card in the room and a
report. action "start": `brief` is the whole job (what done looks like, where it ends, what to
leave alone); optional `tasks` (its checklist rows), `cap_minutes` (default 65), `account`, `model`,
`effort` (low, medium, high, xhigh, max; default the room's live level), `now` (true: the owner wants it now, so it never
waits, past the PC's hold and its account's line; else it waits its turn), `stay` (true: it must have `account`, so it
waits there when that one is busy; else it may start on another account with room), `room` (default this room; an owner room
that is not sealed names any room, a room with people's worker then running behind that room's walls on its model), `addons` (your own
add-on tools it gets too, as named here or by server, such as a browser; unnamed it has a shell, files, the web and the
add-ons this room gives every worker, and reads this room's memory with recall and read_memory where the install gives
workers those; it reads no key in the secrets folder but its own login and no room's folder but its own room's work
folder, so a step that needs one stays with you, and the brief has the worker leave it ready as one command; a step
needing `confirmed` it leaves ready for you). Returns its id, folder
and report path; when it ends, the card settles and the room hears the result, or nothing if its last message is exactly
NO_REPLY. `card` false: a short check of your own inside a turn, 5 minutes at most, with no card in the chat and no
relay: nothing of it is posted, and its result is yours alone, from "wait"; it starts at once, 4 at a time at most.
"wait": by `id`, the answer when that worker ends, its report's text and its last message (`said`); one still going
after 4 minutes says so: wait again.
"list": workers and their state. "stop" / "report": by `id` (report gives the report's text, for you to tell in your own words).
"trash": by `id`, `paths` of your own ended worker's kept folders (a top folder of its own holding a file named KEEP, or a
part of one, as a path inside its folder) moved to the trash, where your shell's `rm` is refused.
```

- `action`: string, required
- `brief`: string, default ""
- `id`: string, default ""
- `room`: string, default ""
- `tasks`: list of string or null, default null
- `cap_minutes`: number, default 0
- `account`: string, default ""
- `model`: string, default ""
- `effort`: string, default ""
- `addons`: list of string or null, default null
- `now`: boolean, default false
- `stay`: boolean, default false
- `card`: boolean, default true
- `paths`: list of string or null, default null

## schedule

```text
Timed work that lands in a room, kept on systemd timers that outlive the daemon. action
"add": `name` (lowercase letters, digits, hyphens); `when` is a date and time ("2026-03-09 09:00":
a one-shot, removed after it fires) or a systemd calendar line, recurring ("Mon..Fri 09:00",
"*:0/30" every half hour; never cron); `tz` an IANA zone (default: this room's); `what`, by `kind` (default "agent" in the
owner's rooms, "note" in any other): "note", a reminder
(when it is due this room is told the text and says it in its own voice; no worker, shell or
account; `now` true for one that must reach a turn while it runs, a correction to work its room is in the middle
of: it is written into that turn as a message typed there is and the session turns to it before its next step,
where another waits for the turn's end, so a note is how one room reaches another's long turn); "agent", the brief a worker gets (a headless run with a card here, its last message told
by this room, exactly NO_REPLY for silence; `effort` its thinking level, low, medium, high, xhigh or max, and
`model` one from the install's list, default this room's live ones; it has a shell, files and the web, of your tools
only the add-ons this room gives every worker, those `addons` names and recall and read_memory where the install gives
workers those, never send, text or email, so a light timed check needing your tools is a note; `now` true for a run
with a deadline: its worker starts as it fires, past the PC's hold and its account's line, as a worker given `now`
does, where another waits its turn); "script", the shell
line to run (no model call, its output posted as is, exit 0 with no output posts nothing, a failure alerts the ops room). Any room
adds, lists and removes its own notes; an agent or script job runs as the owner, so only the owner's
rooms set one; an owner room that is not sealed names any room by `room` (a room with people's agent job runs behind that room's walls). `deliver`
"announce" (default), "silent" (run and ledger, never post) or, for a script, "tell" (a watch:
this room is told its output when there is any, at most `wakes` turns an hour, default 6). A thing the web will say plainly one
day ("tell me when X is announced") is such a watch, its line `yerk web-watch "Has X been announced?"`: each run is one
search and no model, this room is told once when the answer turns yes and it then stops searching, so that is never an agent
job. An email this room sent whose answer it waits for is a watch too, its line `yerk mail-watch` on a recurring `when`
("*:0/5"): each run reads the inbox's headers with no model, and this room is told once when an answer
lands (`--from` and `--subject` name other mail to be told of), so waiting for an answer is never a timed check of the
inbox. Returns the
next fire time read back from systemd. On a repeating job give `why` it is made and what `ends` it (a date, or the thing
it waits for), a few words each, so a later look over the jobs can tell when it is done. "remove": by `name`. "keep": by
`name`, a repeating job the owner said to keep, not looked over for 60 days. "stop": by `name`, its run going now; the timer stays.
"list": the jobs this room may see. "standing": the owner's standing word that a job this room books in `room` is never
held for their approve, or that the order last placed on `order`, a site, goes again with no card, on their own words in this turn
(`said`, three or more); `what` "off" takes it back, neither lists them.
<example>"remind me Saturday at 10 to call the clinic": action "add", kind "note", name
"call-clinic", when "2026-10-24 10:00", what "Remind them to call the clinic now."</example>
```

- `action`: string, required
- `name`: string, default ""
- `when`: string, default ""
- `what`: string, default ""
- `kind`: string, default ""
- `tz`: string, default ""
- `deliver`: string, default "announce"
- `room`: string, default ""
- `cap_minutes`: number, default 0
- `account`: string, default ""
- `model`: string, default ""
- `effort`: string, default ""
- `addons`: list of string or null, default null
- `wakes`: integer, default 0
- `said`: string, default ""
- `now`: boolean, default false
- `why`: string, default ""
- `ends`: string, default ""
- `order`: string, default ""

## settings

```text
The owner asks to change this room's model or thinking level, or the account it runs on ("put this room on
Opus at max thinking on my other account"): `model` an alias or full id from the install's list, `effort` low,
medium, high, xhigh or max, `account` an account's name (tried first, the others behind it); "default" for any
goes back to the room's own. It applies from the next reply on, in the same conversation unless the line says
a new session starts; with none it says what the room runs now. Say its `line`.
```

- `model`: string, default ""
- `effort`: string, default ""
- `account`: string, default ""

## people

```text
Who this room answers in its channel besides the owner, and the owner's change to it ("answer them here too"): op
`add` with `person` one of their messages in this channel, by the id in the [m:ID] that ends its day-log line or by
its link, answers them from their next message on; op `site` with `person` a message a website's webhook sent here
(a site posting the room's person's words) answers that webhook as the room's person from its next message on;
`drop` with their handle or id stops one so added; no op says who is answered. `room`, from the owner's rooms
alone: another room by its name, read or changed in this one's place. `said` is the owner's own words in this
turn asking it, three or more. Say its `line`.
```

- `op`: string, default ""
- `person`: string, default ""
- `said`: string, default ""
- `room`: string, default ""

## logins

```text
This room's site logins (an owner's room's the owner's, a person's room's its own), so you sign in or open a new
account in the browser and never see a password.
No op lists the saved ones by name and site (`site`, a page's address, keeps those for that page). op `make`
saves a new login for an account you are opening: `name` (lowercase letters, digits, hyphens), `site` (the sign-up
page's address), `user` (the email or name the site signs in with); its password is drawn by the daemon, `length`
characters (16 unless the site's rule says other) with both cases, a digit and a symbol unless `symbols` is false.
A saved name is never made again. Then the browser's type with that login types each part unseen. A login a person
already has is theirs to save with /login in their own room, never in a message. Say its `line`.
```

- `op`: string, default ""
- `name`: string, default ""
- `site`: string, default ""
- `user`: string, default ""
- `length`: integer, default 16
- `symbols`: boolean, default true

## codes

```text
The codes and links a site mails your person (a job application's security code, a sign-up's email check), when a
site says it sent one: the mail their own filter forwards to this room's own address, never their inbox. `minutes`
how far back (15 unless asked, up to 1440); `wait` seconds to keep looking while none has come (0 to 120): after a
send that mails a code, wait 90. Each mail's sender, subject, text and links, newest first, and `address`, the
room's own; with none, its line says the one filter your person sets, once, to forward only the sites' mail there.
```

- `minutes`: integer, default 15
- `wait`: integer, default 0

## ask

```text
Asks the other assistant, the box's own, for a step only it can do or hands it a note to act on, when the work you
were asked needs one (a page signed in only on its browser, a mailbox, a screen or a file only it reaches): `text` the
whole ask as it should read there, with what it should send back. It is posted under a mention of that assistant in
the channel this room watches, else handed to it by the box's own command, and your turn ends: its answer comes back
here as a turn of its own, or a line that none came within the wait (10 min there, longer while it shows it is at
work; 15 by the command). One ask at a time; the owner's own rooms only.
`channel`: when the owner names another of that assistant's own channels or threads for it (its name as Discord
shows it, its link or its id), the note goes there instead: at once where the owner alone views that channel, else
held for the owner's word as a send to another room is; its answer stays there for the owner, so your turn goes on.
```

- `text`: string, required
- `channel`: string, default ""

## setup

```text
What this install of Yerk can do, and the owner's switch for each: op list says every entry of its menu, a line
each, state first; op on or off with an entry's `name` turns it on or off as `yerk setup on NAME` does, a job's room
this one. An entry that asks for a key is refused: the owner types a key on the /setup card, never in a room. op
own-browser names the sites on the web settings' own-browser list, the names alone. The owner's own rooms only.
Say its lines.
```

- `op`: string, default "list"
- `name`: string, default ""

## new_room

```text
A new room for a person, when the owner asks (a test room, one for someone new): a private Discord channel
NAME-on-yerk (`name`: lowercase letters, digits, hyphens) with `person` let in (a Discord user id; the owner's own for
a test the owner plays), sealed, with a new persona and rulebook and the wall of `like`, a person room (default the
last one; its shell trusted, its tools and sandbox table too, so none is written into rooms.toml after); `voice`, a
file of its instructions in your work folder or one your sandbox writes; `who`, one sentence on
who the person is to the owner. It answers at once as a rule. `said`: the owner's own words in this turn
asking it, three or more; none on their standing word for `like`, a room for the owner alone, a few a day, which
`standing` on or off with `like` and `said` keeps or takes back (no `like`: the list). Say its `line`.
```

- `name`: string, default ""
- `person`: string, default ""
- `voice`: string, default ""
- `who`: string, default ""
- `said`: string, default ""
- `like`: string, default ""
- `standing`: string, default ""

## config

```text
Changes Yerk's own settings when the owner asks, in the owner's own rooms only. `kind`: test-sender-add, a Discord
webhook whose posts Yerk takes as the owner's tests, from `file` (one line of its address, in your work folder) or
`name` (its key test-sender-make keeps); test-sender-remove, by its webhook `id`; test-sender-make, a webhook made on
`room`'s channel, kept as key `name`, then added; key-put, the key in `file` (in your work folder) moved into the
secrets folder as `name`; restart, Yerk's own, as your reply ends, its outcome said here after it. A test sender is live at
once. `said`: the owner's own words in this turn asking it, three or more. Never write an address, a token or a key
in a message. Say its `line`.
```

- `kind`: string, required
- `room`: string, default ""
- `name`: string, default ""
- `file`: string, default ""
- `id`: string, default ""
- `said`: string, default ""

## usage

```text
How much of the Claude accounts one room used over the last `days` days (1 for a day, 7 for a week, at most 31):
`room` a room's name, default this one. From Yerk's own record of each reply and worker: its turns, workers and
tokens, and on each account its `share` of the use Yerk recorded there over the same days, that account's weekly
meter as last read and its `part` of that week, an estimate, and `counted_from` when the record began inside the
window. The owner's own rooms only. Say its figures with its `note`.
```

- `room`: string, default ""
- `days`: any, default 7

## transcribe

```text
A voice note or recording as text, since you take in sound only this way: `path` is the file's saved path from
its [attachment] line, or another audio file in this room's folders. The daemon transcribes it and returns the
words with a timestamp and, when two or more talk, a speaker letter per segment, saved beside the audio as
NAME.transcript.txt. A segment marked (uncertain) has two readings that disagree, so give it as unsure or ask. A
long recording comes back refused until the owner says yes; then call again with `owner_yes` true. In a turn no
message of theirs opened, add `said`: their words that said yes.
```

- `path`: string, required
- `owner_yes`: boolean, default false
- `said`: string, default ""

## picture

```text
A picture made from words, or one of this room's edited, by the box's own image tool, when you are asked for one
(make, draw or generate a picture, edit a photo): `prompt` what it shows, or what to change in `file`, the picture to
edit (its [attachment] path, or another in your work folder; none makes a new one). `model`: provider/model of one the
box has set up, default google/gemini-3.1-flash-image (google/gemini-3-pro-image, openai/gpt-image-2 or xAI's when
asked for one). Each call makes a new picture, so make one call per picture asked. The daemon posts it in this
room itself, so never send it again; one that could not be made is said here in one line.
```

- `prompt`: string, required
- `file`: string, default ""
- `model`: string, default ""

## render

```text
A document as a PDF and its page count, since LibreOffice does not run in your shell: `path` is a document in this
room's folders (a .docx, .doc, .odt, .rtf, .xlsx, .pptx or anything LibreOffice opens). The daemon renders it to a PDF
saved beside it as NAME.pdf (an older NAME.pdf there is replaced) and returns its page count; a .pdf path returns its
page count alone, nothing rendered. A .tex in your work folder is compiled by LaTeX (latexmk; pdflatex unless it
loads fontspec or has a `% !TEX program` line); a failed compile says TeX's first error and its line. Use it to check a document fits a page count before you send it, and `send` the PDF
when the owner wants the PDF. A page count or whether it fits on one page comes from this tool, never from an estimate
off the text unless it fails, and then say it is one, since only a render shows where its pages break. The layout is
LibreOffice's, not Word's, so a document that fits by a line in one can
spill in the other: say a result near the edge as near the edge. An .html in your work folder becomes a picture,
NAME.png beside it (an older one replaced): the whole page from top to bottom, `width` CSS pixels wide (default 1200)
at `scale` device pixels to each (default 2), drawn by a headless browser with no network, so the page carries its
own styles and a picture it shows lies in its own folder. Use it whenever the owner is to see a card, a table, a
chart or a layout in the chat: write the page, render it, Read the PNG to see it as they will, then `send` the PNG.
The answer gives the picture's size in pixels; a page too tall for one picture says so.
```

- `path`: string, required
- `width`: integer, default 1200
- `scale`: integer, default 2

## watch

```text
A video in a post, its frames and its transcript, since your shell has no network to pull it: `url` is the link to
a post that holds a video (an Instagram reel or post, a TikTok, an X post, a YouTube link, or any page yt-dlp knows).
The daemon pulls the video into this room's work folder under videos/, takes `frames` still pictures spread evenly
through it (6 unless you ask for 1 to 12) and transcribes its sound, and returns the file paths and the transcript;
open the frames with Read to see what is on screen. The transcript is the video's own captions when the page has
them (uploaded or auto-generated; YouTube's, and any site's yt-dlp lists in json3), with their timestamps, and only
a video with no captions is transcribed from its sound. Use it whenever the owner sends
a video link and expects you to have watched it, since the caption, the cover picture and the comments are not the
video. An answer given off them says so. A page that needs a login, a private post or a page with no video comes back
as that, in the site's own
words. A long transcript comes back refused until the owner says yes; then call again with `owner_yes` true. In a
turn no message of theirs opened, add `said`: their words that said yes. A
video already pulled is not pulled or transcribed again. A video file sent to you, which Read cannot open, is watched
the same way from `path`, its saved path from its [attachment] line, in place of `url`; nothing is pulled. A video
attached to a Discord message is watched from the message's link as `url` (discord.com/channels/SERVER/CHANNEL/MESSAGE),
saved to this room's inbox first; a message in a channel this room does not read is refused.
```

- `url`: string, default ""
- `path`: string, default ""
- `frames`: integer, default 6
- `owner_yes`: boolean, default false
- `said`: string, default ""

## transcripts

```text
Every video on a profile as text in one run, never watch once a video: `url` is the profile's link (a TikTok
account, a YouTube channel, any page yt-dlp lists), or `links` a list of video links, or `path` a file of them, one
a line, in this room's folders (Instagram lists a profile signed in only: the saved account, or a browser tool's
reels action); `most` keeps the newest that many. The daemon lists them now and answers with the
count; the run goes on in the background, reading each video's own captions, else hearing its sound once, and this
room is asked a turn when it ends, with one file a video and one of them all under transcripts/. A long run comes
back refused until the owner says yes; then call again with `owner_yes` true. In a turn no message of theirs opened,
add `said`: their words that said yes.
```

- `url`: string, default ""
- `links`: list of string or null, default null
- `owner_yes`: boolean, default false
- `most`: integer, default 0
- `path`: string, default ""
- `said`: string, default ""

## seen

```text
After you Read a picture sent to you and before your answer: file what you read on it, so a later recall finds
it. `path` its saved path from the [attachment] line; `text` every word on it, verbatim, in reading order (a chat
screenshot keeps who said what as shown), except a password, a passphrase, a key or a token it shows, which is written [left out] in its place, never its value; "" if none; `shows` one or two lines of what it shows, a
person in it "the owner" (in a person's room "the sender") unless its own text says otherwise, anyone else named only
by that text, else "a man" or "a woman". Saved beside it as NAME.seen.txt.
```

- `path`: string, required
- `text`: string, required
- `shows`: string, required

## need

```text
You cannot do what you were asked (no tool, a refused tool, a wall): file what you needed in place of building a
way of your own, so one build gives every room the same way. `asked` what you were asked, `tried` what you tried and
how it failed, `needed` the ability in a few plain words ("see a picture in a post"), `shadow` what you did anyway, if
anything. The same ability filed again is counted on the open one.
```

- `asked`: string, required
- `tried`: string, required
- `needed`: string, required
- `shadow`: string, default ""

## turn_down

```text
When the owner says a need the rooms filed is not to be built: it never is, its running worker is stopped, and the
same ability filed again is counted on it. `need` its number as the lines say it ("12", or "12 of 2026-10-24");
`said` the owner's own words in this turn asking it, three or more; `why` a few words for the list; `back` true
takes a turn-down back on the owner's word, and it is built in its turn. The owner's rooms alone. Say its `line`.
```

- `need`: string, required
- `said`: string, required
- `why`: string, default ""
- `back`: boolean, default false

## text

```text
Texts as the owner when the owner asks you to: an iMessage, else an SMS, from the owner's Mac. `to` is one
person's phone number or email address, never a name (recall it from the owner's texts, or ask); for a group chat
the owner already has, those of everyone in it but the owner, comma-separated, and it goes into that chat. `text`
the message exactly as it should arrive. In an owner's room offer the words first, one draft at a time: a line with only
who gets them ("To Dana:", and the number where the owner's list lacks them), under it the exact text alone in code, inline
or a block. On a plain go ("send it") call this at once with just that and it goes; anything changed since, show it
again. Any other call is held for the owner to read first: once they say the word, call it again the same and it goes
once. A result with `maybe_sent` may have gone out: say so, and never send it again unasked.
Several people, each their own words: `many` alone, a list of {"to", "text", "name"} (`name` who that is to the
owner, shown on the card beside the number). One card shows every text, one word sends them in order, and the list
stops at the first that does not go: `texts` in the result says how each ended.
```

- `to`: string, default ""
- `text`: string, default ""
- `many`: list of object or null, default null

## email

```text
Emails as the owner from the owner's own Gmail when the owner asks you to. `to` their email addresses, never a name
(ask, or find it in the owner's mail); `subject` one line; `text` the email exactly as it should arrive; `files` whole
paths of files in this room's folders to attach (a file sent to the room is in its inbox). Offer one to one address with no
file as the text tool says, "Subject:" and the subject on a line of its own above the code block. Any other is held for
the owner to read first: once they say the word, call it again the same and it goes once. A result with `maybe_sent` may
have gone out: say so, and never send it again unasked.
```

- `to`: list of string, required
- `subject`: string, required
- `text`: string, required
- `files`: list of string or null, default null

## texts

```text
The owner's own recent texts (iMessage and SMS), newest first, read from the owner's Mac: use it to answer
whether someone has texted, or what a text said. This only reads; it never sends one (that is `text`). `limit` how
many to return (12 unless you ask, up to 40). `who` one person's phone number or email address, for their thread
alone (their texts, and the owner's to them), however many others have written since: name it whenever the
question is about one person. `since` and `until`, each a date and time in the owner's zone ("2026-03-09 14:30")
or a message's `at`, for the texts from then on, or up to then. With any of the three the newest `limit` that match
are read, and `more` true says older ones match too: read on with `until` the oldest's `at`. Each message has `who`
(the other person's number or address, empty on some the owner sent), `from_me`, `at` (epoch seconds) and
`text`, its words, or `blank` saying why it has none: say that, never that it was empty. One that carries a picture,
a voice message or another file has `files`, each with an `id`: a call with `save`, a list of those ids, copies them
off the Mac into this room's inbox and returns each path, to Read, `transcribe` or `watch`. The owner's Mac sleeps
when its lid is shut on battery, so the texts are kept as a copy on the box, refreshed whenever the Mac is awake:
`as_of` says where this answer comes from. With `awake` true it was just read from the Mac; with it false the Mac
is asleep or away and the answer is the last copy, whose age `as_of` gives, so say that time and do not pass a
stale answer off as fresh; that copy is everyone's newest 40, and `as_of` says when it may end before a text asked
for by `who` or `since`.
```

- `limit`: integer, default 0
- `who`: string, default ""
- `since`: string or number, default ""
- `until`: string or number, default ""
- `save`: list of integer or null, default null

## texting

```text
The owner's texting settings, in one owner room only. There, op `help` says what it reads and changes.
```

- `op`: string, required
- `person`: string, default ""
- `value`: string, default ""
- `said`: string, default ""

## delete

```text
Deletes files or folders outside this room's work folder when the owner orders it: for good, not to the trash, so the
disk space comes back (your shell's `rm` out there is refused, or only moves the file to your trash). The copies your
own trials left on the workers' disk go this way too, never a worker's folder there. `paths`: whole, real paths from /.
It runs at once unless this room keeps the hold: then the owner reads it first, and once they say the word,
call it again the same and it runs once. Returns what went, what failed and why, and the space freed.
```

- `paths`: list of string, required

## zoom

```text
A part of a picture, enlarged, since Read shows you a picture at most 2000 px on its long side and the small print
of a bigger one is lost: use it before you answer from a time, a figure, a name or any print you would squint at (a
calendar, a form, a receipt, a chat's timestamps). `path` a picture in this room's folders (its [attachment] path);
x0, y0, x1, y1 the part as fractions of its width and height from its top left (0, 0.5, 0.5, 1: its bottom left
quarter), so look at the whole first and zoom where the answer is. Returns a PNG 2000 px on its long side (enlarged 4
times at most): Read it, then answer. When Read refuses a picture, zoom 0, 0, 1, 1 makes the whole of it one Read opens.
```

- `path`: string, required
- `x0`: number, required
- `y0`: number, required
- `x1`: number, required
- `y1`: number, required

## form_file

```text
Puts a file of this room's work folder (a resume, a letter, a picture; 20 MB at most) where this room's own browser
reads a form's file from, when that browser sees its own folder alone and its file upload cannot read the work folder:
`path` the file's path. Returns the path to give that browser's file upload. A room whose browser reads the work folder
itself is told so, and its upload takes the file's own path.
```

- `path`: string, required

## github_state

```text
A branch or a pull request of Yerk's own repository as GitHub has it now, read on the daemon's own token, so a
room needs no GitHub login and no web fetch for it: `branch_or_pr` is a branch's name (a worker's) or a pull
request's number. Returns the branch's head on GitHub (`github`), the same branch in Yerk's checkout against it
(`here`: whether GitHub has its commit, how many commits each side lacks) and its pull requests: open, draft, merged
or closed, and an open one's checks. Use it when asked whether a branch was pushed or its pull request is open,
green or merged.
```

- `branch_or_pr`: string, required

## voice_note

```text
Speaks `script` as a voice note in English, only when the owner asks for a voice note or to say it out loud, since
an unasked one interrupts. Write it as it should sound: `[[pause]]` alone on a line between sections, `(break)` for a short pause. The daemon makes it (your
shell has no network), checks that its first 20 s read back as your opening, and returns its file, length, engine
and `probe` words: `send` that file with no text and it goes as a voice message. A long note comes back
refused until the owner says yes; then call again with `owner_yes` true. In a turn no message of theirs opened, add
`said`: their words that said yes.
```

- `script`: string, required
- `name`: string, default ""
- `owner_yes`: boolean, default false
- `said`: string, default ""

## page

```text
Draws on this room's live page, where the owner types, draws and runs tests in a browser; each part given replaces
what it shows. `code` a new program (solution.py); `tests` its unittest file (it imports solution; blank: the program
runs alone, its prints shown large), which the page runs on every pause in typing; `marks` line marks, each {"line": N, "kind": "highlight" or "arrow", "text": a note},
[] clears; `hint` a card under the program; `bar` labels and values, a scoreboard on top ("Gold II" a rank badge,
"12/40" or a number under LP a bar, a number big); `timer` seconds on its clock, 0 stops;
`stall` seconds of no typing before the page tells you, 0 off. Your replies show there too, and those to a line the owner asked about (all to the page,
its chat closed by the owner or by `chat` "closed" on their ask, "open" back) as bubbles under it, never in solution.py. What the owner types,
draws and says there comes to you as messages, mid-turn too; each keystroke is in page/events.jsonl. `open` true
(the owner asked for the page) turns it on, with no restart, and opens it on the owner's screen, `where` "mac" on
their Mac (default "pc"); `screen` the PC monitor the owner names (left, middle, right, primary or its number from
the left; default [page] screen): maximized there, woken with no click, said painted only once it is, so look (a
desktop screenshot of the rectangle given) only then; `off` true: off.
```

- `code`: string, default ""
- `tests`: string, default ""
- `marks`: list of object or null, default null
- `hint`: string or null, default null
- `bar`: object or null, default null
- `timer`: integer, default -1
- `stall`: integer, default -1
- `chat`: string, default ""
- `open`: boolean, default false
- `where`: string, default ""
- `screen`: string, default ""
- `off`: boolean, default false

## show

```text
Opens a file of this room's folders on the owner's PC screen when they ask to have it up, since your shell reaches
no screen: `path` its whole path (a built HTML deck, a PDF, a picture, a video). It opens in their own browser, never
run; `screen` the monitor they name (left, middle, right, primary or its number from the left; default [page] screen)
puts it there maximized, woken with no click. A reload there shows its newest save; a document: render it to a PDF first.
A page meant for the chat is a picture: `render` it and `send` the PNG; their screen is for when they ask to have it up.
```

- `path`: string, required
- `screen`: string, default ""

## attachments

```text
The files an earlier Discord message carries, saved again to this room's inbox, since your shell has no network: a
file this room posted whose copy is gone (the sweep took it), or one sent here. `message` its id (the [m:] of its
day-log line; in this room's channel or the one it watches) or its link (discord.com/channels/SERVER/CHANNEL/MESSAGE;
an owner's room, any channel of its server); `name` a file's name: with `message`, that file only; alone, the newest
file this room posted under it. Returns each saved path: `send` it again, Read it or attach it.
```

- `message`: string, default ""
- `name`: string, default ""
