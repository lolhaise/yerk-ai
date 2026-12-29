### broken-job-asks-2026-12-28 (a job that breaks asks the room that booked it)

- When a job's run fails, times out or is cut, the job's own room now gets one turn that says why: the job's name, when it ran, the reason its run
  left, the command or message it was booked with, and its folder. The room mends the job and sets it going again, does its work, or says in a
  sentence or two what it needs from you; for a passing outage it says nothing. Before, the only word was one line in the machine room, so a watch
  with a fault in its own command could fail at every run and the room that promised its word never knew.
- A room is asked at the first failure of a streak, and at most three times in 24 hours for one job's name. Several jobs that break together, as at a
  restart, are one turn. A restart before the turn, or in it, asks again; one after its reply does not.
- What a run printed before it failed goes in that turn too, up to 4,000 characters, for a job that tells or announces. Before, it was dropped: a
  watch that found what it was set to find and then ended with an error told its room nothing. A `silent` job's output stays in its folder, and so
  does that of a streak's later failures.
- Never asked: a room that answers anyone but you, the machine room about its own job, a run a person stopped, a repeating job's run that a restart
  cut (it comes round again), and a cut run whose job has run again since. A one-shot that was cut is asked about, since nothing runs it again.
- Yerk AI runs nothing again by itself, and the turn tells the room never to hide a job's failure and to look first at what the failed run did.
- The machine room's line, its edit on each later failure and its "ok again" are unchanged.
- **Upgrading:** nothing to set. `repair = false` in a job's table keeps its room out of it, and the jobs list says so. A job that was failing before the
  upgrade asks at its next new failure, not in the middle of the streak it is in. A one-shot's run keeps one more file in its folder, `.booked.json`,
  what it was booked with: an agent job's from its start, a script's when it fails.
