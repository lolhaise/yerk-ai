# relay

The shared Yerk bot's relay, `yerk-relay`: one program, run by whoever runs the shared bot, that stands between Discord and the computers of the people who add that bot to their server. It hands each server's messages to the one Yerk paired with it and keeps none of them. No Yerk uses it yet, and a Yerk with a Discord bot of its own never does.

It reads the bot's token from a file it is given and writes one file, `servers.json`: for each server its id, a hash of its install's key, a hash of the id of the person who paired it, the day it was paired and the day it was last seen. One person has three servers at most, since what a Yerk may ask of the relay is bounded by its server. A row goes when its server is unpaired or when its install has not connected for 90 days, and who paired it goes with it. A message is in its memory for as long as it takes to hand it on, and in no file and no log line ever.

HOSTING: some of what keeps one person from stopping everyone's Yerk, and a message from being kept, is not the relay's to do, and whoever runs it must do it.

- A web server with TLS must stand in front of it, and must limit how many connections one address may hold and how fast it may open them, and end one that says nothing within seconds: 1,017 silent connections of a stranger's used up the 1,024 files a service may open, and the calls of someone else's Yerk on new connections then took 7.2 seconds, 15 at worst, until the stranger let go.
- That web server must write no access log, since a call's path holds channel ids and the tokens of interactions, and must keep no body and no answer on a disk of its own while it passes it on. nginx does both unless it is told not to (`access_log off`, `proxy_request_buffering off`, `proxy_buffering off`).
- It must let a call take 300 seconds, as long as a Discord library waits: a call waits in the relay for its turn, and while a hundred servers ask for all they may, a server's turn comes every 2.5 seconds.
- The relay's unit must have no swap and leave no core dump (`MemorySwapMax=0` and `LimitCORE=0` in systemd), or a message in its memory could end on a disk.
- Its `MemoryMax` must be above what the relay allows itself. It holds 512 MiB of what is on its way for everyone (`--memory`) and then lets go of the server that holds most. What Discord is taking of that server's uploads by then stays until Discord has answered, 200 MiB at most for everyone. With the program itself and the copies a call takes, thirty servers that held all they could, at a Discord that answered after half a minute, brought it to 950 MiB, so 1.5 GiB is enough.
- The files the relay may open must be raised far past 1,024 (`LimitNOFILE`): each connected Yerk takes one, and each call in the relay one and a second while it is at Discord, sixty calls a server at most.
- Pairing codes (`POST /relay/v1/pair`, which needs no server yet) must be given only behind that limit by address: a stranger with made-up keys held all ten thousand codes after 7 seconds, seventeen asks a second keep them held, and until they run out no new person can pair.
- Still to be built with the hosting: the bot leaves a server that no one has paired for a day, and Discord has verified it, since a bot it has not may be in a hundred servers at most.

- `__init__.py`: says what the relay holds, what it passes and what it keeps.
- `__main__.py`: the `yerk-relay` command: puts the parts together, reads the token, serves until it is stopped.
- `body.py`: what an install sends with a call, read whole and written anew, so that Discord reads what the relay read and nothing else.
- `limits.py`: how much one server's install may ask of Discord and hold in the relay, and all of them together, and the line their calls wait in, so that no one person gets the shared bot banned or another's Yerk stopped.
- `pairing.py`: how a server becomes one install's: a code shown on a person's computer and typed into their server with `/pair`, and `/unpair`.
- `rest.py`: the calls an install makes, each checked against its own server before the bot's token goes on it.
- `table.py`: `servers.json`, the one file it writes.
- `upstream.py`: the bot's one connection to Discord, and its calls there.
- `wire.py`: the connection an install makes to the relay, and what decides which install an event goes to.
- `words.py`: every line it shows a person in Discord.
