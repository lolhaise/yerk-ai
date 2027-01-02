// The browser_ tools' hand (need 190): a room whose browser is a Playwright MCP server (browser_navigate, browser_click,
// browser_fill_form and the rest, as Microsoft's @playwright/mcp names them) runs it behind this proxy, which passes every
// message between the room's Claude Code and that server through as it came, a result of the server's without the
// characters a screen does not show (hidden.mjs), and adds one tool, browser_hand: the server's
// current tab put on the person's own screen as the live view web_browser's hand serves (hand.mjs), so the person does a
// step only they can do on a form the room filled there and presses its send themselves; a robot check is the room's to try.
// The view draws and drives the tab through the server's own browser_run_code_unsafe, with code this proxy writes from
// fixed shapes (a frame, a tap at a point, text typed, one named key, a scroll, and at the end the emptying or the blank),
// the person's text and the point as data in them, never code of the room's; that tool stays out of the room's allow. One
// hand a process, browserHandMinutes at most (web.json's fetch section, as web_browser's); it ends on take, the person's
// Done, its time or either side's end. While it holds the tab, starting, live or ending, every call of the room's but
// browser_hand is refused in words, its reads too, and so is the answer to one already on its way; and a hand starts only
// once the room's other calls have answered, since one still running would end, and the server write its page, while the
// tab is the person's. Each text or key the person sends marks its field first, that field's autocomplete off and the
// mark kept on the field itself, so a copy of it carries the mark; at the end the marked fields are emptied, those the
// page took out of the document too, and, in the same call, every password field on the page, the room's own included,
// and every copy of a marked field, whatever the page did to it or to the marks, through the browser's own protocol
// (the sweep, at CODE below), or the tab sent to about:blank when that cannot run, before the tab is the room's again,
// and the first answer after an end says why it ended and which of the two, with any frame the sweep could not reach by
// its count. A worker never hands: it has no person to hand to. With `hand` false (hand-proxy.mjs --no-hand) there is no
// browser_hand: the tool list is the server's own and a call of it goes to the server as any call.
// The tick (browser.mjs tickOnce), with `tick` on: the server's reply to a call of the room's (any but browser_hand and
// browser_close; an error goes on untouched; none while a hand holds the tab) is held while this proxy's own calls look
// for a robot check's box on the page (CODE.look) and, on a load not tapped yet, tap it once (CODE.tap) and look again;
// a box off the screen on a load not tapped yet is scrolled into it first by the look made once more (CODE.look(true));
// then the reply goes on with the tick's line first, or as it came when the look found no box to tap. The look answers by
// an error of its own, as the waits' looks below do and for their reason, so it takes milliseconds of the room's call; the
// tap returns, since the page answers it in the half second the server rests then.
// The mouse (need 209), with `point` on: one more tool, browser_mouse, answered by this proxy through one call of its own
// (CODE.point): the pointer moved, clicked, dragged, pressed or let go at a point of the server's current tab, for what
// no element names (a canvas, a map, a slider, a picture in another site's frame), where browser_click and browser_drag
// have nothing to hold. x and y are read off the newest picture of the window browser_take_screenshot gave: its size is
// read from each such answer as it passes (pictureSize; a fullPage picture or one element's never counts) and the point
// scaled to the page's own points by the window's size, read in the same call, so a picture that came smaller or larger
// than the window, as from a screen that draws more than one pixel a point, lands where the room saw it; `on: "page"`
// takes the page's own points as they are. A picture that came as a file, its answer words and no picture (a server started to keep
// pictures out of its answers, or a call that named a file), has no size to read there, and the file may be where this
// proxy cannot open it (a server in a container): the proxy measures it as the answer passes, by one call of its own
// that takes the window's picture as the server took it and gives back its first 24 bytes alone (CODE.size). A window of
// another shape than the picture, or a point off it, is refused in words with nothing pressed. A held pointer goes in a
// straight line in STEPS even moves, since a page that follows a drag listens for them; nothing in it is made to look
// like a hand. Refused like any call while a hand holds the tab.
// The front (need 238), with `front` on: the server's current tab brought to the front before a press, when another tab of
// its window stands in front of it. A page that opens a tab (a link to a new one) puts that tab in front, while the
// server's current tab stays the one it was; and in a browser the server was attached to (its --cdp-endpoint) a tab behind
// another is hidden and draws no frame, so a click, which waits for its element to rest over two frames, waits its whole
// time out and presses nothing. So each of the room's calls that press (PRESSES) has one call of the proxy's own ahead of
// it (CODE.front, toFront below), a few milliseconds on a tab that shows; what the room sends meanwhile waits behind it,
// as behind a wait's look. Each press of the proxy's own (the person's tap, text, key and scroll, the tick's tap, the
// mouse) brings the tab first in its own call, the person's text and keys before their field is marked, since a field in a
// hidden tab has no focus and would take no mark. A look that fails or takes LOOK_MS is left out, and the room's call goes on
// as it came; its answer does too, with no word of a tab that was brought. In a press's own call the step ends by itself
// (FRONT_MS), well inside the time that call is waited for (CALL_MS): no tab that gives no word holds that press back until
// the room, or the person's view, has been told that it was not made.
// The waits' shadow (settle.mjs), with `settle` given: a browser_wait_for of the room's whose only argument is `time`
// has one call of the proxy's own ahead of it (CODE.before) and one once the server has answered it (CODE.after), and
// `settle` gets that wait's line, numbers alone. The room's call goes on as it came, and so does its answer; what the
// room sends while the first look runs waits behind that call, so the server has it all in the room's order. A look that
// fails or takes LOOK_MS is left out and counted. None is made before a tab is known to be open (the server would open
// one for it), nor while a hand holds the tab, nor beside a wait that is watched already. Each look answers by an error
// of its own: browser_run_code_unsafe rests half a second after code that returns, and none after code that throws, so a
// look takes milliseconds of the room's wait. Nor does that server write an answer of its own for code that throws, which
// would take the page's news since the last one (a new title, a console line, a download) from the room's next answer.
import { challenge, TICK_MS, tickFrame, tickLook, tickOnce, tickShown } from "./browser.mjs";
import { handHost, handPublic, handWhere, startHand } from "./hand.mjs";
import { hiddenOut } from "./hidden.mjs";
import { EVERY, LAST, LOOK_MS, STILL, told, waitLine, watched, watchOff, watchOn } from "./settle.mjs";

