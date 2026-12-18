### rule-parts-2026-12-18 (a rule a room saves comes back once for a rewrite unless it holds its six parts, and each night every lesson that misses one is told to the room that owns it)

- On a store of lessons (memory/rules/), every road that saves a rule, a new lesson or one replaced in place, runs one check
  of six parts (shape.parts): its reason; where or when it applies (or triggers, or rooms that load the shared rules); a
  real reply on file as its example, `<example>Bounced, daily/YYYY-MM-DD.md:N</example>` or Landed, whose line N is a
  message line of that day log; no never or always without its scope and the case that lifts it (or "even when asked");
  its job's own file, never a second copy of a job that has one; and no clash left with another lesson. A save that misses
  any is refused with `not filed: a rule is saved only when it is whole: ...` and one line a part in `fix`, each saying
  what tripped it, what to write and the Claude docs' sentence it rests on. The room rewrites and calls `remember` again
  with the same job.
- The six bind on every model a room runs. Until now the never-or-always check bound only where a room ran Claude Fable
  5.2, and no room did.
- A "since" that dates something (since Nov 21, since last week, since then) is no reason.
- One file: a new job whose words match a live lesson's job (lower case, a/an/the, possessives and small words out, a
  plural's s off) or its file name is refused, the line naming that job and its file; it is checked again under the
  writers' lock, so two filings at once cannot both make a file. A job whose only lesson was retired is filed new.
- A clash: a line `remember` lists in `older` from a lesson that says no to a word this rule names (or names one this rule
  says no to), linked by another kind beside it (a topic, a token both name, near-duplicate words, a job named), when the
  two can load in one room. Settling it `kept` no longer settles it: the refusal's clash line says so; `superseded`
  retires the other lesson as before, or file that lesson's job again with the case in it. Two rules saying no to one
  word, rooms that never load together, and a rulebook, persona or voice line are no clash.
- A replace in place keeps each Landed or Bounced cite of the old words that still resolves, or names it in `older` as
  `daily/D.md:N | dropped: why` (two words of why or more).
- Each night `yerk doctor` reads every live lesson by the same six parts and writes the misses to
  `<state>/rules-misses.json`, by the room in each lesson's `filed:` (a gone or sealed room's to the machine room). That
  room's next message carries at most three of them, oldest lesson first, under "Lessons of yours the rule check
  refuses; file each again with its job before your answer:". A line clears when its lesson is filed again and passes,
  or is retired. A lesson the owner's lists hold as the owner's words (rules-no-reason.tsv, rules-kept.tsv) is no miss at night
  of the part it is listed for; filed again, it must pass all six.
- A store not yet converted to lessons, and the conversion, check as before.
- **Upgrading:** none: the check is on by default and `<state>/rules-gate.off` turns its refusing off, read on each
  filing with no restart; the nightly read lists the misses either way.
