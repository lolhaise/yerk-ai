// web_browser on a real Chrome (chrome.mjs): each room's own profile folder and debug port on the PC, the flags it starts
// with, its wall, the room's own Chrome left by an ended process closed first, one a live process holds refused, and the
// refusals before any start. A stand-in Chrome in a temp folder writes DevToolsActivePort as Chrome does and answers on
// its port; nothing starts a browser, nothing leaves this machine.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { launch } from "../lib/browser.mjs";
import http from "node:http";
import { CHROME_FLAGS, bridgeCommand, chromeArgs, chromeProfile, launchChrome, portRange, reachOf, winPath } from "../lib/chrome.mjs";
import { DEFAULTS, resolveSettings } from "../lib/fetch/util.js";
import { NO_CHROME, webBrowser } from "../lib/tools.mjs";

const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "yerk-web-chrome-"));
const WALL = { server: "http://127.0.0.1:41999", port: 41999 };
const toWin = (p) => `C:${p.replaceAll("/", "\\")}`;
let ids = 0;

// The PC as the tests see it: the Chromes answering, by port, each with its browser's own id; spawn starts one.
function pc(profiles, extra = {}) {
  const up = new Map();
  const spawned = [];
  const sent = [];
  const deps = {
    toWin,
    sleep: async () => {},
    fetch: async (url) => {
      const port = Number(new URL(url).port);
      if (!up.has(port)) throw new Error("ECONNREFUSED");
      return { json: async () => ({ webSocketDebuggerUrl: `ws://127.0.0.1:${port}${up.get(port)}` }) };
    },
    spawn: (cmd, args) => {
      spawned.push({ cmd, args });
      const dir = args.find((a) => a.startsWith("--user-data-dir=")).slice(16).replace(/^C:/, "").replaceAll("\\", "/");
      const port = Number(args.find((a) => a.startsWith("--remote-debugging-port=")).slice(24));
      const at = `/devtools/browser/id-${++ids}`;
      up.set(port, at);
      fs.writeFileSync(path.join(dir, "DevToolsActivePort"), `${port}\n${at}`);
      return { on() {}, unref() {} };
    },
    connect: async (url) => {
      const port = Number(new URL(url).port);
      const ctx = { pages: () => [], close: async () => {} };
      return {
        url,
        contexts: () => [ctx],
        newBrowserCDPSession: async () => ({
          send: async (method, params) => {
            sent.push({ url, method, params });
            if (method === "Browser.close") up.delete(port);
          },
        }),
        close: async () => {},
      };
    },
    ...extra,
  };
  const settings = { browserEngine: "chrome", browserChromePath: path.join(TMP, "chrome.exe"), browserChromeProfiles: profiles, browserChromePort: 9300, browserChromePortCount: 4 };
  return { up, spawned, sent, deps, settings };
}

test("a room's Chrome is a real one on a profile of its own: its folder named by the room, its own port, its wall", async () => {
  const root = fs.mkdtempSync(path.join(TMP, "pc-"));
  const box = pc(root);
  const ctx = await launchChrome(box.settings, WALL, { room: "room-a", deps: box.deps });
  assert.equal(box.spawned.length, 1);
  const { cmd, args } = box.spawned[0];
  assert.equal(cmd, box.settings.browserChromePath);
  assert.ok(args.includes(`--user-data-dir=${toWin(path.join(root, "room-a"))}`));
  assert.ok(args.includes("--remote-debugging-port=9300"));
  assert.ok(args.includes(`--proxy-server=${WALL.server}`) && args.includes("--proxy-bypass-list=<-loopback>"));
  assert.ok(args.includes("--force-webrtc-ip-handling-policy=disable_non_proxied_udp"));
  assert.equal(args.some((a) => /^--(headless|enable-automation)/.test(a)), false);
  // the connection goes to the browser its own profile names, and a page saves nothing on the PC's disk
  assert.match(box.sent[0].url, /^ws:\/\/127\.0\.0\.1:9300\/devtools\/browser\/id-\d+$/);
  assert.deepEqual(box.sent[0].params, { behavior: "deny" });
  // closing the room's browser quits its Chrome, the profile kept
  await ctx.close();
  assert.equal(box.sent.at(-1).method, "Browser.close");
  assert.equal(box.up.size, 0);
  assert.ok(fs.statSync(path.join(root, "room-a")).isDirectory());
});

