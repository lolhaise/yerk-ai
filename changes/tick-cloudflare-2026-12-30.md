### tick-cloudflare-2026-12-30 (a form that ends in Cloudflare's check goes through again in a room whose browser ticks a robot check's box)

- After each answer of a room's browser tools the tick looks for a robot check's box, and it asked every frame of the page, Cloudflare's own
  (challenges.cloudflare.com) too. No box it knows stands in that frame, and a script run there is what the check takes for a bot: it failed with
  error 600010 or asked for its box each time, and a form behind it was refused.
- The look leaves that frame and every frame in it alone. reCAPTCHA's and hCaptcha's boxes are found and ticked as before, in a frame beside it too.
  Nothing about the browser is hidden, and Cloudflare's own box is ticked no more than it was.
- Measured on two checks of our own, on example.com, in a room's browser: with no look 36 of 36 passed, with it 0 of 6, with it mended 18 of 18, the
  watch on timed waits among them.
- A room's browser tools read the plug-in as the room's process starts, so an open room has this from its next start: `yerk room close ROOM` ends an
  idle room's process and keeps its session.
