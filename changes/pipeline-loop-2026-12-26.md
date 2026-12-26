### pipeline-loop-2026-12-26 (Yerk no longer stands still every two minutes, a job whose run was killed says so, and the replay no longer doubts itself at every deploy)

- With `[needs] at_once` above 1 and some months of needs on file, the daemon stood still every two minutes, for a third of a
  second to nearly a whole one and now and then for three: nothing you sent was heard meanwhile and no card moved. It counted
  the needs under way once for every need on file, and read the whole file for each count. With 172 needs it now stands still
  for 0.02 s at the most. What it decides, starts and says is as it was.
- A script job killed together with the part of Yerk that runs it, as the kernel does when memory runs out, read as running
  until yerkd next started past the job's time limit, and nobody was told. It is now closed within three minutes and said as
  any failed run is, once; a job that dies so every time has its one line edited. The checks that run every minute cost what
  they did: a minute's look asks systemd nothing unless a script has run for two minutes.
- `yerk replay`, and a deploy's card, read "not to be believed" whenever a call of the week copied or moved a folder that holds
  a file Yerk guards: the replay runs where your folders cannot be seen, so it could not tell whether the file was there. It now
  asks both versions those calls once more, told whether it is there and what kind of thing it is, never what is in it. What it
  still cannot know, such as what a file holds, is a reason as before.
- **Upgrading:** nothing to do. The deploy that brings this is itself still replayed the old way.