test("two rooms get two profiles and two ports: a port another Chrome answers on is skipped", async () => {
  const root = fs.mkdtempSync(path.join(TMP, "pc-"));
  const box = pc(root);
  box.up.set(9300, "/devtools/browser/someone-else");
  await launchChrome(box.settings, WALL, { room: "room-a", deps: box.deps });
  await launchChrome(box.settings, WALL, { room: "room-b", deps: box.deps });
  const dirs = box.spawned.map((s) => s.args.find((a) => a.startsWith("--user-data-dir=")));
  const ports = box.spawned.map((s) => s.args.find((a) => a.startsWith("--remote-debugging-port=")));
  assert.deepEqual(ports, ["--remote-debugging-port=9301", "--remote-debugging-port=9302"]);
  assert.notEqual(dirs[0], dirs[1]);
  box.up.set(9303, "/devtools/browser/another");
  await assert.rejects(launchChrome(box.settings, WALL, { room: "room-c", deps: box.deps }), /a Chrome answers on every port of browserChromePort's range \(9300 to 9303\)/);
});

test("the room's own Chrome left by an ended process is closed before the start; one a live process holds refuses", async () => {
  const root = fs.mkdtempSync(path.join(TMP, "pc-"));
  const box = pc(root, { alive: () => false });
  await launchChrome(box.settings, WALL, { room: "room-a", deps: box.deps });
  const first = box.spawned[0].args.find((a) => a.startsWith("--remote-debugging-port="));
  fs.writeFileSync(path.join(root, "room-a", "yerk-holder"), "999999\n");
  await launchChrome(box.settings, { server: "http://127.0.0.1:42000", port: 42000 }, { room: "room-a", deps: box.deps });
  assert.equal(box.sent.filter((s) => s.method === "Browser.close").length, 1);
  assert.equal(box.spawned.length, 2);
  // its own port again, on this process's wall
  assert.equal(box.spawned[1].args.find((a) => a.startsWith("--remote-debugging-port=")), first);
  assert.ok(box.spawned[1].args.includes("--proxy-server=http://127.0.0.1:42000"));
  fs.writeFileSync(path.join(root, "room-a", "yerk-holder"), "999999\n");
  const held = pc(root, { alive: () => true });
  held.up = box.up;
  held.deps.fetch = box.deps.fetch;
  await assert.rejects(launchChrome(held.settings, WALL, { room: "room-a", deps: held.deps }), /another process of this room holds its Chrome/);
  assert.equal(held.spawned.length, 0);
});

test("no profiles folder, a room no folder can take, a folder off the PC's drive or no Chrome: refused before any start", async () => {
  const root = fs.mkdtempSync(path.join(TMP, "pc-"));
  const box = pc(root);
  for (const room of ["", ".", "..", "a/b", "c:d"]) assert.throws(() => chromeProfile(box.settings, room, toWin), /no name a profile folder of its own can take/);
  assert.throws(() => chromeProfile({}, "room-a", toWin), /browserChromeProfiles names no folder/);
  assert.equal(winPath("/mnt/d/Data/rooms/room-a"), "D:\\Data\\rooms\\room-a");
  assert.throws(() => winPath("/srv/rooms"), /under \/mnt\/<drive>\//);
  await assert.rejects(launchChrome({ ...box.settings, browserChromePath: "" }, WALL, { room: "room-a", deps: box.deps }), /browserChromePath names no Chrome/);
  assert.throws(() => chromeArgs("C:\\p", 9300, {}), /never starts without its wall/);
  assert.equal(box.spawned.length, 0);
});

test("a Chrome that never opens its debug port is said, and nothing is driven", async () => {
  const root = fs.mkdtempSync(path.join(TMP, "pc-"));
  const box = pc(root, { spawn: () => ({ on() {}, unref() {} }) });
  await assert.rejects(launchChrome({ ...box.settings, browserChromeStartMs: 1000 }, WALL, { room: "room-a", deps: box.deps }), /did not open its debug port in 1 s/);
  assert.equal(box.sent.length, 0);
});

test("browserEngine chrome is read from web.json, launch takes it, and open says what is not set up", async () => {
  assert.equal(DEFAULTS.browserEngine, "");
  assert.equal(DEFAULTS.browserChromePath, "");
  assert.equal(DEFAULTS.browserChromeProfiles, "");
  const s = resolveSettings({ browserEngine: "chrome", browserChromePort: 9400, browserChromePortCount: 2 }, { stateDir: path.join(TMP, "state") });
  assert.equal(s.browserEngine, "chrome");
  assert.deepEqual(portRange(s), [9400, 9401]);
  assert.equal(resolveSettings({ browserEngine: "firefox" }, { stateDir: path.join(TMP, "state") }).browserEngine, "");
  const root = fs.mkdtempSync(path.join(TMP, "pc-"));
  const box = pc(root);
  const ctx = await launch(box.settings, path.join(TMP, "unused"), WALL, { room: "room-a", deps: box.deps });
  assert.equal(typeof ctx.close, "function");
  assert.equal(box.spawned.length, 1);
  assert.ok(CHROME_FLAGS.length > 0);
  const at = { private: path.join(TMP, "no-private"), work: path.join(TMP, "work"), room: "room-a" };
  const r = await webBrowser({ action: "open", url: "https://forms.example.org/apply" }, { deps: { settingsOverrides: { browserEngine: "chrome", stateDir: path.join(TMP, "state") } }, at });
  assert.equal(r.isError, true);
  assert.equal(r.content[0].text, NO_CHROME);
});

test("the bridge: each connection rides a process of its own piped to the PC's loopback port, and closes with the browser", async () => {
  const [ps, args] = bridgeCommand("/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe", 9301);
  assert.equal(ps, "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe");
  assert.deepEqual(args.slice(0, 4), ["-NoLogo", "-NoProfile", "-NonInteractive", "-Command"]);
  assert.match(args[4], /TcpClient\('127\.0\.0\.1',9301\)/);
  assert.equal((args[4].match(/\d+\.\d+\.\d+\.\d+/g) || []).every((a) => a === "127.0.0.1"), true);
  // a stand-in Chrome's debug port, and a stand-in for the PowerShell that pipes its stdin and stdout to it
  const chrome = http.createServer((req, res) => res.end(JSON.stringify({ webSocketDebuggerUrl: `ws://${req.headers.host}/devtools/browser/abc-1` })));
  await new Promise((r) => chrome.listen(0, "127.0.0.1", r));
  const pipe = 'const s=require("net").connect(+process.argv[1],"127.0.0.1");process.stdin.pipe(s);s.pipe(process.stdout);s.on("close",()=>process.exit(0));';
  const ran = [];
  const reach = reachOf({ browserChromeHost: "198.51.100.9" }, { bridge: (port) => (ran.push(port), [process.execPath, ["-e", pipe, String(port)]]) });
  const at = await reach.at(chrome.address().port);
  assert.match(at, /^127\.0\.0\.1:\d+$/);
  const body = await (await fetch(`http://${at}/json/version`)).json();
  assert.equal(body.webSocketDebuggerUrl, `ws://${at}/devtools/browser/abc-1`);
  assert.deepEqual(ran, [chrome.address().port]);
  await reach.close();
  await assert.rejects(fetch(`http://${at}/json/version`));
  chrome.close();
  // with no bridge named, the box reaches the port at browserChromeHost itself
  assert.equal(await reachOf({ browserChromeHost: "198.51.100.9" }).at(9300), "198.51.100.9:9300");
});
