// The browser_ tools' hand (lib/pwhand.mjs): the proxy between a room and a stand-in Playwright MCP server, its view served
// on loopback through hand.mjs and asked through a plain node http client; no browser, no network, no tailscale.
import assert from "node:assert/strict";
import http from "node:http";
import net from "node:net";
import { test } from "node:test";
import vm from "node:vm";
import { ASKED_MS, CALL_MS, CODE, DRIVE, FRONT_MS, HAND, HAND_TOOL, looked, marked, mcpPage, pictureSize, POINT, POINT_TOOL, proxy, SHOT, STEPS, toFront } from "../lib/pwhand.mjs";
import * as browserLib from "../lib/browser.mjs";
import { LOOK_MS } from "../lib/settle.mjs";

const MARK = ["YERK", "HAND"].join("");
const JPEG = Buffer.from("a frame's bytes");

// A stand-in server: each browser_run_code_unsafe call it is sent is written down and answered as the code asks, a frame
// as 1280 by 720, the emptying with `count` fields and, when the code sweeps (it names DOM.getDocument), `swept` fields
// more, `unreached` frames and `flag(got)` (1: the tab is at about:blank); `drives` false answers that tool as unknown,
// as a server without it does; `fail(code)` answers it as a page that threw, and `hold(code)` keeps the answer in
// got.held until the test sends it; the tick's look (CODE.look, the scrolling one too) is answered with `look(got)`, in the
// error its code throws, the look's own code last in got.codes, and the call ahead of a press (CODE.front) in an error too; the mouse's code (it names the picture's width, pw) with `point(code)`, and the measure
// of a picture that came as a file (it gives a picture's first 24 bytes) with `size(code)`. Every other line is kept,
// and got.order has every message in the order it came, a code as its text; got.raw has each line the client got as it came.
function standIn({ drives = true, count = 1, swept = 0, unreached = 0, flag = () => 0, fail = () => false, hold = () => false, look = () => "-", point = () => "ok", size = () => head(800, 600) } = {}) {
  const got = { codes: [], lines: [], toClient: [], raw: [], order: [], held: [] };
  let p;
  const toServer = (line) => {
    let msg;
    try {
      msg = JSON.parse(line);
    } catch {
      return got.lines.push({ raw: line });
    }
    if (msg.params?.name !== DRIVE) return got.order.push(msg), got.lines.push(msg);
    const code = msg.params.arguments.code;
    got.order.push(code);
    got.codes.push(code);
    const emptied = code.includes("DOM.getDocument") ? `${count}:${swept}:${unreached}:${flag(got)}` : `${count}`;
    const out = isSize(code) ? `${MARK}:${size(code)}:${MARK}` : code.includes("page.screenshot") ? `${MARK}:1280:720:${JPEG.toString("base64")}:${MARK}` : code === CODE.empty?.() ? `${MARK}:${emptied}:${MARK}` : code === CODE.look?.() || code === CODE.look?.(true) ? `${MARK}:${look(got)}:${MARK}` : code.includes("const pw = ") ? `${MARK}:${point(code)}:${MARK}` : `${MARK}:ok:${MARK}`;
    const threw = drives && !fail(code) && (code === CODE.look?.() || code === CODE.look?.(true) || code === CODE.front());
    const result = threw ? { content: [{ type: "text", text: `### Error\nError: ${out}` }], isError: true } : drives && !fail(code)
      ? { content: [{ type: "text", text: `### Ran Playwright code\n${code}\n### Result\n${JSON.stringify(out)}` }] }
      : { content: [{ type: "text", text: drives ? "### Error\nError: the page threw" : `Tool "${DRIVE}" not found` }], isError: true };
    const send = () => p.server(JSON.stringify({ jsonrpc: "2.0", id: msg.id, result }));
    if (hold(code)) return got.held.push({ id: msg.id, code, send });
    setImmediate(send);
  };
  const toClient = (line) => (got.raw.push(line), got.toClient.push(JSON.parse(line)));
  return { got, toServer, toClient, bind: (x) => (p = x) };
}

function wired({ drives, worker = false, settings = {}, startHand, page, callMs, count, swept, unreached, flag, fail, hold, now, hand, tick, look, ticks, point, points, size, front, lookMs } = {}) {
  const s = standIn({ drives, count, swept, unreached, flag, fail, hold, look, point, size });
  const deps = { tailnet: async () => "", ...(startHand ? { startHand } : {}), ...(page ? { page } : {}), ...(callMs ? { callMs } : {}), ...(now ? { now } : {}), ...(ticks ? { tick: ticks } : {}), ...(lookMs ? { lookMs } : {}) };
  const p = proxy({ toClient: s.toClient, toServer: s.toServer, settings, worker, deps, ...(front === undefined ? {} : { front }), ...(hand === undefined ? {} : { hand }), ...(tick === undefined ? {} : { tick }), ...(points === undefined ? {} : { point: points }) });
  s.bind(p);
  return { p, got: s.got };
}

const call = (id, name, args = {}) => JSON.stringify({ jsonrpc: "2.0", id, method: "tools/call", params: { name, arguments: args } });
const textOf = (reply) => reply.result.content.map((c) => c.text).join("\n");
// waits until ok() holds, two seconds at most
async function until(ok, ms = 2000) {
  for (const t0 = Date.now(); !ok(); await new Promise((r) => setTimeout(r, 5))) if (Date.now() - t0 > ms) throw new Error("it did not come in time");
}

function ask(link, method, path, body, host) {
  const u = new URL(link);
  const key = u.hash.slice("#key=".length);
  return new Promise((resolve, reject) => {
    const headers = { host: host ?? u.host, "x-yerk-hand": key, ...(body ? { "content-type": "application/json" } : {}) };
    const r = http.request({ host: u.hostname, port: u.port, method, path, headers, agent: false }, (res) => {
      const parts = [];
      res.on("data", (b) => parts.push(b));
      res.on("end", () => resolve({ status: res.statusCode, headers: res.headers, body: Buffer.concat(parts) }));
    });
    r.on("error", reject);
    r.end(body ? JSON.stringify(body) : undefined);
  });
}

// What the owner's front does with a call to a link on it: sends it on to the view's port on this machine, the port the
// link's path names, its Host and its path as they came (a tunnel keeps both).
function viaFront(link, method, path, body) {
  const u = new URL(link);
  const port = Number(u.pathname.split("/")[1]);
  return ask(`http://127.0.0.1:${port}/${port}/hand${u.hash}`, method, `/${port}${path}`, body, u.host);
}

// A port free on loopback now.
const freePort = () => new Promise((resolve) => {
  const s = net.createServer().listen(0, "127.0.0.1", () => {
    const port = s.address().port;
    s.close(() => resolve(port));
  });
});

