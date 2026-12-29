// The tick's own calls (lib/pwhand.mjs, held) before a stand-in of the browser's server that runs the very code it is sent, as
// Microsoft's @playwright/mcp runs browser_run_code_unsafe: code that throws is answered at once, its error in the answer's
// words; code that returns is answered once the server has rested half a second (REST). The page is a stand-in too, a robot
// check's box in a frame of it. No browser, no network; the look on a real page is browser-engine.test.mjs's.
import assert from "node:assert/strict";
import { test } from "node:test";
import vm from "node:vm";
import { TICKED } from "../lib/browser.mjs";
import { CODE, DRIVE, looked, proxy, thrown } from "../lib/pwhand.mjs";

const MARK = ["YERK", "HAND"].join("");
const REST = 500; // ms the server rests after code that returned, and none after code that threw
const SOON = { wait: 8000, every: 2 }; // the looks after the tap for as long as a room's, every 2 ms: they end with what they wait for, however busy the machine is
const OUT = { wait: 40, every: 2 }; // and for 40 ms, for a box that neither passes nor shows pictures
const PASSED = "Yerk ticked the robot check's box on this page once, one real click, and it passed: the page's answer field holds a value. Press the form's send again.";
const words = (text) => ({ content: [{ type: "text", text }] });
const refused = (text) => ({ ...words(text), isError: true });
// the room's answer as the server wrote it, its spaces, its order of keys and an escape no JSON writer here gives
const came = (id) => `{ "result":{"content":[{"text":"### Page\\n- Page URL: https://jobs.example.org/apply \\u00e9","type":"text"}] },"id":${id}, "jsonrpc":"2.0"}`;
// and with the tick's line first, whole
const opens = (id, line) => JSON.stringify({ result: { content: [{ type: "text", text: line }, JSON.parse(came(id)).result.content[0]] }, id, jsonrpc: "2.0" });

// A page 1280 by 720 with a robot check's box in a frame `y` down it, 304 by 78, the box 28 by 28 at 12, 24 in it (`box` false:
// none); `click(at)` is what a click on the page does to it: at.checked, or at.round for the pictures.
function pageOf({ y = 100, box = true, click = () => {} } = {}) {
  const at = { y, checked: false, round: false, clicks: [] };
  const main = { evaluate: async () => ({ load: "1790000000000.5 https://jobs.example.org/apply", width: 1280, height: 720, answered: false, box: null }) };
  const el = {
    boundingBox: async () => ({ x: 40, y: at.y, width: 304, height: 78 }),
    evaluate: async (fn) => (String(fn).includes("scrollIntoView") ? void (at.y = 321) : String(fn).includes("getComputedStyle")),
    dispose: async () => {},
  };
  const frame = { evaluate: async () => ({ load: "of its own", width: 304, height: 78, answered: false, box: { checked: at.checked, x: 12, y: 24, width: 28, height: 28 } }), frameElement: async () => el };
  const mouse = { click: async (...p) => (at.clicks.push(p), click(at)) };
  return { at, page: { mainFrame: () => main, frames: () => (box ? [main, frame] : [main]), evaluate: async () => (at.round ? "a robot check" : ""), mouse } };
}

