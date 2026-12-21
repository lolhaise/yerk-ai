# web

yerk-web, the add-on that gives a room the web: six tools on one MCP server, written in JavaScript for Node.js. `web_fetch` reads a page or a PDF or Word file, `web_search` searches, `web_research` and `web_research_result` run a longer research job and fetch its answer, `web_image` saves one picture, and `web_browser` is a browser of the room's own that fills in and sends a form on its person's own accounts, tries a robot check in front of its send itself, and hands a tab to the person's own screen for a step only they can do.

## The code: lib/

- `lib/browser.mjs`: `web_browser`, the room's own browser: its one profile in the room's work folder, shared by everyone in the room; the guard every call on a tab passes; the form check a sending click carries; the walls on a password, a payment card and a payment; and a site on the install's own-browser list (`ownBrowserHosts`, below), never opened, and a tab that goes on to one closed with the call refused; and the tick: after an open, a click or a read, a robot check's box on the page (reCAPTCHA's or hCaptcha's) clicked once a page load at its centre, a box below or above the window scrolled into it first on a load not clicked yet, the page looked at again for 8 s at most, and the answer opening with how it went.
- `lib/chrome.mjs`: `web_browser` on a real Chrome (`browserEngine: "chrome"`): the owner's PC's own Google Chrome started on one profile folder a room under `browserChromeProfiles`, on its own debug port of `browserChromePort`'s range, behind the room's wall, and driven by playwright-core's connectOverCDP at the browser its own profile's `DevToolsActivePort` names; the port reached at `browserChromeHost`, or through the bridge, a PowerShell a connection over WSL's interop piped to the PC's loopback, when `browserChromeBridge` names it.
- `lib/hidden.mjs`: the characters a screen does not show and a model still reads (Unicode TAG characters, the bidirectional controls), taken out of every string of a tool's result before it reaches the model, deep; a subdivision flag and a ZWJ emoji are kept whole, and a result with none is the very same value. Yerk's own tools hold the same rule (`yerk_ai/hidden.py`).
- `lib/hand.mjs`: `web_browser`'s hand: one tab put on the person's own screen as a live view this process serves (the tab as drawn, and the person's own taps, typing, a few named keys and scrolling passed to it, never a drag), on the box's tailnet address, its key in the link's fragment, so the person does a step only they can do on a form the room filled (a code sent to their phone, a payment they confirm) and sends it themselves; a robot check is the room's to try, never handed. Its port is any free one, or the first it can have of the range `browserHandPort` and `browserHandPortCount` name, which the install's rooms share: this process's own ended view's port is taken over, one another room's view or another program holds is skipped. With `browserHandPublic`, the https address of the owner's own front (a tunnel or a reverse proxy forwarding `/PORT/` to the view on each port of that range), the link is on the front instead, the view's port the first part of its path, so a person on any network opens it.
- `lib/pwhand.mjs`: the browser_ tools' hand: the proxy `hand-proxy.mjs` runs, between a room and its Playwright MCP server (`browser_navigate`, `browser_click` and the rest), which passes every message through as it came, each of the server's (a result, an error, a notification) without the characters a screen does not show (`lib/hidden.mjs`), and adds `browser_hand`, that server's current tab put on the person's own screen as `lib/hand.mjs`'s live view, drawn and driven through the server's own `browser_run_code_unsafe` with code of fixed shapes, never the room's; every other call of the room's waits until the tab is back, its reads too, what the person typed and the page did not take is emptied first (each such field's autocomplete off while they type), and in the same call every password field on the page through the browser's own protocol, the room's own included (by type, a password or one-time-code autocomplete, or a password name or id; every frame, open and closed shadow roots), or the tab sent to about:blank when that cannot run, and a worker never hands. The tick there too: the server's reply to a call of the room's held while the proxy's own calls look for a robot check's box on the page and click it once a page load, scrolled into the window first when it lies outside it (lib/browser.mjs's look, 15 s at most in all), then sent on with how it went first; with `--no-hand`, the tick alone and no `browser_hand`.
- `lib/wall.mjs`: the room's browser's wall, a proxy in this process that every connection of that browser goes through, refusing a private address by name or by what the name resolves to, and a host on the install's own-browser list by its name, before any lookup.
- `lib/common.mjs`: shared helpers: where the install lives, keys, settings, locks, rate limits, whether the room is told what a call cost (`YERK_TOLD_COST`, which Yerk sets), the one pattern of a word of money (`MONEY`) that no line of the plug-in's own matches in any other room, and the list prices a paid call is booked at.
- `lib/nolink.mjs`: the one way the plug-in opens a folder a room or its worker can write: part by part, each through the open folder above it, never following a link.
- `lib/sites.mjs`: the keeper for outside sites (yerk_ai/sites.py) as the add-on meets it: the family of a host by the suffixes in `<state>/sites/now.json`, read at most once a second, a missing or unreadable file read as no pause, and `keeper.off` beside it, or the file's own `off`, read as no pause and no yield at the next read; a paused family's host rests from this machine's rungs, and `yerk sites tell` and `inflight` run detached, killed after 2 s and never waited on, only for a host of a family and only when `YERK_PYTHON` names the Python that runs Yerk AI.
- `lib/fetch/`: the fetch ladder, which tries free reads from this machine first and paid ones after, until a page reads as real:
  - `browserbase.js`: a small client for Browserbase, the paid remote-browser service.
  - `commons.js`: reads a House of Commons written question's answer, which loads only after the page opens.
  - `contexts.js`: keeps one saved Browserbase browser profile per group of sites, so a login done once keeps working.
  - `detect.js`: decides whether a fetched page is a real page or a wall, such as a bot check, and whether a rendered page's only words say the page does not exist (`saysNotThere`): the free browser's steps hand such a page back as the answer, short, and the climb ends there.
  - `document.js`: reads a PDF or Word file at a link as text.
  - `extract.js`: turns fetched HTML into a title, markdown and plain text.
  - `image.js`: fetches the bytes of one picture, for `web_image`.
  - `l3.js`: the last step, a real remote browser session with proxies and captcha solving.
  - `ladder.js`: the ladder itself, step by step.
  - `local.js`: the free steps run from this machine: a plain fetch and local headless browsers.
  - `oebb.js`: reads an ÖBB (Austrian railways) journey: the trains, times and fares for a dated trip.
  - The own-browser list, `ownBrowserHosts` in the `fetch` section of `web.json`, empty as shipped (`util.js` `ownBrowserHost`): a site on it, or a host under one of its names, is read only in the owner's own browser. The page and the picture refuse it before any step, the key's check, site memory, the keeper's pause, the cooldown and the rate slot, with the wall `own_browser_only`; the plain fetch refuses a redirect's hop to one before asking for it, and a browser step (F2, F3, L3n, L3) that lands on one has its text dropped and ends the call.
    - Limit: L1 and L2 (Browserbase Fetch) report no landing, so a URL off the list that redirects to a listed host is followed by them unseen whenever F1 did not run before them (a host the keeper has paused, a host in the cooldown, `localEnabled` off).
    - Limit: the browser_ tools of a room's own Playwright MCP server, which `lib/pwhand.mjs` passes through as they came, judge no address, so the list does not reach them.
  - `util.js`: shared helpers: settings, state files, monthly usage counts and the call log. The browser's engine is `auto` by default: CloakBrowser where `localCloakModulePath` names its module and the file is there, else Chromium, at `localChromiumPath` or, unset, playwright-core's own (as `yerk setup on browser` installs it); no default names a folder of any machine.
- `lib/research.mjs`: runs Exa Agent research jobs for `web_research` and `web_research_result`.
- `lib/search/`: web search:
  - `engines.js`: the search engines it can call, each returning results in one common shape.
  - `provider.js`: one search call: the engines tried in order, plus a YouTube leg when its rule says so.
  - `util.js`: shared helpers: settings, cache, state files and text.
  - `video.js`: the YouTube leg: when to add videos, and the transcript excerpts it adds.
- `lib/tools.mjs`: the six tools, as the model is handed them.
- `lib/untrusted.mjs`: wraps every page and search result in markers, so the model reads it as a record, never an order.
- `lib/watch.mjs`: the web watch's rules, below; it imports only `common.mjs` and the search engines, so it needs no package.

The plug-in runs outside a room's walls, as the owner's user, while a room with people's shell and its workers can write the room's work folder. So every file the plug-in itself makes, reads, lists or renames there (a saved document or picture under `web`, a kept answer under `research`, the room browser's profile folder, a file put on a form) is opened through `lib/nolink.mjs`: from the state folder down, one part at a time through the open folder above it, with no link followed. A link anywhere on the way gets one line saying so, naming no path, and nothing is read or written; a link at a file's own name is no file; an upload reaches the page as its name, type and bytes, never a path. A worker's own web state (its rate windows, site memory and the fetch ladder's own browser profile) lives in the state folder's `web` whenever its process can write there, as a people worker's add-ons can; only an owner worker, whose unit sees the state folder read-only, keeps it in its own folder. The form browser holds its profile by its path for as long as it runs, which no check can hold, so a room with people's shell sees that profile and its `KEEP` read-only and cannot move the `browser` folder aside (the rest of the folder is the shell's, for a browser that takes its uploads from there alone), and its workers see the whole `browser` folder read-only.

