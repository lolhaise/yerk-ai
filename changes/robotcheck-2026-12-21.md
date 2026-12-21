### robotcheck-2026-12-21 (a robot check in front of a form a room was asked to send is tried by the room itself, never handed to a person)

- The owner's standing order: a robot check on anything the owner or one of their people asked for is tried by the room,
  in every room; a miss is said as a miss, never as a choice not to try; a check is never handed to a person by a link.
  What every room is told said the opposite in six places, and two rooms followed it: one handed a filled form's check to
  its person's screen at once, one left two applications unsent with no click on the check in front of their sign-in.
- What a room is told now says the order plainly: a robot check in front of a form the room was asked to send is tried by
  the room itself on that tab, one real click on its box (the tick), then a read of the page for the check's hidden answer
  (a reCAPTCHA's response field holds a value) and the send pressed; a picture round that follows is tried on the same
  tab; a check still there after a real try is said as a miss with what was tried, and the room goes on with its other
  work. It is never handed to a person, the owner included.
- `web_browser`: its description and the note after a click that meets a check say so ("Try it yourself on this tab: one
  real click on its box ..."), in place of "This browser neither solves a check nor passes itself off as a person ... so
  send nothing more from it". `hand` is for a step only the person can do (a code sent to their phone, a payment they
  confirm), and its answer says that step, never a robot check.
- `browser_hand` (the hand a room with a Playwright MCP server's `browser_` tools gets): its description and its answer
  name no robot check; it hands a tab for a step only the person can do.
- `abilities.toml`: form-checks (its `what`, its `how`, `needs` and `why_not`), store-stock's bot-check line, room-chrome's
  walls line, and the `what` of form-hand, browser-hand and hand-anywhere say the same; how a check is recognised and a
  check's kinds are unchanged.
- No code refused a click on a check before and none does now: the walls on a password, a payment card and a payment, the
  gates and the room's channel path are unchanged.
