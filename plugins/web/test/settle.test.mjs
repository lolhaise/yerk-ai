// The waits' shadow (lib/settle.mjs, lib/pwhand.mjs with `settle`): the proxy between a room and a stand-in Playwright MCP
// server, the line of each wait, the reading on made-up times and the file; no browser, no network. The looks on real pages
// are settle-engine.test.mjs.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { EventEmitter } from "node:events";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, test } from "node:test";
import vm from "node:vm";
import { CODE, DRIVE, HAND, POINT, proxy, WAIT } from "../lib/pwhand.mjs";
import { endsAt, keepWait, LEAST, LOOK_MS, RESTS, stretches, waitLine, watched } from "../lib/settle.mjs";

const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "yerk-settle-"));
after(() => fs.rmSync(TMP, { recursive: true, force: true }));

const MARK = ["YERK", "HAND"].join("");
const isBefore = (c) => c.includes("function watchOn(");
const isAfter = (c) => c.includes("function watchOff(");
// What the look after says of a wait of 3 s: 2 requests begun and none open, no navigation, a change from 400 to 900 ms
// and requests to 1200.
const TIMES = "3010;2;0;0;0;400-900;300-700,600-1200";
const thrown = (said) => ({ content: [{ type: "text", text: `### Error\nError: ${MARK}:${said}:${MARK}` }], isError: true });
const WORDS = "### Result\nWaited for 3 seconds\n### Page\n- Page URL: https://jobs.example.org/apply?who=Nora\n- Page Title: Apply here";

// The proxy with a stand-in server: got.order has each message the server is sent, as the line it came as, a look as
// "before", "after" or "tick"; `look(kind)` gives a look's answer (a result, { error } or null for none until got.held is
// called); got.client has each line the room gets, got.lines each wait's line.
function wired({ settle = true, look = () => undefined, ...more } = {}) {
  const got = { order: [], codes: [], client: [], lines: [], held: [] };
  const kind = (code) => (isBefore(code) ? "before" : isAfter(code) ? "after" : code === CODE.look() ? "tick" : code);
  let p;
  const toServer = (line) => {
    const msg = JSON.parse(line);
    if (msg.params?.name !== DRIVE) return got.order.push(line);
    const k = kind(msg.params.arguments.code);
    got.order.push(k);
    got.codes.push(msg.params.arguments.code);
    const said = look(k);
    const plain = { content: [{ type: "text", text: `### Result\n"${MARK}:load-1:-:-:0:0:0:${MARK}"` }] };
    const result = said ?? (k === "before" ? thrown("ok") : k === "after" ? thrown(TIMES) : plain);
    const send = () => p.server(JSON.stringify({ jsonrpc: "2.0", id: msg.id, ...(result.error ? result : { result }) }));
    if (said === null) return got.held.push(send);
    setImmediate(send);
  };
  p = proxy({ toClient: (l) => got.client.push(l), toServer, hand: false, ...(settle ? { settle: typeof settle === "function" ? settle : (l) => got.lines.push(l) } : {}), ...more });
  return { p, got };
}
const call = (id, name, args = {}) => JSON.stringify({ jsonrpc: "2.0", id, method: "tools/call", params: { name, arguments: args } });
const reply = (id, result = { content: [{ type: "text", text: WORDS }] }) => JSON.stringify({ jsonrpc: "2.0", id, result });
const FAILED = { content: [{ type: "text", text: "### Error\nError: the element is not there" }], isError: true };
async function until(ok, ms = 2000) {
  for (const t0 = Date.now(); !ok(); await new Promise((r) => setTimeout(r, 2))) if (Date.now() - t0 > ms) throw new Error("it did not come in time");
}
// the room's page is open: a navigate of its own, answered
async function opened(w, id = 900) {
  await w.p.client(call(id, "browser_navigate", { url: "https://jobs.example.org/apply" }));
  w.p.server(reply(id));
  await until(() => w.got.client.length > 0);
  for (const k of ["order", "codes", "client"]) w.got[k].length = 0;
  return w;
}
// one wait of the room's, answered by the server once it has it, until the room has its answer
async function waitFor(w, id, args, result) {
  const line = call(id, WAIT, args);
  const said = reply(id, result);
  const on = w.p.client(line);
  await until(() => w.got.order.includes(line));
  await on;
  w.p.server(said);
  await until(() => w.got.client.includes(said));
  return { line, said };
}

