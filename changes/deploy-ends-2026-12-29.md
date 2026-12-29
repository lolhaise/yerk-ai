### deploy-ends-2026-12-29 (no setting's restart onto a file yerkd cannot start from)

- **No restart onto a settings file that yerkd cannot start from.** While yerkd.toml, rooms.toml or accounts.toml does not parse, a `yerk setup` change,
  a new room and a room's own `config` restart begin no restart, and whoever asked reads which file it is and at which line, never a word of it. A file
  that breaks while a restart waits ends that restart, and yerkd runs on. Before, a broken yerkd.toml was read as an empty one: the restart came at
  once, over whatever was running, and yerkd did not come up again.
- **Upgrading:** nothing to set.
