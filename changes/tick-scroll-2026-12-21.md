### tick-scroll-2026-12-21 (a robot check's box below the window is scrolled into view before the tool's one click)

- The tick (tick-2026-12-21) clicked a robot check's box only when its centre was inside the window. A form that puts
  the box at its bottom, below the window, got no click from the tool, and the click was left to the room.
- `web_browser` and a room's Playwright MCP server behind the web plug-in's hand proxy: when the look finds no box on the
  screen but one shown and not ticked outside the window, on a page load not clicked on yet, it looks once more and
  scrolls that box's frame into the middle of the window (as far as the page goes), waits for the page to draw it
  there, and clicks once at the box's new centre. The answer opens with how it went, as before.
- A page load the tool already clicked on is never scrolled again, so a room working further down the page is never
  pulled back to the box. One click a page load and the four lines are unchanged; no picture is solved, no outside
  service is asked, and nothing about the browser is hidden or changed.