test("S1 the key off: a timed wait is the one call the server gets, and its answer goes on as it came", async () => {
  const w = await opened(wired({ settle: false }));
  const { line, said } = await waitFor(w, 1, { time: 3 });
  assert.deepEqual(w.got.order, [line]);
  assert.deepEqual(w.got.client, [said]);
  assert.deepEqual(w.got.codes, []);
});

test("S2 the key on: one look, then the room's wait byte for byte, one look, then its answer byte for byte; the tick after them as without", async () => {
  // a line no JSON writer here gives: its spaces, its order of keys and an escape stay as they came, both ways
  const line = `{ "method":"tools/call","id": "w-1", "jsonrpc":"2.0", "params":{"arguments":{"time":3.0},"name":"${WAIT}","_meta":{"progressToken":7}} }`;
  const said = `{"result":{ "content":[{"text":"### Result\\nWaited for 3 seconds \\u00e9","type":"text"}] ,"_meta":{"a":1}},"id":"w-1","jsonrpc":"2.0"}`;
  for (const tick of [false, true]) {
    const w = await opened(wired({ tick }));
    await w.p.client(line);
    assert.deepEqual(w.got.order, ["before", line]);
    w.p.server(said);
    assert.deepEqual(w.got.client, []); // held until the look after has its times
    await until(() => w.got.client.length > 0);
    assert.deepEqual(w.got.client, [said]);
    assert.deepEqual(w.got.order, ["before", line, "after", ...(tick ? ["tick"] : [])]);
    assert.equal(w.got.lines.length, 1);
  }
});

test("S3 a wait for a text, a text to go, a text with a time, or no time that is one, gets no look and leaves no line", async () => {
  for (const args of [{ text: "Thank you" }, { textGone: "Loading" }, { text: "Thank you", time: 3 }, { time: 3, textGone: "Loading" }, { time: 3, text: "" }, {}, { time: 0 }, { time: -1 }, { time: "3" }, { time: null }]) {
    const w = await opened(wired());
    const { line, said } = await waitFor(w, 1, args);
    assert.deepEqual([w.got.order, w.got.client, w.got.lines], [[line], [said], []], JSON.stringify(args));
  }
  const w = await opened(wired());
  const click = call(2, "browser_click", { time: 3 });
  await w.p.client(click);
  assert.deepEqual(w.got.order, [click]); // another tool with a time of its own
});

test("S4 no look goes to a server with no tab known to be open: it would open one, and the wait would not answer as it does", async () => {
  const w = wired();
  const none = { content: [{ type: "text", text: "### Error\nError: No open pages available." }], isError: true };
  await waitFor(w, 1, { time: 3 }, none);
  assert.deepEqual(w.got.codes, []);
  await opened(w);
  await waitFor(w, 2, { time: 3 });
  assert.equal(w.got.codes.length, 2);
  for (const [id, name, args] of [[3, "browser_close", {}], [5, "browser_tabs", { action: "close" }]]) {
    await w.p.client(call(id, name, args));
    w.p.server(reply(id));
    const before = w.got.codes.length;
    await waitFor(w, id + 1, { time: 3 }, none);
    assert.equal(w.got.codes.length, before, name);
    await opened(w, 900 + id);
  }
  await w.p.client(call(7, "browser_click", { target: "e1" }));
  w.p.server(reply(7, FAILED)); // a call that failed says nothing of the tab
  await waitFor(w, 8, { time: 3 });
  assert.equal(w.got.lines.length, 2);
});

