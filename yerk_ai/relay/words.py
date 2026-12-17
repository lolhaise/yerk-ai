"""Every line the relay puts in front of a person in Discord, in STYLE.md's form: the state first, then the reason on a line of
its own. They are its own words and not yerk_ai/words.py's, because the relay imports nothing else of Yerk AI."""

PAIR_ABOUT = "Connect this server to the Yerk on your computer"
CODE_ABOUT = "The code your computer shows, like ABCD-EFGH"
UNPAIR_ABOUT = "Disconnect this server from its Yerk"

PAIRED = "🟢 paired: this server talks to your Yerk now\nOnly the rooms you set up there are read. `/unpair` undoes it."
UNPAIRED = "🟢 unpaired: this server has no Yerk now\nThe relay has forgotten it."
NOT_MANAGER = "🔴 not done: it needs Manage Server here\nAsk someone who manages this server to type it."
NO_CODE = "🔴 not paired: that code is not live\nA code works once, for 10 minutes. Your computer can show a new one."
SERVER_TAKEN = "🔴 not paired: this server already has a Yerk\n`/unpair` here first, then the code again."
INSTALL_TAKEN = "🔴 not paired: your Yerk has another server\nOne Yerk, one server: `/unpair` there first."
THREE = "🔴 not paired: you have three servers already\nThree is the most for one person: `/unpair` in one of them first."
NOT_PAIRED = "⚪ nothing to undo: this server has no Yerk"
NOT_SAVED = "🔴 not done: the relay could not save it\nNothing changed. Try again in a minute."
OFFLINE = "🔴 not done: this server's Yerk is offline\nMessages wait in the channel and are read when it is back."