export const HAND = "browser_hand";
export const DRIVE = "browser_run_code_unsafe";
export const CALL_MS = 15000;
export const FRONT_MS = 5000; // the tab to the front in a press's own call: a third of CALL_MS, the rest the press's
export const ASKED_MS = 600000; // a call of the room's with no answer in this long no longer holds a hand back
export const HAND_TOOL = {
  name: HAND,
  description:
    "Hands this browser's current tab to the person's own screen for a step on a form only that person can do, such as a code sent to their phone or a payment they confirm: a live view of the tab at a link you give the person in this room, which passes their own taps, typing, a few named keys and scrolling to it, so they do that step and press the send themselves. action hand (the default) starts it, take ends it; one tab at a time, 15 minutes at most, and it ends on the person's Done too. Until the tab is back this browser's every other tool waits, its reads too. What the person typed and the page did not take is emptied when the tab comes back, so the person presses the form's own send before Done; after, browser_snapshot says whether the form went, never taken as sent before that. A hand's end empties every password field on the page, the room's own included, so a room that filled one fills it again after it reads the page. Never from a worker.",
  inputSchema: { type: "object", properties: { action: { type: "string", enum: ["hand", "take"] } }, additionalProperties: false },
};
export const POINT = "browser_mouse";
export const SHOT = "browser_take_screenshot";
export const WAIT = "browser_wait_for";
export const STEPS = 12; // the moves a held pointer makes on its way: a page that follows a drag listens for them
export const POINT_TOOL = {
  name: POINT,
  description:
    "Moves, clicks, drags, presses or lets go of this browser's pointer at a point of its current tab, for what no element names: a canvas, a map, a slider, a picture in another site's frame, where browser_click and browser_drag have nothing to hold. Take browser_take_screenshot of the window first (not fullPage, not one element) and read x and y off that picture in its own pixels, from its top left: the point is scaled to the page for you, whatever size the picture came in, and whether it came in the answer or as a file you opened. on page takes x and y as the page's own points instead, as getBoundingClientRect gives them in the top page. action click (the default) clicks at x, y (button left, right or middle; count 2 for a double click); move puts the pointer there; drag presses at x, y, goes to to_x, to_y in a straight line and lets go; down presses at x, y and up goes to x, y and lets go, for a drag of more than one leg. The answer says where on the page it landed: take the picture again to see what it did, and again after the page scrolled or changed, before the next point is read.",
  inputSchema: {
    type: "object",
    properties: {
      action: { type: "string", enum: ["click", "move", "drag", "down", "up"] },
      x: { type: "number" },
      y: { type: "number" },
      to_x: { type: "number" },
      to_y: { type: "number" },
      on: { type: "string", enum: ["picture", "page"] },
      button: { type: "string", enum: ["left", "right", "middle"] },
      count: { type: "integer", enum: [1, 2] },
    },
    required: ["x", "y"],
    additionalProperties: false,
  },
};
export const TAKEN = "the room took it back";
// The seconds a call of the room's waits for and nothing else, else 0; whether a call of its can leave no tab open; and the
// tools whose answer says nothing of one.
const timed = (name, a) => (name === WAIT && a && typeof a === "object" && Object.keys(a).join() === "time" && Number.isFinite(a.time) && a.time > 0 ? a.time : 0);
const shuts = (name, a) => name === "browser_close" || (name === "browser_tabs" && a?.action === "close");
const TABLESS = /^browser_(?:get_config|install|cookie|localstorage|sessionstorage|storage|set_storage|route|unroute|network_state|\w+_tracing|\w+_video|stop_recording|resume)/;
// The room's calls that press or type on the page, the server's own pointer among them (browser_mouse is the proxy's).
export const PRESSES = /^browser_(?:click|hover|drag|drop|check|uncheck|type|fill_form|select_option|press_\w+|key(?:down|up)|mouse_\w+)$/;
const MARK = "YERK" + "HAND"; // the answer's mark: the code below builds it at run time, so an echo of the code never holds it

const num = (v) => {
  const n = Number(v);
  if (!Number.isFinite(n)) throw new Error("not a number");
  return String(n);
};
const shape = (body) => `async (page) => { const m = ["YERK", "HAND"].join(""); ${body} }`;
const OK = `return m + ":ok:" + m;`;
// The person's text or key marks, before it goes in and in the same call, the field it goes to: in whichever frame has
// the focus, its focused element through open shadow roots, when that is an input that takes text, a textarea or a
// contenteditable. The mark is a map on that frame's window, the field's own autocomplete kept in it; an input's or a
// textarea's autocomplete is off from its first mark until the end, so Chrome saves none of what is typed there into
// the tab's history or the profile's session files. The mark is kept on the field itself too, at its first mark: its
// data-ac-kept attribute, the field's own autocomplete as it was ("" when it had none, and on a contenteditable), never
// written again, so a copy the page makes of the field carries it to the sweep below; a copy the person types in again
// is marked with that attribute's autocomplete as its own, never the mark's off. The name holds no product name: a page
// and every script on it read a field's attributes. A frame that cannot be read fails the input: no text lands
// unmarked.
const TYPED = `for (const f of page.frames()) await f.evaluate(() => { let e = document.hasFocus() ? document.activeElement : null; while (e && e.shadowRoot && e.shadowRoot.activeElement) e = e.shadowRoot.activeElement; const field = e instanceof HTMLTextAreaElement || (e instanceof HTMLInputElement && !["checkbox", "radio", "button", "submit", "reset", "file", "image", "range", "color", "hidden"].includes(e.type)); if (e && (field || e.isContentEditable)) { const s = (window[Symbol.for("yerk.typed")] ??= new Map()); if (!s.has(e)) { const k = e.getAttribute("data-ac-kept"); if (k === null) { s.set(e, e.getAttribute("autocomplete")); e.setAttribute("data-ac-kept", field ? (e.getAttribute("autocomplete") ?? "") : ""); } else s.set(e, k === "" ? null : k); } if (field) e.setAttribute("autocomplete", "off"); } });`;
// The sweep, after the marks' emptying in the same call: every password field on the page emptied through the browser's
// own protocol, whatever the page did to it or to the marks. A field is an input, by its local name whatever the case
// the page's markup gives it (a page served as XHTML names it in lower case; one of another namespace is passed by,
// never a fault), whose type is password, whose autocomplete holds current-password, new-password or one-time-code, or
// whose name or id holds passw, pwd, passcode or passphrase (a box a show-password control put in place drops the type
// but keeps such a name) and that is no checkbox, radio, button, submit, reset, image, file, range or color; and so is
// every element that carries the mark's data-ac-kept, whatever its type, name or kind (a copy of a field the person
// typed in: an input, a textarea or a contenteditable's copy). The room's own values are emptied with the person's. A
// session for the page and one for each frame of a process of its own (a frame of its parent's process is in its
// parent's document); each session's document read whole, through frames and open and closed shadow roots, the
// browser's own roots inside a field skipped. Each field with a value is emptied in a world of the sweep's own in its
// frame, where no script of the page reaches the setter or the function: that world's value setter (an input's, a
// textarea's) or its text removed (any other element that carries the attribute), then input and change, so a
// framework's state follows; an element that carries the attribute has its autocomplete put back from it, emptied or
// not, and the attribute taken off, so none is left on the page the sweep reaches. A refused command or a function that
// threw fails the call, and the blank follows; a frame whose session cannot be opened is counted, never read. Every
// session is detached before the call returns, and the document read never leaves it: the answer is counts alone, with
// whether the tab is at about:blank.
const WIPE = `function () { if (!(this instanceof HTMLInputElement)) return false; const d = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value"); if (d.get.call(this) === "") return false; d.set.call(this, ""); this.dispatchEvent(new InputEvent("input", { bubbles: true, composed: true, inputType: "deleteContent" })); this.dispatchEvent(new Event("change", { bubbles: true })); return true; }`;
const KEPT = `function () { const k = this.getAttribute("data-ac-kept"); const kind = this instanceof HTMLInputElement ? HTMLInputElement : this instanceof HTMLTextAreaElement ? HTMLTextAreaElement : null; const d = kind && Object.getOwnPropertyDescriptor(kind.prototype, "value"); const had = d ? d.get.call(this) !== "" : this.textContent !== ""; if (had) { if (d) d.set.call(this, ""); else this.textContent = ""; this.dispatchEvent(new InputEvent("input", { bubbles: true, composed: true, inputType: "deleteContent" })); this.dispatchEvent(new Event("change", { bubbles: true })); } if (kind && k !== null) k === "" ? this.removeAttribute("autocomplete") : this.setAttribute("autocomplete", k); this.removeAttribute("data-ac-kept"); return had; }`;
const SWEEP = `const keeps = (list) => { for (let i = 0; i + 1 < (list || []).length; i += 2) if (String(list[i]).toLowerCase() === "data-ac-kept") return true; return false; }; const hit = (list) => { const a = new Map(); for (let i = 0; i + 1 < (list || []).length; i += 2) a.set(String(list[i]).toLowerCase(), String(list[i + 1])); if (a.has("data-ac-kept")) return true; const type = (a.get("type") || "").toLowerCase(); if (type === "password") return true; if ((a.get("autocomplete") || "").toLowerCase().split(/\\s+/).some((t) => ["current-password", "new-password", "one-time-code"].includes(t))) return true; return [a.get("name"), a.get("id")].some((v) => /passw|pwd|passcode|passphrase/i.test(v || "")) && !["checkbox", "radio", "button", "submit", "reset", "image", "file", "range", "color"].includes(type); }; let w = 0, u = 0; const all = []; const main = page.mainFrame(); try { for (const f of page.frames()) { let c; try { c = await page.context().newCDPSession(f === main ? page : f); } catch (e) { if (f === main) throw e; if (!String(e && e.message).includes("does not have a separate CDP session")) u++; continue; } all.push(c); const { root } = await c.send("DOM.getDocument", { depth: -1, pierce: true }); const top = (await c.send("Page.getFrameTree")).frameTree.frame.id; const found = []; const walk = [[root, top]]; while (walk.length) { const [x, fr] = walk.pop(); const kept = keeps(x.attributes); if ((kept || String(x.localName || x.nodeName || "").toLowerCase() === "input") && hit(x.attributes)) found.push([x.backendNodeId, fr, kept]); for (const y of x.children || []) walk.push([y, fr]); for (const y of x.shadowRoots || []) if (y.shadowRootType !== "user-agent") walk.push([y, fr]); if (x.contentDocument) walk.push([x.contentDocument, x.frameId || fr]); } const worlds = new Map(); for (const [id, fr, kept] of found) { if (!worlds.has(fr)) worlds.set(fr, (await c.send("Page.createIsolatedWorld", { frameId: fr, worldName: "yerk-sweep" })).executionContextId); const { object } = await c.send("DOM.resolveNode", { backendNodeId: id, executionContextId: worlds.get(fr) }); const r = await c.send("Runtime.callFunctionOn", { objectId: object.objectId, functionDeclaration: kept ? ${JSON.stringify(KEPT)} : ${JSON.stringify(WIPE)}, returnByValue: true }); if (r.exceptionDetails) throw new Error("the sweep's emptying threw"); if (r.result && r.result.value === true) w++; } } } finally { for (const c of all) await c.detach().catch(() => {}); } const b = main.url() === "about:blank" ? 1 : 0;`;

