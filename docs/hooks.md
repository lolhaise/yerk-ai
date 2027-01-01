# Hooks

The hooks block of a room's --settings file (written 0600): every event a command hook, curl posting the event's JSON to the daemon with the process's token as its secret header, read from `header` (the 0600 file the daemon writes beside it), never on curl's command line, which /proc shows every local user while a hook runs. Never `type: http`: Claude Code 2.1.301 sends those through a sandboxed room's network proxy, which refuses the daemon's loopback port with 403 (2026-10-19, 389 silent refusals in two rooms). Resume is out of SessionStart's matcher: no reset. PreToolUse is the gate, and a gate that cannot be asked refuses: Claude Code carries an action out when its hook fails unless the hook blocks, and on that day the 170 gate calls among those refusals each let its action through. So the gate's curl gives up at 8 s, inside the hook's 10, and any failure of it exits 2 with GATE_DOWN, which blocks the call and tells the model why; `onFailure: block` (Claude Code 2.1.295 on) blocks a hook that Claude Code itself had to end. No other event blocks on a failure: a lost message or a turn that cannot end is no gate. PreCompact alone asks the daemon nothing: it prints `focus`, a file written beside the header, and only for `auto`, since a /compact of Yerk AI's own carries that text already. An exit of 2 would block the compaction, so whatever goes wrong with the file it prints nothing and exits 0.

Written by `yerk docs own` from yerk_ai/hooks.py (EVENTS, settings_for); change those and run it again, never this page.

## UserPromptSubmit

Timeout 10 s. It adds the per-message parts: the clock line, the metadata line, in an owner room where the owner's phone last was (location.py, capped at `place`; never on a person's message), in the [texting] report room while texting is dry or live its own block, the rules, persona and voice lines changed since the session last looked (context.news) and the topic rules the message names (context.topics), together capped at `rules` (uncapped: the whole lines that fit, the rest with the next messages), and the recall part (render_recall: what is not on file, the owner's people and things the message names with their best lines, the best hits of a question about the owner's past, then this room's lines of the last 14 days on its topic, capped at `recall`), then in an owner room whose layer keeps taste.jsonl the owner's rated replies (taste.py, capped at `taste`); every assembly goes to the room's assembled.jsonl, and a message that is the approval word from an approver approves the room's held action, and in an owner room a new message that is a plain go-ahead ("send it", "go", gates.is_go) said next its one held text or email. An uncapped install ([limits] uncapped) holds no part to its line: past Claude Code's 10,000 the text is cut at a line and its last line names the file holding it whole.

## Stop

Timeout 10 s. It runs the rule checks, no judge, each bouncing the turn once: an image never read, a voice note never transcribed, a video never watched or a picture never filed; a turn ending with nothing visible; a final text that only reports a filing; a final text that tells back a filing it made (Filed, Logged, the rule restated); a final text opening with a note to itself before the answer; a status board in a room with people; in any other room, a mark the install retired ([gates] retired_marks; none by default); a fenced block posted on an earlier day; the sheet rule; the person and quote rules; a person's message folded into the turn that the final never names. The evidence rules after a reply only log (shadow rows).

## PreToolUse

Timeout 10 s. It runs the gates in order (gates.py): hardline, trash (a delete rewritten into the trash), restart, people files (a write into another room's, one with people), approval; ahead of them all, a step on a browser's page (gates.ACTING) that comes after one that failed or was refused in its message on that server is refused, with one line for the model, and so is any call there after one of its message that ran into its time limit (gates.paged); a call the daemon gave no answer for (down, slow past 8 s, an error) is refused, never run, with one line for the model; a command no gate has a word on that came with no description, all its row on the card can say, runs and is asked for one beside its result; a call that writes a clock time later than now runs and is told the time now beside its result.

## PostToolUse

Timeout 10 s. It times the call into the tool_times ledger, and a result holding a character a screen does not show (a TAG character, a bidirectional control: hidden.answer) it answers with that result, in its own shape, without them, which the model reads in its place; a result with none goes on as it came; beside either, once, that the kernel stopped processes of the room's for memory (words.ROOM_KILLED, or ROOMS_KILLED where the line met was the one over all rooms), that its cap on processes refused a start (words.ROOM_REFUSED), or in place of both that a command of it kept starting copies of itself and was ended (words.ROOM_STOPPED), which its next message says when no call came after; and beside the very call whose kill, pkill or killall the room's own signal wall refused (Yerkd.refused_told), that the process is not one this start of the room started and nothing is broken, with the command that ends one an earlier start left, where the room's shell can run it.

## PostToolUseFailure

Timeout 10 s. It times the call, marks the message of a step on a browser's page, whose later steps there then do not run (nor any call there after a time limit), and a rewritten delete whose trash command failed is ledgered with one line for the room; beside the error, the same lines on processes stopped or refused, and the same on a refused kill.

## ConfigChange

Timeout 10 s. It writes the tamper row (who, what, when, the hashes before and after), never blocks.

## SessionStart

Timeout 15 s, on startup, clear, compact. It re-adds the recall pack after a `compact` (not to a copy of a session whose first message carried it) and lets the topic rules ride again and what changed since the session's start be told again (uncapped: the pack whole and the topic rules the session start did not carry that fit, each told once); after a `startup` or `clear` that replaced a session which had answered something, it posts the reset line.

## PreCompact

Timeout 10 s, on auto. It gives a compaction Claude Code makes itself inside a turn the text Yerk AI's own carry after /compact (the room's compact_focus, else words.COMPACT_FOCUS), which Claude Code adds to its summary's instructions: printed from the file the daemon writes beside the token's as the session starts, the daemon not asked; with that file gone it prints nothing, and it never stops a compaction.
