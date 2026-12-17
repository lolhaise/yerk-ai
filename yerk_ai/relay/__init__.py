"""The shared Yerk bot's relay: the program the project runs so that a person can add one Yerk bot to their server instead of
making a bot of their own. It hands each person's messages to their own Yerk and to no one else, in memory, and keeps nothing.

What it holds on disk: the bot's token, in a file its operator gives it, and one table, `servers.json`, of which server belongs
to which install: a server's id, a hash of the install's key, two dates (table.py). What it holds in memory: each install's
connection and the channels it asked to hear, pairing codes for ten minutes, the tokens of interactions it handed out for
fifteen, how many calls each install made, and which channel is in which server. What it passes: Discord's own events, to the
install of the server they happened in (wire.py), and that install's own calls, each checked against that server before the bot's
token goes on it (rest.py). What it keeps of a message: nothing. No body, name or id reaches a file or a log line.

Toward an install it speaks Discord's own gateway and REST protocol, so the Discord library an install runs needs only another
address. It imports the standard library, aiohttp and itself: none of the rest of Yerk AI, and no Discord library, which would
keep message objects of its own. tests/test_relay.py and tests/test_relay_limits.py hold each of these sentences."""
