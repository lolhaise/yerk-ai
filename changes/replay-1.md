### replay-1 (before a new version runs, last week's real tool calls are put to its rules, and you read what it would answer differently)

- `yerk replay [REF]` asks the version that runs and the one about to ship what each would answer on every tool call your rooms and their
  workers made in the last seven days, and lists the calls they answer differently: what goes now that asked before, and what is asked or
  refused now. Nothing is run, sent or asked of the running daemon, and no model is used. A week of 57,000 calls takes a minute or two.
- A change to a rule passes thousands of tests, and a test asks only what its writer thought of. Real calls are kept whole here, so a rule
  that reads a new part of a call is seen too. `--settings DIR` asks the same of a rooms.toml or yerkd.toml you are about to put in place.
- It says when it is not to be believed, and then never says "the same": something a rule read that a replay does not have, a room with
  calls missing from its record, answers that are not the ones your running gate really gave. A rule that changed and that no call met is
  named.
- Each list has a mark made of its kinds and rooms. `--read MARK` ends with exit 0 for the list you have read, and one more call of a kind
  you read changes nothing; a new kind does.
- A deploy that changes Yerk AI's own code does this by itself before anything moves and adds a line to its card. It never stops a deploy.
  `[deploy] replay = false` turns it off.
- What it prints names rooms, tools, answers and counts, never a call's text. The list of calls is a file only you can read, under the state
  folder for seven days, and a call from a room with people stands in it without its input.
- What it cannot see, it says at the end: what a tool refuses inside itself after the gate, Claude Code's own permission lists, and the sandbox.
- A row in the ledger's `gates` table names the call it is of.
