# relay

The shared Yerk bot's relay, `yerk-relay`: one program, run by whoever runs the shared bot, that stands between Discord and the computers of the people who add that bot to their server. It hands each server's messages to the one Yerk paired with it and keeps none of them. No Yerk uses it yet, and a Yerk with a Discord bot of its own never does.

It reads the bot's token from a file it is given and writes one file, `servers.json`: for each server its id, a hash of its install's key, the day it was paired and the day it was last seen. A message is in its memory for as long as it takes to hand it on, and in no file and no log line ever.

- `__init__.py`: says what the relay holds, what it passes and what it keeps.
- `__main__.py`: the `yerk-relay` command: puts the parts together, reads the token, serves until it is stopped.
- `limits.py`: how much one install may ask of Discord, and all of them together, so that no one person gets the shared bot banned.
- `pairing.py`: how a server becomes one install's: a code shown on a person's computer and typed into their server with `/pair`, and `/unpair`.
- `rest.py`: the calls an install makes, each checked against its own server before the bot's token goes on it.
- `table.py`: `servers.json`, the one file it writes.
- `upstream.py`: the bot's one connection to Discord, and its calls there.
- `wire.py`: the connection an install makes to the relay, and what decides which install an event goes to.
- `words.py`: every line it shows a person in Discord.
