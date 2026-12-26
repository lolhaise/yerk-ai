### minute-burst-2026-12-25 (Yerk hears you at the top of every minute, however many checks start in it)

- On an install with many script jobs due every minute, the daemon stood still as the minute turned, for a second or more and
  now and then for 17: nothing you sent was heard and no card moved. It no longer does. With 32 such checks at once on a
  ledger of 400 MB it stood still for 1.4 s, and for 4 to 12 s when one of them had found something; now for 0.02 s at the
  most, in the first minute after an update too.
- A check with nothing to say no longer asks the daemon anything, and costs about a tenth of the CPU it did: its run starts
  without loading Yerk whenever its job is as it was at its last run, and writes its own row. One with something to say, one
  that failed and the first good one after a failure go the way they always have.
- The longest stops were one question. A watch that found something had its whole past read, every run it ever made, to see
  whether an earlier finding still waited. That question, what a watch was told in the last hour, a stop by hand and a
  start now read only the runs they are about.
- What a job does is as it was: its time, its cap, its output and where that goes, its `wakes`, its alert, `yerk jobs`,
  stopping one by hand. A check that finds nothing while the daemon is down is no longer kept as undelivered, and its unit
  no longer reads failed, since it had nothing to deliver.
- `python tests/minute_burst.py --scratch DIR` plays such a minute against a daemon of its own and prints what it cost.
- **Upgrading:** nothing to do. The first start adds three small indexes to the ledger, a few seconds once on a large one;
  the release before reads the ledger as it did.
