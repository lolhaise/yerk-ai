### doctor-fix-brief-2026-12-28 (a fix worker is given the whole cold read, and a finding a turn has taken is not waiting)

- A cold read of a need's pull request that says `fix first` starts a fix worker. Its brief held the first line of the
  read's report alone, cut at 200 characters, so a finding further down was missed or guessed at. The brief now names the
  report's file and asks that every finding in it is fixed or answered.
- One such finding is fixed here: a message holding the words `HTTP Error 403` alone, which any page can answer, was
  handed the entry on YouTube videos.
- A builder's brief asked for the pull request's number by `gh pr list`. Its pull request is opened from outside its run,
  so there was none to list, on a machine with `gh` or without. The report's first line names the branch.
- A worker on the workers' disk was told to keep what must outlive it in "a folder of yours holding a file named KEEP",
  and one put the file at its own folder's top, where nothing reads it. The line says a folder inside it now.
- `yerk doctor` said a room's findings waited for its turn while the room was in the middle of answering them: a run
  reads undelivered until the turn that has it ends, and such a turn can take an hour. Only what no turn has taken counts.
