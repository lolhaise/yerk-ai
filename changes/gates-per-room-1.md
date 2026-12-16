### gates-per-room-1 (the approval rules the owner drops reach his own rooms alone; a room with people keeps every one)

- The approval rules a room does without are its own now: rooms.toml `gates_off`, a list of built-in rule names, in `[defaults]`
  and in an owner room's own table. An owner room carries `[defaults] gates_off` as it carries `allow`; its own list replaces
  the default whole, and `gates_off = []` keeps every rule in that room. A name that is no rule drops nothing, and the doctor
  names it.
- A room with people keeps every rule, whatever the owner's rooms drop: the start refuses `gates_off` in its table, nothing
  from `[defaults]` reaches it, and the cut of the list never reads a drop for it. The same holds for every worker started from
  it and every job's worker in it: a worker takes the list of the room it starts for.
- In an owner room, a dropped rule for another room (a send, a job booked there, a worker started there) still holds the call
  toward a room with people, or toward a room it cannot name; to another owner room and to the machine room it goes.
- That hold reads the target room's privacy as every other reader does: a room with people whose `privacy` is written
  empty or false (`""`, `false`, `0` or `[]`) is a room with people, so an owner room's send, job or worker toward it waits
  for the word whatever the owner's rooms drop.
  The machine room's pass reads the sender's privacy the same way: such a room's own send, job or worker there waits too.
- An install's own rule (yerkd.toml `[gates.external.NAME]`) is never dropped in the owner's rooms, under its own name or
  under a built-in's: `gates_off` and the old key drop a built-in rule only as the release writes it.
- The texting writer reads `text-out` in its report room's list, and the doctor's texting check with it.
- **Upgrading:** from this release yerkd.toml `[gates] off` reaches the owner's rooms alone: a room with people, and every worker
  started from one, keeps every rule. Put its names in rooms.toml `[defaults] gates_off` (owner rooms carry it, as `allow`),
  then delete it: a room that has a `gates_off` never reads the old key, and a later release stops reading it. Until then the
  start logs one line and the doctor names the key. A room with people refuses `gates_off`.
