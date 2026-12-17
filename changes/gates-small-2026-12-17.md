### gates-small-2026-12-17 (a script put on a timer asks for a mail, a text or a payment as a command does, and a list of folders no delete ever takes)

- A script job is read as it is booked, by the same rules that read a shell command: a mail, a text, a payment or a rule of your own
  in its line waits for your word, the whole line shown. Your standing word for jobs booked in another room never covers one.
  Before, only the booking was looked at, never what would run. Jobs already booked, and those written by hand, are as they were.
- `[deletes] keep` in yerkd.toml: paths no delete takes, whether a room asks for it, you approve it or the room deletes unasked.
  `"~/projects"` keeps the folder itself, and `"~/projects/**"` all that is in it too. Your home's `.ssh` and `.gnupg` are kept with no
  entry. A list that is not whole paths stops the start.
- A worker is never briefed from a key file: the daemon reads a brief's file itself and copies it where the room reads it.
- On WSL the whole disk is mounted a second time (`/mnt/wslg/distro`), and a worker of one of your rooms could read there what its
  unit hides. That mount is shut to it. A room with people and its workers never saw it.
- **Upgrading:** nothing to set. If your rooms delete without asking (`delete-outside` in `gates_off`), name the folders you would never
  want gone in `[deletes] keep`.
