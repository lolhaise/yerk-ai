// The browser_ tools' hand (lib/pwhand.mjs): the proxy between a room and a stand-in Playwright MCP server, its view served
// on loopback through hand.mjs and asked through a plain node http client; no browser, no network, no tailscale.
import assert from "node:assert/strict";
import http from "node:http";
import { test } from "node:test";
import { CODE, DRIVE, HAND, HAND_TOOL, marked, mcpPage, proxy } from "../lib/pwhand.mjs";

const MARK = ["YERK", "HAND"].join("");
const JPEG = Buffer.from("a frame's bytes");

// A stand-in server: each browser_run_code_unsafe call it is sent is written down and answered as the code asks, a frame
// as 1280 by 720; `drives` false answers that tool as unknown, as a server without it does; every other line is kept.
function standIn({ drives = true } = {}) {
  const got = { codes: [], lines: [], toClient: [] };
  let p;
  const toServer = (line) => {
    let msg;
    try {
      msg = JSON.parse(line);
    } catch {
      return got.lines.push({ raw: line });
    }
    if (msg.params?.name !== DRIVE) return got.lines.push(msg);
    got.codes.push(msg.params.arguments.code);
    const code = msg.params.arguments.code;
    const out = code.includes("page.screenshot") ? `${MARK}:1280:720:${JPEG.toString("base64")}:${MARK}` : `${MARK}:ok:${MARK}`;
    const result = drives
      ? { content: [{ type: "text", text: `### Ran Playwright code\n${code}\n### Result\n${JSON.stringify(out)}` }] }
      : { content: [{ type: "text", text: `Tool "${DRIVE}" not found` }], isError: true };
    setImmediate(() => p.server(JSON.stringify({ jsonrpc: "2.0", id: msg.id, result })));
  };
  const toClient = (line) => got.toClient.push(JSON.parse(line));
  return { got, toServer, toClient, bind: (x) => (p = x) };
}

function wired({ drives, worker = false, settings = {}, startHand } = {}) {
  const s = standIn({ drives });
  const p = proxy({ toClient: s.toClient, toServer: s.toServer, settings, worker, deps: { tailnet: async () => "", ...(startHand ? { startHand } : {}) } });
  s.bind(p);
  return { p, got: s.got };
}

const call = (id, name, args = {}) => JSON.stringify({ jsonrpc: "2.0", id, method: "tools/call", params: { name, arguments: args } });
const textOf = (reply) => reply.result.content.map((c) => c.text).join("\n");
// waits until ok() holds, two seconds at most
async function until(ok, ms = 2000) {
  for (const t0 = Date.now(); !ok(); await new Promise((r) => setTimeout(r, 5))) if (Date.now() - t0 > ms) throw new Error("it did not come in time");
}

function ask(link, method, path, body) {
  const u = new URL(link);
  const key = u.hash.slice("#key=".length);
  return new Promise((resolve, reject) => {
    const headers = { host: u.host, "x-yerk-hand": key, ...(body ? { "content-type": "application/json" } : {}) };
    const r = http.request({ host: u.hostname, port: u.port, method, path, headers, agent: false }, (res) => {
      const parts = [];
      res.on("data", (b) => parts.push(b));
      res.on("end", () => resolve({ status: res.statusCode, headers: res.headers, body: Buffer.concat(parts) }));
    });
    r.on("error", reject);
    r.end(body ? JSON.stringify(body) : undefined);
  });
}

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

test("an end the room did not make is said before the next answer", async () => {
  const { p, got } = wired();
  await p.client(call(1, HAND));
  const link = textOf(got.toClient.find((m) => m.id === 1)).split("\n")[1];
  assert.equal((await ask(link, "POST", "/hand/done", {})).status, 204);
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

test("an answer to a call the room sent before the hand, coming while the hand is live, is the refusal and never the answer", async () => {
  const { p, got } = wired();
  await p.client(call(1, "browser_wait_for", { time: 30 }));
  assert.ok(got.lines.some((m) => m.id === 1));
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
  for (const code of [CODE.frame(), CODE.tap(1, 2), CODE.text("x"), CODE.key("Enter"), CODE.scroll(400)]) {
    assert.ok(!code.includes(MARK));
    assert.match(code, /^async \(page\) => \{/);
  }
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
  await p.end("the browser's server ended");
  await waiting;
  assert.equal(p.live(), false);
});

test("the server's end ends a live hand: its view closes and its link answers no more", async () => {
  const { p, got } = wired();
  await p.client(call(1, HAND));
  const link = textOf(got.toClient.find((m) => m.id === 1)).split("\n")[1];
  assert.equal(p.live(), true);
  try {
    await p.end("the browser's server ended");
    assert.equal(p.live(), false);
    assert.equal((await ask(link, "GET", "/hand/frame")).status, 410);
  } finally {
    await p.client(call(2, HAND, { action: "take" })); // a hand an end left live is taken here, so a red never holds the run open
  }
});

test("hand-proxy.mjs runs the server as its child: its tools listed with browser_hand, its own calls answered, its end the proxy's", async () => {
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
  const lines = [];
  let buf = "";
  p.stdout.on("data", (b) => {
    buf += b;
    for (let i; (i = buf.indexOf("\n")) >= 0; buf = buf.slice(i + 1)) lines.push(JSON.parse(buf.slice(0, i)));
  });
  p.stdin.write(`${JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" })}\n${call(2, "browser_click", { target: "Next" })}\n`);
  for (let i = 0; i < 100 && lines.length < 2; i++) await new Promise((r) => setTimeout(r, 20));
  assert.deepEqual(lines.find((m) => m.id === 1).result.tools.map((t) => t.name), ["browser_click", DRIVE, HAND]);
  assert.equal(textOf(lines.find((m) => m.id === 2)), "clicked Next");
  const code = new Promise((r) => p.on("exit", r));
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
