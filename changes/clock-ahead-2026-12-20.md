### clock-ahead-2026-12-20 (a time written ahead of the clock is told the time now)

- A room is handed one `[clock]` line as its message comes and nothing after it, so a turn that runs on for minutes keeps
  only a guess of the time. In one install a room's turn ran on for minutes, and one command near its end wrote a work note
  whose steps were set down at clock times a few minutes ahead of the clock, with a length of time worked out from them: the
  steps were real, their times were guesses that ran ahead.
- Now a room's call that writes a clock time more than one and at most sixty minutes after now (a command, a file it writes
  or edits, the memory tool's line, a scheduled job's text) runs as it would have, and the hook that runs the gates answers
  it with one note beside its result: the time now, in the `[clock]` line's own form, and that a time set down as passed is
  one read from a clock, a length of time two such reads apart, and a time planned ahead stands as it is. No refusal, no
  red row, no line in the room and no gate row in the ledger; the journal says `a time N min ahead of the clock` for each.
- Only the text a call writes is read: a command, a Write's content, an Edit's new text less a time its old text holds, the
  memory tool's `text` and a job's `what`. Never a code file's (by its extension), a job's `when`, a memory line's `due` or
  `until`, a post, a question or a brief. A time inside a link or an inline code span, a shell line's words after `date `,
  a length of time, another zone's time, a zone's offset after a time (+05:30) and one with another day's date beside it
  are left out; an hour 1 to 11 with no AM
  or PM is the nearer of the two to now, and 0:05 written at 23:59 is six minutes ahead. One minute ahead is a second
  rounded up and gets nothing; past an hour is a plan.
- A call a gate has a word on (a hold, a refusal, a delete moved to the trash) gets that word alone. A command with no
  description that writes a time ahead gets both notes in one answer, the description's first.
- mechanics.md's `[clock]` sentence gets one clause: it is the time the message came, and a call that writes a later time
  is answered with the time now.
- What it costs: a call that writes no such time is answered as before and starts nothing; the text is read whole in a
  linear pass, a million characters in about a tenth of a second. The note is 266 characters on a Saturday.
- The tests: 16 new in tests/test_gates.py (the work note, a block's heading, a plan, a link, a version number, the grace
  and the ceiling, a date beside a time, both notes at once, a hold's own word, the fields never read, the note's words,
  the mechanics line, a long text with no time, the room's zone, midnight, a zone's offset). 16 breaks of the change, 16 red.
- **Upgrading:** none: no install acts.