// The tab to the front, in the server's process on its current tab. A tab that shows is left as it is, after one question
// to its page. So is a hidden one when no other tab of its window shows: the window is minimized then, or covered where the
// browser can tell, no tab stands in front of this one, and to bring it up is to put the window over whatever is on that
// screen (a tab brings its window with it, as the server's own browser_tabs does when it selects one). A tab with no word
// in half a second (a page that is busy, a dialog) is none to bring, and among the others one that may stand in front; so is
// one whose window cannot be read. A new tab whose site has not answered yet is in no list of Playwright's: the browser
// itself is asked for the page targets with no address, and one in this window may stand in front (a browser that does not
// say has none). Neither of the two can say that it shows, so neither counts in a window the browser says is minimized; a
// tab that does say so stands in front whatever the browser says of its window. The first tab found in front settles it, so
// a question with no answer keeps no tab behind one that shows. Each question goes through a session of its own, whose end
// is never waited for: Playwright asks that tab's page something before it ends one, and a page with a dialog open, or in a
// long script, does not answer until that is over. Once the tab has said that it is hidden the rest has `ms` at most,
// whatever does not answer, and nothing is brought after that. Brought, the tab has half a second at most to draw, so a key
// that comes next finds a page that has drawn.
export async function toFront(page, ms) {
  const wait = (time) => page.waitForTimeout(time).then(() => "", () => "");
  const state = (p) => Promise.race([p.evaluate(() => document.visibilityState).catch(() => ""), wait(500)]);
  const asked = async (p, ask) => {
    const c = await page.context().newCDPSession(p);
    try {
      return await ask(c);
    } finally {
      c.detach().catch(() => {});
    }
  };
  const place = (c, of) => c.send("Browser.getWindowForTarget", of);
  if ((await state(page)) !== "hidden") return false;
  let late = false;
  const bring = async () => {
    const at = await asked(page, place).catch(() => null);
    const own = at?.windowId ?? null;
    const small = at?.bounds?.windowState === "minimized";
    const over = async (p) => {
      const says = await state(p);
      return says !== "hidden" && (says === "visible" || !small) && (own === null || (await asked(p, place).then((w) => w.windowId, () => own)) === own);
    };
    const coming = async (c) => {
      if (small) return false;
      const fresh = (await c.send("Target.getTargets")).targetInfos.filter((t) => t.type === "page" && !t.subtype && !t.url);
      return (await Promise.all(fresh.map((t) => place(c, { targetId: t.targetId }).then((w) => w.windowId === own, () => false)))).includes(true);
    };
    const tabs = [...page.context().pages().filter((p) => p !== page).map(over), asked(page, coming)];
    const front = await Promise.any(tabs.map((t) => t.then((is) => is || Promise.reject()))).catch(() => false);
    if (late || !front) return false;
    await page.bringToFront();
    await Promise.race([page.evaluate(() => new Promise((f) => requestAnimationFrame(() => requestAnimationFrame(() => f())))).catch(() => {}), wait(500)]);
    return true;
  };
  return Promise.race([bring(), wait(ms).then(() => !(late = true))]);
}
// The step as code, `ms` long at most past the tab's own word, which has half a second: whatever it meets, what comes after it runs.
const front = (ms) => `await (${toFront})(page, ${ms}).catch(() => {});`;
const FRONT = front(FRONT_MS);