test("the server's tool list gains browser_hand, and every other line goes on as it came", async () => {
  const { p, got } = wired();
  await p.client(JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" }));
  await p.client("not json at all");
  assert.deepEqual(got.lines.map((m) => m.method ?? m.raw), ["tools/list", "not json at all"]);
  p.server(JSON.stringify({ jsonrpc: "2.0", id: 1, result: { tools: [{ name: "browser_click" }, { name: DRIVE }] } }));
  p.server(JSON.stringify({ jsonrpc: "2.0", method: "notifications/message", params: { level: "info" } }));
  assert.deepEqual(got.toClient[0].result.tools.map((t) => t.name), ["browser_click", DRIVE, HAND]);
  assert.equal(got.toClient[1].method, "notifications/message");
  assert.equal(HAND_TOOL.inputSchema.additionalProperties, false);
});

test("the wall the room met: its browser's tab goes on the person's screen, drawn and tapped through the server", async () => {
  const { p, got } = wired({ settings: { browserHandMinutes: 15 } });
  await p.client(call(7, HAND, { action: "hand" }));
  const reply = got.toClient.find((m) => m.id === 7);
  assert.equal(reply.result.isError, undefined, textOf(reply));
  const link = textOf(reply).split("\n").find((l) => l.startsWith("http://127.0.0.1:"));
  assert.match(textOf(reply), /on this machine alone/);
  assert.match(link, /\/hand#key=/);
  const frame = await ask(link, "GET", "/hand/frame");
  assert.equal(frame.status, 200);
  assert.deepEqual(frame.body, JPEG);
  assert.equal(frame.headers["x-yerk-width"], "1280");
  const tap = await ask(link, "POST", "/hand/input", { tap: [640, 360] });
  assert.equal(tap.status, 204);
  assert.ok(got.codes.some((c) => c.includes("page.mouse.click(640, 360)")));
  const typed = await ask(link, "POST", "/hand/input", { text: `a "quoted" line\nand </script>` });
  assert.equal(typed.status, 204);
  assert.ok(got.codes.some((c) => c.includes(`page.keyboard.insertText(${JSON.stringify(`a "quoted" line\nand </script>`)})`)));
  // while it is live: an act of the room's waits, and a read waits too
  await p.client(call(8, "browser_click", { target: "Submit" }));
  assert.match(textOf(got.toClient.find((m) => m.id === 8)), /browser_click waits: the tab is on the person's screen/);
  await p.client(call(9, "browser_snapshot"));
  assert.match(textOf(got.toClient.find((m) => m.id === 9)), /browser_snapshot waits: the tab is on the person's screen/);
  assert.ok(!got.lines.some((m) => m.id === 9));
  assert.ok(!got.lines.some((m) => m.id === 8));
  await p.client(call(10, HAND, { action: "take" }));
  assert.match(textOf(got.toClient.find((m) => m.id === 10)), /the tab is back/);
  assert.equal((await ask(link, "GET", "/hand/frame")).status, 410);
  await p.client(call(11, "browser_click", { target: "Submit" }));
  assert.ok(got.lines.some((m) => m.id === 11));
});

// need 191: the link was the view's own address alone, which a person on no network of the owner's cannot open.
test("the wall the room met: with browserHandPublic and browserHandPort set, browser_hand's link is on the owner's front, its port in the path, and the view answers what the front forwards", async () => {
  const first = await freePort();
  const { p, got } = wired({ settings: { browserHandMinutes: 15, browserHandListen: "127.0.0.1", browserHandPort: first, browserHandPortCount: 1, browserHandPublic: "https://hand.example.org" } });
  await p.client(call(7, HAND, { action: "hand" }));
  const text = textOf(got.toClient.find((m) => m.id === 7));
  assert.match(text, /to open on any phone or computer, on any network \(through the front web\.json's browserHandPublic names\):\n/);
  const link = text.split("\n")[1];
  assert.match(link, new RegExp(`^https://hand\\.example\\.org/${first}/hand#key=[A-Za-z0-9_-]{43}$`));
  const frame = await viaFront(link, "GET", "/hand/frame");
  assert.equal(frame.status, 200);
  assert.deepEqual(frame.body, JPEG);
  assert.equal((await viaFront(link, "POST", "/hand/input", { tap: [640, 360] })).status, 204);
  assert.ok(got.codes.some((c) => c.includes("page.mouse.click(640, 360)")));
  await p.client(call(8, HAND, { action: "take" }));
  assert.match(textOf(got.toClient.find((m) => m.id === 8)), /the tab is back/);
  assert.equal((await viaFront(link, "GET", "/hand/frame")).status, 410);
});

test("an end the room did not make is said before the next answer, with nothing more when nothing typed was left", async () => {
  const { p, got } = wired({ count: 0 });
  await p.client(call(1, HAND));
  const link = textOf(got.toClient.find((m) => m.id === 1)).split("\n")[1];
  assert.equal((await ask(link, "POST", "/hand/done", {})).status, 204);
  await until(() => !p.live());
  await p.client(call(2, "browser_snapshot"));
  p.server(JSON.stringify({ jsonrpc: "2.0", id: 2, result: { content: [{ type: "text", text: "the page" }] } }));
  const after = got.toClient.find((m) => m.id === 2);
  assert.match(after.result.content[0].text, /the tab is back from the person's screen: the person pressed Done; read it with browser_snapshot/);
  assert.equal(after.result.content[1].text, "the page");
  await p.client(call(3, "browser_snapshot"));
  p.server(JSON.stringify({ jsonrpc: "2.0", id: 3, result: { content: [{ type: "text", text: "the page" }] } }));
  assert.equal(got.toClient.find((m) => m.id === 3).result.content.length, 1);
});

test("a new hand drops the note of the one before it: the first answer after the room takes the tab back says no end", async () => {
  const { p, got } = wired();
  await p.client(call(1, HAND));
  const link = textOf(got.toClient.find((m) => m.id === 1)).split("\n")[1];
  assert.equal((await ask(link, "POST", "/hand/done", {})).status, 204);
  await until(() => !p.live());
  await p.client(call(2, HAND));
  assert.match(textOf(got.toClient.find((m) => m.id === 2)), /the browser's tab is on the person's screen/);
  assert.equal(p.live(), true);
  await p.client(call(4, HAND, { action: "take" }));
  assert.equal(p.live(), false);
  await p.client(call(3, "browser_snapshot"));
  p.server(JSON.stringify({ jsonrpc: "2.0", id: 3, result: { content: [{ type: "text", text: "the page" }] } }));
  assert.deepEqual(got.toClient.find((m) => m.id === 3).result.content, [{ type: "text", text: "the page" }]);
});

// A view that serves nothing: its start held until go(), its end the proxy's onEnd, as hand.mjs calls it.
function heldHand() {
  let go;
  const ready = new Promise((r) => (go = r));
  let gone = "";
  const startHand = async (_page, o) => {
    await ready;
    return { link: "http://127.0.0.1:9/hand#key=k", host: "127.0.0.1", until: Date.now() + 60000, ended: () => gone, end: (w) => void (gone || ((gone = w), o.onEnd(w))), close: async () => {} };
  };
  return { startHand, go: () => go() };
}

const READ_TOOLS = ["browser_snapshot", "browser_take_screenshot", "browser_console_messages", "browser_network_requests", "browser_wait_for"];

test("the tab is the person's until it is back: each read is refused while the hand starts and while it is live, and passes after", async () => {
  const h = heldHand();
  const { p, got } = wired({ startHand: h.startHand });
  let id = 100;
  const refused = async (when) => {
    for (const name of READ_TOOLS) {
      const i = ++id;
      await p.client(call(i, name));
      const r = got.toClient.find((m) => m.id === i);
      assert.ok(r && !got.lines.some((m) => m.id === i), `${name} ${when} went on to the server`);
      assert.equal(r.result.isError, true);
      assert.equal(textOf(r), `${name} waits: the tab is on the person's screen. browser_hand with action take ends that now; until then this browser's every other tool waits, its reads too`);
    }
  };
  const handing = p.client(call(1, HAND));
  await refused("while the hand starts");
  h.go();
  await handing;
  assert.equal(got.toClient.find((m) => m.id === 1).result.isError, undefined);
  await refused("while the hand is live");
  await p.client(call(2, HAND, { action: "take" }));
  for (const name of READ_TOOLS) {
    await p.client(call(++id, name));
    assert.ok(got.lines.some((m) => m.id === id), `${name} after the take`);
  }
});

test("a hand is not started while a call of the room's has not answered: it would end on the person's screen; once it has answered the hand starts", async () => {
  const { p, got } = wired();
  await p.client(call(1, "browser_wait_for", { time: 30 }));
  await p.client(call(2, HAND));
  const no = got.toClient.find((m) => m.id === 2);
  assert.equal(no.result.isError, true);
  assert.match(textOf(no), /^browser_hand: another call of this browser's has not answered yet, and it would end while the tab is on the person's screen: ask again once it has answered$/);
  assert.equal(p.live(), false);
  assert.equal(got.codes.length, 0); // no frame was asked for: the hand never started
  p.server(JSON.stringify({ jsonrpc: "2.0", id: 1, result: { content: [{ type: "text", text: "the page as it stands" }] } }));
  assert.deepEqual(got.toClient.find((m) => m.id === 1).result.content, [{ type: "text", text: "the page as it stands" }]); // no hand held the tab
  await p.client(call(3, HAND));
  assert.equal(p.live(), true);
  await p.client(call(4, HAND, { action: "take" }));
  assert.equal(p.live(), false);
});

test("an answer to a call the room sent before the hand, coming while the hand is live, is the refusal and never the answer", async () => {
  let t = 1_000_000;
  const { p, got } = wired({ now: () => t });
  await p.client(call(1, "browser_wait_for", { time: 30 }));
  assert.ok(got.lines.some((m) => m.id === 1));
  t += ASKED_MS + 1; // a call with no answer in this long no longer holds a hand back, and its answer may still come
  await p.client(call(2, HAND));
  assert.equal(p.live(), true);
  p.server(JSON.stringify({ jsonrpc: "2.0", id: 1, result: { content: [{ type: "text", text: "the page as it stands" }] } }));
  const r = got.toClient.find((m) => m.id === 1);
  assert.equal(r.result.isError, true);
  assert.match(textOf(r), /^browser_wait_for waits: the tab is on the person's screen\. browser_hand with action take ends that now/);
  assert.ok(!JSON.stringify(got.toClient).includes("the page as it stands"));
  await p.client(call(3, HAND, { action: "take" }));
  await p.client(call(4, "browser_snapshot"));
  p.server(JSON.stringify({ jsonrpc: "2.0", id: 4, result: { content: [{ type: "text", text: "the page" }] } }));
  assert.deepEqual(got.toClient.find((m) => m.id === 4).result.content, [{ type: "text", text: "the page" }]);
});

test("a worker never hands, and nothing reaches the server for it", async () => {
  const { p, got } = wired({ worker: true });
  await p.client(call(1, HAND));
  assert.match(textOf(got.toClient[0]), /never handed from a worker/);
  assert.equal(got.toClient[0].result.isError, true);
  assert.equal(got.codes.length, 0);
});

test("a server with no browser_run_code_unsafe is named, and no view starts", async () => {
  let started = false;
  const { p, got } = wired({ drives: false, startHand: async () => ((started = true), {}) });
  await p.client(call(1, HAND));
  assert.match(textOf(got.toClient[0]), /did not draw its tab through browser_run_code_unsafe/);
  assert.equal(started, false);
  await p.client(call(2, "browser_click", { target: "Submit" }));
  assert.ok(got.lines.some((m) => m.id === 2));
});

test("a refusal names the server's reason, never its section header", async () => {
  const shaped = "### Error\nError: page.screenshot: Target page, context or browser has been closed"; // as the real server answers
  const out = [];
  const p = proxy({
    toClient: (l) => out.push(JSON.parse(l)),
    toServer: (l) => {
      const { id } = JSON.parse(l);
      setImmediate(() => p.server(JSON.stringify({ jsonrpc: "2.0", id, result: { content: [{ type: "text", text: shaped }], isError: true } })));
    },
    deps: { tailnet: async () => "" },
  });
  await p.client(call(1, HAND));
  const said = textOf(out[0]);
  assert.match(said, /did not draw its tab through browser_run_code_unsafe: Error: page\.screenshot: Target page, context or browser has been closed$/);
  assert.ok(!said.includes("###"), said);
  assert.equal(out[0].result.isError, true);
  assert.equal(p.live(), false);
});

test("the reason is the first line that is no markdown header: blank lines first, only headers, 200 characters at most", () => {
  const refused = (text) => () => marked({ content: [{ type: "text", text }], isError: true });
  assert.throws(refused("\n  \n### Error\n\n  the tab was closed  \n"), { message: "the tab was closed" });
  assert.throws(refused("\n### Error\n## Result\n"), { message: "Error" });
  const long = "a reason ".repeat(30);
  assert.throws(refused(`### Error\n${long}`), { message: long.slice(0, 200) });
  assert.throws(refused("#hashtag, no header\n### Error"), { message: "#hashtag, no header" });
  assert.throws(refused("### \n  ##   \nthe tab was closed"), { message: "the tab was closed" }); // a header with no words is a header still
});

test("browser_hand takes action hand or take alone; a take with no hand says so", async () => {
  const { p, got } = wired();
  await p.client(call(1, HAND, { action: "solve" }));
  await p.client(call(2, HAND, { action: "hand", url: "https://example.org" }));
  await p.client(call(3, HAND, { action: "take" }));
  assert.match(textOf(got.toClient[0]), /action is hand or take/);
  assert.match(textOf(got.toClient[1]), /action is hand or take/);
  assert.match(textOf(got.toClient[2]), /no tab is on the person's screen/);
  assert.equal(got.codes.length, 0);
});

test("the code shapes: data as literals, a point as numbers, and the mark only at run time", () => {
  for (const code of [CODE.frame(), CODE.tap(1, 2), CODE.text("x"), CODE.key("Enter"), CODE.scroll(400), CODE.empty(), CODE.blank()]) {
    assert.ok(!code.includes(MARK));
    assert.match(code, /^async \(page\) => \{/);
  }
  // the person's text or key marks its field first, in the same call: the mark, then autocomplete off, then the input
  for (const [code, act] of [[CODE.text("x"), "await page.keyboard.insertText("], [CODE.key("Tab"), "await page.keyboard.press("]]) {
    const at = (part) => code.indexOf(part);
    assert.ok(at("for (const f of page.frames()) await f.evaluate(") > 0, code);
    assert.ok(at('document.hasFocus() ? document.activeElement : null') > 0 && at("e.shadowRoot.activeElement") > 0, code);
    assert.ok(at('window[Symbol.for("yerk.typed")] ??= new Map()') > 0 && at('s.set(e, e.getAttribute("autocomplete"))') > 0, code);
    assert.ok(at('e.setAttribute("autocomplete", "off")') > at('s.set(e, e.getAttribute("autocomplete"))'), code);
    assert.ok(at(act) > at('e.setAttribute("autocomplete", "off")'), code);
  }
  // the text only as a literal: two texts give the same code but for it
  const a = "made-up words", b = `"); throw new Error("no"); ("`;
  assert.equal(CODE.text(a).replace(JSON.stringify(a), "@"), CODE.text(b).replace(JSON.stringify(b), "@"));
  assert.equal(CODE.key(a).replace(JSON.stringify(a), "@"), CODE.key(b).replace(JSON.stringify(b), "@"));
  // the emptying and the blank are fixed code: every frame, the native setter, input then change, autocomplete put back
  const e = CODE.empty();
  assert.equal(CODE.empty.length + CODE.blank.length, 0);
  for (const part of ["for (const f of page.frames()) n += await f.evaluate(", 'window[Symbol.for("yerk.typed")]', "if (!e.isConnected) continue;", '.prototype, "value").set.call(e, "")', 'e.textContent = ""', 'new InputEvent("input", { bubbles: true, composed: true, inputType: "deleteContent" })', 'new Event("change", { bubbles: true })', 'a === null ? e.removeAttribute("autocomplete") : e.setAttribute("autocomplete", a)', "s?.clear()"]) {
    assert.ok(e.includes(part), part);
  }
  assert.ok(e.indexOf('set.call(e, "")') < e.indexOf('new InputEvent("input"') && e.indexOf('new Event("change"') < e.indexOf("e.removeAttribute"));
  assert.match(CODE.blank(), /await page\.goto\("about:blank", \{ waitUntil: "commit", timeout: 10000 \}\);/);
  assert.throws(() => CODE.tap("1); process.exit(", 2));
  assert.equal(CODE.key("Tab").includes(`page.keyboard.press("Tab")`), true);
  assert.equal(marked({ content: [{ type: "text", text: `x\n"${MARK}:ok:${MARK}"` }] }), "ok");
  assert.throws(() => marked({ content: [{ type: "text", text: "Error: page closed" }] }), /page closed/);
  assert.throws(() => marked({ content: [{ type: "text", text: `${MARK}:ok:${MARK}` }], isError: true }));
});

test("a point or a scroll that is no finite number never goes into the code", () => {
  for (const bad of [Infinity, -Infinity, NaN, "1e999", "x"]) {
    assert.throws(() => CODE.tap(bad, 1), /not a number/);
    assert.throws(() => CODE.tap(1, bad), /not a number/);
    assert.throws(() => CODE.scroll(bad), /not a number/);
  }
});

test("the page over the server: a frame's size is its own, and a refused input throws", async () => {
  const page = mcpPage(async (code) => (code.includes("screenshot")
    ? { content: [{ type: "text", text: `${MARK}:800:600:${JPEG.toString("base64")}:${MARK}` }] }
    : { content: [{ type: "text", text: "Error: target closed" }], isError: true }));
  assert.deepEqual(await page.screenshot(), JPEG);
  assert.deepEqual(await page.evaluate(), [800, 600]);
  await assert.rejects(page.mouse.click(1, 1), /target closed/);
});

test("the server's end ends a live hand and refuses a call still waiting", async () => {
  const sent = [];
  const p = proxy({ toClient: () => {}, toServer: (l) => sent.push(JSON.parse(l)), deps: { tailnet: async () => "", callMs: 60000 } });
  const waiting = p.client(call(1, HAND));
  await new Promise((r) => setImmediate(r));
  assert.equal(sent.length, 1);
  await p.end("the browser's server ended", { serverGone: true });
  await waiting;
  assert.equal(p.live(), false);
});

test("the server's end ends a live hand: its view closes and its link answers no more", async () => {
  const { p, got } = wired();
  await p.client(call(1, HAND));
  const link = textOf(got.toClient.find((m) => m.id === 1)).split("\n")[1];
  assert.equal(p.live(), true);
  try {
    await p.end("the browser's server ended", { serverGone: true });
    assert.equal(p.live(), false);
    assert.equal((await ask(link, "GET", "/hand/frame")).status, 410);
  } finally {
    await p.client(call(2, HAND, { action: "take" })); // a hand an end left live is taken here, so a red never holds the run open
  }
});

test("hand-proxy.mjs runs the server as its child: its tools listed with browser_hand, its own calls answered, its end the proxy's", { timeout: 60_000 }, async (t) => {
  const { spawn } = await import("node:child_process");
  const { mkdtempSync } = await import("node:fs");
  const { tmpdir } = await import("node:os");
  const { join } = await import("node:path");
  const server = `const rl = require("node:readline").createInterface({ input: process.stdin });
rl.on("line", (l) => { const m = JSON.parse(l); const out = (result) => process.stdout.write(JSON.stringify({ jsonrpc: "2.0", id: m.id, result }) + "\\n");
  if (m.method === "tools/list") out({ tools: [{ name: "browser_click" }, { name: "${DRIVE}" }] });
  else if (m.method === "tools/call") out({ content: [{ type: "text", text: "clicked " + m.params.arguments.target }] }); });`;
  const priv = mkdtempSync(join(tmpdir(), "pwhand-"));
  const p = spawn(process.execPath, [new URL("../hand-proxy.mjs", import.meta.url).pathname, "--private", priv, "--", process.execPath, "-e", server], { stdio: ["pipe", "pipe", "pipe"] });
  t.after(() => p.kill("SIGKILL")); // on a red too: one left running held node to the file's own limit
  const code = new Promise((r) => p.on("exit", r));
  const lines = [];
  let buf = "";
  // both answers, or the proxy gone: two processes start before the first, and on a busy box no two seconds were enough
  const answered = new Promise((r) => {
    p.stdout.on("data", (b) => {
      buf += b;
      for (let i; (i = buf.indexOf("\n")) >= 0; buf = buf.slice(i + 1)) lines.push(JSON.parse(buf.slice(0, i)));
      if (lines.length >= 2) r();
    });
  });
  p.stdin.write(`${JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" })}\n${call(2, "browser_click", { target: "Next" })}\n`);
  await Promise.race([answered, code]);
  assert.deepEqual(lines.find((m) => m.id === 1).result.tools.map((t) => t.name), ["browser_click", DRIVE, HAND, POINT]);
  assert.equal(textOf(lines.find((m) => m.id === 2)), "clicked Next");
  p.stdin.end();
  assert.equal(await code, 0);
});

test("hand-proxy.mjs with no server named says how it is run", async () => {
  const { spawnSync } = await import("node:child_process");
  const r = spawnSync(process.execPath, [new URL("../hand-proxy.mjs", import.meta.url).pathname, "--private", "/nonexistent"], { encoding: "utf8" });
  assert.equal(r.status, 2);
  assert.match(r.stderr, /usage: node plugins\/web\/hand-proxy.mjs/);
});

test("a fault inside the hand is its answer's refusal, and the proxy and the room's browser go on", async () => {
  const { p, got } = wired({ startHand: async (_page, o) => ({ ended() { throw new Error("a fault in the view"); }, end: (w) => o.onEnd(w), close: async () => {} }) });
  await p.client(call(1, HAND));
  assert.match(textOf(got.toClient[0]), /browser_hand: a fault in the view/);
  assert.equal(got.toClient[0].result.isError, true);
  await p.client(call(2, HAND, { action: "take" }));
  assert.match(textOf(got.toClient[1]), /the tab is back/);
  await p.client(call(3, "browser_click", { target: "Next" }));
  assert.ok(got.lines.some((m) => m.id === 3));
});

const linkOf = (got, id) => textOf(got.toClient.find((m) => m.id === id)).split("\n")[1];
const orderOf = (got, want) => got.order.findIndex((x) => (typeof want === "string" ? x === want : x?.id === want));
const snapshot = (p, id) => p.client(call(id, "browser_snapshot"));
const answerWith = (p, id, text) => p.server(JSON.stringify({ jsonrpc: "2.0", id, result: { content: [{ type: "text", text }] } }));

test("after the person's text and Done the emptying runs before the room's next call passes; a call meanwhile is refused", async () => {
  let holding = true;
  const { p, got } = wired({ hold: (c) => holding && c === CODE.empty?.() });
  await p.client(call(1, HAND));
  const link = linkOf(got, 1);
  assert.equal((await ask(link, "POST", "/hand/input", { text: "made-up words" })).status, 204);
  assert.equal((await ask(link, "POST", "/hand/done", {})).status, 204);
  await until(() => got.held.length === 1);
  await snapshot(p, 2);
  assert.match(textOf(got.toClient.find((m) => m.id === 2)), /^browser_snapshot waits: the tab is on the person's screen/);
  assert.ok(!got.lines.some((m) => m.id === 2));
  assert.equal(p.live(), true);
  holding = false;
  got.held[0].send();
  await until(() => !p.live());
  await snapshot(p, 3);
  assert.ok(orderOf(got, CODE.empty()) >= 0 && orderOf(got, CODE.empty()) < orderOf(got, 3));
  answerWith(p, 3, "the page");
  const after = got.toClient.find((m) => m.id === 3).result.content;
  assert.equal(after[0].text, "the tab is back from the person's screen: the person pressed Done; what the person typed and the page did not take was emptied: 1 field(s); read it with browser_snapshot to see whether the form went, never taken as sent before that");
  assert.equal(after[1].text, "the page");
});

test("a take empties what the person typed before its answer, and the room's next call passes after", async () => {
  const { p, got } = wired({ count: 2 });
  await p.client(call(1, HAND));
  const link = linkOf(got, 1);
  assert.equal((await ask(link, "POST", "/hand/input", { text: "made-up words" })).status, 204);
  assert.equal((await ask(link, "POST", "/hand/input", { key: "Tab" })).status, 204);
  await p.client(call(2, HAND, { action: "take" }));
  assert.ok(orderOf(got, CODE.empty()) > orderOf(got, CODE.key("Tab")));
  assert.match(textOf(got.toClient.find((m) => m.id === 2)), /^the tab is back: the person's view of it ended; what the person typed and the page did not take was emptied: 2 field\(s\)\. /);
  await snapshot(p, 3);
  assert.ok(orderOf(got, CODE.empty()) < orderOf(got, 3));
});

test("at the end of the hand's time what the person typed is emptied before the room's next call passes", async () => {
  const { p, got } = wired({ settings: { browserHandMinutes: 0.01 } });
  await p.client(call(1, HAND));
  assert.equal((await ask(linkOf(got, 1), "POST", "/hand/input", { text: "made-up words" })).status, 204);
  await until(() => !p.live(), 3000);
  assert.ok(got.codes.includes(CODE.empty()));
  await snapshot(p, 2);
  assert.ok(orderOf(got, CODE.empty()) < orderOf(got, 2));
  answerWith(p, 2, "the page");
  assert.match(got.toClient.find((m) => m.id === 2).result.content[0].text, /^the tab is back from the person's screen: its 0\.01 minutes ran out; what the person typed and the page did not take was emptied: 1 field\(s\);/);
});

test("at the client's end what the person typed is emptied before the proxy's end is over", async () => {
  const { p, got } = wired();
  await p.client(call(1, HAND));
  assert.equal((await ask(linkOf(got, 1), "POST", "/hand/input", { text: "made-up words" })).status, 204);
  await p.end("the room's session ended");
  assert.ok(got.codes.includes(CODE.empty()));
  assert.ok(!got.codes.includes(CODE.blank()));
  assert.equal(p.live(), false);
});

test("an input of the view's that comes after the end began never reaches the server", async () => {
  let view;
  let holding = true;
  const { p, got } = wired({ page: (run) => (view = mcpPage(run)), hold: (c) => holding && c === CODE.empty?.() });
  await p.client(call(1, HAND));
  assert.equal((await ask(linkOf(got, 1), "POST", "/hand/done", {})).status, 204);
  await until(() => got.held.length === 1);
  await assert.rejects(view.keyboard.insertText("made-up late words"));
  holding = false;
  got.held[0].send();
  await until(() => !p.live());
  await assert.rejects(view.keyboard.press("Enter"));
  assert.ok(!got.codes.some((c) => c.includes("made-up late words") || c.includes('press("Enter")')));
});

test("an emptying that answers an error or never answers: the tab is sent to about:blank, and the note says so", async () => {
  for (const how of ["error", "no answer"]) {
    const { p, got } = wired({ callMs: 150, fail: (c) => how === "error" && c === CODE.empty?.(), hold: (c) => how === "no answer" && c === CODE.empty?.() });
    await p.client(call(1, HAND));
    assert.equal((await ask(linkOf(got, 1), "POST", "/hand/input", { text: "made-up words" })).status, 204);
    assert.equal((await ask(linkOf(got, 1), "POST", "/hand/done", {})).status, 204);
    await until(() => !p.live());
    assert.ok(orderOf(got, CODE.empty()) < orderOf(got, CODE.blank()), how);
    await snapshot(p, 2);
    assert.ok(orderOf(got, CODE.blank()) < orderOf(got, 2), how);
    answerWith(p, 2, "the page");
    assert.match(got.toClient.find((m) => m.id === 2).result.content[0].text, /the person pressed Done; what the person typed and the page did not take could not be emptied, so the page was blanked \(the tab sent to about:blank\); read it/, how);
  }
});

test("when neither the emptying nor the blank runs and the server still does, the tab stays shut until a take runs the end again", async () => {
  let broken = true;
  const { p, got } = wired({ fail: (c) => broken && (c === CODE.empty?.() || c === CODE.blank?.()) });
  await p.client(call(1, HAND));
  assert.equal((await ask(linkOf(got, 1), "POST", "/hand/input", { text: "made-up words" })).status, 204);
  assert.equal((await ask(linkOf(got, 1), "POST", "/hand/done", {})).status, 204);
  await until(() => got.codes.includes(CODE.blank?.()));
  await new Promise((r) => setTimeout(r, 20));
  await snapshot(p, 2);
  const shut = got.toClient.find((m) => m.id === 2);
  assert.equal(shut.result.isError, true);
  assert.match(textOf(shut), /^browser_snapshot waits: the person's view of the tab ended, but what they typed and the page did not take could not be emptied, and the tab could not be sent to about:blank/);
  assert.ok(!got.lines.some((m) => m.id === 2));
  await p.client(call(3, HAND, { action: "take" }));
  assert.equal(got.codes.filter((c) => c === CODE.empty()).length, 2);
  assert.equal(got.toClient.find((m) => m.id === 3).result.isError, true);
  await snapshot(p, 4);
  assert.ok(!got.lines.some((m) => m.id === 4));
  await p.client(call(7, HAND));
  assert.match(textOf(got.toClient.find((m) => m.id === 7)), /^browser_hand: the person's view of the tab ended, but what they typed/);
  broken = false;
  await p.client(call(5, HAND, { action: "take" }));
  assert.match(textOf(got.toClient.find((m) => m.id === 5)), /^the tab is back: the person's view of it ended; what the person typed and the page did not take was emptied: 1 field\(s\)/);
  await snapshot(p, 6);
  assert.ok(got.lines.some((m) => m.id === 6));
});

// The end's sweep (need 190's follow-up), as the proxy reads it: one call, the marks' emptying and then the sweep; its
// answer counts alone; a sweep refused is the blank; a frame not reached said by its count.
const BACK = "read it with browser_snapshot to see whether the form went, never taken as sent before that";
const BLANKED_WORDS = "what the person typed and the page did not take could not be emptied, so the page was blanked (the tab sent to about:blank)";
async function handDone(p, got) {
  await p.client(call(1, HAND));
  const link = linkOf(got, 1);
  assert.equal((await ask(link, "POST", "/hand/input", { text: "made-up words" })).status, 204);
  const before = got.codes.length;
  assert.equal((await ask(link, "POST", "/hand/done", {})).status, 204);
  await until(() => !p.live());
  return got.codes.slice(before);
}
const noteOf = async (p, got, id) => {
  await snapshot(p, id);
  answerWith(p, id, "the page");
  return got.toClient.find((m) => m.id === id).result.content[0].text;
};

test("the end's one call empties the marked fields and then sweeps every password field, and the note counts both", async () => {
  const { p, got } = wired({ count: 1, swept: 2 });
  const sent = await handDone(p, got);
  assert.deepEqual(sent, [CODE.empty()]);
  const e = sent[0];
  const at = (part) => e.indexOf(part);
  for (const part of ["page.context().newCDPSession(f === main ? page : f)", "does not have a separate CDP session", 'c.send("DOM.getDocument", { depth: -1, pierce: true })', "x.contentDocument", "x.shadowRoots", 'y.shadowRootType !== "user-agent"', 'c.send("Page.createIsolatedWorld"', 'c.send("DOM.resolveNode", { backendNodeId: id, executionContextId: worlds.get(fr) })', 'c.send("Runtime.callFunctionOn"', "if (r.exceptionDetails) throw", "c.detach()", 'main.url() === "about:blank"']) {
    assert.ok(at(part) > 0, part);
  }
  assert.ok(at('window[Symbol.for("yerk.typed")]') < at("DOM.getDocument"), "the marks first, then the sweep");
  assert.ok(at("s?.clear(); return k;") < at("newCDPSession"), "the marks' emptying done before any session");
  assert.ok(at("finally { for (const c of all) await c.detach()") > at("Runtime.callFunctionOn"), "every session detached at the end, whatever came");
  assert.ok(e.endsWith('return m + ":" + n + ":" + w + ":" + u + ":" + b + ":" + m; }'), "counts and the flag alone between the marks");
  assert.equal(await noteOf(p, got, 2), `the tab is back from the person's screen: the person pressed Done; what the person typed and the page did not take was emptied: 3 field(s); ${BACK}`);
});

test("the sweep finds a field by its local name whatever its case, and passes a node named input that is no HTML input by", () => {
  const e = CODE.empty();
  assert.ok(e.includes('String(x.localName || x.nodeName || "").toLowerCase() === "input"'), "the protocol's localName, else its nodeName, lower-cased");
  assert.ok(!e.includes('x.nodeName === "INPUT"'), "never the name compared exactly");
  assert.ok(e.includes("function () { if (!(this instanceof HTMLInputElement)) return false;"), "the emptying answers false for it, never a throw");
});

test("the typed mark is kept on the field itself, so a copy of it carries the mark; the marks' emptying and the sweep take it off", () => {
  for (const code of [CODE.text("x"), CODE.key("Tab")]) {
    const at = (part) => code.indexOf(part);
    // at the first mark only, the field's own autocomplete ("" when none, or a contenteditable); a copy carrying it is
    // marked with its value as its own autocomplete, never the mark's off
    assert.ok(at('if (!s.has(e)) { const k = e.getAttribute("data-ac-kept"); if (k === null) { s.set(e, e.getAttribute("autocomplete")); e.setAttribute("data-ac-kept", field ? (e.getAttribute("autocomplete") ?? "") : ""); } else s.set(e, k === "" ? null : k); }') > 0, code);
    assert.ok(at('e.setAttribute("data-ac-kept"') < at('e.setAttribute("autocomplete", "off")'), code);
  }
  const e = CODE.empty();
  // a marked field out of the document emptied too, before the check that skips its events and its putting back
  assert.ok(e.includes('.set.call(e, ""); else e.textContent = ""; if (!e.isConnected) continue;'));
  assert.ok(e.includes('e.setAttribute("autocomplete", a); e.removeAttribute("data-ac-kept"); k++;'));
  // the sweep takes every element carrying it, whatever its name or kind, and its own function takes it off
  assert.ok(e.includes('(kept || String(x.localName || x.nodeName || "").toLowerCase() === "input") && hit(x.attributes)'));
  assert.ok(e.includes('if (a.has("data-ac-kept")) return true;'));
  assert.ok(e.includes("functionDeclaration: kept ? "));
  for (const part of ["instanceof HTMLTextAreaElement ? HTMLTextAreaElement", 'this.textContent = \\"\\"', 'this.removeAttribute(\\"data-ac-kept\\"); return had;']) assert.ok(e.includes(part), part);
  assert.ok(e.indexOf('e.removeAttribute("data-ac-kept")') < e.indexOf("DOM.getDocument"), "the marks first, then the sweep");
});

test("a frame the browser could not reach is said by its count in the note, and no other word of the page", async () => {
  const { p, got } = wired({ count: 1, unreached: 1 });
  assert.deepEqual(await handDone(p, got), [CODE.empty()]);
  assert.equal(await noteOf(p, got, 2), `the tab is back from the person's screen: the person pressed Done; what the person typed and the page did not take was emptied: 1 field(s); 1 frame(s) the browser could not reach were not swept; ${BACK}`);
  // a take says it as well, and with nothing emptied the count of what was not reached is still said
  const t = wired({ count: 0, unreached: 2 });
  await t.p.client(call(1, HAND));
  await t.p.client(call(2, HAND, { action: "take" }));
  assert.equal(textOf(t.got.toClient.find((m) => m.id === 2)), "the tab is back: the person's view of it ended; what the person typed and the page did not take was emptied: 0 field(s); 2 frame(s) the browser could not reach were not swept. Read it with browser_snapshot to see whether the form went, never taken as sent before that");
});

test("a sweep the browser refuses fails the end's call as a whole: the blank follows, and the note says the page was blanked", async () => {
  const { p, got } = wired({ fail: (c) => c.includes("DOM.getDocument") });
  assert.deepEqual(await handDone(p, got), [CODE.empty(), CODE.blank()]);
  assert.equal(await noteOf(p, got, 2), `the tab is back from the person's screen: the person pressed Done; ${BLANKED_WORDS}; ${BACK}`);
});

test("after a tab that stayed shut, the take that finds it at about:blank with nothing to empty says the page was blanked", async () => {
  let broken = true;
  const { p, got } = wired({ count: 0, flag: (g) => (g.codes.includes(CODE.blank()) ? 1 : 0), fail: (c) => broken && (c === CODE.empty?.() || c === CODE.blank?.()) });
  await p.client(call(1, HAND));
  assert.equal((await ask(linkOf(got, 1), "POST", "/hand/input", { text: "made-up words" })).status, 204);
  assert.equal((await ask(linkOf(got, 1), "POST", "/hand/done", {})).status, 204);
  await until(() => got.codes.includes(CODE.blank?.()));
  await new Promise((r) => setTimeout(r, 20));
  assert.equal(p.live(), true); // shut: neither ran
  broken = false; // the blank that answered late went through: the tab is at about:blank
  await p.client(call(2, HAND, { action: "take" }));
  assert.equal(got.codes.filter((c) => c === CODE.empty()).length, 2);
  assert.equal(textOf(got.toClient.find((m) => m.id === 2)), `the tab is back: the person's view of it ended; ${BLANKED_WORDS}. Read it with browser_snapshot to see whether the form went, never taken as sent before that`);
  assert.equal(p.live(), false);
});

test("a hand on a page that was at about:blank before it, with no blank tried: its end says no blank", async () => {
  const { p, got } = wired({ count: 0, flag: () => 1 });
  assert.deepEqual(await handDone(p, got), [CODE.empty()]);
  assert.equal(await noteOf(p, got, 2), `the tab is back from the person's screen: the person pressed Done; ${BACK}`);
  const t = wired({ count: 0, flag: () => 1 });
  await t.p.client(call(1, HAND));
  await t.p.client(call(2, HAND, { action: "take" }));
  assert.equal(textOf(t.got.toClient.find((m) => m.id === 2)), "the tab is back: the person's view of it ended. Read it with browser_snapshot to see whether the form went, never taken as sent before that");
});

test("at the server's end with a hand live, or ending, the proxy ends at once: no emptying or blank is sent or waited for", async () => {
  for (const when of ["live", "ending"]) {
    let holding = false;
    const { p, got } = wired({ callMs: 60000, hold: () => holding });
    await p.client(call(1, HAND));
    assert.equal((await ask(linkOf(got, 1), "POST", "/hand/input", { text: "made-up words" })).status, 204);
    holding = true;
    if (when === "ending") {
      assert.equal((await ask(linkOf(got, 1), "POST", "/hand/done", {})).status, 204);
      await until(() => got.held.length === 1);
    }
    const sent = got.codes.length;
    const t0 = Date.now();
    await p.end("the browser's server ended", { serverGone: true });
    assert.ok(Date.now() - t0 < 1000, when);
    assert.equal(p.live(), false, when);
    assert.deepEqual(got.codes.slice(sent), [], when);
  }
});

test("a late answer to a call of the proxy's own, a frame among them, reaches no client", async () => {
  let holding = false;
  const { p, got } = wired({ callMs: 100, hold: (c) => holding && c.includes("page.screenshot") });
  await p.client(call(1, HAND));
  holding = true;
  assert.equal((await ask(linkOf(got, 1), "GET", "/hand/frame")).status, 503);
  assert.equal(got.held.length, 1);
  const before = got.toClient.length;
  got.held[0].send();
  assert.equal(got.toClient.length, before);
  assert.ok(!got.toClient.some((m) => String(m.id).startsWith("yerk-hand-")));
  await p.client(call(2, HAND, { action: "take" }));
});

test("no text the person typed reaches the room: not in any message the client side gets, nor in the proxy's stderr", async () => {
  const { spawn } = await import("node:child_process");
  const { mkdtempSync, writeFileSync } = await import("node:fs");
  const { tmpdir } = await import("node:os");
  const { join } = await import("node:path");
  // A stand-in server with a page of one field: the person's text goes into it, the room's reads show it as the real
  // server's snapshot does, the emptying clears it when it was marked (a sweep's answer has nothing more swept or out of
  // reach, and no blank), and the server's own answers echo the code it ran.
  const server = `const rl = require("node:readline").createInterface({ input: process.stdin });
const mark = ["YERK", "HAND"].join(""); let value = "", marked = false;
rl.on("line", (l) => { const m = JSON.parse(l); const out = (result) => process.stdout.write(JSON.stringify({ jsonrpc: "2.0", id: m.id, result }) + "\\n");
  if (m.method === "tools/list") return out({ tools: [{ name: "browser_snapshot" }, { name: "${DRIVE}" }] });
  if (m.method !== "tools/call") return;
  if (m.params.name !== "${DRIVE}") return out({ content: [{ type: "text", text: "### Page state\\n- textbox \\"Password\\": " + value }] });
  const code = m.params.arguments.code; let r = "ok";
  if (code.includes("page.screenshot")) r = "1280:720:" + Buffer.from("a frame").toString("base64");
  else if (code.includes("deleteContent")) { r = (marked ? "1" : "0") + (code.includes("DOM.getDocument") ? ":0:0:0" : ""); if (marked) value = ""; marked = false; }
  else { if (code.includes("yerk.typed")) marked = true; const t = /insertText\\(("(?:[^"\\\\]|\\\\.)*")\\)/.exec(code); if (t) value += JSON.parse(t[1]); }
  out({ content: [{ type: "text", text: "### Ran Playwright code\\n" + code + "\\n### Result\\n" + JSON.stringify(mark + ":" + r + ":" + mark) }] }); });`;
  const SENTINEL = "madeUpSecret-not-a-real-one-42";
  const priv = mkdtempSync(join(tmpdir(), "pwhand-"));
  writeFileSync(join(priv, "web.json"), JSON.stringify({ fetch: { browserHandListen: "127.0.0.1" } }));
  const p = spawn(process.execPath, [new URL("../hand-proxy.mjs", import.meta.url).pathname, "--private", priv, "--", process.execPath, "-e", server], { stdio: ["pipe", "pipe", "pipe"] });
  let out = "";
  let err = "";
  p.stdout.on("data", (b) => (out += b));
  p.stderr.on("data", (b) => (err += b));
  const reply = async (id) => {
    await until(() => out.split("\n").some((l) => l && JSON.parse(l).id === id), 5000);
    return out.split("\n").filter(Boolean).map((l) => JSON.parse(l)).find((m) => m.id === id);
  };
  const send = (line) => p.stdin.write(`${line}\n`);
  try {
    send(JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" }));
    await reply(1);
    send(call(2, HAND));
    const link = textOf(await reply(2)).split("\n")[1];
    assert.match(link, /^http:\/\/127\.0\.0\.1:\d+\/hand#key=/);
    assert.equal((await ask(link, "POST", "/hand/input", { text: SENTINEL })).status, 204);
    assert.equal((await ask(link, "POST", "/hand/input", { key: "Tab" })).status, 204);
    assert.equal((await ask(link, "GET", "/hand/frame")).status, 200);
    send(call(3, "browser_snapshot"));
    await reply(3);
    assert.equal((await ask(link, "POST", "/hand/done", {})).status, 204);
    let id = 10;
    for (let r; ; ) {
      send(call(++id, "browser_snapshot"));
      r = await reply(id);
      if (!r.result.isError) break;
    }
    assert.match(textOf(await reply(id)), /the person pressed Done; what the person typed and the page did not take was emptied: 1 field\(s\)/);
    send(call(50, HAND));
    const again = textOf(await reply(50)).split("\n")[1];
    assert.equal((await ask(again, "POST", "/hand/input", { text: SENTINEL })).status, 204);
    send(call(51, HAND, { action: "take" }));
    assert.match(textOf(await reply(51)), /^the tab is back/);
    send(call(52, "browser_snapshot"));
    await reply(52);
  } finally {
    const code = new Promise((r) => p.on("exit", r));
    p.stdin.end();
    assert.equal(await code, 0);
  }
  assert.ok(out.length > 0);
  assert.ok(!out.includes(SENTINEL), "the typed text is in a message the client side got");
  assert.ok(!err.includes(SENTINEL), "the typed text is in the proxy's stderr");
});

test("the words are true: none says the room reads while the tab is handed, and each says what the person typed is emptied", async () => {
  const { p, got } = wired({ count: 0 });
  await p.client(call(1, HAND));
  const handed = textOf(got.toClient.find((m) => m.id === 1));
  for (const t of [HAND_TOOL.description, handed]) {
    assert.ok(!/but for its reads|only reads/.test(t), t);
    assert.match(t, /every other tool waits, its reads too/);
    assert.match(t, /typed and the page did not take is emptied when the tab comes back, so (the person presses|they press) the form's own send before Done/);
  }
  await p.client(call(2, HAND, { action: "take" }));
  const take = textOf(got.toClient.find((m) => m.id === 2));
  assert.equal(take, "the tab is back: the person's view of it ended. Read it with browser_snapshot to see whether the form went, never taken as sent before that");
});

// The owner's standing order: a robot check is the room's to try, never handed to a person; the hand stays for a step only
// the person can do. So neither the hand tool's description nor its answer names a robot check.
test("the hand tool's description names no robot check: the hand is for a step on a form only the person can do", async () => {
  assert.equal(HAND_TOOL.description, "Hands this browser's current tab to the person's own screen for a step on a form only that person can do, such as a code sent to their phone or a payment they confirm: a live view of the tab at a link you give the person in this room, which passes their own taps, typing, a few named keys and scrolling to it, so they do that step and press the send themselves. action hand (the default) starts it, take ends it; one tab at a time, 15 minutes at most, and it ends on the person's Done too. Until the tab is back this browser's every other tool waits, its reads too. What the person typed and the page did not take is emptied when the tab comes back, so the person presses the form's own send before Done; after, browser_snapshot says whether the form went, never taken as sent before that. A hand's end empties every password field on the page, the room's own included, so a room that filled one fills it again after it reads the page. Never from a worker.");
  const { p, got } = wired({ count: 0 });
  await p.client(call(1, HAND));
  const handed = textOf(got.toClient.find((m) => m.id === 1));
  assert.match(handed, /\nIt shows the tab live and passes their own taps, typing and scrolling to it, so they do the step only they can do and press its send themselves; Done there hands it back\. What they typed and the page did not take is emptied when the tab comes back, so they press the form's own send before Done\. Until then this browser's every other tool waits, its reads too \(browser_hand with action take ends it now\); browser_snapshot after says whether it went, never taken as sent before that\.(\n|$)/);
  for (const t of [HAND_TOOL.description, handed]) assert.doesNotMatch(t, /robot check|captcha|picture puzzle|solves a check|pass the check|passes the check|pass its/i, t);
});

test("hand-proxy.mjs at the server's end with a hand live exits at once: no emptying or blank is waited for", async () => {
  const { spawn } = await import("node:child_process");
  const { mkdtempSync, writeFileSync } = await import("node:fs");
  const { tmpdir } = await import("node:os");
  const { join } = await import("node:path");
  // a stand-in server that ends a moment after the person's first text, as a browser that crashed
  const server = `const rl = require("node:readline").createInterface({ input: process.stdin });
const mark = ["YERK", "HAND"].join("");
rl.on("line", (l) => { const m = JSON.parse(l); const out = (result) => process.stdout.write(JSON.stringify({ jsonrpc: "2.0", id: m.id, result }) + "\\n");
  if (m.method === "tools/list") return out({ tools: [{ name: "${DRIVE}" }] });
  const code = m.params.arguments.code;
  if (code.includes("insertText")) setTimeout(() => process.exit(0), 50);
  out({ content: [{ type: "text", text: JSON.stringify(mark + ":" + (code.includes("page.screenshot") ? "1280:720:" + Buffer.from("a frame").toString("base64") : "ok") + ":" + mark) }] }); });`;
  const priv = mkdtempSync(join(tmpdir(), "pwhand-"));
  writeFileSync(join(priv, "web.json"), JSON.stringify({ fetch: { browserHandListen: "127.0.0.1" } }));
  const p = spawn(process.execPath, [new URL("../hand-proxy.mjs", import.meta.url).pathname, "--private", priv, "--", process.execPath, "-e", server], { stdio: ["pipe", "pipe", "pipe"] });
  let out = "";
  p.stdout.on("data", (b) => (out += b));
  const exited = new Promise((r) => p.on("exit", (code) => r({ code, at: Date.now() })));
  try {
    p.stdin.write(`${call(1, HAND)}\n`);
    await until(() => out.includes('"id":1'), 5000);
    const link = textOf(JSON.parse(out.split("\n").find((l) => l.includes('"id":1')))).split("\n")[1];
    const t0 = Date.now();
    assert.equal((await ask(link, "POST", "/hand/input", { text: "made-up words" })).status, 204);
    const { code, at } = await Promise.race([exited, new Promise((r) => setTimeout(() => r({ code: "still running", at: Date.now() }), 5000))]);
    assert.equal(code, 0);
    assert.ok(at - t0 < 3000, `${at - t0} ms`);
  } finally {
    p.kill();
  }
});

// The tick: a robot check's box on the page a reply of the room's call comes from is clicked once by this proxy itself, one
// tap at its centre through its own calls, and the reply goes on with the line first. The four lines, pinned whole.
const PASSED = "Yerk ticked the robot check's box on this page once, one real click, and it passed: the page's answer field holds a value. Press the form's send again.";
const ROUND = "Yerk ticked the robot check's box on this page once, one real click, and a picture round showed. Try it yourself on this tab: look at the pictures with a screenshot, click the squares it asks for, press Verify. If it still stands after a real try, say you missed it and what you tried, a miss and never a choice; never hand it to a person, the owner included.";
const NEITHER = "Yerk ticked the robot check's box on this page once, one real click, and in 8 seconds it neither passed nor showed a picture round. Read the page again; if the check still stands, say it as a miss with what you saw. Never hand it to a person, the owner included.";
const MISSED = (why) => `Yerk found a robot check's box on this page and could not click it: ${why}. Say it as a miss with that reason; never hand it to a person, the owner included.`;
// The look's answer as CODE.look gives it: the load's key, the box's centre ("-" for none), passed, a picture round, and
// whether a box shown and not ticked lies outside the window.
const LOOK = (key, box = null, passed = 0, round = 0, away = 0) => [key, ...(box ?? ["-", "-"]), passed, round, away].join(":");
const isLook = (c) => c === CODE.look?.();
const isScrolling = (c) => c === CODE.look?.(true) && !isLook(c); // the look that scrolls a box outside the window into it
const isTap = (c) => c.includes("page.mouse.click(");
const kinds = (got) => got.codes.map((c) => (isLook(c) ? "look" : isScrolling(c) ? "scrolling look" : c));
const FAST = { wait: 40, every: 5 }; // the look after the tap in 40 ms, every 5 ms (8 s and 250 ms in a room)
const PAGE = "### Page state\n- Page URL: https://jobs.example.org/apply";
const BOX = [152, 241.5];
const tickedOn = async (p, got, id, name = "browser_navigate") => {
  await p.client(call(id, name, { url: "https://jobs.example.org/apply" }));
  answerWith(p, id, PAGE);
  await until(() => got.toClient.some((m) => m.id === id));
  return got.toClient.find((m) => m.id === id);
};

test("T2 the tick: a reply to browser_navigate on a page with a box: the look and one tap reach the server as the proxy's own calls, never the client, and the reply comes with the passed line first", async () => {
  const { p, got } = wired({ tick: true, ticks: FAST, look: (g) => (g.codes.some(isTap) ? LOOK("load-1", null, 1) : LOOK("load-1", BOX)) });
  const reply = await tickedOn(p, got, 1);
  assert.deepEqual(reply, { jsonrpc: "2.0", id: 1, result: { content: [{ type: "text", text: PASSED }, { type: "text", text: PAGE }] } });
  assert.deepEqual(kinds(got), ["look", CODE.tap(152, 241.5), "look"]);
  assert.match(CODE.tap(152, 241.5), /await page\.mouse\.click\(152, 241\.5\);/);
  assert.deepEqual(got.lines.map((m) => [m.id, m.params?.name]), [[1, "browser_navigate"]]); // the room's call alone went as the room's
  assert.equal(got.toClient.length, 1); // none of the proxy's own answers reached the client
});

test("T3 the tick: a picture round after the tap is the picture-round line first", async () => {
  const { p, got } = wired({ tick: true, ticks: FAST, look: (g) => LOOK("load-1", BOX, 0, g.codes.some(isTap) ? 1 : 0) });
  const reply = await tickedOn(p, got, 1, "browser_click");
  assert.deepEqual(reply.result.content, [{ type: "text", text: ROUND }, { type: "text", text: PAGE }]);
  assert.deepEqual(kinds(got), ["look", CODE.tap(152, 241.5), "look"]);
});

test("T4 the tick: neither passed nor a picture round in the look's time is the neither line first, the look made again and the tap once", async () => {
  const { p, got } = wired({ tick: true, ticks: FAST, look: () => LOOK("load-1", BOX) });
  const reply = await tickedOn(p, got, 1);
  assert.deepEqual(reply.result.content, [{ type: "text", text: NEITHER }, { type: "text", text: PAGE }]);
  assert.equal(got.codes.filter(isTap).length, 1);
  assert.ok(got.codes.filter(isLook).length >= 3, kinds(got).join(" "));
  assert.deepEqual(kinds(got).slice(0, 2), ["look", CODE.tap(152, 241.5)]);
});

test("T5 the tick: a refused tap is the could-not line with its reason; a server that never answers holds the reply no longer than the tick's time", async () => {
  assert.equal(browserLib.TICK_MS, 15000);
  assert.equal(browserLib.TICK_WAIT_MS, 8000);
  assert.equal(browserLib.TICK_EVERY_MS, 250);
  const refused = wired({ tick: true, ticks: FAST, look: () => LOOK("load-1", BOX), fail: isTap });
  const reply = await tickedOn(refused.p, refused.got, 1);
  assert.deepEqual(reply.result.content, [{ type: "text", text: MISSED("Error: the page threw") }, { type: "text", text: PAGE }]);
  assert.deepEqual(kinds(refused.got), ["look", CODE.tap(152, 241.5)]);
  // the tap never answered: the could-not line once the tick's time is up (300 ms here, 15 s in a room)
  const silent = wired({ tick: true, ticks: { ...FAST, ms: 300 }, look: () => LOOK("load-1", BOX), hold: isTap });
  const t0 = Date.now();
  const late = await tickedOn(silent.p, silent.got, 1);
  assert.ok(Date.now() - t0 < 1500, `held ${Date.now() - t0} ms`);
  assert.deepEqual(late.result.content, [{ type: "text", text: MISSED("the browser did not answer in 0.3 s") }, { type: "text", text: PAGE }]);
  assert.equal(silent.got.held.length, 1);
  // the look itself never answered: no box is known, and the reply goes on as it came once the time is up
  const mute = wired({ tick: true, ticks: { ...FAST, ms: 300 }, hold: isLook });
  const t1 = Date.now();
  const plain = await tickedOn(mute.p, mute.got, 1);
  assert.ok(Date.now() - t1 < 1500, `held ${Date.now() - t1} ms`);
  assert.deepEqual(plain.result.content, [{ type: "text", text: PAGE }]);
  assert.deepEqual(kinds(mute.got), ["look"]);
  // the proxy goes on: the next call passes
  await mute.p.client(call(2, "browser_snapshot"));
  assert.ok(mute.got.lines.some((m) => m.id === 2));
});

test("T6 the tick: a second reply on the same load taps no more; a new load is tapped once", async () => {
  let key = "load-1";
  const { p, got } = wired({ tick: true, ticks: FAST, look: () => LOOK(key, BOX) });
  assert.equal((await tickedOn(p, got, 1)).result.content[0].text, NEITHER);
  const again = await tickedOn(p, got, 2, "browser_snapshot");
  assert.deepEqual(again.result.content, [{ type: "text", text: PAGE }]);
  assert.equal(got.codes.filter(isTap).length, 1);
  key = "load-2";
  assert.equal((await tickedOn(p, got, 3, "browser_click")).result.content[0].text, NEITHER);
  assert.equal(got.codes.filter(isTap).length, 2);
});

// The tick's scroll: a look that says a box shown and not ticked lies outside the window (away), on a load not tapped yet,
// is made again once as the scrolling look (CODE.look(true)), and its centre is tapped once. A load tapped already gets
// the plain look alone, so a room working on down a page is never pulled back to its box.
const AWAY = (key) => LOOK(key, null, 0, 0, 1);
const scrolledTo = (box) => (g) => (isScrolling(g.codes.at(-1)) ? LOOK("load-1", box) : AWAY("load-1"));

test("tick scroll T3: a look that says the box is away, on a load not tapped: the proxy's own scrolling look, then one tap at its centre, the passed line first", async () => {
  const { p, got } = wired({ tick: true, ticks: FAST, look: (g) => (g.codes.some(isTap) ? LOOK("load-1", null, 1) : scrolledTo(BOX)(g)) });
  const reply = await tickedOn(p, got, 1);
  assert.deepEqual(reply, { jsonrpc: "2.0", id: 1, result: { content: [{ type: "text", text: PASSED }, { type: "text", text: PAGE }] } });
  assert.deepEqual(kinds(got), ["look", "scrolling look", CODE.tap(152, 241.5), "look"]);
  assert.equal(got.toClient.length, 1);
  // the flag is a literal of the shape's own, and the answer's sixth field is read as strictly as the rest
  assert.ok(CODE.look().includes(", false); throw new Error(m + ") && CODE.look(true).includes(", true); throw new Error(m + "), CODE.look(true));
  assert.equal(CODE.look("true"), CODE.look());
  assert.deepEqual(looked(AWAY("k")), { key: "k", box: null, passed: false, round: false, away: true });
  assert.deepEqual(looked(LOOK("k", BOX)), { key: "k", box: { x: 152, y: 241.5 }, passed: false, round: false, away: false });
  for (const bad of ["k:-:-:0:0", "k:-:-:0:0:2", "k:-:-:0:0:", "k:-:-:0:0:1:0", "k:-:-:0:0:yes"]) assert.throws(() => looked(bad), /^Error: the look gave no answer$/);
});

test("tick scroll T4: the same on a load already tapped: no scrolling look, and the reply goes on as it came", async () => {
  const { p, got } = wired({ tick: true, ticks: FAST, look: scrolledTo(BOX) });
  assert.equal((await tickedOn(p, got, 1)).result.content[0].text, NEITHER);
  assert.deepEqual(kinds(got).slice(0, 3), ["look", "scrolling look", CODE.tap(152, 241.5)]);
  const before = got.codes.length;
  const again = await tickedOn(p, got, 2, "browser_snapshot");
  assert.deepEqual(again.result.content, [{ type: "text", text: PAGE }]);
  assert.deepEqual(kinds(got).slice(before), ["look"]);
  assert.equal(got.codes.filter(isScrolling).length, 1);
  assert.equal(got.codes.filter(isTap).length, 1);
});

test("T7 the tick: a page with no box: the reply goes on as main sends it, the very line, after one look", async () => {
  const { p, got } = wired({ tick: true, ticks: FAST, look: () => LOOK("load-1") });
  await p.client(call(1, "browser_navigate", { url: "https://jobs.example.org/apply" }));
  const line = '{"jsonrpc":"2.0","id":1,"result":{"content":[{"type":"text","text":"the page"}]}}';
  p.server(line);
  await until(() => got.raw.length > 0);
  assert.deepEqual(got.raw, [line]);
  assert.deepEqual(kinds(got), ["look"]);
});

test("T8 --no-hand: the tool list has no browser_hand, a browser_hand call is the server's own answer, and an error reply gets no look", async () => {
  const { p, got } = wired({ hand: false, tick: true, ticks: FAST, look: () => LOOK("load-1", BOX) });
  await p.client(JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" }));
  p.server(JSON.stringify({ jsonrpc: "2.0", id: 1, result: { tools: [{ name: "browser_click" }, { name: DRIVE }] } }));
  assert.deepEqual(got.toClient[0].result.tools.map((t) => t.name), ["browser_click", DRIVE]);
  await p.client(call(2, HAND, { action: "hand" }));
  assert.deepEqual(got.lines.map((m) => m.id), [1, 2]); // it went to the server as any call
  const unknown = { content: [{ type: "text", text: `### Error\nTool "${HAND}" not found` }], isError: true };
  p.server(JSON.stringify({ jsonrpc: "2.0", id: 2, result: unknown }));
  await p.client(call(3, "browser_click", { target: "Send" }));
  const threw = { content: [{ type: "text", text: "### Error\nError: the element is not there" }], isError: true };
  p.server(JSON.stringify({ jsonrpc: "2.0", id: 3, result: threw }));
  await p.client(call(4, "browser_click", { target: "Send" }));
  p.server(JSON.stringify({ jsonrpc: "2.0", id: 4, error: { code: -32603, message: "the server failed" } }));
  assert.deepEqual(got.toClient.slice(1), [{ jsonrpc: "2.0", id: 2, result: unknown }, { jsonrpc: "2.0", id: 3, result: threw }, { jsonrpc: "2.0", id: 4, error: { code: -32603, message: "the server failed" } }]);
  assert.deepEqual(got.codes, []); // no look, no hand drawn
  assert.equal(p.live(), false);
});

test("T8 hand-proxy.mjs --no-hand: its server's tools with browser_mouse and no browser_hand, and a call's reply on a page with a box comes with the passed line first", async () => {
  const { spawn } = await import("node:child_process");
  const { mkdtempSync } = await import("node:fs");
  const { tmpdir } = await import("node:os");
  const { join } = await import("node:path");
  const server = `const rl = require("node:readline").createInterface({ input: process.stdin });
const M = ["YERK", "HAND"].join(""); let tapped = false;
rl.on("line", (l) => { const m = JSON.parse(l); const out = (result) => process.stdout.write(JSON.stringify({ jsonrpc: "2.0", id: m.id, result }) + "\\n");
  if (m.method === "tools/list") return out({ tools: [{ name: "browser_click" }, { name: "${DRIVE}" }] });
  if (m.params.name !== "${DRIVE}") return out({ content: [{ type: "text", text: "clicked " + m.params.arguments.target }] });
  const tap = m.params.arguments.code.includes("page.mouse.click(");
  const said = tap ? "ok" : tapped ? "load-1:-:-:1:0:0" : "load-1:20:30:0:0:0";
  tapped ||= tap;
  out({ content: [{ type: "text", text: "### Result\\n" + JSON.stringify(M + ":" + said + ":" + M) }] }); });`;
  const priv = mkdtempSync(join(tmpdir(), "pwhand-"));
  const p = spawn(process.execPath, [new URL("../hand-proxy.mjs", import.meta.url).pathname, "--private", priv, "--no-hand", "--", process.execPath, "-e", server], { stdio: ["pipe", "pipe", "pipe"] });
  const lines = [];
  let buf = "";
  p.stdout.on("data", (b) => {
    buf += b;
    for (let i; (i = buf.indexOf("\n")) >= 0; buf = buf.slice(i + 1)) lines.push(JSON.parse(buf.slice(0, i)));
  });
  p.stdin.write(`${JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" })}\n${call(2, "browser_click", { target: "Next" })}\n`);
  await until(() => lines.length >= 2, 5000).catch(() => {});
  const code = new Promise((r) => p.on("exit", r));
  p.stdin.end();
  assert.deepEqual(lines.find((m) => m.id === 1)?.result.tools.map((t) => t.name), ["browser_click", DRIVE, POINT]);
  assert.deepEqual(lines.find((m) => m.id === 2)?.result.content, [{ type: "text", text: PASSED }, { type: "text", text: "clicked Next" }]);
  assert.equal(await code, 0);
});

// The mouse (browser_mouse): a made-up drawing board, a picture with no element in it to name. A PNG's first bytes and a
// JPEG's, each of a size the test names, stand in for the server's pictures; the stand-in answers the mouse's code as a
// window 800 by 600 that did what it was asked unless the test says otherwise.
const png = (w, h) => {
  const b = Buffer.alloc(33);
  Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13]).copy(b);
  b.write("IHDR", 12, "latin1");
  b.writeUInt32BE(w, 16);
  b.writeUInt32BE(h, 20);
  return b.toString("base64");
};
const jpeg = (w, h) => Buffer.concat([Buffer.from([0xff, 0xd8, 0xff, 0xe0, 0, 4, 1, 2, 0xff, 0xdb, 0, 5, 1, 2, 3, 0xff, 0xc0, 0, 11, 8, h >> 8, h & 255, w >> 8, w & 255, 3]), Buffer.alloc(8)]).toString("base64");
const shotOf = (data, mimeType = "image/png") => ({ content: [{ type: "text", text: "### Result\nTook the viewport screenshot" }, { type: "image", data, mimeType }] });
// a picture that came as a file: the answer is words and no picture, the file's link in them; and what the proxy's
// measure of such a picture gets back, a PNG's first 24 bytes with the size the test names
const FILED = { content: [{ type: "text", text: "### Result\n- [Screenshot of viewport](shots/page-1.png)\n### Ran Playwright code\nawait page.screenshot({ path: 'shots/page-1.png', scale: 'css', type: 'png' });" }] };
const head = (w, h) => Buffer.from(png(w, h), "base64").subarray(0, 24).toString("base64");
const isSize = (code) => code.includes("b.subarray(0, 24)");
async function filed(p, id, args = {}, result = FILED) {
  await p.client(call(id, SHOT, args));
  p.server(JSON.stringify({ jsonrpc: "2.0", id, result }));
}
// what CODE.point's code answers on a window `vw` by `vh`, worked out from the numbers in the code itself
const window_ = (vw, vh) => (code) => {
  const n = (re) => re.exec(code).slice(1).map(Number);
  const [pw, ph] = n(/const pw = (-?[0-9.]+), ph = (-?[0-9.]+);/);
  const [x, y, tx, ty] = n(/const a = at\((-?[0-9.e+]+), (-?[0-9.e+]+)\), b = at\((-?[0-9.e+]+), (-?[0-9.e+]+)\);/);
  if (pw && Math.abs(vw * ph - vh * pw) > 0.02 * vh * pw) return `moved:${vw}:${vh}`;
  const at = (px, py) => (pw ? [Math.round((px * vw) / pw), Math.round((py * vh) / ph)] : [Math.round(px), Math.round(py)]);
  const pts = [at(x, y), at(tx, ty)];
  if (pts.some((q) => q[0] < 0 || q[1] < 0 || q[0] > vw || q[1] > vh)) return `off:${vw}:${vh}`;
  return `ok:${vw}:${vh}:${pts.flat().join(":")}`;
};
// a room's picture of the window: the call, then the server's answer with a picture of the size given
async function pictured(p, id, data, args = {}, mimeType) {
  await p.client(call(id, SHOT, args));
  p.server(JSON.stringify({ jsonrpc: "2.0", id, result: shotOf(data, mimeType) }));
}

test("M1 the mouse: the tool list gains browser_mouse beside browser_hand, once, and without `point` the list is as it was", async () => {
  const { p, got } = wired({ points: true });
  await p.client(JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" }));
  p.server(JSON.stringify({ jsonrpc: "2.0", id: 1, result: { tools: [{ name: "browser_drag" }, { name: SHOT }] } }));
  assert.deepEqual(got.toClient[0].result.tools.map((t) => t.name), ["browser_drag", SHOT, HAND, POINT]);
  assert.deepEqual(got.toClient[0].result.tools[3], POINT_TOOL);
  await p.client(JSON.stringify({ jsonrpc: "2.0", id: 2, method: "tools/list" }));
  p.server(JSON.stringify({ jsonrpc: "2.0", id: 2, result: { tools: [{ name: POINT }, { name: HAND }] } }));
  assert.deepEqual(got.toClient[1].result.tools.map((t) => t.name), [POINT, HAND]); // a server that names them already: none twice
  const bare = wired({ hand: false, points: true });
  await bare.p.client(JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" }));
  bare.p.server(JSON.stringify({ jsonrpc: "2.0", id: 1, result: { tools: [{ name: "browser_drag" }] } }));
  assert.deepEqual(bare.got.toClient[0].result.tools.map((t) => t.name), ["browser_drag", POINT]);
  const off = wired({});
  await off.p.client(JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" }));
  off.p.server(JSON.stringify({ jsonrpc: "2.0", id: 1, result: { tools: [{ name: "browser_drag" }] } }));
  assert.deepEqual(off.got.toClient[0].result.tools.map((t) => t.name), ["browser_drag", HAND]);
  await off.p.client(call(2, POINT, { x: 1, y: 2, on: "page" }));
  assert.deepEqual(off.got.lines.map((m) => m.params?.name), [undefined, POINT]); // with `point` off the call is the server's own
  assert.deepEqual(off.got.codes, []);
});

test("M2 the mouse: a drag on a picture with no element to name is the proxy's own call, a point on the picture scaled to the page", async () => {
  const { p, got } = wired({ points: true, point: window_(800, 600) });
  await pictured(p, 1, png(1600, 1200)); // the picture came twice the window's size
  await p.client(call(2, POINT, { action: "drag", x: 300, y: 300, to_x: 700, to_y: 500 }));
  assert.deepEqual(got.lines.map((m) => m.params?.name), [SHOT]); // the server was asked for the picture alone, never for browser_mouse
  assert.equal(got.codes.length, 1);
  assert.equal(got.codes[0], CODE.point({ action: "drag", x: 300, y: 300, tx: 700, ty: 500, pw: 1600, ph: 1200 }));
  const code = got.codes[0];
  const at = (part) => code.indexOf(part);
  assert.ok(at("await page.mouse.move(a[0], a[1]);") > 0 && at('await page.mouse.down({ button: "left" });') > at("await page.mouse.move(a[0], a[1]);"), code);
  assert.ok(at(`await page.mouse.move(b[0], b[1], { steps: ${STEPS} });`) > at("page.mouse.down(") && at('await page.mouse.up({ button: "left" });') > at("{ steps: "), code);
  assert.deepEqual(got.toClient[1], { jsonrpc: "2.0", id: 2, result: { content: [{ type: "text", text: `pressed at 150, 150, went to 350, 250 in a straight line and let go there, in the page's own points (the window is 800 by 600 of them, the picture 1600 by 1200). ${SHOT} shows what it did` }] } });
});

test("M3 the mouse: click, move, down and up each say where they landed; a JPEG's size is read as a PNG's is; on page takes the page's own points", async () => {
  const { p, got } = wired({ points: true, point: window_(800, 600) });
  await pictured(p, 1, jpeg(400, 300), {}, "image/jpeg"); // the picture came half the window's size
  await p.client(call(2, POINT, { x: 100, y: 50 }));
  await p.client(call(3, POINT, { action: "click", x: 100, y: 50, button: "right", count: 2 }));
  await p.client(call(4, POINT, { action: "move", x: 10.4, y: 20 }));
  await p.client(call(5, POINT, { action: "down", x: 10, y: 20 }));
  await p.client(call(6, POINT, { action: "up", x: 399, y: 299, button: "middle" }));
  await p.client(call(7, POINT, { action: "click", x: 640, y: 480, on: "page" }));
  const tail = (scaled) => `, in the page's own points${scaled ? " (the window is 800 by 600 of them, the picture 400 by 300)" : ""}. ${SHOT} shows what it did`;
  assert.deepEqual(got.toClient.slice(1).map(textOf), [
    `clicked at 200, 100${tail(true)}`,
    `clicked twice with the right button at 200, 100${tail(true)}`,
    `the pointer is at 21, 40${tail(true)}`,
    `pressed at 20, 40 and holding: action up lets go${tail(true)}`,
    `went to 798, 598 and let go with the middle button there${tail(true)}`,
    `clicked at 640, 480${tail(false)}`,
  ]);
  assert.ok(got.toClient.slice(1).every((m) => !m.result.isError));
  assert.match(got.codes[1], /await page\.mouse\.click\(a\[0\], a\[1\], \{ button: "right", clickCount: 2 \}\);/);
  assert.match(got.codes[3], /await page\.mouse\.move\(a\[0\], a\[1\]\); await page\.mouse\.down\(\{ button: "left" \}\); return/);
  assert.ok(got.codes[4].includes(`await page.mouse.move(a[0], a[1], { steps: ${STEPS} }); await page.mouse.up({ button: "middle" });`));
  assert.match(got.codes[5], /const pw = 0, ph = 0;/);
  assert.deepEqual(pictureSize(png(1568, 882)), { w: 1568, h: 882 });
  assert.deepEqual(pictureSize(jpeg(1568, 882)), { w: 1568, h: 882 });
  for (const none of ["", "bm90IGEgcGljdHVyZQ==", undefined, Buffer.from([0xff, 0xd8, 0x00, 0x01, 0x02, 0x03]).toString("base64")]) assert.equal(pictureSize(none), null);
});

test("M4 the mouse: with no picture of the window yet nothing is pressed, and a fullPage picture or one element's is no picture of the window", async () => {
  const { p, got } = wired({ points: true, point: window_(800, 600) });
  const none = `${POINT}: nothing was pressed: no picture of the window has come through this browser's answers yet, so a point on one cannot be placed. Take ${SHOT} of the window (not fullPage, not one element) and read x and y off it, or give the page's own points with on page`;
  await p.client(call(1, POINT, { x: 5, y: 5 }));
  assert.deepEqual(got.toClient[0].result, { content: [{ type: "text", text: none }], isError: true });
  await pictured(p, 2, png(800, 4000), { fullPage: true });
  await pictured(p, 3, png(120, 40), { element: "the board", ref: "e7" });
  await pictured(p, 4, png(120, 40), { target: "e7" });
  await p.client(call(5, POINT, { x: 5, y: 5 }));
  assert.equal(textOf(got.toClient.at(-1)), none);
  assert.deepEqual(got.codes, []);
  await pictured(p, 6, png(800, 600));
  await p.client(call(7, POINT, { x: 5, y: 5 }));
  assert.match(textOf(got.toClient.at(-1)), /^clicked at 5, 5, /);
  // a newer picture of the window whose answer carries one with no size to read: the older picture's size is not kept for it
  await pictured(p, 8, "bm90IGEgcGljdHVyZQ==", {}, "image/webp");
  await p.client(call(9, POINT, { x: 5, y: 5 }));
  assert.equal(textOf(got.toClient.at(-1)), none);
  assert.deepEqual(got.codes.filter(isSize), []); // a picture in the answer is no file: nothing is measured for it
  // a picture that failed keeps the one before it
  await pictured(p, 10, png(800, 600));
  await p.client(call(11, SHOT, {}));
  p.server(JSON.stringify({ jsonrpc: "2.0", id: 11, result: { content: [{ type: "text", text: "### Error\nError: the page closed" }], isError: true } }));
  await p.client(call(12, POINT, { x: 5, y: 5 }));
  assert.match(textOf(got.toClient.at(-1)), /^clicked at 5, 5, /);
});

test("M5 the mouse: a window of another shape than the picture, and a point off it, are refused in words with nothing pressed", async () => {
  const { p, got } = wired({ points: true, point: window_(800, 600) });
  await pictured(p, 1, png(1600, 900)); // 16 by 9, and the window is 4 by 3 now
  await p.client(call(2, POINT, { x: 100, y: 100 }));
  assert.deepEqual(got.toClient.at(-1).result, { content: [{ type: "text", text: `${POINT}: nothing was pressed: the window is 800 by 600 points now and the newest picture of it is 1600 by 900, another shape, so a point on that picture is no point of the window. Take ${SHOT} again and read x and y off the new picture` }], isError: true });
  await pictured(p, 3, png(1600, 1200));
  await p.client(call(4, POINT, { action: "drag", x: 100, y: 100, to_x: 1700, to_y: 100 }));
  assert.deepEqual(got.toClient.at(-1).result, { content: [{ type: "text", text: `${POINT}: nothing was pressed: a point is off the picture, which is 1600 by 1200: x from 0 to 1600 and y from 0 to 1200` }], isError: true });
  await p.client(call(5, POINT, { x: -1, y: 10, on: "page" }));
  assert.deepEqual(got.toClient.at(-1).result, { content: [{ type: "text", text: `${POINT}: nothing was pressed: a point is off the window, which is 800 by 600 points: x from 0 to 800 and y from 0 to 600` }], isError: true });
  // the code itself presses nothing on either answer: each return comes before the action
  const code = got.codes.at(-1);
  assert.ok(code.indexOf('return m + ":moved"') < code.indexOf('return m + ":off"') && code.indexOf('return m + ":off"') < code.indexOf("await page.mouse."), code);
});

test("M6 the mouse: what is no action, no number or no known key never reaches the browser, and the code takes numbers alone", async () => {
  const { p, got } = wired({ points: true });
  await pictured(p, 1, png(800, 600));
  const bad = [{ x: 1 }, { y: 1 }, { x: "1", y: 2 }, { x: 1, y: 2, action: "press" }, { x: 1, y: 2, on: "screen" }, { x: 1, y: 2, button: "back" }, { x: 1, y: 2, count: 3 }, { x: 1, y: 2, to_x: 3, to_y: 4 },
    { action: "drag", x: 1, y: 2 }, { action: "drag", x: 1, y: 2, to_x: 3 }, { x: 1, y: 2, code: "page.close()" }, { x: 1e999, y: 2 }, { x: null, y: 2 }, {}];
  for (const [i, args] of bad.entries()) await p.client(call(10 + i, POINT, args));
  const use = `${POINT}: action is click, move, drag, down or up; x and y are numbers, and a drag takes to_x and to_y too, no other action does; on is picture or page; button is left, right or middle; count is 1 or 2; and nothing else`;
  assert.deepEqual(got.toClient.slice(1).map((m) => [textOf(m), m.result.isError]), bad.map(() => [use, true]));
  assert.deepEqual(got.codes, []);
  for (const no of [Infinity, NaN, "1); process.exit("]) {
    assert.throws(() => CODE.point({ action: "click", x: no, y: 1 }), /not a number/);
    assert.throws(() => CODE.point({ action: "drag", x: 1, y: 1, tx: 2, ty: no }), /not a number/);
    assert.throws(() => CODE.point({ action: "click", x: 1, y: 1, pw: no, ph: 1 }), /not a number/);
    assert.throws(() => CODE.point({ action: "click", x: 1, y: 1, count: no }), /not a number/);
  }
  assert.throws(() => CODE.point({ action: "page.close()", x: 1, y: 1 }), /not an action/);
  assert.throws(() => CODE.point({ action: "constructor", x: 1, y: 1 }), /not an action/);
  const a = "left", b = `" }); await page.close(); ({ x: "`;
  assert.equal(CODE.point({ action: "click", x: 1, y: 1, button: a }).replace(JSON.stringify(a), "@"), CODE.point({ action: "click", x: 1, y: 1, button: b }).replace(JSON.stringify(b), "@"));
  const code = CODE.point({ action: "click", x: 1, y: 2 });
  assert.ok(!code.includes(MARK));
  assert.match(code, /^async \(page\) => \{/);
});

test("M7 the mouse: a server that refuses the call, a page that threw and a browser that never answers are each the tool's refusal, and the proxy goes on", async () => {
  const none = wired({ points: true, drives: false });
  await none.p.client(call(1, POINT, { x: 1, y: 2, on: "page" }));
  assert.deepEqual(none.got.toClient[0].result, { content: [{ type: "text", text: `${POINT}: the browser did not do it: Tool "${DRIVE}" not found` }], isError: true });
  const threw = wired({ points: true, fail: () => true });
  await threw.p.client(call(1, POINT, { x: 1, y: 2, on: "page" }));
  assert.deepEqual(threw.got.toClient[0].result, { content: [{ type: "text", text: `${POINT}: the browser did not do it: Error: the page threw` }], isError: true });
  const mute = wired({ points: true, hold: () => true, callMs: 30 });
  await mute.p.client(call(1, POINT, { x: 1, y: 2, on: "page" }));
  assert.deepEqual(mute.got.toClient[0].result, { content: [{ type: "text", text: `${POINT}: the browser did not do it: the browser did not answer in 15 s` }], isError: true });
  mute.got.held[0].send(); // its late answer reaches no client
  await mute.p.client(call(2, "browser_click", { target: "Next" }));
  assert.equal(mute.got.toClient.length, 1);
  assert.deepEqual(mute.got.lines.map((m) => m.id), [2]);
  const odd = wired({ points: true, point: () => "ok:800:600:1" });
  await odd.p.client(call(1, POINT, { x: 1, y: 2, on: "page" }));
  assert.deepEqual(odd.got.toClient[0].result, { content: [{ type: "text", text: `${POINT}: the browser did not do it: the pointer gave no answer` }], isError: true });
});

test("M8 the mouse: while a hand holds the tab the pointer waits like any call, a hand does not start while the pointer is on its way, and the tool's words name no robot check", async () => {
  const fake = () => ({ link: "http://127.0.0.1:1/#key=k", until: Date.now() + 60000, ended: () => "", end() {}, close: async () => {} });
  const { p, got } = wired({ points: true, startHand: async () => fake(), point: window_(800, 600) });
  await p.client(call(1, HAND, { action: "hand" }));
  assert.equal(p.live(), true);
  await p.client(call(2, POINT, { x: 1, y: 2, on: "page" }));
  assert.equal(got.toClient[1].result.isError, true);
  assert.match(textOf(got.toClient[1]), new RegExp(`^${POINT} waits: the tab is on the person's screen`));
  assert.equal(got.codes.filter((c) => c.includes("const pw = ")).length, 0);
  const slow = wired({ points: true, startHand: async () => fake(), hold: (code) => code.includes("const pw = "), point: window_(800, 600) });
  const going = slow.p.client(call(1, POINT, { x: 1, y: 2, on: "page" }));
  await until(() => slow.got.held.length === 1);
  await slow.p.client(call(2, HAND, { action: "hand" }));
  assert.match(textOf(slow.got.toClient[0]), /^browser_hand: another call of this browser's has not answered yet/);
  assert.equal(slow.p.live(), false);
  slow.got.held[0].send();
  await going;
  assert.match(textOf(slow.got.toClient[1]), /^clicked at 1, 2, /);
  assert.doesNotMatch(POINT_TOOL.description, /robot|captcha|check|puzzle|human/i);
  assert.deepEqual(POINT_TOOL.inputSchema.required, ["x", "y"]);
  assert.equal(POINT_TOOL.inputSchema.additionalProperties, false);
});

test("M9 the mouse: a picture whose answer comes while a hand holds the tab never reached the room, so no point is placed on it", async () => {
  let t = 1_000_000;
  const fake = (o) => ({ link: "http://127.0.0.1:1/#key=k", until: Date.now() + 60000, ended: () => "", end: (w) => o.onEnd(w), close: async () => {} });
  const { p, got } = wired({ points: true, startHand: async (_page, o) => fake(o), now: () => t, point: window_(800, 600) });
  await pictured(p, 1, png(800, 600));
  await p.client(call(2, SHOT, {}));
  t += ASKED_MS + 1; // a call with no answer in this long no longer holds a hand back, and its answer may still come
  await p.client(call(3, HAND));
  assert.equal(p.live(), true);
  p.server(JSON.stringify({ jsonrpc: "2.0", id: 2, result: shotOf(png(1600, 1200)) }));
  assert.match(textOf(got.toClient.find((m) => m.id === 2)), new RegExp(`^${SHOT} waits: the tab is on the person's screen`));
  await p.client(call(4, HAND, { action: "take" }));
  await p.client(call(5, POINT, { x: 400, y: 300 }));
  // the point is placed on the picture the room did get, 800 by 600, never on the one it did not
  assert.equal(textOf(got.toClient.find((m) => m.id === 5)), `clicked at 400, 300, in the page's own points (the window is 800 by 600 of them, the picture 800 by 600). ${SHOT} shows what it did`);
});

test("M10 the mouse: a picture's answer with none to read, a content that is no list or a picture whose data is no text, goes on as the very line that came, and the proxy goes on", async () => {
  // what the reading of a picture's size can meet on an answer's way to the room; a throw there is no call's refusal: it ends the proxy
  const noText = { toString: null }; // no text can be made of it: String() of it throws
  const odd = ["a picture, in words", { type: "image", data: png(800, 600) }, 7, true, [{ type: "image", data: noText }], [{ type: "image", data: [noText] }], [null, 7, "image", { type: "image" }, { type: "image", data: 7 }]];
  const results = [...odd.map((content) => ({ content })), null, "a picture, in words", 7, [{ type: "image", data: png(800, 600) }]];
  const { p, got } = wired({ points: true, point: window_(800, 600) });
  for (const [i, result] of results.entries()) {
    const id = 10 * (i + 1);
    await pictured(p, id, png(800, 600)); // a picture of the window with a size to read, then a newer one with none
    await p.client(call(id + 1, SHOT, {}));
    const line = JSON.stringify({ jsonrpc: "2.0", id: id + 1, result });
    assert.doesNotThrow(() => p.server(line), line);
    assert.equal(got.raw.at(-1), line); // as a proxy with no mouse passes it on
    await p.client(call(id + 2, POINT, { x: 5, y: 5 }));
    assert.match(textOf(got.toClient.at(-1)), new RegExp(`^${POINT}: nothing was pressed: no picture of the window has come`), line); // the older picture's size is not kept for it
  }
  assert.deepEqual(got.codes, []);
  for (const none of [noText, [noText], {}, [], 7, true, null]) assert.equal(pictureSize(none), null);
  // the proxy's own process around a server that answers so: both answers reach the room as they came, the next call is answered, and it ends at the room's end alone
  const { spawn } = await import("node:child_process");
  const { mkdtempSync } = await import("node:fs");
  const { tmpdir } = await import("node:os");
  const { join } = await import("node:path");
  const shots = { 1: "a picture, in words", 2: [{ type: "image", data: noText }] };
  const server = `const rl = require("node:readline").createInterface({ input: process.stdin });
const M = ["YERK", "HAND"].join(""); const shots = ${JSON.stringify(shots)};
rl.on("line", (l) => { const m = JSON.parse(l); const out = (result) => process.stdout.write(JSON.stringify({ jsonrpc: "2.0", id: m.id, result }) + "\\n");
  if (m.params.name === "${SHOT}") return out({ content: shots[m.id] });
  if (m.params.name === "${DRIVE}") return out({ content: [{ type: "text", text: "### Result\\n" + JSON.stringify(M + ":load-1:-:-:0:0:0:" + M) }] });
  out({ content: [{ type: "text", text: "clicked " + m.params.arguments.target }] }); });`;
  const priv = mkdtempSync(join(tmpdir(), "pwhand-"));
  const child = spawn(process.execPath, [new URL("../hand-proxy.mjs", import.meta.url).pathname, "--private", priv, "--no-hand", "--", process.execPath, "-e", server], { stdio: ["pipe", "pipe", "pipe"] });
  const lines = [];
  let buf = "";
  let ended = false;
  child.stdout.on("data", (b) => {
    buf += b;
    for (let i; (i = buf.indexOf("\n")) >= 0; buf = buf.slice(i + 1)) lines.push(JSON.parse(buf.slice(0, i)));
  });
  const code = new Promise((r) => child.on("exit", (c) => ((ended = true), r(c))));
  child.stdin.on("error", () => {}); // a proxy that ended before its time: the red is the lines below, never a write to a closed pipe
  child.stdin.write(`${call(1, SHOT)}\n${call(2, SHOT)}\n${call(3, "browser_click", { target: "Next" })}\n`);
  await until(() => lines.length >= 3 || ended, 5000).catch(() => {});
  assert.equal(ended, false); // still there after both answers
  child.stdin.end();
  assert.deepEqual(lines.toSorted((a, b) => a.id - b.id), [
    { jsonrpc: "2.0", id: 1, result: { content: shots[1] } },
    { jsonrpc: "2.0", id: 2, result: { content: shots[2] } },
    { jsonrpc: "2.0", id: 3, result: { content: [{ type: "text", text: "clicked Next" }] } },
  ]);
  assert.equal(await code, 0);
});

test("M11 the mouse: a picture of the window that came as a file, its answer words and no picture, is measured by the proxy's own call as the answer passes, and a point read off it lands scaled to the page", async () => {
  // the wall: a server started to keep pictures out of its answers saves each to a file and answers with the file's link,
  // so no answer ever held a size to read, and the mouse placed no point right after a picture was taken
  const { p, got } = wired({ points: true, point: window_(800, 600), size: () => head(1600, 1200) });
  const line = JSON.stringify({ jsonrpc: "2.0", id: 1, result: FILED });
  await p.client(call(1, SHOT, {}));
  p.server(line);
  assert.equal(got.raw.at(-1), line); // the answer went on at once, as the very line that came
  assert.deepEqual(got.codes, [CODE.size()]); // one call of the proxy's own, sent as the answer passed
  await p.client(call(2, POINT, { x: 300, y: 300 }));
  assert.deepEqual(got.toClient.at(-1), { jsonrpc: "2.0", id: 2, result: { content: [{ type: "text", text: `clicked at 150, 150, in the page's own points (the window is 800 by 600 of them, the picture 1600 by 1200). ${SHOT} shows what it did` }] } });
  assert.equal(got.codes[1], CODE.point({ action: "click", x: 300, y: 300, pw: 1600, ph: 1200 }));
  assert.deepEqual(got.lines.map((m) => m.params?.name), [SHOT]); // the server was asked for the picture alone as the room's call
  assert.equal(got.toClient.length, 2); // the measure's answer reached no client
  // the measure's code: the window's picture as the server takes its own, and its first 24 bytes alone come back
  const code = CODE.size();
  assert.match(code, /^async \(page\) => \{/);
  assert.ok(code.includes('const b = await page.screenshot({ type: "png", scale: "css", timeout: 10000 });') && code.includes('b.subarray(0, 24).toString("base64")'), code);
  assert.ok(!code.includes(MARK) && code.split("toString(").length === 2, code); // nothing else of the picture is made into text
  assert.ok(CODE.size("device").includes('scale: "device"'));
  for (const odd of ["css", undefined, null, 7, `device" }); await page.close(); ({ x: "`]) assert.equal(CODE.size(odd), code); // no word of a room's reaches the code
  // a call that asks for the screen's own pixels is measured the same way, and one that names its file comes as a file from any server
  await filed(p, 3, { scale: "device" });
  await filed(p, 4, { filename: "board.png", type: "png" });
  assert.deepEqual(got.codes.slice(2), [CODE.size("device"), code]);
  // the file's link as an item of its own beside the words is a file too: words and no picture
  const linked = wired({ points: true, point: window_(800, 600) });
  await filed(linked.p, 1, {}, { content: [{ type: "text", text: "### Result\nSaved the screenshot of the viewport" }, { type: "resource_link", uri: "file:///shots/page-1.png", name: "page-1.png" }] });
  assert.deepEqual(linked.got.codes, [code]);
  // a fullPage picture or one element's that came as a file is no picture of the window: nothing is measured for it
  await filed(p, 5, { fullPage: true });
  await filed(p, 6, { element: "the board", target: "e7" });
  assert.equal(got.codes.length, 4);
  // the newest picture counts, whichever way it came: one in the answer after one in a file, and a file after that
  await pictured(p, 7, png(400, 300));
  await p.client(call(8, POINT, { x: 100, y: 50 }));
  assert.match(textOf(got.toClient.at(-1)), /^clicked at 200, 100, in the page's own points \(the window is 800 by 600 of them, the picture 400 by 300\)/);
  await filed(p, 9);
  await p.client(call(10, POINT, { action: "drag", x: 300, y: 300, to_x: 700, to_y: 500 }));
  assert.match(textOf(got.toClient.at(-1)), /^pressed at 150, 150, went to 350, 250 in a straight line and let go there, in the page's own points \(the window is 800 by 600 of them, the picture 1600 by 1200\)/);
  // a window of another shape than the measured picture, and a point off it, are refused as for a picture in the answer
  const wide = wired({ points: true, point: window_(800, 600), size: () => head(1600, 900) });
  await filed(wide.p, 1);
  await wide.p.client(call(2, POINT, { x: 100, y: 100 }));
  assert.deepEqual(wide.got.toClient.at(-1).result, { content: [{ type: "text", text: `${POINT}: nothing was pressed: the window is 800 by 600 points now and the newest picture of it is 1600 by 900, another shape, so a point on that picture is no point of the window. Take ${SHOT} again and read x and y off the new picture` }], isError: true });
  await filed(p, 11);
  await p.client(call(12, POINT, { x: 1700, y: 100 }));
  assert.deepEqual(got.toClient.at(-1).result, { content: [{ type: "text", text: `${POINT}: nothing was pressed: a point is off the picture, which is 1600 by 1200: x from 0 to 1600 and y from 0 to 1200` }], isError: true });
});

test("M12 the mouse: a point asked for while the measure is on its way waits for it, and a measure that cannot be taken is said in words with nothing pressed", async () => {
  const slow = wired({ points: true, point: window_(800, 600), hold: isSize });
  await filed(slow.p, 1);
  const going = slow.p.client(call(2, POINT, { x: 400, y: 300 }));
  await until(() => slow.got.held.length === 1);
  await new Promise((r) => setTimeout(r, 20));
  assert.equal(slow.got.toClient.length, 1); // the picture's answer alone: the point waits, nothing pressed or refused yet
  assert.deepEqual(slow.got.codes.filter((c) => !isSize(c)), []);
  slow.got.held[0].send();
  await going;
  assert.equal(textOf(slow.got.toClient.at(-1)), `clicked at 400, 300, in the page's own points (the window is 800 by 600 of them, the picture 800 by 600). ${SHOT} shows what it did`);
  const no = (why) => `${POINT}: nothing was pressed: the newest picture of the window came as a file, and its size could not be measured: ${why}. So a point on it cannot be placed: take ${SHOT} of the window again, or give the page's own points with on page`;
  const cases = [
    [{ drives: false }, `Tool "${DRIVE}" not found`], // a server without the tool the proxy's own calls go through
    [{ fail: isSize }, "Error: the page threw"],
    [{ hold: isSize, callMs: 30 }, "the browser did not answer in 15 s"],
    [{ size: () => "bm90IGEgcGljdHVyZQ==" }, "the measure gave no size"],
    [{ size: () => head(0, 600) }, "the measure gave no size"],
  ];
  for (const [how, why] of cases) {
    const { p, got } = wired({ points: true, point: window_(800, 600), ...how });
    await pictured(p, 1, png(800, 600)); // an older picture with a size: not kept for the newer one that has none
    await filed(p, 2);
    await p.client(call(3, POINT, { x: 5, y: 5 }));
    assert.deepEqual(got.toClient.at(-1), { jsonrpc: "2.0", id: 3, result: { content: [{ type: "text", text: no(why) }], isError: true } }, why);
    assert.deepEqual(got.codes.filter((c) => c.includes("const pw = ")), [], why); // nothing pressed
    if (how.hold) continue; // that stand-in answers no code at all
    // the proxy goes on: a picture in an answer is read as before, and the pointer lands off it
    await pictured(p, 4, png(800, 600));
    await p.client(call(5, POINT, { x: 5, y: 5 }));
    if (how.drives === false || how.fail) continue; // the pointer's own call meets the same server
    assert.match(textOf(got.toClient.at(-1)), /^clicked at 5, 5, /, why);
  }
  // an answer of text alone that is the server's refusal measures nothing and keeps the picture before it
  const { p, got } = wired({ points: true, point: window_(800, 600) });
  await pictured(p, 1, png(400, 300));
  await p.client(call(2, SHOT, {}));
  p.server(JSON.stringify({ jsonrpc: "2.0", id: 2, result: { content: [{ type: "text", text: "### Error\nError: the page closed" }], isError: true } }));
  await p.client(call(3, POINT, { x: 5, y: 5 }));
  assert.match(textOf(got.toClient.at(-1)), /^clicked at 10, 10, /);
  assert.deepEqual(got.codes.filter(isSize), []);
  // an answer with no words in it is no file either: nothing in it, or a link alone
  await filed(p, 4, {}, { content: [] });
  await filed(p, 4, {}, { content: [{ type: "resource_link", uri: "file:///shots/page-1.png", name: "page-1.png" }] });
  assert.deepEqual(got.codes.filter(isSize), []);
  await p.client(call(5, POINT, { x: 5, y: 5 }));
  assert.match(textOf(got.toClient.at(-1)), new RegExp(`^${POINT}: nothing was pressed: no picture of the window has come`));
});

test("M13 the mouse: the measure beside a hand and the tick: no hand starts while it is on its way, none is taken for a picture that came while a hand held the tab, and a reply the tick holds is measured too", async () => {
  const fake = (o) => ({ link: "http://127.0.0.1:1/#key=k", until: Date.now() + 60000, ended: () => "", end: (w) => o.onEnd(w), close: async () => {} });
  const slow = wired({ points: true, startHand: async (_page, o) => fake(o), hold: isSize, point: window_(800, 600) });
  await filed(slow.p, 1);
  await until(() => slow.got.held.length === 1);
  await slow.p.client(call(2, HAND, { action: "hand" }));
  assert.match(textOf(slow.got.toClient.at(-1)), /^browser_hand: another call of this browser's has not answered yet/);
  assert.equal(slow.p.live(), false);
  slow.got.held[0].send();
  await slow.p.client(call(3, POINT, { x: 400, y: 300 }));
  assert.match(textOf(slow.got.toClient.at(-1)), /^clicked at 400, 300, /);
  await slow.p.client(call(4, HAND, { action: "hand" })); // the measure answered: the hand starts
  assert.equal(slow.p.live(), true);
  // a picture's answer that comes while a hand holds the tab never reached the room: nothing is measured for it
  let t = 1_000_000;
  const { p, got } = wired({ points: true, startHand: async (_page, o) => fake(o), now: () => t, point: window_(800, 600), size: () => head(1600, 1200) });
  await pictured(p, 1, png(800, 600));
  await p.client(call(2, SHOT, {}));
  t += ASKED_MS + 1;
  await p.client(call(3, HAND));
  assert.equal(p.live(), true);
  p.server(JSON.stringify({ jsonrpc: "2.0", id: 2, result: FILED }));
  assert.match(textOf(got.toClient.find((m) => m.id === 2)), new RegExp(`^${SHOT} waits: the tab is on the person's screen`));
  await p.client(call(4, HAND, { action: "take" }));
  assert.deepEqual(got.codes.filter(isSize), []);
  await p.client(call(5, POINT, { x: 400, y: 300 }));
  assert.equal(textOf(got.toClient.find((m) => m.id === 5)), `clicked at 400, 300, in the page's own points (the window is 800 by 600 of them, the picture 800 by 600). ${SHOT} shows what it did`);
  // with the tick on, as hand-proxy.mjs runs it: the reply is held for the look, the measure is taken beside it, and the reply goes on as it came
  const ticked = wired({ points: true, tick: true, ticks: FAST, hand: false, point: window_(800, 600), size: () => head(1600, 1200) });
  await ticked.p.client(call(1, SHOT, {}));
  ticked.p.server(JSON.stringify({ jsonrpc: "2.0", id: 1, result: FILED }));
  await until(() => ticked.got.toClient.some((m) => m.id === 1));
  assert.deepEqual(ticked.got.toClient[0], { jsonrpc: "2.0", id: 1, result: FILED });
  assert.deepEqual(kinds(ticked.got), [CODE.size(), "look"]);
  await ticked.p.client(call(2, POINT, { x: 300, y: 300 }));
  assert.match(textOf(ticked.got.toClient.find((m) => m.id === 2)), /^clicked at 150, 150, in the page's own points \(the window is 800 by 600 of them, the picture 1600 by 1200\)/);
});

// The front (need 238): the server's current tab behind another one of its browser's, so that a click waited its time out
// for a frame a hidden tab never draws. The proxy brings the tab to the front before a press; the real server and a real
// Chromium are front-engine.test.mjs's.
const PRESSING = ["browser_click", "browser_hover", "browser_drag", "browser_drop", "browser_type", "browser_fill_form", "browser_select_option", "browser_press_key", "browser_mouse_click_xy", "browser_mouse_wheel"];
const QUIET = ["browser_navigate", "browser_snapshot", SHOT, "browser_tabs", "browser_wait_for", "browser_evaluate", "browser_file_upload", "browser_handle_dialog", "browser_resize", "browser_close"];
const sentTo = (got) => got.order.map((x) => (x === CODE.front() ? "front" : (x?.params?.name ?? x)));

test("F1 the front: each call that presses or types has the proxy's own call ahead of it and goes on as it came; no other call has one, and without `front` none does", async () => {
  const { p, got } = wired({ front: true });
  const lines = [...PRESSING, ...QUIET].map((name, i) => call(i + 1, name, { target: "e5", text: "a made-up word" }));
  for (const l of lines) await p.client(l);
  assert.deepEqual(sentTo(got), [...PRESSING.flatMap((n) => ["front", n]), ...QUIET]);
  assert.deepEqual(got.lines, lines.map((l) => JSON.parse(l)));
  p.server(JSON.stringify({ jsonrpc: "2.0", id: 1, result: { content: [{ type: "text", text: "clicked" }] } }));
  assert.deepEqual(got.toClient, [{ jsonrpc: "2.0", id: 1, result: { content: [{ type: "text", text: "clicked" }] } }]); // no word of the tab that came
  const off = wired({});
  for (const l of lines) await off.p.client(l);
  assert.deepEqual(sentTo(off.got), [...PRESSING, ...QUIET]);
});

test("F2 the front: what the room sends while its tab comes to the front waits behind that press, and the server has it all in the room's order", async () => {
  const { p, got } = wired({ front: true, hold: (code) => code === CODE.front() });
  const all = [call(1, "browser_click", { target: "e5" }), call(2, "browser_snapshot"), call(3, "browser_press_key", { key: "Tab" }), call(4, "browser_snapshot")].map((l) => p.client(l));
  await new Promise((r) => setImmediate(r));
  assert.deepEqual(sentTo(got), ["front"]);
  got.held.shift().send();
  await until(() => got.held.length);
  assert.deepEqual(sentTo(got), ["front", "browser_click", "browser_snapshot", "front"]);
  got.held.shift().send();
  await Promise.all(all);
  assert.deepEqual(sentTo(got), ["front", "browser_click", "browser_snapshot", "front", "browser_press_key", "browser_snapshot"]);
});

test("F3 the front: a call ahead that the server refuses, or answers late or never, is left out: the press goes on once as it came, and the room hears nothing of it", async () => {
  for (const [what, opts] of [["refused", { fail: (c) => c === CODE.front() }], ["no such tool", { drives: false }], ["never answered", { hold: (c) => c === CODE.front(), lookMs: 20 }]]) {
    const { p, got } = wired({ front: true, ...opts });
    const line = call(1, "browser_click", { target: "e5" });
    await p.client(line);
    assert.deepEqual(sentTo(got), ["front", "browser_click"], what);
    got.held.forEach((h) => h.send()); // the late answer
    await new Promise((r) => setImmediate(r));
    assert.deepEqual([got.lines, got.toClient], [[JSON.parse(line)], []], what);
  }
});

test("F4 the front: while a hand holds the tab a press is refused with no call ahead of it, and each press of the proxy's own brings the tab first in its own call", async () => {
  const h = heldHand();
  const { p, got } = wired({ front: true, startHand: h.startHand });
  h.go();
  await p.client(call(1, HAND));
  const before = got.order.length;
  await p.client(call(2, "browser_click", { target: "e5" }));
  assert.match(textOf(got.toClient.at(-1)), /^browser_click waits: the tab is on the person's screen/);
  assert.equal(got.order.length, before);
  const presses = [[CODE.tap(1, 2), "page.mouse.click("], [CODE.text("x"), "page.keyboard.insertText("], [CODE.key("Tab"), "page.keyboard.press("], [CODE.scroll(40), "page.mouse.wheel("], [CODE.point({ action: "drag", x: 1, y: 2, tx: 3, ty: 4 }), "page.mouse.down("]];
  for (const [code, press] of presses) assert.ok(code.includes("page.bringToFront()") && code.indexOf("page.bringToFront()") < code.indexOf(press), press);
  assert.ok(CODE.text("x").indexOf("page.bringToFront()") < CODE.text("x").indexOf("yerk.typed")); // the field's mark is made on the tab in front
  const point = CODE.point({ action: "click", x: 1, y: 2 });
  assert.ok(point.indexOf("page.bringToFront()") < point.indexOf("page.viewportSize()")); // and the window measured once the tab has its size
  for (const code of [CODE.frame(), CODE.empty(), CODE.blank(), CODE.look(), CODE.size(), CODE.after()]) assert.ok(!code.includes("bringToFront"));
});

const LIMIT = 1000; // the step's limit as these tests call it

// A tab as toFront meets one: `state` is what its page says of itself, null for a page that gives no word; `win` its window,
// null for a browser that does not say; a half second is over at once and the step's own limit a little after. `tabs` are
// the browser's others that Playwright lists; `bounds` is the window's state, `targets` what the browser lists itself (null:
// it does not say), a target's window its own, and `mute(what)` true for a question the browser never answers, its answer
// then kept in `held`. No session's end ever answers, as none does on a tab with a dialog open.
function tabOf(state, win, tabs = [], { bounds = "normal", targets = [], mute = () => false } = {}) {
  const did = [];
  const held = [];
  const say = (what, value) => (mute(what) ? new Promise((r) => held.push(() => r(value()))) : Promise.resolve().then(value));
  const tab = (s, w) => ({ win: w, evaluate: async (fn) => (did.push(String(fn).includes("requestAnimationFrame") ? "drew" : "asked"), s === null ? new Promise(() => {}) : s) });
  const page = Object.assign(tab(state, win), {
    waitForTimeout: async (ms) => void (assert.ok([500, LIMIT, LOOK_MS - 500, FRONT_MS].includes(ms), `${ms} ms`), await new Promise((r) => setTimeout(r, ms === 500 ? 5 : 60))),
    bringToFront: () => say("bring", () => void did.push("brought")),
    mouse: { click: async () => void did.push("clicked") },
  });
  const all = [page, ...tabs.map(([s, w]) => tab(s, w))];
  const send = async (p, method, params) => say(method, () => {
    if (method === "Target.getTargets" && targets) return { targetInfos: targets.map(([type, url, , subtype], i) => ({ targetId: String(i), type, url, ...(subtype ? { subtype } : {}) })) };
    assert.equal(method, "Browser.getWindowForTarget");
    const at = params ? targets[Number(params.targetId)][2] : p.win;
    if (at === null) throw new Error("Browser window not found");
    return { windowId: at, bounds: { windowState: bounds } };
  });
  page.context = () => ({ pages: () => all, newCDPSession: (p) => say("session", () => {
    if (p.win === null) throw new Error("CDP session is only available in Chromium");
    return { send: (method, params) => send(p, method, params), detach: () => (did.push("let go"), new Promise(() => {})) };
  }) });
  return { page, did, held };
}

test("F5 the front: brought only when another tab of the window shows, gives no word or has no address yet; a tab that shows, a window minimized or covered and another window's tab are left as they are", async () => {
  const cases = [
    ["a tab that shows", ["visible", 1, [["hidden", 1]]], false],
    ["behind another tab", ["hidden", 1, [["visible", 1], ["hidden", 1]]], true],
    ["hidden, and no other tab", ["hidden", 1], false],
    ["a window minimized or covered: no tab of it shows", ["hidden", 1, [["hidden", 1], ["hidden", 1]]], false],
    ["minimized, a tab of another window showing", ["hidden", 1, [["hidden", 1], ["visible", 2]]], false],
    ["another tab of the window that gives no word", ["hidden", 1, [[null, 1]]], true],
    ["another window's tab that gives no word", ["hidden", 1, [[null, 2]]], false],
    ["a browser that does not say a tab's window", ["hidden", null, [["visible", null]]], true],
    ["a tab that gives no word itself", [null, 1, [["visible", 1]]], false],
    ["minimized, as the browser says, a tab of the window giving no word", ["hidden", 1, [[null, 1]], { bounds: "minimized" }], false],
    ["behind a tab that says it shows, in a window the browser says is minimized", ["hidden", 1, [["visible", 1]], { bounds: "minimized" }], true],
    ["behind a new tab whose site has not answered", ["hidden", 1, [["hidden", 1]], { targets: [["page", "https://jobs.example.org/", 1], ["page", "", 1]] }], true],
    ["such a tab in another window", ["hidden", 1, [], { targets: [["page", "", 2]] }], false],
    ["such a tab, its window not said", ["hidden", 1, [], { targets: [["page", "", null]] }], false],
    ["such a tab in a window the browser says is minimized", ["hidden", 1, [], { bounds: "minimized", targets: [["page", "", 1]] }], false],
    ["targets with no address that are no tab: a worker, a page drawn ahead in its own tab", ["hidden", 1, [], { targets: [["service_worker", "", 1], ["page", "", 1, "prerender"]] }], false],
    ["a browser that does not list its targets, behind a tab that shows", ["hidden", 1, [["visible", 1]], { targets: null }], true],
  ];
  for (const [what, tab, brought] of cases) {
    const { page, did } = tabOf(...tab);
    assert.equal(await toFront(page, LIMIT), brought, what);
    assert.equal(did.filter((d) => d === "brought").length, brought ? 1 : 0, what);
    assert.equal(did.at(-1) === "drew", brought, what); // and then waited for until it has drawn
  }
  const { page, did } = tabOf("visible", 1, [["hidden", 1]]);
  await toFront(page, LIMIT);
  assert.deepEqual(did, ["asked"]); // one question to a tab that shows, and none to another tab
});

test("F6 the front: a tab that cannot be brought stops no press of the proxy's own, and the call ahead of the room's answers by an error, which the server never rests after", async () => {
  const run = (code, page) => vm.runInContext(`(${code})`, vm.createContext({}))(page); // no clock of its own, as the server lends none
  const { page, did } = tabOf("hidden", 1, [["visible", 1]]);
  page.bringToFront = async () => { throw new Error("the browser would not"); };
  assert.equal(await run(CODE.tap(3, 4), page), `${MARK}:ok:${MARK}`);
  assert.equal(did.at(-1), "clicked");
  await assert.rejects(run(CODE.front(), page), new RegExp(`${MARK}:ok:${MARK}`));
  const fine = tabOf("hidden", 1, [["visible", 1]]);
  await assert.rejects(run(CODE.front(), fine.page), new RegExp(`${MARK}:ok:${MARK}`));
  assert.ok(fine.did.includes("brought"));
});

test("F7 the front: whatever the browser never answers, the step ends by its own limit and the press behind it in the same call is made; a tab is not brought by an answer that comes after that, and one that shows is enough with another question open", async () => {
  const run = (code, page) => vm.runInContext(`(${code})`, vm.createContext({}))(page);
  for (const [what, tabs, targets] of [["session", [["visible", 1]]], ["Browser.getWindowForTarget", [["visible", 1]]], ["Target.getTargets", [["hidden", 1]], [["page", "", 1]]], ["bring", [["visible", 1]]]]) {
    const { page, did, held } = tabOf("hidden", 1, tabs, { targets, mute: (q) => q === what });
    assert.equal(await run(CODE.tap(3, 4), page), `${MARK}:ok:${MARK}`, what);
    assert.equal(did.at(-1), "clicked", what);
    for (let i = 0; i < 50; i++, await new Promise((r) => setImmediate(r))) held.splice(0).forEach((answer) => answer()); // the browser's answers, late, and each one it is asked for after
    assert.deepEqual(did.filter((d) => d === "brought").length, what === "bring" ? 1 : 0, what); // the bring itself was on its way already
  }
  for (const [tabs, mute] of [[[["visible", 1]], (q) => q === "Target.getTargets"], [[["visible", 1], [null, 1]], () => false]]) {
    const { page, did } = tabOf("hidden", 1, tabs, { mute });
    const from = did.length;
    assert.equal(await toFront(page, LIMIT), true);
    assert.deepEqual(did.slice(from).filter((d) => d === "brought" || d === "drew"), ["brought", "drew"]);
  }
  assert.ok(500 + FRONT_MS < CALL_MS / 2 && CODE.tap(3, 4).includes(`(page, ${FRONT_MS})`)); // the press has more than half of its call left
  assert.ok(CODE.front().includes(`(page, ${LOOK_MS - 500})`)); // and the call ahead of the room's is over when the proxy waits for it no longer
});