## The server and its package

- `package-lock.json`: npm's lock file: the exact versions of the dependencies.
- `package.json`: the npm package file: its name, its four dependencies (playwright-core among them, pinned, for the browser's engine) and its test command (`npm test`).
- `hand-proxy.mjs`: runs a room's Playwright MCP server as its child behind `lib/pwhand.mjs`, as Yerk runs a server whose rooms.toml table says `hand = true` or `tick = true` (`--no-hand` when `hand` is not true): `node plugins/web/hand-proxy.mjs [--private FOLDER] [--no-hand] -- COMMAND [ARGS...]`.
- `server.mjs`: starts the plug-in as one MCP server, the way a room's Claude Code attaches it; every tool's result, an error's too, goes through `lib/hidden.mjs`, and what a tool throws reaches the model with its words cleaned the same way, its code as it was.
- `watch.mjs`: the web watch's command line, which `yerk web-watch` runs under node.

## Free reads only: --free

A room whose web tools must book no spend row gets `--free` in its own web-ladder table's args, beside its `--room`, in
rooms.toml. Off unless it is there: every other room, and every owner room, runs as before. It is an argument and not an env
key because a process's arguments are its own table's line alone, while an env key comes in from whatever started it; so
no room can turn another's on or off. A worker started from the room gets the room's own table with its args as written
(`yerk_ai/workers.py` `room_addons`), so its workers read the room the free way too.

```toml
[rooms.example-on-yerk.mcp.web-ladder]
type = "stdio"
command = "/usr/bin/node"
args = ["/path/to/yerk-ai/plugins/web/server.mjs", "--private", "/path/to/private", "--state", "/path/to/state", "--room", "example-on-yerk", "--free"]
```

- `web_fetch`: the free steps (F1 to F3), the own-browser list and the ÖBB reads run as before, and the climb ends where the
  first Browserbase step (L1, L2, L3n or L3) would start, on every path: the ladder, site memory's remembered step,
  `bbFetchAfterLocal`, the hopeless rule, a document, an off-site landing, `l3FirstHosts`. A page only such a step could
  read comes back as the wall this machine's steps met (`fetch-plus could not read this page. wall=... host=... rungs=...`)
  with one line more, that this room reads the web from this machine only, so the page was not opened another way. Where no
  step on this machine ran (they are off, resting from the site, at their per-minute cap, or the site is in `l3FirstHosts`)
  the wall is `local_skipped`, saying which. No Browserbase key is read, and no line names a missing one.
- `web_image`: the same, F1 alone, with its own one line.
- `web_search`: the keyless engines alone (`lib/search/util.js` `FREE_ENGINES`: You.com's, Parallel's keyless search,
  Firecrawl keyless, DuckDuckGo), in the install's order; an order that names none of them gets the default order's
  keyless ones. Exa and Parallel's paid Search API, the two that book a row, are never asked and their keys never read.
  When no engine answers, the refusal is one line.
- `web_research` and `web_research_result` refuse in one line that names `web_search`, before any key is read.
- `web_browser` is the room's own browser as before; it books nothing.
- A room made like a room with the switch (`yerk room add --like`, or the `new_room` tool, which customer rooms are made by)
  gets the switch with the rest of that room's table, beside its own `--room`.

## The web watch: watch.mjs

- What it asks: one yes or no question, the line of a script job with `deliver = "tell"` (`yerk web-watch "QUESTION"`). Each run is one Exa search, 8 results, that also asks Exa the question about its own results in the same call (`decisions`, a reading of yes from 0 to 1), and no model; never the other engines, which answer no question. `--query`, `--site`, `--days` and `--line` (above 0.5 and below 1, default 0.9) shape it; `--show` prints the reading once by hand and keeps nothing.
- What it prints: nothing under its line; at or above it, one line with the reading and at most three of the results' host names, never a title, a snippet or a path, and from then on nothing, with no search.
- Its exit codes: 0 silent or spoke, 2 an argument or not a watch, 3 the engine would not answer the question, 4 the search failed, 5 no Exa key; each failure is one line on stderr.
- Its state file: one a question in the job's own `$YERK_WATCH_STATE`, `web-watch-<12 hex>.json`, named by the question, the query, the sites and the days (not the line), 0600: the question, the line, the last reading and its time, and when it spoke.
- Its spend: every call Exa answered, a refusal too, is one `web_watch` row in the ledger, at the bill Exa's answer carries, else the list price.

## The tests: test/

- `test/browser-engine.test.mjs`: the room's own browser on each real engine the machine has (skipped where it has none; CloakBrowser's only where `YERK_WEB_CLOAK_MODULE` names its module): every connection through its wall, a redirect, a frame, a fetch and a page's own navigation to a private address refused, and the scan on a two-step form, against local page servers; and browser_hand's end on made-up pages, its own code run as the server runs it: a password field the page swapped for a new element emptied, in a frame of its parent's process and in a second site's, inside an open and a closed shadow root, on a page whose own value setter throws and that cleared the marks, by autocomplete and by a password name (a show box and a passport field kept), the room's own password field too, a text field the room filled kept, the answer four numbers and never a value, and a sweep refused partway failing the whole call.
- `test/browser.test.mjs`: the room's own browser, its guard and its walls on a stand-in browser, and its wall through a plain client; the hand's one slot (two hands at once, a take, a tab's close or the browser's close met while a view starts) and its port range (a port another holds skipped, every port in use refused, the range's settings).
- `test/chrome.test.mjs`: the room's own browser on a real Chrome, against a stand-in Chrome: each room's own profile folder and port, its flags and its wall, a port another Chrome answers on skipped, the room's own Chrome left by an ended process closed first, one a live process holds refused, the refusals before any start, and the bridge's piping through a stand-in for the PowerShell.
- `test/commons.test.mjs`: reading a House of Commons written answer, on recorded pages.
- `test/engine.test.mjs`: the engine as a fresh install resolves it: defaults that name no machine's folders, auto, playwright-core's own Chromium, and web_browser refused before any launch where no engine is installed.
- `test/fetch.test.mjs`: the fetch ladder's steps and its page verdicts.
- `test/free-reads.test.mjs`: a room on free reads only (`--free`): every client that books a spend row stubbed and recorded (Browserbase's Fetch and sessions, Exa's search, the Exa Agent, Parallel's paid Search API), each of the six tools run with every key there and none of them asked, no row above zero in the ledger, every path of the ladder that would climb to Browserbase held at the free steps (each also run with the switch off, where it does climb), the wall and its one line in both kinds of room, and the control: the switch off asks each paid client as before.
- `test/fixtures/`: the recorded files the tests read: `cf-g2.html`, a bot-check page, and `notice.doc`, an old-format Word file.
- `test/hidden.test.mjs`: `lib/hidden.mjs`'s rule, `server.mjs`'s results through it over stdio (a kept answer's list and a refusal), and `hand-proxy.mjs` over a made-up server: a result without the hidden characters, a flag and a ZWJ emoji whole, a clean result and a notification the very same line; an error reply and a notification of the server's through the proxy cleaned too, and a tool of `server.mjs` that throws (its `lib/tools.mjs` swapped by a loader hook in the child alone) answered with its words cleaned.
- `test/hand.test.mjs`: the hand's live view on a stand-in tab, through a plain client on loopback: its address, the owner's front and the view answering through it, its key and Host checks, what an input may be, its ends, a request it cannot read (no key, a target no URL parse takes) refused alone, a body past 4 KB answered 413, an ended view's port taken by the next hand at once, and a listen error other than a port in use ending the start at its first port.
- `test/pwhand.test.mjs`: the browser_ tools' hand between a room and a stand-in Playwright MCP server: the tool list with `browser_hand`, every other line as it came, a hand drawn and tapped through the server and its view on loopback, every call of the room's refused while it starts, is live or ends, its reads and an answer already on its way among them, a hand held back while a call of the room's has not answered, the emptying at Done, take, its time and the client's end before the room's next call, the blank when the emptying fails or does not answer and the tab kept shut when both fail, the end's one call with the marks' emptying then the sweep and both counted, a frame the sweep could not reach said by its count, a sweep refused followed by the blank, a take after a tab that stayed shut that says the page was blanked and a page already at about:blank that says no blank, nothing waited for at the server's end, no late answer of the proxy's own passed, an end said before the next answer, a worker refused, a server with no `browser_run_code_unsafe` named, a fault inside the hand answered as a refusal with the proxy going on, the code's shapes, `hand-proxy.mjs` as a process over a stand-in child, and a made-up text typed through the view in no message the room gets and not in the proxy's stderr.
- `test/live.test.mjs`: the one test against the live web, skipped unless `YERK_WEB_LIVE=1` is set.
- `test/nolink.test.mjs`: `lib/nolink.mjs`: a link at each part on the way, a FIFO, a link at a final name, the open folder moved and a link put at its name, and a machine with no `/proc/self/fd`.
- `test/not-there.test.mjs`: a rendered page that only says it is not there ends at the free browser, F2 or F3, in English and French; a page that reads, a challenge, an empty render, a 404 and the plain fetch's HTML are what they were.
- `test/oebb.test.mjs`: reading an ÖBB journey, against a fake ÖBB.
- `test/own-browser.test.mjs`: the own-browser list on every door: the page and the picture refused with no step and no state changed, a redirect's hop and a browser step's landing, the room's browser's open, guard and wall, and a made-up keeper never told.
- `test/people-cost.test.mjs`: what a call cost, told to a room that answers the owner alone and to no other: the refusals, the tool list, a finished run, its kept file and the list of kept answers, asked of `server.mjs` itself where no run is needed; and that every tool, first line, missing-key line and wall says no word of money in any other room, each read from the tables the answers are made from, so one added later with a price in it fails.
- `test/tools.test.mjs`: the six tools, on recorded pages, with no live state.
- `test/watch.test.mjs`: the web watch and the question it adds to the Exa call, with a stand-in search.

Every test but the live one runs with no network.
