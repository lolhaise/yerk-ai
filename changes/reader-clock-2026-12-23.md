### reader-clock-2026-12-23 (one slow page no longer holds a room's web tools)

- A page whose tags nest deep, as an old page with thousands of unclosed tags nests them, could take the page reader 20 s at
  20 KB and over 100 s at 50 KB, and until it was done the room's web server answered nothing else. Each page is now read in
  a thread of its own, on a clock, and the server goes on answering meanwhile.
- After 15 s the thread is ended and the page comes back as its plain text, without its headings and links. That read has 3 s
  of its own; when it is not back either, the page counts as empty and the ladder tries its next step. A page a Browserbase
  step brings near the end of the call gets the time that is left, 5 s at the least, so its answer still comes in time.
- A thread that holds over 1 GB is ended the same way, and so is the read of a page that breaks its thread: the page is read
  as plain text and the server stays up.
- What still ran over a whole page on the server's own thread after the read, its blanks and its titles, goes through it once:
  313 KB of `<title>` in a script took 5 s, a run of 40,000 em spaces 3 s.
- Every other page reads as it did, field for field. The thread's start adds about 0.1 s to a page.
- Where no thread can start, the page is read in the server itself, as before.