// The proxy with the tick on before that server. got.order: the room's calls by name, the proxy's own as look, scrolling look
// and tap, and each rest of the server's; got.rested: the ms it rested in all, on its own clock; got.client: each line the
// room got, as it came. `rest()` is how long a rest takes here; `say(kind, n)` answers the nth call of a kind in the page's
// place: a result, { error }, or null for none until got.held is called.
function wired(page, { rest = async () => {}, say = () => undefined, ticks = SOON } = {}) {
  const got = { order: [], client: [], held: [], rested: 0 };
  const sent = {};
  let p;
  async function ran(code) {
    try {
      const out = await vm.runInContext(`(${code})`, vm.createContext({}))(page);
      got.order.push("rest");
      got.rested += REST;
      await rest();
      return words(`### Result\n${JSON.stringify(out)}`);
    } catch (err) {
      return refused(`### Error\n${err}`);
    }
  }
  const kind = (code) => (code === CODE.look() ? "look" : code === CODE.look(true) ? "scrolling look" : /^async \(page\) => \{ .*await page\.mouse\.click\(/.test(code) ? "tap" : code);
  async function toServer(line) {
    const { id, params } = JSON.parse(line);
    if (params.name !== DRIVE) return got.order.push(params.name);
    const k = kind(params.arguments.code);
    got.order.push(k);
    const said = say(k, (sent[k] = (sent[k] ?? 0) + 1));
    const send = (result) => p.server(JSON.stringify({ jsonrpc: "2.0", id, ...(result.error ? result : { result }) }));
    if (said === null) return got.held.push(() => send(words("### Result\nlate")));
    send(said ?? (await ran(params.arguments.code)));
  }
  p = proxy({ toClient: (l) => got.client.push(l), toServer: (l) => void toServer(l), hand: false, tick: true, deps: { tick: ticks } });
  return { p, got };
}
async function until(ok, ms = 10000) {
  for (const t0 = Date.now(); !ok(); await new Promise((r) => setTimeout(r, 2))) if (Date.now() - t0 > ms) throw new Error("it did not come in time");
}
// one call of the room's, answered by the server with `came`: the line the room gets for it
async function asked(w, id, name = "browser_click") {
  await w.p.client(JSON.stringify({ jsonrpc: "2.0", id, method: "tools/call", params: { name, arguments: {} } }));
  const n = w.got.client.length;
  w.p.server(came(id));
  await until(() => w.got.client.length > n);
  return w.got.client[n];
}

test("K1 a box ticked and passed: the room's answer to the letter, one look, one tap at its centre, the server's rest after the tap alone, one look more", async () => {
  const { page, at } = pageOf({ click: (a) => (a.checked = true) });
  const w = wired(page);
  assert.equal(await asked(w, 1), opens(1, PASSED));
  assert.deepEqual(w.got.order, ["browser_click", "look", "tap", "rest", "look"]);
  assert.deepEqual([at.clicks, w.got.rested], [[[66, 138]], REST]);
  assert.equal(TICKED.passed, PASSED);
});

test("K2 a round of pictures after the tap, and a box that stays as it was: the room's answer to the letter", async () => {
  const round = wired(pageOf({ click: (a) => (a.round = true) }).page);
  assert.equal(await asked(round, 1), opens(1, TICKED.round));
  assert.deepEqual([round.got.order, round.got.rested], [["browser_click", "look", "tap", "rest", "look"], REST]);
  const { page, at } = pageOf();
  const stays = wired(page, { ticks: OUT });
  assert.equal(await asked(stays, 2), opens(2, TICKED.neither));
  assert.deepEqual(stays.got.order.slice(0, 4), ["browser_click", "look", "tap", "rest"]);
  assert.ok(stays.got.order.length > 4 && stays.got.order.slice(4).every((x) => x === "look"), stays.got.order.join()); // looked at, tapped once
  assert.deepEqual([at.clicks.length, stays.got.rested], [1, REST]);
  // the same load again: one look, no tap, the line as it came
  const before = stays.got.order.length;
  assert.equal(await asked(stays, 3, "browser_snapshot"), came(3));
  assert.deepEqual([stays.got.order.slice(before), stays.got.rested], [["browser_snapshot", "look"], REST]);
});

test("K3 a box off the screen is scrolled into it by the look made once more, then ticked where it is now", async () => {
  const { page, at } = pageOf({ y: 3000, click: (a) => (a.checked = true) });
  const w = wired(page);
  assert.equal(await asked(w, 1), opens(1, PASSED));
  assert.deepEqual(w.got.order, ["browser_click", "look", "scrolling look", "tap", "rest", "look"]);
  assert.deepEqual([at.clicks, w.got.rested], [[[66, 359]], REST]);
});

test("K4 no box, or one the page has ticked: the very line the server wrote, after one look", async () => {
  const done = pageOf();
  done.at.checked = true;
  for (const { page, at } of [pageOf({ box: false }), done]) {
    const w = wired(page);
    assert.equal(await asked(w, 1), came(1));
    assert.deepEqual([w.got.order, w.got.client.length, at.clicks], [["browser_click", "look"], 1, []]);
  }
});

test("K5 the half second: the room has its answer though the server's rest after code that returns never ends", async () => {
  const never = { rest: () => new Promise(() => {}) };
  const w = wired(pageOf({ box: false }).page, never);
  for (const [id, name] of [[1, "browser_navigate"], [2, "browser_snapshot"], [3, "browser_fill_form"]]) assert.equal(await asked(w, id, name), came(id));
  assert.deepEqual([w.got.order.includes("rest"), w.got.rested], [false, 0]);
  // and the look by itself: as the server runs it, its answer is an error, never a value the server would rest after
  await assert.rejects(vm.runInContext(`(${CODE.look()})`, vm.createContext({}))(pageOf().page), { message: `${MARK}:1790000000000.5%20https%3A%2F%2Fjobs.example.org%2Fapply:66:138:0:0:0:${MARK}` });
  // the tap returns: the page answers it in that rest, before it is looked at
  assert.equal(await vm.runInContext(`(${CODE.tap(66, 138)})`, vm.createContext({}))(pageOf().page), `${MARK}:ok:${MARK}`);
});

// What the server says when a look did not run, or not as we wrote it.
const NOT_RUN = [
  refused('### Error\nError: Tool "browser_run_code_unsafe" does not handle the modal state.'),
  refused("### Error\nError: page.evaluate: Execution context was destroyed, most likely because of a navigation"),
  refused("### Error\nError: page.evaluate: Target crashed "),
  refused(`### Error\nTool "${DRIVE}" not found`),
  refused(`### Error\nSyntaxError: Unexpected token\n### Ran Playwright code\n${CODE.look()}`), // its echo of the code never holds the mark
  refused("### Error\nError: -:-:-:0:0:0"),
  refused(""),
];
const NONSENSE = [
  words("### Result\nhello"),
  words(""),
  { content: "words" },
  {},
  ...["", "ok", "k:-:-:0:0", "k:1:-:0:0:0", "k:-:-:0:0:yes", "k:-:-:0:0:0:0"].map((x) => refused(`### Error\nError: ${MARK}:${x}:${MARK}`)),
];

test("K6 a look the server refuses, never answers or answers with nonsense: no tick, the very line as it came, and the next answer's look finds the box", async () => {
  for (const said of [...NOT_RUN, ...NONSENSE, { error: { code: -32603, message: "no such tool" } }, null]) {
    const { page, at } = pageOf({ click: (a) => (a.checked = true) });
    const ticks = { ...SOON, ms: said === null ? 30 : 15000 }; // a look that never answers holds the first answer for the tick's whole time
    const w = wired(page, { say: (k, n) => (k === "look" && n === 1 ? said : undefined), ticks });
    const why = JSON.stringify(said)?.slice(0, 200);
    assert.equal(await asked(w, 1), came(1), why);
    assert.deepEqual([w.got.order, at.clicks], [["browser_click", "look"], []], why);
    for (const send of w.got.held) send(); // a late answer of a look's reaches no one
    w.got.order.length = 0;
    ticks.ms = 15000; // the next answer's tick has its time whole
    assert.equal(await asked(w, 2), opens(2, PASSED), why);
    assert.deepEqual([w.got.order, w.got.client.length], [["browser_click", "look", "tap", "rest", "look"], 2], why);
  }
  // after the tap a look that did not run is made again, and one refused to the end is the line of a check that neither passed nor showed pictures
  for (const [last, line] of [[3, PASSED], [Infinity, TICKED.neither]]) {
    const w = wired(pageOf({ click: (a) => (a.checked = true) }).page, { say: (k, n) => (k === "look" && n > 1 && n <= last ? NOT_RUN[1] : undefined), ticks: line === PASSED ? SOON : OUT });
    assert.equal(await asked(w, 1), opens(1, line));
  }
});

test("K7 a look that did not run is never read as one that found no box: the server's own error throws, and only what the look's code threw is read", () => {
  for (const said of [...NOT_RUN, ...NONSENSE]) assert.throws(() => looked(thrown(said)), Error, JSON.stringify(said));
  assert.deepEqual(looked(thrown(refused(`### Error\nError: ${MARK}:k:-:-:0:0:0:${MARK}\n\nError: one the page left behind`))), { key: "k", box: null, passed: false, round: false, away: false });
});
