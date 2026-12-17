### shared-bot-relay-2026-12-09 (nothing changes for you yet: the relay of the shared Yerk bot is in the repository to read)

- A later change lets a new person add one shared Yerk bot to their server with a link, in place of making a Discord bot of
  their own. This is the part that will stand between Discord and their computer, `yerk_ai/relay/`, run as `yerk-relay` by
  whoever runs that bot. No Yerk talks to it yet, it runs nowhere, and a bot of your own stays a way in and never uses it.
- What it holds: a file with the bot's token, and one table, `servers.json`, of which server belongs to which computer (a
  server's id, a hash of that computer's key, two dates). It keeps no message and logs none, and no name or id in a log line.
- Its tests fail if a message is ever kept or logged, if one server's events or calls ever reach another's, or if one
  computer asks more of Discord than the bot that everyone shares can bear: a busy one is slowed down and loses nothing.
- **Upgrading:** nothing to do.
