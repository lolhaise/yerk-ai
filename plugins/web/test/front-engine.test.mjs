// The tab to the front before a press (lib/pwhand.mjs, need 238) on the very server and a real Chromium: playwright-core's own
// copy of the Playwright MCP server, attached to a running Chromium by its --cdp-endpoint, as a room's may be. In a browser it
// is attached to, that server sets none of its defaults, the one that keeps each tab drawing among them, so a tab behind
// another is hidden there and draws no frame. Chromium runs in its new headless mode, which has windows with tabs in them (the
// headless shell has none behind another), and nothing here asks for a screen. The pages come from a loopback server and
// nothing leaves this machine. Skipped where the machine has no whole Chromium, or this playwright-core holds no such server.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import { createRequire } from "node:module";
import os from "node:os";
import path from "node:path";
import readline from "node:readline";
import { after, before, describe, test } from "node:test";
import vm from "node:vm";
import { chromium } from "playwright-core";
import { CODE, FRONT_MS, toFront } from "../lib/pwhand.mjs";

const SERVER = path.join(path.dirname(createRequire(import.meta.url).resolve("playwright-core/package.json")), "lib", "entry", "mcp.js");
const PROXY = new URL("../hand-proxy.mjs", import.meta.url).pathname;
const whole = () => {
  try {
    return fs.existsSync(chromium.executablePath());
  } catch {
    return false;
  }
};
const skip = !whole() ? "no chromium engine on this machine" : !fs.existsSync(SERVER) ? "this playwright-core holds no MCP server" : false;

// A form that writes down what reaches it, and the pages its links open in a new tab: one that answers, one that opens a
// dialog, and /never, whose site never answers.
const PAGES = {
  "/form": `<a id="next" href="/next" target="_blank">the next page</a> <a id="asks" href="/asks" target="_blank">a page that asks</a> <a id="never" href="/never" target="_blank">a slow site</a> <button id="press">press</button> <input id="name"> <select id="size"><option>small<option>large</select> <p id="box">a box</p>
    <script>window.seen = []; const on = (id, kind, say) => document.getElementById(id).addEventListener(kind, (e) => seen.push(say(e)));
    on("press", "click", () => "click"); on("press", "dblclick", () => "double click"); on("press", "mouseover", () => "over"); on("box", "mouseover", () => "over the box"); on("box", "mouseup", () => "let go on the box");
    on("name", "keydown", (e) => "key " + e.key); on("name", "input", (e) => "holds " + e.target.value); on("size", "change", (e) => "chose " + e.target.value);</script>`,
  "/next": "<p>the next page</p>",
  "/asks": `<p>a page that asks</p><script>setTimeout(() => confirm("a made-up question"), 100);</script>`,
};
const stop = []; // what the end undoes, the last first
let base, endpoint, dir, mine;

const until = async (ok, what, ms = 10_000) => {
  for (const end = Date.now() + ms; ; await new Promise((r) => setTimeout(r, 20))) {
    const got = await ok();
    if (got) return got;
    assert.ok(Date.now() < end, `${what} never came`);
  }
};
const env = () => ({ ...process.env, HOME: dir, XDG_CONFIG_HOME: dir, XDG_CACHE_HOME: dir }); // a home the run may write, and no one's own
const over = (child) => new Promise((r) => (child.exitCode !== null || child.signalCode !== null ? r() : child.once("exit", r)));