// The shapes, each a function of page: data goes in as a number or a JSON string, which JavaScript reads as a literal.
export const CODE = {
  frame: () => shape(`const b = await page.screenshot({ type: "jpeg", quality: 60, timeout: 10000 }); const v = page.viewportSize() || await page.evaluate(() => ({ width: innerWidth, height: innerHeight })); return m + ":" + v.width + ":" + v.height + ":" + b.toString("base64") + ":" + m;`),
  tap: (x, y) => shape(`${FRONT} await page.mouse.click(${num(x)}, ${num(y)}); ${OK}`),
  text: (t) => shape(`${FRONT} ${TYPED} await page.keyboard.insertText(${JSON.stringify(String(t))}); ${OK}`),
  key: (k) => shape(`${FRONT} ${TYPED} await page.keyboard.press(${JSON.stringify(String(k))}); ${OK}`),
  scroll: (n) => shape(`${FRONT} await page.mouse.wheel(0, ${num(n)}); ${OK}`),
  // every marked field still on the page, in every frame, emptied as the page's own code follows: the native value
  // setter (a framework's own setter on the element is passed by), then input and change; a contenteditable's text
  // removed; then its autocomplete as it was, and the mark's attribute taken off. A marked field no longer in the
  // document is emptied too, with no event and nothing put back, so a page that puts the same element back after the
  // end shows nothing typed; it is not counted. Then the sweep, above. Answers how many the marks emptied, how many the
  // sweep did, how many frames it could not reach, and 1 when the tab is at about:blank, else 0.
  empty: () => shape(`let n = 0; for (const f of page.frames()) n += await f.evaluate(() => { let k = 0; const s = window[Symbol.for("yerk.typed")]; for (const [e, a] of s ?? []) { const field = e instanceof HTMLInputElement || e instanceof HTMLTextAreaElement; if (field) Object.getOwnPropertyDescriptor((e instanceof HTMLTextAreaElement ? HTMLTextAreaElement : HTMLInputElement).prototype, "value").set.call(e, ""); else e.textContent = ""; if (!e.isConnected) continue; e.dispatchEvent(new InputEvent("input", { bubbles: true, composed: true, inputType: "deleteContent" })); e.dispatchEvent(new Event("change", { bubbles: true })); if (field) a === null ? e.removeAttribute("autocomplete") : e.setAttribute("autocomplete", a); e.removeAttribute("data-ac-kept"); k++; } s?.clear(); return k; }); ${SWEEP} return m + ":" + n + ":" + w + ":" + u + ":" + b + ":" + m;`),
  // the tab sent to about:blank, its old document gone at the commit, when the emptying cannot run
  blank: () => shape(`await page.goto("about:blank", { waitUntil: "commit", timeout: 10000 }); ${OK}`),
  // the tick's look (browser.mjs tickLook, its in-page functions its arguments, then its scroll as the literal true when
  // `scroll` is true, else false): the load's key as a URI component (no colon in it), the box's centre or "-:-", then
  // passed, a picture round and away (a box off the screen) as 1 or 0
  // the measure of a picture of the window that came as a file: the window's picture taken as the server takes its own
  // (`scale` css, a picture in the page's points, unless the room's call said device), and its first 24 bytes given
  // back, a PNG's header with its width and height, read as any picture's (pictureSize); no pixel of it leaves the server
  size: (scale) => shape(`const b = await page.screenshot({ type: "png", scale: ${scale === "device" ? '"device"' : '"css"'}, timeout: 10000 }); return m + ":" + b.subarray(0, 24).toString("base64") + ":" + m;`),
  // the mouse: the tab in front, then the window's size read (a tab has its window's size once it is in front), then each
  // point scaled from a picture of it `pw` by `ph` to the page's own points (pw 0: they are the page's already); a window of
  // another shape than the picture answers moved and a point off the window off, nothing pressed; else the action, a held
  // pointer's way in STEPS even moves, and ok with the window's size and where the two points landed (the second is the
  // first again when the action has one)
  point: ({ action, x, y, tx = x, ty = y, pw = 0, ph = 0, button = "left", count = 1 }) => {
    const held = JSON.stringify(String(button));
    const acts = {
      move: `await page.mouse.move(a[0], a[1]);`,
      click: `await page.mouse.click(a[0], a[1], { button: ${held}, clickCount: ${num(count)} });`,
      drag: `await page.mouse.move(a[0], a[1]); await page.mouse.down({ button: ${held} }); await page.mouse.move(b[0], b[1], { steps: ${STEPS} }); await page.mouse.up({ button: ${held} });`,
      down: `await page.mouse.move(a[0], a[1]); await page.mouse.down({ button: ${held} });`,
      up: `await page.mouse.move(a[0], a[1], { steps: ${STEPS} }); await page.mouse.up({ button: ${held} });`,
    };
    if (!Object.hasOwn(acts, action)) throw new Error("not an action");
    return shape(`${FRONT} const v = page.viewportSize() || await page.evaluate(() => ({ width: innerWidth, height: innerHeight })); const pw = ${num(pw)}, ph = ${num(ph)}; const size = ":" + v.width + ":" + v.height + ":"; if (pw && Math.abs(v.width * ph - v.height * pw) > 0.02 * v.height * pw) return m + ":moved" + size + m; const at = (x, y) => (pw ? [Math.round((x * v.width) / pw), Math.round((y * v.height) / ph)] : [Math.round(x), Math.round(y)]); const a = at(${num(x)}, ${num(y)}), b = at(${num(tx)}, ${num(ty)}); if ([a, b].some((q) => q[0] < 0 || q[1] < 0 || q[0] > v.width || q[1] > v.height)) return m + ":off" + size + m; ${acts[action]} return m + ":ok" + size + a.join(":") + ":" + b.join(":") + ":" + m;`);
  },
  // the tick's look, above, its answer thrown, never returned
  look: (scroll) => shape(`const r = await (${tickLook})(page, ${tickFrame}, ${tickShown}, ${challenge}, ${scroll === true ? "true" : "false"}); throw new Error(m + ":" + [encodeURIComponent(r.key), r.box ? r.box.x : "-", r.box ? r.box.y : "-", r.passed ? 1 : 0, r.round ? 1 : 0, r.away ? 1 : 0].join(":") + ":" + m);`),
  // the call ahead of a press of the room's: the tab to the front (toFront), its answer thrown, never returned
  front: () => shape(`${front(LOOK_MS - 500)} throw new Error(m + ":ok:" + m);`),
  // the waits' shadow (settle.mjs): the look before a wait, which ends by itself `ms` after it began when no look after
  // comes, and the look after, its answer the times watchOff gives; each answer thrown, never returned
  before: (ms) => shape(`await (${watchOn})(page, ${JSON.stringify(`(${told})(${STILL * 1000}, ${EVERY})`)}, ${num(ms)}); throw new Error(m + ":ok:" + m);`),
  after: () => shape(`throw new Error(m + ":" + await (${watchOff})(page, ${STILL * 1000}) + ":" + m);`),
};
// The look's answer as CODE.look gives it, as tickOnce reads it; any other answer throws.
export function looked(text) {
  const [key, x, y, passed, round, away, ...more] = String(text).split(":");
  const number = (v) => /^-?[0-9]+(?:\.[0-9]+)?(?:e[-+]?[0-9]+)?$/i.test(v);
  const none = x === "-" && y === "-";
  if (more.length || !key || !(none || (number(x) && number(y))) || ![passed, round, away].every((v) => v === "0" || v === "1")) throw new Error("the look gave no answer");
  return { key, box: none ? null : { x: Number(x), y: Number(y) }, passed: passed === "1", round: round === "1", away: away === "1" };
}
// The size of a picture from its first bytes, given as base64: a PNG's from its header, a JPEG's from its first frame
// header (the first 64 KB are read, past its tables); null for anything else, what is no text included. No picture is
// decoded.
export function pictureSize(b64) {
  const b = Buffer.from(typeof b64 === "string" ? b64.slice(0, 87384) : "", "base64");
  if (b.length >= 24 && b.readUInt32BE(0) === 0x89504e47 && b.toString("latin1", 12, 16) === "IHDR") return { w: b.readUInt32BE(16), h: b.readUInt32BE(20) };
  if (b.length < 4 || b[0] !== 0xff || b[1] !== 0xd8) return null;
  for (let i = 2; i + 8 < b.length; i += 2 + b.readUInt16BE(i + 2)) {
    if (b[i] !== 0xff) return null;
    const k = b[i + 1];
    if (k >= 0xc0 && k <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(k)) return { w: b.readUInt16BE(i + 7), h: b.readUInt16BE(i + 5) };
  }
  return null;
}
// The size of the first picture an answer carries that has one to read, else null. Every answer of the server's to a
// picture of the window is read here before it goes on, so an answer of any shape has none to read and never throws: a
// throw here is no call's refusal, it ends the proxy and the room's browser with it. A content that is no list holds
// no picture.
const pictureOf = (result) => (Array.isArray(result?.content) ? result.content : []).map((c) => (c?.type === "image" ? pictureSize(c.data) : null)).find((s) => s && s.w > 0 && s.h > 0) ?? null;
// Whether an answer holds its picture nowhere in itself: words and no picture, as a server answers that saved the
// picture to a file and gives the file's link (in its text, or as an item of another kind beside it). An answer of any
// other shape is none: a picture with no size to read is no file, and neither is an answer with no words.
const filed = (result) => Array.isArray(result?.content) && result.content.some((c) => c?.type === "text") && !result.content.some((c) => c?.type === "image");
// Whether a browser_take_screenshot call asks for the window as it shows: no fullPage and no one element.
const whole = (a) => !["fullPage", "ref", "element", "selector", "target"].some((k) => a?.[k]);
const POINT_USE = `${POINT}: action is click, move, drag, down or up; x and y are numbers, and a drag takes to_x and to_y too, no other action does; on is picture or page; button is left, right or middle; count is 1 or 2; and nothing else`;
const NO_PICTURE = `${POINT}: nothing was pressed: no picture of the window has come through this browser's answers yet, so a point on one cannot be placed. Take ${SHOT} of the window (not fullPage, not one element) and read x and y off it, or give the page's own points with on page`;
const NO_SIZE = (why) => `${POINT}: nothing was pressed: the newest picture of the window came as a file, and its size could not be measured: ${why}. So a point on it cannot be placed: take ${SHOT} of the window again, or give the page's own points with on page`;
const OWN = "yerk-hand-"; // the ids of the proxy's own calls
const EMPTIED = (k) => `what the person typed and the page did not take was emptied: ${k} field(s)`;
const BLANKED = "what the person typed and the page did not take could not be emptied, so the page was blanked (the tab sent to about:blank)";
const SHUT = "the person's view of the tab ended, but what they typed and the page did not take could not be emptied, and the tab could not be sent to about:blank, so the tab is not this room's: browser_hand with action take tries both again";

