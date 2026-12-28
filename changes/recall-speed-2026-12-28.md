### recall-speed-2026-12-28 (a search of the memory takes about half the time and finds the same)

- A room's `recall`, and the look-up before each message, asked yerk-index for meaning only after the keywords were read,
  so they took the two together. Both are asked at once now, and a search takes the slower one. A keyword read that fails
  is answered at once, as before, and a search of keywords alone starts nothing beside it.
- The keyword half ranks in the keyword index alone and then reads the chunks that made it. One joined query read a chunk
  for every match before it sorted them. Which of those chunks hold which word is read in a small table in memory, not
  asked of the whole index a word at a time. The hits and their order are what they were for every shape of search: with
  the docs left out, in a room that may not read everything, within a range of days (which keeps the query it had).
- yerk-index goes through its vectors on three threads of its own, with the same scores to the last bit.
  `YERK_SCAN_THREADS=1` in the unit's environment is one thread again.
- Measured on the author's index, 645,000 chunks and 1.38 million vectors, over 63 real questions, at the median: the
  keyword half 343 ms to 147, the scan 725 to 256, a whole recall 1,313 to 565 (the provider's part played back at the
  length it had live). The same hits in the same order on all 63.
- `yerk deploy` refused a change where the recall bench's top six had fallen, also where the index alone had made the fall.
  The commit that runs now is asked the same questions on the same index then, and the deploy goes on unless the new code
  scores lower. The weekly `yerk recall-bench` still names the fall.

**Upgrading:** nothing to change. The deploy restarts yerk-index, and recall is keywords alone until it has read its vectors
again: 14 to 37 seconds at the author's last five restarts.
