// The waits' shadow (settle = "log" in a room's browser table, beside tick; hand-proxy.mjs --settle FILE): for each
// browser_wait_for whose only argument is `time`, when a wait that ended once the page had changed and come to rest would
// have ended. Nothing here ends one: the room's wait and its answer are as they are without it (pwhand.mjs), and each such
// wait leaves one line of numbers in FILE, <state>/waits/<room>.jsonl, which `yerk waits` adds up.
// Two looks of the proxy's own go round the wait, each one call of the server's browser_run_code_unsafe with a fixed shape
// (CODE.before and CODE.after there). The one before (watchOn) listens in the server's process on the page's requests and
// navigations, and on what a MutationObserver in each frame tells it; the one after (watchOff) takes the times and removes
// every listener, observer and session. All that is kept is kept in the server's process, on its own browser context; the
// observer runs in a world of its own in each frame (`told` below), where no script of the page's reaches it and nothing
// of it is on the page's window. A look whose after never comes ends by itself, `ms` after it began.
import path from "node:path";
import { append } from "./nolink.mjs";

export const RESTS = [0.5, 0.7, 1]; // the rests each line reads the wait at, in seconds
export const STILL = 0.3; // a stretch with no change and no request in flight is written from this long
export const LEAST = 1; // no wait would end sooner than this
export const LOOK_MS = 2000; // a look that takes longer is left out, and the room's call or answer goes on
export const LAST = 30; // a look whose after never comes ends by itself this many seconds past its wait's own
export const EVERY = 20; // ms: the most often a frame that keeps changing says so

// In each frame, in a world of its own, from its document's start or the look's: every change of the document, its open
// shadow roots with it, kept as spans (changes under `still` ms apart are one) until the server's process asks for them
// (yerkNext, answered at the next change, once in `every` ms at most) or ends it (yerkRest, which gives the rest of them).
// Each span goes as how many ms ago it began and ended, so no clock of the page's is compared with the server's.
export function told(still, every) {
  const all = { subtree: true, childList: true, attributes: true, characterData: true };
  const spans = [];
  let give = null; // the server's open question
  let last = -every;
  let owed = 0;
  const take = () => {
    const now = performance.now();
    last = now;
    return spans.splice(0).map((x) => x.map((t) => now - t));
  };
  const say = () => {
    owed = 0;
    if (!give || !spans.length) return;
    give(take());
    give = null;
  };
  const soon = () => {
    if (performance.now() - last >= every) say();
    else owed ||= setTimeout(say, every);
  };
  const into = (root) => {
    o.observe(root, all);
    for (const e of root.querySelectorAll("*")) if (e.shadowRoot) into(e.shadowRoot);
  };
  const o = new MutationObserver((list) => {
    const t = performance.now();
    if (spans.length && t - spans.at(-1)[1] < still) spans.at(-1)[1] = t;
    else spans.push([t, t]);
    if (give) soon();
    for (const { addedNodes } of list) for (const n of addedNodes) if (n.nodeType === 1) {
      if (n.shadowRoot) into(n.shadowRoot);
      for (const e of n.querySelectorAll("*")) if (e.shadowRoot) into(e.shadowRoot);
    }
  });
  into(document);
  globalThis.yerkNext = () => new Promise((r) => {
    give = r;
    if (spans.length) soon();
  });
  globalThis.yerkRest = () => {
    o.disconnect();
    give?.(null);
    delete globalThis.yerkNext;
    delete globalThis.yerkRest;
    return take();
  };
}