test("S5 what the room sends while the first look runs waits behind its wait, in the room's order", async () => {
  const w = await opened(wired({ look: (k) => (k === "before" ? null : undefined) }));
  const lines = [call(1, WAIT, { time: 3 }), call(2, "browser_snapshot"), JSON.stringify({ jsonrpc: "2.0", method: "notifications/cancelled", params: { requestId: 1 } }), "no json at all"];
  const sent = [];
  const real = w.got.order.push;
  w.got.order.push = (x) => (sent.push(x), real.call(w.got.order, x));
  const all = lines.slice(0, 3).map((l) => w.p.client(l));
  await until(() => w.got.held.length === 1);
  assert.deepEqual(sent, ["before"]);
  w.got.held[0]();
  await Promise.all(all);
  assert.deepEqual(sent, ["before", ...lines.slice(0, 3)]);
});

test("S6 a look that is refused, never answers or answers nonsense is left out and counted; the room's wait and answer go as they came, soon", async () => {
  const refused = { content: [{ type: "text", text: "### Error\nError: Tool \"x\" does not handle the modal state at https://jobs.example.org." }], isError: true };
  const odd = { content: [{ type: "text", text: "### Result\nhello from https://jobs.example.org" }] };
  const cases = [
    ["before", refused, { refused: 1 }], ["before", { error: { code: -32603, message: "no such tool" } }, { refused: 1 }], ["before", null, { late: 1 }], ["before", odd, { garbled: 1 }], ["before", thrown("no"), { garbled: 1 }],
    ["after", refused, { refused: 1 }], ["after", { error: { code: -32603, message: "no such tool" } }, { refused: 1 }], ["after", null, { late: 1 }], ["after", odd, { garbled: 1 }], ["after", { content: "words" }, { garbled: 1 }],
    ...["", "ok", "3010;2;0;0;0;400-900", "3010;2;0;0;0;https://jobs.example.org;", "3010;2;0;0;0;9-x;"].map((t) => ["after", thrown(t), { garbled: 1 }]),
  ];
  for (const [which, result, out] of cases) {
    const w = await opened(wired({ look: (k) => (k === which ? result : undefined), deps: { lookMs: 30 } }));
    const { line, said } = await waitFor(w, 1, { time: 3 }); // which gives up after two seconds: a look's own limit let it go on
    const why = `${which} ${JSON.stringify(result)}`;
    assert.deepEqual([w.got.order, w.got.client], [["before", line, "after"], [said]], why); // the look after goes whatever became of the first: it takes out what that one left
    assert.deepEqual(Object.keys(w.got.lines[0]), ["at", "asked", "taken", ...Object.keys(out)], why);
    assert.deepEqual({ ...w.got.lines[0], at: 0, taken: 0 }, { at: 0, asked: 3, taken: 0, ...out }, why);
    // the proxy goes on, and a late answer of a look's reaches no one
    for (const send of w.got.held) send();
    await w.p.client(call(2, "browser_snapshot"));
    w.p.server(reply(2));
    assert.deepEqual(w.got.client, [said, reply(2)], why);
  }
  assert.equal(LOOK_MS, 2000);
});

