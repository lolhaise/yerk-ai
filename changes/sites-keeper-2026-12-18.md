### sites-keeper-2026-12-18 (one keeper for every job site this connection reads: a wall met by one reader rests the whole site for all of them)

- `yerk sites` is a new command, the keeper for outside site families. A family is every host one wall stands in front of
  (Workday's three domains are one, then Greenhouse, Lever, Ashby, SuccessFactors, Oracle's cloud, SmartRecruiters,
  BambooHR, Taleo, iCIMS, UKG, Rippling, Workable, Breezy, JazzHR, LinkedIn, Indeed and Glassdoor). A batch asks it once
  before it starts (`ask`) and gets one line back: go, with how many requests and the pace; wait, with when; or no, with why.
- A 429 or a robot check met from this machine by any reader (`tell`) pauses its whole family for every reader: until
  04:00 the next morning and at least twelve hours, or 72 hours when the family's last pause ended less than a week ago.
  Only the owner or the room that owns the families lifts a pause, with a reason. A 403, and a wall met on a remote paid
  rung, are kept and pause nothing.
- A family with a nightly budget in the private settings (`[sites.FAMILY] per_night`) is kept: asks past what is left of
  the night (04:00 to 04:00) are answered no. An ask over the family's `large` waits for the owning room's `grant` or
  `refuse`, which `yerk sites pending` prints as one line for it; a standing grant answers the same caller's same ask every
  night after inside its window, and the owner or the owning room may seed one with no ask.
- A night's budget is spent by what the keeper grants. A batch's report at its end (`done`) is kept, what it sent and the
  429s and checks it met, and hands nothing back to the night, so no order of calls reads a kept family past its budget.
- `grant ID` and `refuse ID` name who answers, `--by owner` or `--by` the owning room's name, as `lift` does: any other
  name is refused and the ask is left as it was. The ask keeps who answered it, and a standing grant made with the grant
  keeps that name as its giver.
- A person's application is never refused or slowed: the room's browser only tells the keeper it is on a family's site
  (`inflight`) and where it names a check, each on a side road nothing waits on, and the keeper's batches for that family
  wait while it is there and ten minutes after.
- The web add-on reads the keeper's `now.json` and nothing else of it: a page whose family is paused goes straight to the
  remote rungs instead of trying from this machine first. The add-on runs the command only when its table's env names
  `YERK_PYTHON`, the Python that runs Yerk AI; with none it tells nothing. It also looks for `keeper.off` beside `now.json`
  at each read: once the switch is touched, or `now.json` says the keeper is off, no family reads as paused or held for
  an application, without waiting for a command to rewrite the file.
- The keeper's database, `<state>/sites/keeper.sqlite` (and its `-wal` and `-shm` files), is readable by its own user
  alone (0600) from the moment it is made, in a folder only that user opens (0700), as `now.json` is.
- Every reader's own rules stay as they were under it: the 24-hour rest of a host and the minute caps among them.
- With no `[sites]` table, or with the file `<state>/sites/keeper.off`, the keeper is off: every ask goes and every tell is
  kept and pauses nothing, so an install that sets nothing runs as before.