// The reason a text gives, 200 characters at most: its first non-blank line that is no markdown header (one or more #,
// then a space), as the server's error answers open with one over the line that says why; when every line is a header,
// the first one's own words.
const HEADER = /^#+ /;
const firstLine = (t) => {
  const lines = String(t ?? "").split("\n").map((l) => l.trimStart()).filter((l) => l.trim()); // a header's space kept to read
  return (lines.find((l) => !HEADER.test(l)) ?? lines[0]?.replace(HEADER, "") ?? "").trim().slice(0, 200);
};

const wordsOf = (result) => (Array.isArray(result?.content) ? result.content : []).filter((c) => c?.type === "text").map((c) => String(c.text)).join("\n");
// The page's address in an answer of the server's that says it, "" in any other; and the calls that make a page's load anew at any address.
const addressOf = (result) => /^- Page URL: (.*)$/m.exec(wordsOf(result))?.[1] ?? "";
const LOADS = /^browser_(?:navigate\w*|reload|tabs)$/;
const between = (text) => new RegExp(`${MARK}:(.*?):${MARK}`, "s").exec(text)?.[1];

// What one answer of the server's carries between the marks; a refusal, an error or an answer with no mark throws.
export function marked(result) {
  const text = wordsOf(result);
  const m = between(text);
  if (result?.isError || m === undefined) throw new Error(firstLine(text) || "the browser's server gave no answer");
  return m;
}

// The same for a look, the tick's or one of the waits' shadow, whose answer is an error its code threw; one with no mark
// throws, garbled when it was no error: an error of the server's own says the look did not run, never that it saw nothing.
export function thrown(result) {
  const m = between(wordsOf(result));
  if (m === undefined) throw Object.assign(new Error("the look gave no word"), { garbled: !result?.isError });
  return m;
}

// A page as hand.mjs's view asks one (screenshot, evaluate for its size, mouse and keyboard), over `run`, one call of
// browser_run_code_unsafe with the code given; the size is the frame's own, read with it.
export function mcpPage(run) {
  let size = [0, 0];
  const act = async (code) => void marked(await run(code));
  return {
    async screenshot() {
      const [w, h, b64] = marked(await run(CODE.frame())).split(":");
      size = [Number(w), Number(h)];
      return Buffer.from(String(b64 ?? ""), "base64");
    },
    async evaluate() {
      return size;
    },
    mouse: { click: (x, y) => act(CODE.tap(x, y)), wheel: (_x, y) => act(CODE.scroll(y)) },
    keyboard: { insertText: (t) => act(CODE.text(t)), press: (k) => act(CODE.key(k)) },
  };
}

const said = (text, refused = false) => ({ content: [{ type: "text", text }], ...(refused ? { isError: true } : {}) });

