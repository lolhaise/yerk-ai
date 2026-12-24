### job-unit-stays-2026-12-24 (a one-time job that did its work no longer reads failed)

- A one-shot's run takes itself out of the jobs file as it ends, and its unit's file went with it, before the reload that follows. With
  the file gone systemd put the run, in its last second, on its own start limit of 90 seconds, and killed it as late. So every script
  one-shot that ran longer than that stood in `systemctl --user --failed` though its result was in and told, and a real failure was lost
  among them. The run keeps its unit through that reload now, and drops the file last.
- A script job removed while a run of it goes keeps its unit until that run is over, by the next sync at the latest, and is not killed.
