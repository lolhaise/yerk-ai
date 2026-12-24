### quiet-runs-2026-12-23 (a script job's run that has nothing to say leaves no folder, and an erase counts runs, not files)

- A script job's run that ended well and said nothing left a folder of two empty files for 14 days. A job that runs every minute
  leaves 1,440 of them a day, and one install with sixteen such jobs held over half a million empty files. Now such a run takes its
  folder along as it ends. Its ledger row stays and says the run was and how it ended, so `yerk status`, the doctor, the failure
  count and the morning diff read as before.
- Every other run keeps its folder as it did: one that failed or was cut, one that printed anything (a word on its error stream
  too), one that left a file of its own there, and one whose words are not delivered yet or are held.
- The folders that stand from before go in the nightly sweep, deleted where they stand: in the trash they would be the same files
  for a week more. A folder goes only where the ledger's row says its run ended well and said nothing, and only when both files are
  empty as they are read then. It is the last thing a sweep does and takes five minutes a night at most, so the first night holds
  up nothing else; the rest goes the next nights. The sweep's own lines call them `empty_runs`.
- `yerk room erase` said "files of its workers and job runs" and a number in the tens of thousands of a room used for an hour, which
  reads as that many files of the person's. It says "runs of its booked jobs and workers" now and counts each run once, however
  many files it left.
- After an erase the room no longer reads "saved logins: 1". Serving a room again makes an empty file for its browser, and an empty
  file is no login. A file with anything in it counts until it is gone, as before.
- An erase no longer trips over the folder of a run that goes while it is looked at.
- **Upgrading:** nothing to do. A script of yours that starts something meant to write in `$YERK_JOB_DIR` after the script itself has
  ended should write a file there first, or write elsewhere: with no file and no word the folder goes with the run.
