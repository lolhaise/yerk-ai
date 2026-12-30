### minute-spread-2026-12-29 (Yerk no longer stands still as the minute turns, takes your message a second sooner, and reads its own rows alone)

- **Each repeating check starts at its own second.** On an install with thirty checks due every minute they all started in the same second, each writes its row into the
  ledger, the write lock went from one to the next with no gap, and yerkd waited behind them: for a second or two of many a minute no message was picked up, no card
  moved and every tool call waited. Now the timer of a script job that comes round by the minute (`*:0/1`, `*:0/5`, `*:15`, `8..18:0/10`) has a delay of its own under
  50 seconds, given by systemd from its name and the same every time, so its runs stay as far apart as they were. On a copy with 32 checks that work as an install's do,
  held to two cores, yerkd stood still for up to 1.9 s with all of them on the mark and for 0.02 s at the most with the spread. A job's name, its time, its cap, its
  output and where that goes are as they were, `yerk jobs list` says the second it runs next, and a job at a clock time of the day, one with seconds of its own, a
  one-shot, a note and an agent job keep their second.
- **Your message's turn waits for no signal.** Its turn began only once Discord had answered twice, for the typing signal and for the eyes on the message: about a
  second of each message. They go out as it is taken now and nothing waits for them, not even the turn's end. What Discord answers late stays right: no eyes on a message
  that was answered, no typing in a room whose turn is over. Messages keep their order.
- **No question reads a whole table of the ledger.** Which files went out for a message was looked up over every delivery there is, a room's last reply over every
  delivery of the room, on each message of yours, and what a room last said and what a cut turn did over all the cards' edits and all the gates: up to ten seconds off a
  busy disk, with yerkd standing still. Each reads its own rows now, with the same answers.
- **The schedule tool asks systemd about the job at hand.** An add or a remove had systemd check the calendar line of every job on file and read all its files again
  twice. It checks the one job's line and reloads once. Another job's timer that is missing, left over or not as its job reads now is left as it is and named in the
  answer; `yerk jobs sync` goes over all of them, as before, and is faster by a reload a timer.

**Upgrading:** run `yerk jobs sync` once: it writes the timers of the jobs that come round by the minute anew, and until then they go on starting on the mark. A script that
goes by the clock's own second (runs until second 55, say) should go by its own start instead.
The first start adds three small indexes to the ledger, a few seconds once on a large one; the release before reads the ledger as it did.
