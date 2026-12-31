### said-first-2026-12-31 (a text or an email you were just shown goes when you say "send it", with no second yes)

- A room showed its owner a text for somebody, the exact words in a code block, and the owner answered that it could go. The call
  that sent those very words was held all the same, its card showed them again, and the owner had to say yes a second time.
- In your own room, one text or one email now goes with no card when your message is a plain go-ahead ("send it", "ok send it",
  "send it to her", or the approval word alone) to a reply that showed just that: a line that says who gets it, and under it the
  exact words alone in code, inline or a block. Your go-ahead lets that one call through, once.
- The daemon compares the two and no model judges it: the words character for character, an email's subject too, and the person by
  the number, the address or the first name your lists have for it: texting/people.toml, and beside it a new `names.toml` in the same
  form, for people texting never answers. One person may stand in both, by two names. Where anything differs, or anything was
  posted or said in between, or the reply is older than `approve_minutes`, or it holds two drafts or names two people or nobody, the
  call is held and shown on its card as before. So are a list of texts, a group chat, an email with a file or to more than one
  address, and every call in a room with other people in it or a sealed one.
- A go-ahead may say whom it is for: "send it to him", "text her that", "send it to" and a name. It is still the whole message or
  nothing: a question, a doubt, a condition, a no or a remark behind it is no go-ahead. A name counts only where it is the one of the
  person the text or the email goes to, before a card and after one, and a go-ahead that says a text is none for an email.
- After a card, a plain go-ahead now sends the one held text as it already sent the one held email, and so does the approval word
  said late, as the next thing the room hears.
- The help of the `text` and `email` tools tells a room to offer words this way, one draft at a time. Where all but the name stood, the
  call is held and the room is told to put the name above the words next time.
- "yea", "ya", "ye" and "go do it" count as a go-ahead, "man", "dude" and "mate" round one say nothing, and `[gates] go_fillers`
  names more words of your own that say nothing in one.
- On record: a call let through so has one approval row, with the message that let it through, and a gate row that says `said-first`.
- `[gates] said_first` in yerkd.toml names the actions it is for; `said_first = []` shows every one on a card first, as before. An
  install that sets `go_ahead` or `late_word` keeps what it set.
- **Upgrading:** nothing to do. A plain go-ahead now releases a held text too: set `go_ahead = ["email-out"]` under `[gates]` to keep
  it to emails.