test("S7 a hand that starts: none while a look or its wait is on its way, and a wait while one holds the tab is refused with no look", async () => {
  const hand = { ended: () => "", link: "http://127.0.0.1:1/hand#key=x", until: Date.now() + 60000, host: "127.0.0.1", end: () => {}, close: async () => {} };
  const deps = { tailnet: async () => "", page: () => ({ screenshot: async () => {} }), startHand: async () => hand };
  const busy = /another call of this browser's has not answered yet/;
  const holds = { before: true, after: true };
  const w = await opened(wired({ hand: true, deps, look: (k) => (holds[k] ? null : undefined) }));
  const asked = async (id) => {
    const out = w.p.client(call(id, HAND));
    return { out, text: async () => (await out, JSON.parse(w.got.client.find((l) => JSON.parse(l).id === id)).result.content[0].text) };
  };
  const wait = w.p.client(call(1, WAIT, { time: 3 }));
  const during = await asked(2); // asked for while the first look runs: it waits its turn, then the wait is on its way
  w.got.held.shift()();
  await wait;
  assert.match(await during.text(), busy);
  w.p.server(reply(1));
  assert.match(await (await asked(3)).text(), busy); // while the look after runs
  w.got.held.shift()();
  await until(() => w.got.client.includes(reply(1)));
  assert.match(await (await asked(4)).text(), /the browser's tab is on the person's screen/);
  const sent = w.got.order.length;
  await w.p.client(call(5, WAIT, { time: 3 }));
  assert.match(JSON.parse(w.got.client.at(-1)).result.content[0].text, /^browser_wait_for waits: the tab is on the person's screen/);
  assert.equal(w.got.order.length, sent);
  assert.equal(w.got.lines.length, 1);
});

test("S8 the line: when, the seconds, the first change and the last, the stretches of rest, the requests, the navigations and where each rest would have ended it; numbers alone", async () => {
  let t = 1_790_000_000_000;
  const w = await opened(wired({ deps: { now: () => t } }));
  const line = call(1, WAIT, { time: 3 });
  await w.p.client(line);
  t += 3012;
  w.p.server(reply(1));
  await until(() => w.got.lines.length > 0);
  assert.deepEqual(w.got.lines, [{ at: 1_790_000_003, asked: 3, taken: 3.01, first: 0.4, last: 0.9, quiet: [[0, 0.3], [1.2, 3.01]], begun: 2, open: 0, before: 0, navs: 0, ends: { "0.5": 1.7, "0.7": 1.9, "1.0": 2.2 } }]);
  const numbers = (v) => v === null || typeof v === "number" || (typeof v === "object" && Object.values(v).every(numbers));
  assert.ok(numbers(w.got.lines[0]));
  assert.doesNotMatch(JSON.stringify(w.got.lines[0]), /jobs|example|http|Nora|Apply|browser/);
});

test("S9 a wait the server refuses leaves no line, its look after made; a line that cannot be written costs the room nothing", async () => {
  const w = await opened(wired());
  const { line } = await waitFor(w, 1, { time: 3 }, FAILED);
  assert.deepEqual([w.got.order, w.got.lines], [["before", line, "after"], []]);
  const broken = await opened(wired({ settle: () => { throw new Error("no space left"); } }));
  const { said } = await waitFor(broken, 1, { time: 3 });
  assert.deepEqual(broken.got.client, [said]);
});

test("S10 the looks take numbers alone, each answers by an error of its own, and no word of ours is in what the room gets", async () => {
  assert.throws(() => CODE.before("1); page.close("), /not a number/);
  assert.match(CODE.before(8000), /, 8000\); throw new Error\(m \+ ":ok:" \+ m\); }$/);
  assert.match(CODE.after(), /^async \(page\) => \{ const m = \["YERK", "HAND"\]\.join\(""\); throw new Error\(/);
  const w = await opened(wired());
  await waitFor(w, 1, { time: 4.5 });
  assert.deepEqual(w.got.codes, [CODE.before(34500), CODE.after()]); // the seconds asked and thirty more, when the look would end by itself
  assert.doesNotMatch(w.got.client.join("\n"), /YERK|settle|watch/);
});

test("S12 two waits at once: the first is watched and has its line, the second goes on with no look; one whose answer never came holds none back past its time", async () => {
  let t = 1_790_000_000_000;
  const w = await opened(wired({ deps: { now: () => t } }));
  const [one, two, three, four] = [1, 2, 3, 4].map((id) => call(id, WAIT, { time: id }));
  await w.p.client(one);
  await w.p.client(two);
  assert.deepEqual(w.got.order, ["before", one, two]);
  t += 1004;
  w.p.server(reply(2));
  w.p.server(reply(1));
  await until(() => w.got.client.length === 2);
  assert.deepEqual(w.got.order, ["before", one, two, "after"]);
  assert.deepEqual(w.got.lines.map((l) => [l.asked, l.taken]), [[1, 1]]);
  await w.p.client(three); // the room gives it up, and the server never answers it
  t += 32999;
  await w.p.client(four);
  assert.deepEqual(w.got.order.slice(4), ["before", three, four]);
  t += 1;
  const { line } = await waitFor(w, 5, { time: 5 });
  assert.deepEqual(w.got.order.slice(7), ["before", line, "after"]);
});

// A stand-in page whose browser takes every step of the protocol and says it did; `script(session)` is what it then does with
// the watch it was handed for the page's documents.
function madeUpPage(script) {
  const main = {};
  const context = { newCDPSession: async () => session };
  const page = Object.assign(new EventEmitter(), { context: () => context, mainFrame: () => main, frames: () => [main] });
  const session = Object.assign(new EventEmitter(), {
    detached: 0,
    detach: async () => void session.detached++,
    send: async (method, { expression } = {}) => {
      if (method === "Page.getFrameTree") return { frameTree: { frame: { id: "F1" } } };
      if (method === "Page.addScriptToEvaluateOnNewDocument") return script(session), { identifier: "1" };
      if (method === "Runtime.evaluate" && expression === "yerkNext()") return new Promise(() => {});
      return method === "Runtime.evaluate" ? { result: { value: expression.startsWith("typeof") ? "function" : [] } } : {};
    },
  });
  return { page, session };
}
const asRun = (page, code) => vm.runInContext(`(${code})`, vm.createContext({ setTimeout, clearTimeout }))(page);
const world = (id) => ({ context: { id, name: "yerk-settle", auxData: { frameId: "F1" } } });

test("S11 a browser that takes the watch and puts none in the page fails the look: such a page is never read as one at rest", async () => {
  const none = madeUpPage(() => {});
  await assert.rejects(asRun(none.page, CODE.before(9000)), /^Error: the page has no watch$/);
  assert.deepEqual([none.page.eventNames(), none.session.detached], [[], 1]);
  // a document that came in the wait and got none: the look after fails, its listeners gone all the same
  const lost = madeUpPage((s) => s.emit("Runtime.executionContextCreated", world(1)));
  await assert.rejects(asRun(lost.page, CODE.before(9000)), new RegExp(`${MARK}:ok:${MARK}`));
  assert.equal(lost.page.eventNames().length, 5);
  lost.session.emit("Runtime.executionContextDestroyed", { executionContextId: 1 });
  await assert.rejects(asRun(lost.page, CODE.after()), /^Error: the page's own document was not watched$/);
  assert.deepEqual([lost.page.eventNames(), lost.session.detached], [[], 1]);
  const kept = madeUpPage((s) => s.emit("Runtime.executionContextCreated", world(1)));
  await assert.rejects(asRun(kept.page, CODE.before(9000)), /:ok:/);
  await assert.rejects(asRun(kept.page, CODE.after()), new RegExp(`${MARK}:[0-9]+;0;0;0;0;;:${MARK}`));
});

// The reading, on made-up times.
const times = (more) => ({ asked: 5, taken: 5.01, first: 0.2, last: 0.2, quiet: [], ...more });
test("R1 when a wait would have ended: once the page has changed and been at rest that long, never under a second, null when it runs its full time", () => {
  assert.deepEqual([RESTS, LEAST], [[0.5, 0.7, 1], 1]);
  const cases = [
    // [first, the stretches of rest, the ends at 0.5, 0.7 and 1.0, why]
    [1.4, [[0, 1.4], [1.4, 5.01]], [1.9, 2.1, 2.4], "a change once, then rest"],
    [0.2, [[0.2, 5.01]], [1, 1, 1.2], "a rest that is over before a second ends it at a second"],
    [null, [[0, 5.01]], [null, null, null], "nothing changed: the page may only be slow to begin"],
    [0.1, [], [null, null, null], "never at rest"],
    [2, [[0, 2], [2.1, 2.5], [2.6, 3.2], [3.3, 5.01]], [3.1, 4, 4.3], "a rest too short is passed by, and the first long enough ends it"],
    [0.2, [[0.2, 0.9], [1.5, 5.01]], [2, 2.2, 2.5], "a rest over before the second is up ends nothing"],
    [0.2, [[0.4, 1.0], [2, 5.01]], [1, 2.7, 3], "a rest that reaches the second ends it there"],
    [4.6, [[0, 4.6], [4.6, 5.01]], [null, null, null], "a change near the end leaves no room"],
    [3, [[0, 2.5], [3.1, 5.01]], [3.6, 3.8, 4.1], "the rest before the first change is none"],
    [4.5, [[4.5, 5.01]], [null, null, null], "an end at the full time saves nothing"],
  ];
  for (const [first, quiet, want, said] of cases) assert.deepEqual(RESTS.map((r) => endsAt(times({ first, quiet }), r)), want, said);
  assert.equal(endsAt({ asked: 60, taken: 30.02, first: 0.2, quiet: [[29.4, 30.02]] }, 0.5), 29.9); // a server that waits 30 s at most
  assert.equal(endsAt({ asked: 60, taken: 30.02, first: 0.2, quiet: [[29.6, 30.02]] }, 0.5), null);
  assert.equal(endsAt({ asked: 1, taken: 1.01, first: 0, quiet: [[0, 1.01]] }, 0.5), null); // a wait of a second is never cut
});

test("R2 the stretches of rest: what no change and no request touches, from 0.3 s, a request in flight counted whole and one inside another once", () => {
  assert.deepEqual(stretches([], 3), [[0, 3]]);
  assert.deepEqual(stretches([[1, 1]], 3), [[0, 1], [1, 3]]);
  assert.deepEqual(stretches([[1, 1], [1.29, 1.29], [1.59, 1.59]], 3), [[0, 1], [1.29, 1.59], [1.59, 3]]);
  assert.deepEqual(stretches([[0.5, 2.5], [1, 1.2]], 3), [[0, 0.5], [2.5, 3]]);
  assert.deepEqual(stretches([[2.9, 3.4], [3.5, 3.5]], 3), [[0, 2.9]]);
  assert.deepEqual(stretches([[0, 3]], 3), []);
});

test("R3 a wait's line from the look after's times: a request still open holds the page to the end, one begun before the wait from its start, and what came after the wait's end is not in it", () => {
  const line = (text, more = {}) => waitLine({ at: 5.4, asked: 3, taken: 3.004, seen: watched(text), ...more });
  assert.deepEqual(line("3010;1;1;0;0;200-200;250-3010"), { at: 5, asked: 3, taken: 3, first: 0.2, last: 0.2, quiet: [], begun: 1, open: 1, before: 0, navs: 0, ends: { "0.5": null, "0.7": null, "1.0": null } });
  assert.deepEqual(line("3010;0;0;1;0;1500-1500;0-1400").quiet, [[1.5, 3]]);
  assert.equal(line("3010;0;0;1;0;1500-1500;0-1400").before, 1);
  assert.deepEqual(line("3200;0;0;0;1;500-600,3100-3150;"), { at: 5, asked: 3, taken: 3, first: 0.5, last: 0.6, quiet: [[0, 0.5], [0.6, 3]], begun: 0, open: 0, before: 0, navs: 1, ends: { "0.5": 1.1, "0.7": 1.3, "1.0": 1.6 } });
  assert.deepEqual(line("3010;0;0;0;0;;"), { at: 5, asked: 3, taken: 3, first: null, last: null, quiet: [[0, 3]], begun: 0, open: 0, before: 0, navs: 0, ends: { "0.5": null, "0.7": null, "1.0": null } });
});

// The file.
test("F1 the line's file: <state>/waits made 0700, the file 0600 whatever the umask, a line added to it each time, a link at its name refused", () => {
  const state = path.join(TMP, "state-1");
  const file = path.join(state, "waits", "guest-01.jsonl");
  const was = process.umask(0o002);
  try {
    keepWait(file, { at: 1, asked: 3 });
    keepWait(file, { at: 2, asked: 4 });
  } finally {
    process.umask(was);
  }
  assert.equal(fs.readFileSync(file, "utf8"), `{"at":1,"asked":3}\n{"at":2,"asked":4}\n`);
  assert.deepEqual([fs.statSync(file).mode & 0o777, fs.statSync(path.dirname(file)).mode & 0o777], [0o600, 0o700]);
  const elsewhere = path.join(TMP, "elsewhere.txt");
  fs.writeFileSync(elsewhere, "kept\n");
  fs.symlinkSync(elsewhere, path.join(state, "waits", "guest-02.jsonl"));
  assert.throws(() => keepWait(path.join(state, "waits", "guest-02.jsonl"), { at: 3 }), { code: "ELOOP" });
  assert.equal(fs.readFileSync(elsewhere, "utf8"), "kept\n");
});

test("F2 hand-proxy.mjs --settle FILE puts a wait's line in that file, and without it asks the server nothing more", async () => {
  const server = `const M = ["YERK", "HAND"].join("");
require("node:readline").createInterface({ input: process.stdin }).on("line", (l) => { const m = JSON.parse(l); const { name, arguments: a } = m.params;
  const out = (result) => process.stdout.write(JSON.stringify({ jsonrpc: "2.0", id: m.id, result }) + "\\n");
  if (name !== "${DRIVE}") return out({ content: [{ type: "text", text: "did " + name }] });
  process.stderr.write(a.code.includes("function watchO") ? "look\\n" : "tick\\n");
  const said = a.code.includes("function watchOn(") ? "ok" : a.code.includes("function watchOff(") ? "${TIMES}" : "";
  out(said ? { content: [{ type: "text", text: "### Error\\nError: " + M + ":" + said + ":" + M }], isError: true } : { content: [{ type: "text", text: JSON.stringify(M + ":load-1:-:-:0:0:0:" + M) }] }); });`;
  const run = async (file) => {
    const p = spawn(process.execPath, [new URL("../hand-proxy.mjs", import.meta.url).pathname, "--no-hand", ...(file ? ["--settle", file] : []), "--", process.execPath, "-e", server], { stdio: "pipe" });
    let out = "";
    let err = "";
    p.stdout.on("data", (b) => (out += b));
    p.stderr.on("data", (b) => (err += b));
    const over = new Promise((r) => p.on("exit", r));
    try {
      p.stdin.write(`${call(1, "browser_navigate", { url: "https://jobs.example.org/apply" })}\n`);
      await until(() => out.includes("did browser_navigate"), 10000);
      p.stdin.write(`${call(2, WAIT, { time: 3 })}\n`);
      await until(() => out.includes(`did ${WAIT}`), 10000);
      p.stdin.end();
      assert.equal(await over, 0);
    } finally {
      p.kill();
    }
    assert.deepEqual(out.trim().split("\n").map((l) => JSON.parse(l).result.content), [[{ type: "text", text: "did browser_navigate" }], [{ type: "text", text: `did ${WAIT}` }]]);
    return err;
  };
  const file = path.join(TMP, "state-2", "waits", "guest-01.jsonl");
  const [on, off] = await Promise.all([run(file), run("")]);
  assert.deepEqual([on, off], ["tick\nlook\nlook\ntick\n", "tick\ntick\n"]);
  const lines = fs.readFileSync(file, "utf8").trim().split("\n").map((l) => JSON.parse(l));
  assert.equal(lines.length, 1);
  assert.deepEqual([lines[0].asked, lines[0].begun], [3, 2]);
  assert.equal(fs.statSync(file).mode & 0o777, 0o600);
});
