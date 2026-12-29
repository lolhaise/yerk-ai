### broken-files-2026-12-29 (a deploy onto a broken settings file, a page that never answers, and five quiet ends, mended)

- **No deploy restarts yerkd onto a settings file it cannot start from.** A deploy looks at yerkd.toml, rooms.toml and accounts.toml as it begins, and
  again right before its restart, which can be hours later. One that does not parse, or that a start would refuse (a `people` that is no list), ends the
  deploy: nothing moves, yerkd runs on, and the card says which file it is and at which line, never a word of it. The need whose deploy meets one is not
  held: its deploy is asked for again once the file is mended, and until then one line in the machine room says what it waits for. A rollback runs all the
  same, and its card names the file. Before, the new yerkd met the file alone and did not come up, the rollback started the old one on the same file, and
  every room was down until somebody mended it.
- **A web page with a frame that never answers no longer holds up every browser call.** After each call in a room's browser, Yerk looks for a robot
  check's box in every frame of the page. The frames have one second now, all of them at once, and one that gave no word is not asked again until that
  word comes after all, it has a new document or the page is loaded anew. A box in any other frame is found and ticked as before. Before, one such frame
  held each call 15 seconds. The browser's own server waits on such a page too, up to 30 seconds for its picture of the page, and that is as it was.
- **A yerkd.toml that does not parse leaves /status answering.** /status and `yerk status` say at which line it is, and all else as ever, read from the
  settings yerkd started with. The line is gone at the first ask after the file is mended. A deploy or a setting's restart that waits meanwhile ends at its
  next look and says that line, and `yerk setup list` says it and lists what does not hang on that file. Before, there was no status and no list, and what
  waited did so for an hour and gave up with only "yerkd not answering".
- **A script job's run whose end was never handed over is told at the next start.** What runs a job can be killed right after it wrote how the run ended,
  before it said so. One that failed is said now as it would have been then, in the machine room and to the job's room; one that ended well has its output
  posted late; one with nothing to say is closed. A runner that is still at it is left to say so itself, and a run that ended more than a day before is
  closed with no word. Before, no start ever found such a run.
- **An agent job whose worker waited in line and then did not start tells its room**, as one that is refused at once does: the room gets the turn a failed
  run gives, once a streak, and what a one-shot was set to do is kept in its run's folder, to be run again. Before, the one word of it was a line in the
  machine room, and a one-shot was gone.
- **A need whose deploy was killed goes on.** What yerkd runs once that deploy's unit is over decides: the need is live when that holds its change, and
  else its deploy is asked for again, said once. The deploy's row reads `killed`. Before, the need stood deploying for good, and no other need was deployed
  for two hours.
- **A sweep started for a full workers' disk frees that disk first**, by the same rules, and then does the rest. It has an hour, where it had 15 minutes.
  One that is stopped says what had gone by then, and fails. Before, that disk came near the end: on a slow one the sweep was cut with nothing of it done,
  and said nothing of what it had taken.
- **Upgrading:** an install with a copy of its own of units/yerk-retention.service keeps the 15 minutes until the new file is copied over it
  (`cp units/yerk-retention.service ~/.config/systemd/user/`, then `systemctl --user daemon-reload`).
