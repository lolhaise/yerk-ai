### shared-bot-relay-2026-12-09 (nothing changes for you yet: the relay of the shared Yerk bot is in the repository to read)

- A later change lets a new person add one shared Yerk bot to their server with a link, in place of making a Discord bot of
  their own. This is the part that will stand between Discord and their computer, `yerk_ai/relay/`, run as `yerk-relay` by
  whoever runs that bot. No Yerk talks to it yet, it runs nowhere, and a bot of your own stays a way in and never uses it.
- What it holds: a file with the bot's token, and one table, `servers.json`, of which server belongs to which computer (a
  server's id, a hash of that computer's key, a hash of the id of the person who paired it, two dates). It keeps no message
  and logs none, and no name or id in a log line.
- Its tests fail if a message is ever kept or logged, or if one server's events, calls or posts ever reach another's: by a
  forward hidden in a file's form, by a post sent under another's number, or by a call held open while the server is unpaired.
- They fail too if all of them together ask more of Discord than the bot that everyone shares can bear, if one server takes
  another's turn toward Discord or more of the relay's memory than there is for everyone, or if one person has more than three
  servers: a busy one waits for its own turns and loses nothing. Beside a hundred servers that ask for all they may, a call of
  anyone else's took 1.6 seconds and none was lost. What the machine it runs on has to do for that is in its README.md.
- **Upgrading:** nothing to do.
