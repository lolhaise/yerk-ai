### flaky-tests-2026-12-23 (a paste of comments on the live page no longer holds the other rooms, and the tests that failed by luck are mended at their causes)

- On a room's live page, a paste with many `#` comments wrote the whole chat file again for each of them, 60 times, on the one loop
  every room's hooks and tools wait on: seconds on a busy disk. It is written once for them all now.
- The copy of a session a room compacts off to the side has its own id from the moment the room holds it. It was given one as its
  process started, a moment later, and for an instant it carried the live session's.
- A web page that ends the thread it is read in is never read on the room's own web server any more. On a busy machine the thread's end
  could be heard before its word that it had begun, and the page was then read in place, where a slow one holds every other call.
- The shared bot's relay tells a call past its turn the wait it means: 0.2 seconds was told as 0.201 on many readings of the clock.
- The tests: a test waits for the very thing it reads next, reads what code costs as its own thread's work, and is over only once its
  rooms' turns and copies are (CONTRIBUTING.md says it in a sentence). The stand-in for Claude Code no longer misses a line that
  landed in one read with the line before it.
- **Upgrading:** nothing to do.