// In the server's process, the look before. The page's own session and one for each frame of a process of its own (a frame
// of its parent's process is seen by its parent's) put `source`, told() above, into every document they have and every one
// that comes, from its start, and each is asked for its changes as they come, so what a document saw is kept when the page
// leaves it. A page that cannot be watched so fails the look: it is never read as one at rest. The wait begins as this
// returns.
export async function watchOn(page, source, ms) {
  const key = Symbol.for("yerk.settle");
  const home = page.context();
  await home[key]?.end(); // one whose look after never came
  const world = "yerk-settle";
  const from = Date.now();
  const at = () => Date.now() - from;
  const s = { zero: 0, changes: [], open: new Map(), over: [], navs: [], parts: [], setting: [], ended: null, at };
  const going = new Set(); // the frames with a request of their own on its way for another document
  home[key] = s;
  const done = (r) => {
    s.over.push([s.open.get(r) ?? -1, at()]); // -1: it had begun before the look
    s.open.delete(r);
  };
  const frameOf = (r) => {
    try {
      return r.frame();
    } catch {
      return null; // a request with no frame yet, or none at all
    }
  };
  const left = (f) => { // what a document asked for is over with it: no word of its end comes once the document is gone
    for (const r of [...s.open.keys()]) if (!r.isNavigationRequest() && frameOf(r) === f) done(r);
  };
  const heard = (spans) => {
    const now = at();
    for (const x of spans) s.changes.push(x.map((ago) => now - ago));
  };
  const call = async (c, contextId, expression, awaitPromise = false) => {
    const { result, exceptionDetails } = await c.send("Runtime.evaluate", { contextId, expression, awaitPromise, returnByValue: true });
    if (exceptionDetails) throw new Error("a frame has no watch");
    return result.value;
  };
  const listen = async (c, contextId) => {
    for (let got; (got = await call(c, contextId, "yerkNext()", true).catch(() => null)); ) heard(got); // over with its document
  };
  const watch = async (target) => {
    let c;
    try {
      c = await home.newCDPSession(target);
    } catch (err) {
      if (target === page) throw err;
      return;
    }
    const part = { c, own: target === page, worlds: new Map(), script: "" };
    s.parts.push(part);
    c.on("Runtime.executionContextCreated", ({ context }) => {
      if (context.name !== world) return;
      part.worlds.set(context.id, context.auxData?.frameId);
      void listen(c, context.id);
    });
    c.on("Runtime.executionContextDestroyed", (e) => part.worlds.delete(e.executionContextId));
    c.on("Runtime.executionContextsCleared", () => part.worlds.clear());
    const [, , got, { frameTree }] = await Promise.all([
      c.send("Page.enable"),
      c.send("Runtime.enable"),
      c.send("Page.addScriptToEvaluateOnNewDocument", { source, worldName: world, runImmediately: true }),
      c.send("Page.getFrameTree"),
    ]);
    part.script = got.identifier;
    part.top = frameTree.frame.id;
    const mine = [...part.worlds].filter(([, frame]) => frame === part.top).map(([id]) => call(c, id, "typeof yerkNext").catch(() => ""));
    if (part.own && !(await Promise.all(mine)).includes("function")) throw new Error("the page has no watch");
  };
  const set = (target) => s.setting.push(target === page ? watch(page) : watch(target).catch(() => {})); // a frame that goes meanwhile fails no look
  const on = {
    request: (r) => {
      s.open.set(r, at());
      if (r.isNavigationRequest()) going.add(frameOf(r));
    },
    requestfinished: done,
    requestfailed: (r) => {
      done(r);
      if (r.isNavigationRequest()) going.delete(frameOf(r));
    },
    framedetached: left,
    framenavigated: (f) => {
      heard([[0, 0]]);
      if (going.delete(f)) left(f); // another document, never an address changed in place
      if (f === page.mainFrame()) s.navs.push(at());
      else if (!s.ended) set(f);
    },
  };
  s.end = () => (s.ended ??= (async () => {
    globalThis.clearTimeout?.(s.timer);
    for (const [name, f] of Object.entries(on)) page.off(name, f);
    if (home[key] === s) delete home[key];
    await Promise.allSettled(s.setting); // what is still being put in place is put in place first, then taken out with the rest
    let own = false; // the page's own document, the one it has now, gave its changes
    await Promise.all(s.parts.map(async (part) => {
      if (part.script) await part.c.send("Page.removeScriptToEvaluateOnNewDocument", { identifier: part.script }).catch(() => {}); // one whose page or frame is gone took it with it
      await Promise.all([...part.worlds].map(async ([id, frame]) => {
        const rest = await call(part.c, id, "yerkRest()").catch(() => null);
        if (rest) heard(rest);
        if (rest && part.own && frame === part.top) own = true;
      }));
      await part.c.detach().catch(() => {});
    }));
    return own;
  })());
  s.timer = globalThis.setTimeout?.(() => void s.end().catch(() => {}), ms);
  s.timer?.unref?.();
  for (const [name, f] of Object.entries(on)) page.on(name, f);
  set(page);
  for (const f of page.frames()) if (f !== page.mainFrame()) set(f);
  try {
    await Promise.all(s.setting);
  } catch (err) {
    await s.end().catch(() => {});
    throw err;
  }
  s.zero = at();
}

