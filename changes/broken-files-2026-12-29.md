### broken-files-2026-12-29 (a deploy onto a broken settings file, a page that never answers, and five quiet ends, mended)

- **No deploy restarts yerkd onto a settings file it cannot start from.** A deploy looks at yerkd.toml, rooms.toml and accounts.toml as it begins, and
  again right before its restart, which can be hours later. One that does not parse, or that a start would refuse (a `people` that is no list), ends the
  deploy: nothing moves, yerkd runs on, and the card says which file it is and at which line, never a word of it. The need whose deploy meets one is not
  held: its deploy is asked for again once the file is mended, and until then one line in the machine room says what it waits for. A rollback runs all the
  same, and its card names the file. Before, the new yerkd met the file alone and did not come up, the rollback started the old one on the same file, and
  every room was down until somebody mended it.
