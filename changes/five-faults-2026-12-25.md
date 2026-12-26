### five-faults-2026-12-25 (a move into the private folder is refused as a copy is, a stopped worker stays stopped, and a person you took out stays out)

- Yerk refuses a worker's write of its start-up files (`yerkd.toml`, `rooms.toml`, `accounts.toml`), and a room's while a reply
  runs. That refusal knew a copy into the private folder but not a move: `mv /x/rooms.toml` there went through. So did a copy or a
  move with `-t`, a move after a `cd` into the folder, a `>` into a name in quotes, and any write to one given as `$HOME/...` or by
  a pattern.
  It could touch any install whose workers can write the private folder, which is each one that does not hide the home from
  them (`[workers] home`); what such a file says takes effect at the next start. A worker's own settings files had the same
  gaps, but its unit holds those read-only and refused the write all the same. The files of a room with people had a few of them.
  All three are now read alike: a folder as the target, `-t`, a `cd` before it, another name on the way in, a link, a pattern, a
  loop, a whole folder's content. Reading such a file, copying it out, and moving anything else in or out go through as before.
- A worker you stopped while it waited in line could start all the same, with no card and no report, its time and its account's
  use spent; and one could be started twice, so a worker that ran was told as "did not start" and its result never came. Both took
  two workers in line that may start at once, as when a hold on the machine ends. Neither can happen now, nor can a stop be lost that
  comes while the worker is just being started. A card that says how a worker ended is no longer turned back into "waiting" or "running".
- `/fast on` asks Claude Code first, for up to 20 seconds, and then wrote back what the room kept from before it asked. A person you
  took out of the room in that time, or a model, a thinking level or a standing word you changed, was as before at the next restart: the
  person was answered again. The `people` tool did the same while it asked Discord who wrote a message. It could touch any install whose
  room answers others. What a room keeps is now changed in one place, which reads it, changes it and writes it with no wait between.
  A model chosen while `/fast on` asks stands, and fast mode is not kept on one that has none.
- Nine small steps ran with nothing in Yerk holding them, which Python may then drop halfway with no line in the log: a message read
  again after a full disk, a watched channel's messages, a text's decision, the taking back of `/saved`'s answer and of an offer, a
  turn's card and its marks, a line to the machine room. All are held until they are done.
- Two `transcripts` calls at once with one file of links started two runs, so a video could be fetched and paid for twice. One
  runs now, as for a profile's link. Two messages at one moment could leave "typing" on after the reply; it now ends with it.
- **Upgrading:** nothing to do.
