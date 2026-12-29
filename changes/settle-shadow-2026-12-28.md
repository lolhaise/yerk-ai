### settle-shadow-2026-12-28 (a week's numbers on how much of a browser's timed waits a room could have back)

- A room that fills in a form asks its browser to wait a number of seconds after most steps, since it cannot see when the
  page is ready. Nothing about that changes here: every wait still runs as long as it was asked to. What is new is a record
  of when each one would have ended had it stopped once the page had changed and come to rest, so that the switch itself can
  be decided on numbers.
- `settle = "log"` in a room's browser table, beside `tick = true`, turns the record on for that room. Any other value stops
  the start with one line that says what to write; with no such line it is off, and the browser gets no call more than
  before.
- `yerk waits [--days N]` prints, per room and in all: the waits, the minutes asked for, the minutes a rest of 0.5, 0.7 and
  1 second would have saved, how many would have run their full time, and how many could not be read.
- The record is numbers alone, one line a wait in `<state>/waits/<room>.jsonl`, readable by the owner only: the seconds,
  when the page first and last changed, how long it was at rest, and how many requests and navigations there were. No
  address, no word of a page and no name. `yerk room erase` takes a room's file with the rest of it.
- It costs the room a few hundredths of a second a wait, adds nothing to what the room reads, and leaves nothing on the page
  for a site to see. A page that cannot be read within two seconds is left alone and counted.
- A page on which nothing changes during a wait counts as one that would have run its full time: it may only be slow to
  begin.
- **Upgrading:** nothing to do. The record is off until a room's browser table says `settle = "log"`; the room reads it at
  its next start.
