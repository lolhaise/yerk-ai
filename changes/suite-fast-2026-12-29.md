### suite-fast-2026-12-29 (Yerk AI's own tests cost nearly a third less, and a room with a shell starts sooner on a full home folder)

- **A run of the tests takes 30 percent less processor time, every test kept.** Each change waits for one whole run of the tests, which had grown from four
  minutes to ten in twelve days. Where each second went was written down and the causes mended from the largest down: a wait of 150 seconds for
  a memory index that never came in one test, a database built column by column in 4,600 tests, the same large files parsed again and again, a
  table that grew from test to test. No test was dropped and none checks less.
- **A room with a shell starts sooner where the home folder is full.** Before each start Yerk AI lists what that room's shell may never touch. It
  compared every folder with every other and followed every name to where it leads; it now follows links alone and looks each folder up once. On a
  made-up home of 460 entries that took nearly six seconds of work a room, and takes a sixth of a second now. The list is the same, in the same order.
- **The size limits are read once.** `budgets.toml` was parsed anew each time a room started or a file was sent, 11 milliseconds each time. The same
  text is now parsed once, and a file that changed is read anew at the next look, as before.
- **Upgrading:** nothing to do.
