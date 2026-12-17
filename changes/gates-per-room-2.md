### gates-per-room-2 (mail and texts wait for your word by every plain road, your rooms delete what you order without stopping, and a room with people's files are closed to every other room)

- Mail is held apart from other messages, in every room: an add-on's mail tool that sends, replies or forwards, by its own name
  (`mail-out`) or by its `action` (`mail-action`). `message-out` holds every other message as before, but a tool whose own name
  is reading words alone passes now in every room: a browser's console messages, a list of messages, one read. Any other word
  in the name (`browser_send`) and it holds. A text through an add-on's own tool is held by name too (`text-tool`).
- The shell's plain roads to mail and texts are held in every room: a mail program, or SMTP code in a one-liner (`mail-cli`), and
  Messages driven by `osascript` (`text-cli`), over ssh too, by its whole path or after a pipe. A script file, a heredoc's body and code built at run time are not read.
- In an owner room whose `gates_off` names `delete-outside`, the `delete` tool runs at once, with no hold, and a plain `rm`,
  `unlink` or `trash` outside the work folder is moved into the room's own trash, at `outside/` and its whole path there, emptied by
  the nightly sweep. What was refused stays refused, its backups now with it: Yerk AI's own folders, the home, a top folder, a mounted disk, a link on the way.
  A room that keeps the rule, and every room with people, is as it was.
- A room with people's own files (its state folder, its layer, else the persona, rulebook and voice files it names) are written by
  that room and Yerk's own tools alone: a write into them by another room's shell or file tools, or by an owner room's worker, is
  refused, a delete of them too, wherever the layer is. Reading them stays free.
  A room with people that tries is told only that it is outside its own folders, never whose it is.
- While a person's turn runs or the memory index rebuilds, code given to an interpreter (`python3 -c`, `node -e`) that writes a
  start-up file is refused, as a redirect or a `cp` onto one was.
- An owner room that is not sealed reads the memory folder with Read, Grep and Glob, whatever its layer; those reads were refused, a
  red line on its card each time, while its shell read the same files.
- yerkd.toml `[gates] off` is read no more: it drops nothing in any room. The start's log and the doctor name the key while it is there.
- **Upgrading:** nothing to set for the new rules: `mail-out`, `mail-action`, `mail-cli` and `text-cli` hold in every room from the
  restart and never belong in `gates_off`. An owner room whose `gates_off` already names `delete-outside` deletes what you order
  outside its folder with no hold from then on; take the name out of the list to be asked each time. If yerkd.toml still has
  `[gates] off`, every rule it named holds again: put its names in rooms.toml `[defaults] gates_off` and delete the key.
