### index-sweep-2026-12-24 (rebuilding the memory index while Yerk runs no longer empties it)

- `yerk-index --rebuild` builds a new index file beside the live one. The running index deleted that file while it was being written,
  taking it for an old one, and the link was then moved to a file that was gone: every search of the memory found next to nothing
  until the index had been read in again. A file begun after the last swap stays now, for a day at most.
- A rebuild whose new file is gone by the end stops there, and the index that was live stays live.
- `yerk-index --rebuild` beside a running index ends when the file is built, in place of staying on as a second index that takes the
  first one's calls.
- **Upgrading:** nothing to do.