// The server attached to that Chromium, bare or behind the proxy as Yerk runs it; `call` is a room's call of one of its tools.
async function attached(proxied) {
  const server = [SERVER, "--cdp-endpoint", endpoint, "--timeout-action", proxied ? "15000" : "1500", "--timeout-settle", "50"]; // the wall is waited out once, and a press on a busy machine has its time
  const child = spawn(process.execPath, proxied ? [PROXY, "--private", dir, "--no-hand", "--", process.execPath, ...server] : server, { stdio: ["pipe", "pipe", "ignore"], env: env(), cwd: dir });
  const open = new Map();
  readline.createInterface({ input: child.stdout }).on("line", (l) => {
    const m = JSON.parse(l);
    open.get(m.id)?.(m);
  });
  let n = 0;
  const ask = (method, params) => new Promise((r) => (open.set(++n, r), child.stdin.write(`${JSON.stringify({ jsonrpc: "2.0", id: n, method, params })}\n`)));
  await ask("initialize", { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "a made-up room", version: "1" } });
  child.stdin.write(`${JSON.stringify({ jsonrpc: "2.0", method: "notifications/initialized" })}\n`);
  const end = async () => {
    child.stdin.end();
    child.kill();
    await over(child);
  };
  stop.push(end);
  return {
    end,
    async call(name, args) {
      const { result } = await ask("tools/call", { name, arguments: args });
      return { text: result.content.map((c) => c.text).join("\n"), isError: Boolean(result.isError) };
    },
  };
}
const pageAt = (at) => until(() => mine.pages().find((p) => p.url() === `${base}${at}`), at);
const shows = (page) => page.evaluate(() => document.visibilityState);

