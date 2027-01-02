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
// none); `click(at)` is what a click on the page does to it: at.checked, or at.round for the pictures. at.others: more frames of
// it (`frameOf`); at.asked: each frame asked, by its name; at.goes(f): frame f, or the page itself, on to a new document, as
// Playwright says it. Its clock is at.clock: a second of the look's is over once at.second() is called, and never by itself.
const never = () => new Promise(() => {});
const frameOf = (at, name, answers = async () => ({ load: name, width: 9, height: 9, answered: false, box: null })) => ({ evaluate: (fn) => (at.asked.push(name), answers(fn)), frameElement: async () => null });
function pageOf({ y = 100, box = true, click = () => {} } = {}) {
  const at = { y, checked: false, round: false, clicks: [], others: [], asked: [], clock: [], loads: 1, main: null, on: [] };
  const main = { evaluate: async () => (at.asked.push("the page"), at.main ? at.main() : { load: `${at.loads === 1 ? "" : at.loads}1790000000000.5 https://jobs.example.org/apply`, width: 1280, height: 720, answered: false, box: null }) };
  at.second = () => at.clock.splice(0).forEach((go) => go());
  at.goes = (f = main) => (f === main && at.loads++, at.on.forEach((h) => h(f)));
  const el = {
    boundingBox: async () => ({ x: 40, y: at.y, width: 304, height: 78 }),
    evaluate: async (fn) => (String(fn).includes("scrollIntoView") ? void (at.y = 321) : String(fn).includes("getComputedStyle")),
    dispose: async () => {},
  };
  const frame = { evaluate: async () => (at.asked.push("the box"), { load: "of its own", width: 304, height: 78, answered: false, box: { checked: at.checked, x: 12, y: 24, width: 28, height: 28 } }), frameElement: async () => el };
  const mouse = { click: async (...p) => (at.clicks.push(p), click(at)) };
  const page = { mainFrame: () => main, frames: () => [main, ...at.others, ...(box ? [frame] : [])], evaluate: async () => (at.round ? "a robot check" : ""), mouse, url: () => "https://jobs.example.org/apply" };
  page.waitForTimeout = (ms) => (ms === 500 ? never() : new Promise((go) => (assert.equal(ms, 1000), at.clock.push(go)))); // the half second is the tab's own, asked whether it shows before a tap
  page.on = (what, h) => (assert.equal(what, "framenavigated"), at.on.push(h));
  return { at, page };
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
  const kind = (code) => (code === CODE.look() ? "look" : code === CODE.look(true) ? "scrolling look" : /^async \(page\) => \{ .*await page\.mouse\.click\(/s.test(code) ? "tap" : code);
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
    if (said === null) { // but a load whose look had no answer in its whole time is not looked at again; K10 has the new one
      assert.equal(await asked(w, 2), came(2));
      assert.deepEqual([w.got.order.splice(0), at.clicks], [["browser_click"], []]);
    }
    const next = said === null ? "browser_navigate" : "browser_click";
    assert.equal(await asked(w, 3, next), opens(3, PASSED), why);
    assert.deepEqual([w.got.order, w.got.client.length], [[next, "look", "tap", "rest", "look"], said === null ? 3 : 2], why);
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

// one call of the room's on a page with a frame that gives no word: nothing reaches the room while the look's second runs, and its answer once that is over
async function askedLate(w, at, id, name) {
  const n = w.got.client.length;
  const got = asked(w, id, name);
  await until(() => at.asked.length > 0);
  for (let k = 0; k < 20; k++) await new Promise(setImmediate);
  assert.equal(w.got.client.length, n);
  at.second();
  return got;
}

test("K8 a box in a frame that answers, beside frames that never do: found after one second for all of them, ticked, and none of them asked again on this load", async () => {
  const { page, at } = pageOf({ click: (a) => (a.checked = true) });
  at.others.push(frameOf(at, "dead 1", never), frameOf(at, "live"), frameOf(at, "dead 2", never));
  const w = wired(page);
  assert.equal(await askedLate(w, at, 1), opens(1, PASSED));
  assert.deepEqual([w.got.order, at.clicks], [["browser_click", "look", "tap", "rest", "look"], [[66, 138]]]);
  assert.deepEqual(at.asked, ["the page", "dead 1", "live", "dead 2", "the box", "the page", "live", "the box"]); // the look after the tap passes them over
  at.asked.length = 0;
  assert.equal(await asked(w, 2, "browser_snapshot"), came(2)); // the next call waits for nothing: no second of the page's is over here
  assert.deepEqual(at.asked, ["the page", "live", "the box"]);
});

test("K9 a page with a dead frame and no box: one second on its first answer, none on the next; a dead frame that has its document in the end is asked again", async () => {
  const { page, at } = pageOf({ box: false });
  const words = { say: never };
  const slow = frameOf(at, "slow", (fn) => words.say(fn));
  at.others.push(slow);
  const w = wired(page);
  assert.equal(await askedLate(w, at, 1, "browser_navigate"), came(1));
  assert.deepEqual(at.asked.splice(0), ["the page", "slow"]);
  for (const [id, name] of [[2, "browser_snapshot"], [3, "browser_evaluate"]]) assert.equal(await asked(w, id, name), came(id));
  assert.deepEqual(at.asked.splice(0), ["the page", "the page"]);
  words.say = async () => ({ load: "slow", width: 304, height: 78, answered: true, box: null });
  at.goes(slow);
  assert.equal(await asked(w, 4), came(4));
  assert.deepEqual(at.asked, ["the page", "slow"]);
});

test("K10 a page whose own frame gives no word: nothing of it is asked again, and a new load of it is looked at and its box ticked", async () => {
  const { page, at } = pageOf({ click: (a) => (a.checked = true) });
  at.main = never;
  const w = wired(page);
  assert.equal(await askedLate(w, at, 1), came(1));
  assert.deepEqual(at.asked.splice(0), ["the page", "the box"]);
  assert.equal(await asked(w, 2, "browser_snapshot"), came(2));
  assert.deepEqual([at.asked, at.clicks], [[], []]);
  at.main = null;
  assert.equal(await asked(w, 3, "browser_snapshot"), came(3)); // it answers again, and it is the same load
  assert.deepEqual([at.asked, at.clicks], [[], []]);
  at.goes(); // the same address loaded again
  assert.equal(await asked(w, 4), opens(4, PASSED));
  assert.deepEqual(at.clicks, [[66, 138]]);
});

test("K11 a frame that takes a part of the second is read, and one the page is slow with after the tap is passed over for that look alone", async () => {
  const { page, at } = pageOf({ box: false });
  let word;
  at.others.push(frameOf(at, "half", () => new Promise((go) => (word = () => go({ load: "half", width: 9, height: 9, answered: true, box: null })))));
  const look = vm.runInContext(`(${CODE.look()})`, vm.createContext({}))(page).then(() => assert.fail("it returned"), (e) => looked(thrown(refused(`### Error\n${e}`))));
  await until(() => word);
  word();
  assert.equal((await look).passed, true); // its answer field holds a value
  // the page busy with the check as it is looked at after the tap: passed over once, asked again, and passed is seen
  const busy = pageOf({ click: (a) => (a.main = never) });
  const w = wired(busy.page);
  const got = asked(w, 1);
  await until(() => busy.at.asked.filter((x) => x === "the page").length > 1);
  Object.assign(busy.at, { main: null, checked: true }).second();
  assert.equal(await got, opens(1, PASSED));
});

test("K12 a box off the screen beside a dead frame is scrolled to and ticked; and a load the server gave no look of is told from a new one by its address", async () => {
  const { page, at } = pageOf({ y: 3000, click: (a) => (a.checked = true) });
  at.others.push(frameOf(at, "dead", never));
  const w = wired(page);
  assert.equal(await askedLate(w, at, 1), opens(1, PASSED));
  assert.deepEqual([w.got.order, at.clicks], [["browser_click", "look", "scrolling look", "tap", "rest", "look"], [[66, 359]]]);
  assert.equal(at.asked.filter((x) => x === "dead").length, 1);
  // the server answers no look: this load's calls go on at once from the next one on, and one that says another address is looked at
  const ticks = { ...SOON, ms: 30 };
  let silent = true;
  const other = pageOf({ click: (a) => (a.checked = true) });
  const mute = wired(other.page, { say: (k) => (k === "look" && silent ? null : undefined), ticks });
  for (const id of [1, 2, 3]) assert.equal(await asked(mute, id), came(id));
  assert.deepEqual(mute.got.order.splice(0), ["browser_click", "look", "browser_click", "browser_click"]);
  silent = false;
  ticks.ms = 15000;
  const n = mute.got.client.length;
  await mute.p.client(JSON.stringify({ jsonrpc: "2.0", id: 4, method: "tools/call", params: { name: "browser_click", arguments: {} } }));
  mute.p.server(came(4).replace("/apply", "/thanks"));
  await until(() => mute.got.client.length > n);
  assert.deepEqual([mute.got.order, other.at.clicks], [["browser_click", "look", "tap", "rest", "look"], [[66, 138]]]);
});

test("K13 a page, or a frame, that is slow and not dead is asked again once its word has come: a box on a page busy for its first second is ticked at the next call, and a dead frame beside them stays passed over", async () => {
  const { page, at } = pageOf({ click: (a) => (a.checked = true) });
  const words = [];
  const slow = () => new Promise((go) => words.push(go));
  at.main = slow;
  at.others.push(frameOf(at, "slow", slow), frameOf(at, "dead", never));
  const w = wired(page);
  assert.equal(await askedLate(w, at, 1, "browser_navigate"), came(1));
  assert.deepEqual([at.asked.splice(0), at.clicks], [["the page", "slow", "dead", "the box"], []]);
  assert.equal(await asked(w, 2, "browser_snapshot"), came(2)); // still busy: nothing is asked, nothing waited for
  assert.deepEqual([at.asked, at.clicks], [[], []]);
  at.main = null;
  for (const go of words) go(null); // the page is through with its own work, and both answer what they were asked then
  at.others[0].evaluate = async () => (at.asked.push("slow"), null);
  assert.equal(await asked(w, 3), opens(3, PASSED));
  assert.deepEqual([at.asked.slice(0, 3), at.asked.includes("dead"), at.clicks], [["the page", "slow", "the box"], false, [[66, 138]]]);
});

test("K14 Cloudflare's check is asked nothing: neither its frame nor one in it, however deep, while a box in another site's frame beside it is still ticked", async () => {
  const { page, at } = pageOf({ click: (a) => (a.checked = true) });
  const at_ = (name, url, parent = null) => Object.assign(frameOf(at, name), { url: () => url, parentFrame: () => parent });
  const check = at_("the check", "https://challenges.cloudflare.com/cdn-cgi/challenge-platform/h/g/turnstile/f/av0/rch/x/0x4AAA/auto/fbE/new/normal?lang=auto");
  const inner = at_("a frame in it", "about:blank", check);
  at.others.push(check, inner, at_("one deeper", "about:srcdoc", inner), at_("a name like it", "https://challenges.cloudflare.com.example.org/"), at_("an employer's form", "https://jobs.example.org/form"));
  const w = wired(page);
  assert.equal(await asked(w, 1), opens(1, PASSED));
  assert.deepEqual([...new Set(at.asked)], ["the page", "a name like it", "an employer's form", "the box"]);
});

test("K15 of a robot check's frames the one with a box to tick is asked and no other: not its pictures, not one with no box to see, nor a frame in them", async () => {
  const { page, at } = pageOf({ box: false });
  const at_ = (name, url, parent = null) => Object.assign(frameOf(at, name), { url: () => url, parentFrame: () => parent });
  const H = "https://newassets.hcaptcha.com/captcha/v1/0a/static/hcaptcha.html";
  const G = "https://www.google.com/recaptcha";
  const pictures = at_("hCaptcha's pictures", `${H}#frame=challenge&id=0a&host=jobs.example.org`);
  const box = at_("hCaptcha's box", `${H}#frame=checkbox&id=0a&host=jobs.example.org`);
  at.others.push(
    pictures, at_("a frame in them", "about:blank", pictures), at_("hCaptcha's closed room", `${H}#frame=enclave&id=0a`), at_("hCaptcha's box that nobody sees", `${H}#frame=checkbox-invisible&id=0a`),
    box, at_("a frame in the box", "about:blank", box),
    at_("Google's box", `${G}/api2/anchor?ar=1&k=6L&size=normal&cb=x`), at_("Google's business box", `${G}/enterprise/anchor?ar=1&k=6L&cb=x`),
    at_("Google's check with no box", `${G}/api2/anchor?ar=1&k=6L&size=invisible&cb=x`), at_("Google's pictures", `${G}/api2/bframe?hl=en&k=6L`), at_("the same by its other name", "https://www.recaptcha.net/recaptcha/enterprise/bframe?k=6L"),
    at_("an Arkose puzzle", "https://client-api.arkoselabs.com/fc/gc/?token=1"), at_("a slider", "https://geo.captcha-delivery.com/captcha/?initialCid=1"),
    at_("a name like it", "https://hcaptcha.com.example.org/#frame=challenge"), at_("a page of Google's", "https://docs.google.com/forms/d/e/1/viewform?recaptcha=1"), at_("an employer's form", "https://jobs.example.org/form"),
  );
  const w = wired(page);
  assert.equal(await asked(w, 1), came(1));
  assert.deepEqual([...new Set(at.asked)], ["the page", "hCaptcha's box", "Google's box", "Google's business box", "a name like it", "a page of Google's", "an employer's form"]);
});

test("K16 the page on top is no check's frame: on a check's own demo page its box is asked as on any other page, and its pictures are not", async () => {
  const H = "https://newassets.hcaptcha.com/captcha/v1/0a/static/hcaptcha.html#frame=";
  const G = "https://www.google.com/recaptcha/api2/";
  for (const [top, box, pictures] of [["https://accounts.hcaptcha.com/demo", `${H}checkbox&id=0a`, `${H}challenge&id=0a`], [`${G}demo`, `${G}anchor?ar=1&k=6L&size=normal`, `${G}bframe?k=6L`]]) {
    const { page, at } = pageOf({ box: false });
    const main = Object.assign(page.mainFrame(), { url: () => top });
    const at_ = (name, url) => Object.assign(frameOf(at, name), { url: () => url, parentFrame: () => main });
    at.others.push(at_("the box", box), at_("the pictures", pictures));
    assert.equal(await asked(wired(page), 1), came(1));
    assert.deepEqual([...new Set(at.asked)], ["the page", "the box"], top);
  }
});