// The proxy: `toClient(line)` and `toServer(line)` write one message each; `client(line)` and `server(line)` take one
// line from each side. Returns { client, server, end(why, { serverGone }), live() }, serverGone true when the server's
// own process ended. A line that is no JSON goes on as it came. `hand` false: no browser_hand; `tick` true: the tick;
// `point` true: browser_mouse; `front` true: the tab to the front before a press of the room's; `settle`, a function, the
// waits' shadow: it is given each wait's line.
export function proxy({ toClient, toServer, settings = {}, worker = false, hand: hands = true, tick = false, point: points = false, front = false, settle = null, deps = {} }) {
  const lists = new Set(); // the client's tools/list calls, whose answers get browser_hand and browser_mouse
  let shot = null; // the newest picture of the window the server answered with: { w, h }, null when its answer had none to read; for one that came as a file, its measure: a promise of { w, h }, or of { why } when it could not be measured
  let sizing = 0; // the measures still on their way
  let pointing = 0; // the mouse's calls still on their way
  const tapped = new Set(); // the page loads the tick tapped on, by key
  let load = 0; // the page loads this proxy can tell apart by what passes it: a call that makes one, an address new in an answer
  let address = "";
  let mute = -1; // the one of them whose look the server gave no answer to: not looked at again
  let ticking = 0; // replies held for the tick
  let tab = false; // the server is known to have a tab open: its newest answer to a call of the room's says so
  let ahead = null; // the call ahead of a wait or a press of the room's while it runs, over once that one went on
  const waited = new Map(); // the waits a look went ahead of, by id: { asked, at, out }, `out` counting that look when it was left out
  let looking = 0; // the waits' answers held for the look after
  const mine = new Map(); // this proxy's own calls, by id: { resolve, reject, timer }
  const notes = new Map(); // a client call's id: the note put before its answer
  const asked = new Map(); // the room's calls on their way to the server, by id: the tool's name and when it was sent
  const now = deps.now ?? Date.now;
  let pending = ""; // why the last hand ended, for the next answer
  let n = 0;
  let gone = false; // the server ended: nothing more is sent to it or waited for
  let slot = null; // { hand, cut, why, off, starting, flying, ending, how, shut, tried }

  // One call of the proxy's own; its answer never reaches the client, a late one neither (server below).
  function run(code, ms) {
    if (gone) return Promise.reject(new Error("the browser's server ended"));
    const id = `${OWN}${++n}`;
    return new Promise((resolve, reject) => {
      const late = Object.assign(new Error(`the browser did not answer in ${(ms ?? CALL_MS) / 1000} s`), { late: true });
      const timer = setTimeout(() => (mine.delete(id), reject(late)), ms ?? deps.callMs ?? CALL_MS);
      timer.unref?.();
      mine.set(id, { resolve, reject, timer });
      toServer(JSON.stringify({ jsonrpc: "2.0", id, method: "tools/call", params: { name: DRIVE, arguments: { code } } }));
    });
  }

  // The view's calls for hand s, each kept until it settles, which the hand's end waits for; none once that end has begun,
  // so an input still on its way through the view when Done came never lands after the emptying.
  const drive = (s) => (code) => {
    if (s.ending) return Promise.reject(new Error("the hand has ended"));
    const p = run(code);
    s.flying.add(p);
    p.finally(() => s.flying.delete(p)).catch(() => {});
    return p;
  };

  // How the end of hand s left the tab, in words the room reads: "" when nothing the person typed was left on the page (or
  // the server is gone, and the page with it), else that it was emptied, one call, with the frames the sweep could not
  // reach, or that the page was blanked because it could not be, one call more; null when neither ran. A blank sent at
  // an end of s is kept: a later end of s that finds nothing to empty on about:blank says the page was blanked, since a
  // blank that answered late went through.
  async function clear(s) {
    if (gone) return "";
    try {
      const got = marked(await run(CODE.empty())).split(":");
      if (got.length !== 4 || !got.every((v) => /^[0-9]+$/.test(v)) || !["0", "1"].includes(got[3])) throw new Error("the emptying gave no count");
      const [n, w, u, b] = got.map(Number);
      const k = n + w;
      if (!k && b && s.tried) return BLANKED;
      return k || u ? `${EMPTIED(k)}${u ? `; ${u} frame(s) the browser could not reach were not swept` : ""}` : "";
    } catch {
      if (!gone) s.tried = true;
      return run(CODE.blank()).then(marked).then(() => BLANKED, () => (gone ? "" : null));
    }
  }

  // The hand's end, however it came: the tab stays the person's while every input already sent lands and what they typed
  // is cleared; only then is it the room's again. When neither the emptying nor the blank runs and the server still does,
  // the tab stays shut, every call of the room's but browser_hand refused, and a take runs this again.
  async function finish(s, why) {
    await Promise.allSettled([...s.flying]);
    const how = await clear(s);
    if (slot !== s) return;
    if (how === null) {
      s.shut = why;
      return;
    }
    s.how = how;
    slot = null;
    if (why !== TAKEN) pending = `the tab is back from the person's screen: ${why}${how ? `; ${how}` : ""}; read it with browser_snapshot to see whether the form went, never taken as sent before that`;
  }

  function ended(s, why) {
    if (slot !== s || s.ending) return;
    s.ending = finish(s, why);
  }

  async function cut(s, why) {
    if (s.hand) s.hand.end(why);
    else s.cut ||= why;
    await s.starting;
    await s.ending;
  }

  function claim() {
    const s = { hand: null, cut: "", why: "", off: "", flying: new Set(), ending: null, how: "", shut: "", tried: false };
    slot = s;
    pending = ""; // a new hand's start: the end the kept note tells of is over, never said while this one is live or starting
    s.starting = (async () => {
      let no = "";
      let hand = null;
      try {
        const page = (deps.page || mcpPage)(drive(s));
        try {
          await page.screenshot(); // the first frame before any link: the server draws the tab, or the hand is refused with why
        } catch (err) {
          throw new Error(`the browser's server did not draw its tab through ${DRIVE}: ${firstLine(err?.message || err)}`);
        }
        const { host, why } = await handHost(settings.browserHandListen, deps.tailnet);
        s.why = why ?? "";
        const port = Number(settings.browserHandPort) || 0;
        const last = port && Math.min(65535, port + (Number(settings.browserHandPortCount) || 8) - 1);
        const front = handPublic(settings.browserHandPublic, port);
        s.off = front.why ?? "";
        if (!s.cut) hand = await (deps.startHand || startHand)(page, { host, port, last, front: front.origin, minutes: Number(settings.browserHandMinutes) || 15, onEnd: (w) => ended(s, w) });
      } catch (err) {
        no = `browser_hand: the view did not start: ${firstLine(err?.message || err)}`;
      }
      if (s.cut) {
        await hand?.close();
        hand = null;
        no = `browser_hand: the tab was not handed: ${s.cut} before its view started`;
      }
      s.hand = hand;
      if (!hand && slot === s) slot = null;
      return no;
    })();
    return s;
  }

  function handed(s) {
    const { hand, why, off } = s;
    const gone = hand.ended();
    if (gone) return said(`browser_hand: the tab was not handed: its view ended before the room was told of its link: ${gone}`, true);
    const left = Math.max(1, Math.round((hand.until - Date.now()) / 60000));
    const where = handWhere(hand, why, off);
    return said([
      `the browser's tab is on the person's screen for ${left} min at most. Give the person whose form it is this link, in this room, to open ${where}:`,
      hand.link,
      "It shows the tab live and passes their own taps, typing and scrolling to it, so they do the step only they can do and press its send themselves; Done there hands it back. What they typed and the page did not take is emptied when the tab comes back, so they press the form's own send before Done. Until then this browser's every other tool waits, its reads too (browser_hand with action take ends it now); browser_snapshot after says whether it went, never taken as sent before that.",
    ].join("\n"));
  }

  async function hand(args) {
    const keys = Object.keys(args ?? {});
    const action = args?.action ?? "hand";
    if (keys.some((k) => k !== "action") || !["hand", "take"].includes(action)) return said("browser_hand: action is hand or take, and nothing else", true);
    if (action === "take") {
      const s = slot;
      if (!s) return said("browser_hand take: no tab is on the person's screen", true);
      if (s.shut) {
        s.shut = "";
        s.ending = finish(s, TAKEN); // the end again: the emptying, else the blank
      }
      await cut(s, TAKEN);
      if (slot === s) return said(`browser_hand take: ${SHUT}`, true);
      return said(`the tab is back: the person's view of it ended${s.how ? `; ${s.how}` : ""}. Read it with browser_snapshot to see whether the form went, never taken as sent before that`);
    }
    if (worker) return said("browser_hand: a tab is never handed from a worker: a worker has no person to hand it to; leave this form's send to the room's own turn, where the person is", true);
    if (slot?.ending) await slot.ending;
    if (slot?.shut) return said(`browser_hand: ${SHUT}`, true);
    // a call of the room's still running would end, and the server write its page, while the tab is the person's
    if (!slot && (running() || ticking || pointing || sizing || looking)) return said("browser_hand: another call of this browser's has not answered yet, and it would end while the tab is on the person's screen: ask again once it has answered", true);
    const s = slot ?? claim();
    const no = await s.starting;
    return no ? said(no, true) : handed(s);
  }

  // The measure of a picture of the window that came as a file: one call of the proxy's own, sent as the picture's answer
  // passes, so the window is still as the picture shows it. It never throws: a refusal, a time run out or an answer with
  // no size in it is the why the mouse says.
  function sized(scale) {
    sizing++;
    const read = (r) => {
      const s = pictureSize(marked(r));
      if (!s || !(s.w > 0 && s.h > 0)) throw new Error("the measure gave no size");
      return s;
    };
    return run(CODE.size(scale)).then(read).catch((err) => ({ why: firstLine(err?.message || err) || "it failed" })).finally(() => sizing--);
  }

  // The mouse: one call of the proxy's own, its points off the newest picture of the window unless `on` says page, and
  // what the code answered said in words; a refusal is the tool's error, and nothing was pressed.
  async function point(args) {
    const a = args ?? {};
    const { action = "click", on = "picture", button = "left", count = 1 } = a;
    const two = action === "drag";
    const fine = Object.keys(a).every((k) => ["action", "x", "y", "to_x", "to_y", "on", "button", "count"].includes(k))
      && ["click", "move", "drag", "down", "up"].includes(action) && ["picture", "page"].includes(on) && ["left", "right", "middle"].includes(button) && [1, 2].includes(count)
      && ["x", "y", ...(two ? ["to_x", "to_y"] : [])].every((k) => typeof a[k] === "number" && Number.isFinite(a[k])) && (two || (a.to_x === undefined && a.to_y === undefined));
    if (!fine) return said(POINT_USE, true);
    const pic = on === "picture" ? await shot : { w: 0, h: 0 }; // a measure still on its way is waited for
    if (!pic) return said(NO_PICTURE, true);
    if (pic.why) return said(NO_SIZE(pic.why), true);
    const got = marked(await run(CODE.point({ action, x: a.x, y: a.y, ...(two ? { tx: a.to_x, ty: a.to_y } : {}), pw: pic.w, ph: pic.h, button, count }))).split(":");
    const [how, w, h, ax, ay, bx, by] = got;
    if (!["ok", "moved", "off"].includes(how) || got.length !== (how === "ok" ? 7 : 3) || !got.slice(1).every((v) => /^[0-9]+$/.test(v))) throw new Error("the pointer gave no answer");
    const of = pic.w ? `the picture, which is ${pic.w} by ${pic.h}: x from 0 to ${pic.w} and y from 0 to ${pic.h}` : `the window, which is ${w} by ${h} points: x from 0 to ${w} and y from 0 to ${h}`;
    if (how === "moved") return said(`${POINT}: nothing was pressed: the window is ${w} by ${h} points now and the newest picture of it is ${pic.w} by ${pic.h}, another shape, so a point on that picture is no point of the window. Take ${SHOT} again and read x and y off the new picture`, true);
    if (how === "off") return said(`${POINT}: nothing was pressed: a point is off ${of}`, true);
    const with_ = button === "left" ? "" : ` with the ${button} button`;
    const did = {
      click: `clicked${count === 2 ? " twice" : ""}${with_} at ${ax}, ${ay}`,
      move: `the pointer is at ${ax}, ${ay}`,
      drag: `pressed${with_} at ${ax}, ${ay}, went to ${bx}, ${by} in a straight line and let go there`,
      down: `pressed${with_} at ${ax}, ${ay} and holding: action up lets go`,
      up: `went to ${ax}, ${ay} and let go${with_} there`,
    }[action];
    return said(`${did}, in the page's own points${pic.w ? ` (the window is ${w} by ${h} of them, the picture ${pic.w} by ${pic.h})` : ""}. ${SHOT} shows what it did`);
  }

  const answer = (id, result) => toClient(JSON.stringify({ jsonrpc: "2.0", id, result }));
  // Why a look was left out, as its count in the wait's line: its time ran out, the server refused it or the page's code
  // threw, or it answered nothing that can be read.
  const why = (err) => ({ [err?.late ? "late" : err?.garbled ? "garbled" : "refused"]: 1 });
  // While a hand holds the tab, starting, live or ending, every call of the room's but browser_hand is refused, its reads
  // too, and so is the answer to one already on its way: no word of the page is in it.
  // Whether a call of the room's is still on its way: one sent less than ASKED_MS ago with no answer yet.
  const running = () => {
    const t = now() - ASKED_MS;
    for (const a of asked.values()) if (a.at >= t) return true;
    return false;
  };
  const waits = (name) => said(slot?.shut ? `${name} waits: ${SHUT}` : `${name} waits: the tab is on the person's screen. browser_hand with action take ends that now; until then this browser's every other tool waits, its reads too`, true);

  async function client(line) {
    while (ahead) await ahead;
    let msg;
    try {
      msg = JSON.parse(line);
    } catch {
      return toServer(line);
    }
    const asks = msg && typeof msg === "object" && msg.id !== undefined && msg.id !== null;
    if (asks && msg.method === "tools/list" && (hands || points)) lists.add(msg.id);
    if (asks && msg.method === "tools/call") {
      const name = msg.params?.name;
      if (name === HAND && hands) {
        // whatever the hand meets is its answer's refusal, never a fault that ends the proxy and the room's browser with it
        const out = await hand(msg.params?.arguments).catch((err) => said(`browser_hand: ${firstLine(err?.message || err) || "it failed"}`, true));
        return answer(msg.id, out);
      }
      if (slot) return answer(msg.id, waits(name));
      if (name === POINT && points) {
        const note = pending; // why the last hand ended, first in this answer as in any
        pending = "";
        pointing++;
        // whatever the pointer meets is its answer's refusal, never a fault that ends the proxy and the room's browser with it
        const out = await point(msg.params?.arguments).catch((err) => said(`${POINT}: the browser did not do it: ${firstLine(err?.message || err) || "it failed"}`, true));
        pointing--;
        if (note) out.content.unshift({ type: "text", text: note });
        return answer(msg.id, out);
      }
      asked.set(msg.id, { name: String(name), at: now(), view: points && name === SHOT && whole(msg.params?.arguments), scale: msg.params?.arguments?.scale, shuts: shuts(name, msg.params?.arguments) });
      if (pending) notes.set(msg.id, pending);
      pending = "";
      const secs = settle && tab && !watching() ? timed(name, msg.params?.arguments) : 0;
      if (secs || (front && PRESSES.test(name))) {
        ahead = (secs ? before(msg.id, secs) : fronted()).then(() => {
          ahead = null;
          toServer(line);
        });
        return ahead;
      }
    }
    return toServer(line);
  }

  // The tab to the front before a press of the room's. It never throws: whatever it meets, the press goes on as it came.
  const fronted = () => run(CODE.front(), deps.lookMs ?? LOOK_MS).catch(() => {});

  // Whether a wait of the room's is watched now: one at a time is, since a second look would end the first's. One whose
  // answer never came no longer counts once its look has ended by itself.
  const watching = () => [...waited.values()].some((w) => now() - w.at < (w.asked + LAST) * 1000);

  // The look before the room's wait `id`, `secs` long, then the wait's own clock. It never throws: why it was left out is
  // counted in the wait's line.
  async function before(id, secs) {
    const w = { asked: secs, at: 0, out: null };
    waited.set(id, w);
    try {
      if (thrown(await run(CODE.before((secs + LAST) * 1000), deps.lookMs ?? LOOK_MS)) !== "ok") throw Object.assign(new Error("the look gave no word"), { garbled: true });
    } catch (err) {
      w.out = why(err);
    }
    w.at = now();
  }

  // The look after, once the server has answered the wait `w`; then the wait's line, none for a wait the server refused
  // (`fine` false), and the answer goes on (`go`). A first look that was left out has its after too, so whatever it did put
  // there is taken out; the times are read only with both.
  async function after(w, fine, go) {
    const taken = (now() - w.at) / 1000;
    let seen = null;
    looking++;
    try {
      seen = watched(thrown(await run(CODE.after(), deps.lookMs ?? LOOK_MS)));
    } catch (err) {
      w.out ??= why(err);
    }
    looking--;
    try {
      if (fine) settle(waitLine({ at: now() / 1000, asked: w.asked, taken, seen: w.out ? null : seen, out: w.out ?? {} }));
    } catch {} // a line that could not be written is no fault of the room's
    return go();
  }

  function server(line) {
    let msg;
    try {
      msg = JSON.parse(line);
    } catch {
      return toClient(line);
    }
    const reply = msg && typeof msg === "object" && msg.id !== undefined && msg.id !== null && msg.method === undefined;
    if (reply && typeof msg.id === "string" && msg.id.startsWith(OWN)) {
      if (!mine.has(msg.id)) return; // an answer to a call of the proxy's own whose time ran out: it reaches no client
      const { resolve, reject, timer } = mine.get(msg.id);
      mine.delete(msg.id);
      clearTimeout(timer);
      return msg.error ? reject(new Error(String(msg.error.message ?? "the browser's server refused the call"))) : resolve(msg.result);
    }
    const was = reply ? asked.get(msg.id) : undefined;
    const name = was?.name;
    if (name !== undefined) asked.delete(msg.id);
    const fine = !msg.error && !msg.result?.isError;
    if (was?.shuts) tab = false;
    else if (was && fine && !TABLESS.test(name)) tab = true;
    if (was && fine) {
      const to = addressOf(msg.result) || address;
      if (to !== address || LOADS.test(name)) load++;
      address = to;
    }
    const w = reply ? waited.get(msg.id) : undefined;
    if (w) waited.delete(msg.id);
    // the window's newest picture, its measure when it came as a file, or none to read; one that comes while a hand holds the tab never reaches the room, so it is none of the room's
    if (was?.view && !slot && fine) shot = pictureOf(msg.result) ?? (filed(msg.result) ? sized(was.scale) : null);
    if (name !== undefined && slot) {
      notes.delete(msg.id); // the note of an end before this hand, over now
      return answer(msg.id, waits(name));
    }
    return w ? after(w, fine, () => on(msg, line, name, reply)) : on(msg, line, name, reply);
  }

  // One message of the server's on its way to the client.
  function on(msg, line, name, reply) {
    // every message of the server's goes on without the characters a screen does not show (hidden.mjs), deep, a result, an
    // error and a notification alike; one with none of them goes on as the very line that came
    const clean = hiddenOut(msg);
    if (clean !== msg) {
      msg = clean;
      line = JSON.stringify(msg);
    }
    const own = reply && lists.delete(msg.id) && Array.isArray(msg.result?.tools) ? [...(hands ? [HAND_TOOL] : []), ...(points ? [POINT_TOOL] : [])].filter((t) => !msg.result.tools.some((s) => s?.name === t.name)) : [];
    if (own.length) {
      msg.result.tools.push(...own);
      return toClient(JSON.stringify(msg));
    }
    if (tick && name !== undefined && name !== HAND && name !== "browser_close" && !msg.error && !msg.result?.isError && Array.isArray(msg.result?.content)) return held(msg, line, name);
    if (reply && notes.has(msg.id)) {
      const note = notes.get(msg.id);
      notes.delete(msg.id);
      if (Array.isArray(msg.result?.content)) msg.result.content.unshift({ type: "text", text: note });
      return toClient(JSON.stringify(msg));
    }
    return toClient(line);
  }

  // The tick on a reply of the room's call: held while this proxy's own calls look and tap (their answers never reach the
  // client; TICK_MS at most in all, a refusal or a time run out the could-not line, never an end of the proxy), then sent
  // on with the line first, the note of a hand's end after it; with no box tapped, as it came. A page load whose look had
  // no answer in that time is not looked at again: the server takes as long over the next one (its own picture of a page
  // with a dead frame in it, 30 s), and each of the room's calls would wait the tick's whole time out.
  async function held(msg, line, name) {
    ticking++;
    const here = load;
    let out = false; // the look on its way has no answer yet
    const look = async (scroll) => {
      out = true;
      const r = await run(CODE.look(scroll === true)).catch((err) => {
        out = Boolean(err.late);
        throw err;
      });
      out = false;
      return looked(thrown(r));
    };
    const tap = async (x, y) => void marked(await run(CODE.tap(x, y)));
    const t = here === mute ? null : await tickOnce({ look, tap, tapped, ms: TICK_MS, ...deps.tick }).catch(() => null);
    if (!t && out) mute = here;
    ticking--;
    const note = notes.get(msg.id);
    notes.delete(msg.id);
    if (slot) return answer(msg.id, waits(name));
    if (!t && note === undefined) return toClient(line);
    if (note !== undefined) msg.result.content.unshift({ type: "text", text: note });
    if (t) msg.result.content.unshift({ type: "text", text: t.line });
    return toClient(JSON.stringify(msg));
  }

  // The client or the server went away: a live hand ends as at any end, and this waits for it. When the server is gone
  // nothing is sent to it or waited for: every call of this proxy's own still waiting is refused; the page went with it.
  async function end(why, { serverGone = false } = {}) {
    if (serverGone) {
      gone = true;
      for (const [id, { reject, timer }] of mine) {
        clearTimeout(timer);
        mine.delete(id);
        reject(new Error(why));
      }
    }
    if (slot) await cut(slot, why);
    if (gone) slot = null;
  }

  return { client, server, end, live: () => Boolean(slot?.hand) };
}