describe("the tab to the front before a press, on the server itself", { skip }, () => {
  before(async () => {
    const site = http.createServer((req, res) => req.url !== "/never" && res.writeHead(200, { "content-type": "text/html" }).end(`<!doctype html><title>made-up</title><link rel="icon" href="data:,">${PAGES[req.url] ?? ""}`));
    await new Promise((r) => site.listen(0, "127.0.0.1", r));
    stop.push(() => (site.closeAllConnections(), site.close()));
    base = `http://127.0.0.1:${site.address().port}`;
    dir = fs.mkdtempSync(path.join(os.tmpdir(), "front-"));
    stop.push(() => fs.rmSync(dir, { recursive: true, force: true, maxRetries: 5 }));
    const chrome = spawn(chromium.executablePath(), ["--headless=new", "--no-sandbox", "--remote-debugging-port=0", `--user-data-dir=${dir}/profile`, "--no-first-run", "--disable-dev-shm-usage", "about:blank"], { stdio: "ignore", env: env() });
    stop.push(() => (chrome.kill("SIGKILL"), over(chrome)));
    const port = await until(() => fs.existsSync(`${dir}/profile/DevToolsActivePort`) && fs.readFileSync(`${dir}/profile/DevToolsActivePort`, "utf8").split("\n")[0], "the Chromium's port", 30_000);
    endpoint = `http://127.0.0.1:${port}`;
    const client = await chromium.connectOverCDP(endpoint, { noDefaults: true }); // as the server attaches: the test's own eyes change nothing
    stop.push(() => client.close());
    [mine] = client.contexts();
    mine.on("dialog", () => {}); // with none to listen, this client would close each dialog by itself
  });
  after(async () => {
    for (const undo of stop.reverse()) await undo();
  });

  test("E1 the wall: a link's new tab stands in front, and the bare server's click in its current tab waits its time out and presses nothing; behind the proxy the same click is made", async () => {
    const bare = await attached(false);
    await bare.call("browser_navigate", { url: `${base}/form` });
    await bare.call("browser_click", { target: "#next" });
    const form = await pageAt("/form");
    await until(async () => (await shows(form)) === "hidden", "the tab behind the new one");
    const missed = await bare.call("browser_click", { target: "#press" });
    assert.ok(missed.isError && /Timeout 1500ms exceeded[^]*waiting for[^]*visible, enabled[^]*stable/.test(missed.text), missed.text);
    assert.deepEqual([await shows(form), await form.evaluate(() => seen)], ["hidden", []]);
    await bare.end();
    await (await pageAt("/next")).close();

    const room = await attached(true);
    await room.call("browser_navigate", { url: `${base}/form` });
    await room.call("browser_click", { target: "#next" });
    const next = await pageAt("/next");
    await until(async () => (await shows(form)) === "hidden", "the tab behind the new one");
    const made = await room.call("browser_click", { target: "#press" });
    assert.ok(!made.isError, made.text);
    assert.deepEqual([await shows(form), await shows(next), await form.evaluate(() => seen)], ["visible", "hidden", ["over", "click"]]);

    // each other press and each way to type, another tab put in front of the form before it
    const at = await form.evaluate(() => { const b = document.getElementById("press").getBoundingClientRect(); return { x: b.x + 5, y: b.y + 5 }; });
    for (const [name, args, seen] of [
      ["browser_click", { target: "#press", doubleClick: true }, "double click"],
      ["browser_hover", { target: "#box" }, "over the box"],
      ["browser_drag", { startTarget: "#press", endTarget: "#box" }, "let go on the box"],
      ["browser_mouse", { ...at, on: "page" }, "click"],
      ["browser_type", { target: "#name", text: "plum", slowly: true }, "holds plum"],
      ["browser_press_key", { key: "s" }, "holds plums"],
      ["browser_fill_form", { fields: [{ name: "name", type: "textbox", target: "#name", value: "pear" }] }, "holds pear"],
      ["browser_select_option", { target: "#size", values: ["large"] }, "chose large"],
    ]) {
      await next.bringToFront();
      await until(async () => (await shows(form)) === "hidden", "the tab behind again");
      await form.evaluate((key) => void (window.seen = [], key && document.getElementById("name").focus()), name === "browser_press_key");
      const r = await room.call(name, args);
      const got = await form.evaluate(() => window.seen);
      assert.ok(!r.isError && got.includes(seen) && (await shows(form)) === "visible", `${name}: ${got} ${r.text}`);
    }
    await room.end();
  });

  test("E2 the person's text into a tab behind another: its field has no focus there and would take no mark, so the tab comes to the front first, and the hand's end empties what was typed", async () => {
    const form = await pageAt("/form");
    await form.evaluate(() => { const i = document.getElementById("name"); i.value = ""; i.focus(); });
    await (await pageAt("/next")).bringToFront();
    await until(async () => (await shows(form)) === "hidden", "the tab behind again");
    assert.equal(await form.evaluate(() => document.hasFocus()), false);
    const run = (code) => vm.runInContext(`(${code})`, vm.createContext({}))(form); // as the server runs it
    const field = () => form.evaluate(() => { const i = document.getElementById("name"); return [i.value, i.getAttribute("data-ac-kept"), i.getAttribute("autocomplete")]; });
    await run(CODE.text("a made-up code"));
    assert.deepEqual([await shows(form), await field()], ["visible", ["a made-up code", "", "off"]]);
    assert.match(await run(CODE.empty()), /:1:0:0:0:/); // one field, by its mark
    assert.deepEqual(await field(), ["", null, null]);
  });

  test("E3 a tab that shows is never brought again, and a hidden one with no other tab of its window showing is left where it is", async () => {
    const form = await pageAt("/form");
    const next = await pageAt("/next");
    let brought = 0;
    const real = form.bringToFront.bind(form);
    form.bringToFront = async () => void (brought++, await real());
    await next.bringToFront();
    await until(async () => (await shows(form)) === "hidden", "the tab behind again");
    assert.deepEqual([await toFront(form, FRONT_MS), await toFront(form, FRONT_MS), brought, await shows(form)], [true, false, 1, "visible"]);
    const cdp = await mine.newCDPSession(form);
    const { windowId } = await cdp.send("Browser.getWindowForTarget");
    await cdp.send("Browser.setWindowBounds", { windowId, bounds: { windowState: "minimized" } });
    await until(async () => (await shows(form)) === "hidden", "the window minimized");
    assert.deepEqual([await toFront(form, FRONT_MS), brought], [false, 1]); // every tab of its window hidden
    const [other] = await Promise.all([mine.waitForEvent("page"), cdp.send("Target.createTarget", { url: `${base}/next`, newWindow: true })]);
    await until(async () => (await shows(other)) === "visible", "the other window");
    assert.deepEqual([await toFront(form, FRONT_MS), brought], [false, 1]); // a tab of another window shows, and none of this one's
    assert.equal((await cdp.send("Browser.getWindowForTarget")).bounds.windowState, "minimized");
  });

  // The form in the one window, every other tab closed, and the room's server on it.
  async function afresh() {
    const form = await pageAt("/form");
    for (const p of mine.pages()) if (p !== form) await p.close();
    const cdp = await mine.newCDPSession(form);
    const { windowId } = await cdp.send("Browser.getWindowForTarget");
    const bounds = async (windowState) => void (await cdp.send("Browser.setWindowBounds", { windowId, bounds: { windowState } }));
    await bounds("normal");
    const room = await attached(true);
    await room.call("browser_navigate", { url: `${base}/form` });
    await until(async () => (await shows(form)) === "visible", "the form in front");
    const clicks = () => form.evaluate(() => seen.filter((s) => s === "click").length);
    return { form, room, cdp, bounds, clicks };
  }

  test("E4 a dialog open in the tab in front, whose page answers nothing until it is closed: a click, the mouse and the person's text are each made in their own call, the text marked and emptied, and nothing of them comes once it is closed", async () => {
    const { form, room, clicks } = await afresh();
    const opened = mine.waitForEvent("dialog");
    await room.call("browser_click", { target: "#asks" });
    const dialog = await opened;
    const asks = await pageAt("/asks");
    const behind = async () => {
      await asks.bringToFront();
      await until(async () => (await shows(form)) === "hidden", "the tab behind the one with the dialog");
    };
    const at = await form.evaluate(() => { const b = document.getElementById("press").getBoundingClientRect(); return { x: b.x + 5, y: b.y + 5 }; });
    for (const [n, name, args] of [[1, "browser_click", { target: "#press" }], [2, "browser_mouse", { ...at, on: "page" }]]) {
      await behind();
      const r = await room.call(name, args);
      assert.ok(!r.isError, `${name}: ${r.text}`);
      assert.deepEqual([await clicks(), await shows(form)], [n, "visible"], name);
    }
    await form.evaluate(() => document.getElementById("name").focus());
    await behind();
    const run = (code) => vm.runInContext(`(${code})`, vm.createContext({}))(form); // as the server runs it
    const field = () => form.evaluate(() => { const i = document.getElementById("name"); return [i.value, i.getAttribute("data-ac-kept"), i.getAttribute("autocomplete")]; });
    const late = new Promise((r) => setTimeout(r, 10_000, "no answer in 10 s").unref());
    assert.match(await Promise.race([run(CODE.text("a made-up code")), late]), /:ok:/);
    assert.deepEqual([await shows(form), await field()], ["visible", ["a made-up code", "", "off"]]);
    assert.match(await run(CODE.empty()), /:1:0:0:0:/); // one field, by its mark
    await dialog.dismiss();
    await asks.close();
    await new Promise((r) => setTimeout(r, 300));
    assert.deepEqual([await clicks(), await field()], [2, ["", null, null]]);
    await room.end();
  });

  test("E5 a link's new tab whose site has not answered, which is in no list of Playwright's, stands in front: the click in the tab behind it is made; in a minimized window it is left", async () => {
    const { form, room, cdp, bounds, clicks } = await afresh();
    await room.call("browser_click", { target: "#never" });
    await until(async () => (await shows(form)) === "hidden", "the tab behind the new one");
    assert.deepEqual(mine.pages(), [form]);
    const made = await room.call("browser_click", { target: "#press" });
    assert.ok(!made.isError, made.text);
    assert.deepEqual([await clicks(), await shows(form), mine.pages().length], [1, "visible", 1]);
    await bounds("minimized");
    await until(async () => (await shows(form)) === "hidden", "the window minimized");
    assert.equal(await toFront(form, FRONT_MS), false);
    assert.equal((await cdp.send("Browser.getWindowForTarget")).bounds.windowState, "minimized");
    await room.end();
  });
});
