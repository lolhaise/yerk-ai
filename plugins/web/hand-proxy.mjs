#!/usr/bin/env node
// The browser_ tools' hand, the tick and the mouse (lib/pwhand.mjs): a room's Playwright MCP server run behind it, over
// stdio, as Yerk runs a server whose rooms.toml table says hand = true or tick = true (with --no-hand when hand is not
// true: no browser_hand, the tick and browser_mouse alone; with --settle when it says settle = "log": the waits' shadow,
// lib/settle.mjs, each wait's line of numbers put in that file):
//   node plugins/web/hand-proxy.mjs [--private <private folder>] [--no-hand] [--settle <file>] -- <the server's command> [its args...]
// The server is this process's child, its stderr the room's; every message goes on as it came but browser_hand's and
// browser_mouse's, a result of the server's without the characters a screen does not show (lib/hidden.mjs), and before
// each click, typing or key of the room's the server's current tab comes to the front when another stands before it. The
// hand's settings are web.json's fetch section (browserHandListen, browserHandPort, browserHandPortCount,
// browserHandPublic, browserHandMinutes), as web_browser's are. It ends when either side does, the server's own exit
// status its own; at the room's end a live hand's end runs first, what the person typed emptied while the server still
// answers.
import { spawn } from "node:child_process";
import readline from "node:readline";
import { readSettings, section, where } from "./lib/common.mjs";
import { resolveSettings } from "./lib/fetch/util.js";
import { proxy } from "./lib/pwhand.mjs";
import { keepWait } from "./lib/settle.mjs";

const argv = process.argv.slice(2);
const at = argv.indexOf("--");
if (at < 0 || !argv[at + 1]) {
  process.stderr.write("usage: node plugins/web/hand-proxy.mjs [--private FOLDER] [--no-hand] [--settle FILE] -- COMMAND [ARGS...]\n");
  process.exit(2);
}
const own = argv.slice(0, at);
const here = where(own);
const { browserbaseApiKey, browserbaseProjectId, ...rest } = section(readSettings(here).conf, "fetch");
const child = spawn(argv[at + 1], argv.slice(at + 2), { stdio: ["pipe", "pipe", "inherit"] });
const line = (out) => (text) => out.write(`${text}\n`);
const hand = !own.includes("--no-hand");
const file = own.includes("--settle") ? own[own.indexOf("--settle") + 1] : "";
let told = false;
const settle = file && ((l) => {
  try {
    keepWait(file, l);
  } catch (err) {
    if (!told) process.stderr.write(`hand-proxy: the waits' lines could not be written (${err?.code || "error"})\n`);
    told = true;
  }
});
const p = proxy({ toClient: line(process.stdout), toServer: line(child.stdin), settings: resolveSettings(rest), worker: Boolean(here.worker), hand, settle: settle || null, front: true, tick: true, point: true });
child.stdin.on("error", () => {});
readline.createInterface({ input: process.stdin, crlfDelay: Infinity }).on("line", (l) => void p.client(l).catch(() => {})).on("close", async () => {
  await p.end("the room's session ended");
  child.stdin.end();
});
readline.createInterface({ input: child.stdout, crlfDelay: Infinity }).on("line", (l) => p.server(l));
child.on("error", (err) => {
  process.stderr.write(`hand-proxy: the server did not start: ${err.message}\n`);
  process.exit(1);
});
child.on("exit", async (code, sig) => {
  await p.end("the browser's server ended", { serverGone: true }); // the page went with it: nothing to empty or wait for
  process.exit(code ?? (sig ? 1 : 0));
});
for (const sig of ["SIGTERM", "SIGINT", "SIGHUP"]) process.on(sig, () => child.kill(sig));
