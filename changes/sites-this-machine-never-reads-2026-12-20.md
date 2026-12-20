### sites-this-machine-never-reads-2026-12-20 (sites you name are never read from this machine, and a page that only says it is not there answers at once)

- A new setting, `ownBrowserHosts`, in the `fetch` section of the install's `web.json`: the sites you read only in your own
  browser. It is empty as shipped. A name covers the site and every host under it (`listed.example` covers
  `jobs.listed.example`, and `notlisted.example` is another site); a leading `*.` or `.` and a trailing dot are dropped. It is
  read on every call, so a name you add holds from the next one.
- For a site on the list, `web_fetch` and `web_image` run no step at all: no plain fetch from this machine, no browser here,
  no captcha solver, no Browserbase. Nothing leaves the machine for it, no site memory, cooldown or rate count changes, the
  keeper for outside sites is told nothing, and the call log gets its one line. The list stands above every other setting:
  `l3FirstHosts` naming the same site, the keeper pausing its family, or a missing Browserbase key changes nothing.
- A room is told that the site is on the install's own-browser list and what to do next: in an owner room, open the page in
  your own browser with the hands plug-in; in any other room, say that the site is not read from here, and call none of the
  web tools on it again. The words are the same whether or not the room is told what a call cost.
- A link that redirects to a listed site is stopped too: the plain fetch refuses the hop before asking for it, and a browser
  step that lands on a listed site has its text dropped and ends the call there. Browserbase's Fetch steps cannot see where
  they land, so a link off the list that redirects to a listed site is followed by them unseen whenever the plain fetch did
  not run first (a host whose family the keeper paused, a host resting from this machine, or `localEnabled` off).
- The room's own browser (`web_browser`) refuses a listed site as well: an open is refused in words before anything starts,
  a tab that a link or a redirect takes to one is closed and the call refused, and its wall refuses every connection to one
  (a page, a frame, a picture, a page's own request). A room browser already running takes the list into its wall when it
  next starts. The browser_ tools of a room's own Playwright MCP server are not judged by the list.
- A page that answers with a script shell whose only words, once rendered, say the page does not exist ("page not found",
  "the page you are looking for does not exist", "cette page n'existe plus" and their like) now ends at this machine's free
  browser with the site's own words and a line saying the site answered that this page does not exist. It used to climb
  through Browserbase to be handed the same sentence. A page that reads, a bot check, an empty render and an HTTP 404 are
  what they were.
