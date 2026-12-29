### timers-stay-2026-12-29 (a jobs file that does not read or was emptied takes no timer out, a restart knows which pictures a turn had opened, and five quiet ends, mended)

- **A jobs.toml that does not read, or that something emptied, takes no timer out.** With one bad bracket in it, or no bytes left in it by a full disk, the next sync
  took the timer of every job out. A room's schedule tool did, and answered that it had removed the one it was asked for; so did a one-shot at its own end, with
  nobody asking. Now no timer is made, changed or taken out from a file that does not read, nor from one that is empty, gone or names no job while two or more
  timers made from it stand. That holds on every road: the schedule tool, `yerk jobs sync`, `yerk schedule`, `yerk setup` on and off, a one-shot's end and one
  stopped by hand. Whoever asked is told what is wrong with the file, its line where it does not read, and that nothing was added or removed. With the file put
  right the next sync is a plain one, and takes out the timer of a one-shot that ended meanwhile. `yerk doctor` names an emptied file as it names one that does not
  read, and a start of yerkd on either forgets of no job who it was set for. To end every job on purpose, take each out by its name: the last one's timer goes with it.
- **A turn that a restart cut is not sent back for pictures it had opened.** Only a room's process knew what it had opened, so the next one was told at the end of its
  reply that it had never opened the pictures it had read and filed: a finished reply was sent back, the pictures opened again and the reply written twice. A picture
  filed with `seen`, a recording with its transcript, and a video with its frames and its transcript count as opened now, by the files they left. What was never
  opened, or read and not filed, is asked for as before.
- **Two that open the ledger at one moment never trip over a new column.** After an update that adds one, yerkd's start and a timer's command could both find it
  missing and both add it, and one of them died of it (`duplicate column name`). What is missing is looked for again and added in one write transaction. An open
  that misses nothing takes no write lock, as before. On a ledger that is new, or put back from a copy, one of two could also be told `database is locked` as both
  switched it to its write-ahead log: it asks again.
- **A job's worker that somebody stopped before its unit had started is told as stopped, once.** Its run read `did not start`, the machine room had that line behind the
  stopped one, and the job's room was asked to see to a job that a person had just stopped.
- **On a yerkd.toml that does not read, `yerk room erase` and `yerk mail-watch` say so, with the line.** They took it for an empty one and said that [erase] rooms names no
  room, and that [gmail] has no user. Their exits are as they were. `yerk recall-bench` ends with 1 on such a file and no longer with 2, which its weekly unit counts
  as an install with no question set: the unit fails.
- **`yerk doctor` calls a number of [texting] none only where texting's start does.** It said `not a number above 0; texting stays off` of a 0 and of a number in quotes for
  all ten of them, and the start takes both for seven. One function reads each of them now, for the start and for the doctor. And `parallel = inf`, which ended the
  start of yerkd, keeps texting off as any other that is no number does.
- **The guide's paragraph on the abilities holds no figure**, so no change that adds or builds one has to write it again: `yerk abilities` counts them.