// In the server's process, the look after: the watch ended, then its times in ms from the wait's beginning, as numbers
// alone: how long it watched, requests begun, those still open, those that ended and had begun before it, navigations, the
// spans the page changed in (changes under `still` ms apart are one) and those of its requests, an open one's to the end.
export async function watchOff(page, still) {
  const s = page.context()[Symbol.for("yerk.settle")];
  if (!s) throw new Error("no look went before this one");
  const end = s.at();
  const open = [...s.open.values()];
  if (!(await s.end())) throw new Error("the page's own document was not watched");
  const ms = (t) => Math.max(0, Math.round(Math.min(t, end) - s.zero));
  const spans = [];
  for (const [a, b] of s.changes.filter(([x, y]) => y >= s.zero && x <= end).sort((x, y) => x[0] - y[0])) {
    if (spans.length && a - spans.at(-1)[1] < still) spans.at(-1)[1] = Math.max(spans.at(-1)[1], b);
    else spans.push([a, b]);
  }
  const over = s.over.filter(([, b]) => b >= s.zero);
  const all = [...over, ...open.map((a) => [a, end])];
  const list = (x) => x.map(([a, b]) => `${ms(a)}-${ms(b)}`).join(",");
  return [ms(end), all.filter(([a]) => a >= s.zero).length, open.length, over.filter(([a]) => a < s.zero).length, s.navs.filter((t) => t >= s.zero).length, list(spans), list(all)].join(";");
}

// The look after's answer as watchOff gives it, in ms; any other answer throws.
export function watched(text) {
  const spans = "((?:[0-9]+-[0-9]+(?:,[0-9]+-[0-9]+)*)?)";
  const m = new RegExp(`^([0-9]+);([0-9]+);([0-9]+);([0-9]+);([0-9]+);${spans};${spans}$`).exec(String(text));
  if (!m) throw Object.assign(new Error("the look gave no times"), { garbled: true });
  const [end, begun, open, before, navs] = m.slice(1, 6).map(Number);
  const [changes, requests] = m.slice(6).map((x) => (x ? x.split(",").map((p) => p.split("-").map(Number)) : []));
  return { end, begun, open, before, navs, changes, requests };
}

const hundredths = (s) => Math.round(s * 100) / 100;

// The stretches of `least` seconds or more inside 0 to `full` that no span of `busy` touches, each [start, end].
export function stretches(busy, full, least = STILL) {
  const out = [];
  let from = 0;
  for (const [a, b] of [...busy, [full, full]].sort((x, y) => x[0] - y[0])) {
    const to = Math.min(a, full);
    if (hundredths(to - from) >= least) out.push([from, to]);
    from = Math.max(from, b);
  }
  return out;
}

// When a wait that ends once the page has changed and then been at rest for `rest` seconds would have ended, in seconds from
// its beginning: null when it would have run its full time, a wait in which nothing changed included. `times` is a line's
// own: the seconds asked and taken, the first change (null: none) and the stretches of rest. The line and a switch that ends
// a wait read it here, both.
export function endsAt({ asked, taken, first, quiet }, rest) {
  if (first === null) return null;
  for (const [a, b] of quiet) {
    const t = Math.max(LEAST, hundredths(a + rest));
    if (a >= first && t <= b && t < Math.min(asked, taken)) return t;
  }
  return null;
}

// One wait's line: when it was answered, the seconds asked and taken, and what the look after saw, in seconds from the
// wait's beginning; with a look left out, how many and why (late, refused, garbled) and no times. Numbers alone.
export function waitLine({ at, asked, taken, seen, out = {} }) {
  const line = { at: Math.round(at), asked, taken: hundredths(taken) };
  if (!seen) return { ...line, ...out };
  const secs = (spans) => spans.map(([a, b]) => [hundredths(a / 1000), hundredths(b / 1000)]).filter(([a]) => a <= line.taken);
  const changes = secs(seen.changes);
  const quiet = stretches([...changes, ...secs(seen.requests)], line.taken);
  const times = { ...line, first: changes[0]?.[0] ?? null, last: changes.length ? Math.min(changes.at(-1)[1], line.taken) : null, quiet };
  return { ...times, begun: seen.begun, open: seen.open, before: seen.before, navs: seen.navs, ends: Object.fromEntries(RESTS.map((r) => [r.toFixed(1), endsAt(times, r)])) };
}

// The line written: <state>/waits is made 0700 and the file 0600, through nolink.mjs as the plug-in's other files are.
export const keepWait = (file, line) => append(file, `${JSON.stringify(line)}\n`, { root: path.dirname(path.dirname(file)), make: true });
