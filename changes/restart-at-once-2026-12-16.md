### restart-at-once-2026-12-16 (Yerk restarts at once, and every reply a restart cut is picked up again where it was)

- A restart waits for nobody. A deploy, a `yerk setup` change, a new room and a room's own `config` restart all go at once,
  whatever any room is in the middle of; before, each waited until every room had been quiet for minutes. Two things still hold
  it: a full memory index rebuild, waited out up to `[deploy] cap_minutes`, and the running reply of the room that asked for the
  restart with its `config` tool, 60 seconds from the ask at most.
- A reply a restart cuts is taken up again at the next start, however many restarts come: a planned stop writes down which turn it
  cut and is no try of its messages. The session that was cut is told, after the message, how long ago it was cut, that what it was
  writing is lost, which parts and files are already in the room, what is done and on record, and each call let through on the
  owner's word that never came back, to be checked before it is done again. A session that could not be resumed, or a new one
  since who the room answers changed, is told none of it. The room's card opens with "picked up again after a restart".
- A message that was waiting behind a reply when the restart came runs at the next start as before, and the mark that said it was
  waiting comes off; no card is opened for it as Yerk stops.
- A call that was let through on the owner's word and cut by a restart is held again when it is asked again, and the line the owner
  sees says first that it may have gone through already.
- An approval word typed while Yerk was down approves only what was held when it was typed, never a hold made after it.
- A room whose own replies keep asking for the restart that cuts them is taken up three times; after a fourth the message is ended
  and the room says so. The line that ends a message unrun is posted before its row is ended, so one that cannot be posted is said
  at the next start.
- The deploy's card counts the turns a restart cut by room, the one running when the restart came among them, and names each
  room's compacting copy it dropped.
- **Upgrading:** the ledger gains four columns by itself at the next start (its version is unchanged, so the build before still
  opens it); `[deploy] quiet_seconds` and `copy_seconds` are read by nothing now, and a value left in yerkd.toml is harmless.
- An owner room's ask handed to the box's hand command (a room that watches no channel) outlives a restart. The command runs in a
  unit of its own, `yerk-hand-<id>`, as a worker does, writing what it printed to a 0600 file beside the ask in the state folder,
  and the ask's row is written when it is handed. The next start tells an answer that came while yerkd was down as it would have
  been told, watches again one still running and tells it when it ends, and says once, in a fixed line of Yerk's own, that an ask
  whose command is gone with no answer was cut by the restart, to ask again if it still matters. One ask a room at a time holds
  across the restart. A stop no longer waits on a hand in flight: before, it held yerkd's exit until systemd killed it.
- A reply a restart caught after its last part was posted and recorded, before its message was marked answered, is ended answered
  at the next start: nothing runs, nothing is posted, the session is told nothing. Before, it was taken up again with a line
  saying nothing had been seen, so the room could post the same answer twice. One with a part that never went out is taken up
  again as before, its line naming what is in the room.
