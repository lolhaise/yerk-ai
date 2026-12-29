// web_browser on a real engine, each one this machine has (playwright-core with its Chromium, and CloakBrowser's), a case
// skipped with its reason where the engine is missing: the network wall's pages through browse() itself, and scan on a
// two-step form. A loopback server stands in for a public site, jobs.test, which the wall's judge calls public by its port
// alone (the guard's lookup gives it a documentation address); a second loopback server is this machine's own service, and
// after each case it has had no request. Past the first page the early refusal by name is taken away, so the wall stands
// alone. Nothing leaves this machine.
import assert from "node:assert/strict";
import dns from "node:dns/promises";
import fs from "node:fs";
import http from "node:http";
import net from "node:net";
import { createRequire } from "node:module";
import os from "node:os";
import path from "node:path";
import { after, before, test } from "node:test";
import vm from "node:vm";
import { browse, challenge, closeBrowser, launch, scan } from "../lib/browser.mjs";
import { CODE, marked } from "../lib/pwhand.mjs";
import * as browserLib from "../lib/browser.mjs";
import * as pwLib from "../lib/pwhand.mjs";
import { localBrowserPresent } from "../lib/fetch/local.js";
import { resolveSettings } from "../lib/fetch/util.js";
import { judgeHost } from "../lib/wall.mjs";

const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "yerk-web-browser-"));
const GONE = /that page went on to a private address, which never opens here; the tab is closed/;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// playwright-core for the plain Chromium: this plug-in's own.
function playwrightCore() {
  try {
    const main = createRequire(import.meta.url).resolve("playwright-core");
    const esm = path.join(path.dirname(main), "index.mjs");
    return fs.existsSync(esm) ? esm : main;
  } catch {}
  return "";
}

// CloakBrowser's module is no default of the plug-in's: its case runs where YERK_WEB_CLOAK_MODULE names one (its binary where
// CloakBrowser's own CLOAKBROWSER_CACHE_DIR says).
const CLOAK = process.env.YERK_WEB_CLOAK_MODULE || "";
const ENGINES = ["chromium", "cloak"].map((engine) => {
  const settings = resolveSettings({}, { localBrowserEngine: engine, playwrightCorePath: engine === "chromium" ? playwrightCore() : "", localCloakModulePath: engine === "cloak" ? CLOAK : "", stateDir: path.join(TMP, "state") });
  const skip = engine === "cloak" && !CLOAK ? "set YERK_WEB_CLOAK_MODULE to CloakBrowser's module to run it" : `no ${engine} engine on this machine`;
  return { engine, settings, opts: localBrowserPresent(settings) ? {} : { skip } };
});

const WIZARD = `<div id="s1"><label>First name <input name="a"></label><label>Last name <input name="b"></label>
  <button type="button" onclick="s1.style.display='none';s2.style.display='block'">Continue</button></div>
  <div id="s2" style="display:none"><label>Phone <input name="c"></label><label>City <input name="d"></label></div>
  <div><label>Country <input name="e" oninput="if(this.value==='Other'){x.style.display='block'}"></label>
  <div id="x" style="display:none"><label>Which country <input name="f" value="prefilled"></label></div></div>`;

// A form with a reCAPTCHA as a page carries it: the widget's own box (304 by 78), its badge (256 by 60), and the picture
// challenge's frame (400 by 580) drawn off the page and hidden, as it waits; the send draws it 400 ms after its click,
// as a puzzle shown at submit is drawn once the page's script has asked its service. The frames' addresses are
// refused by the wall (the test's judge refuses every host but jobs.test, before any lookup): the probe reads the
// frame elements alone, so nothing leaves this machine.
const RC = "https://www.google.com/recaptcha/api2";
const CHECKS_PAGE = `<div><label>Full name <input name="n"></label>
  <button type="button" id="go">Submit application</button></div>
  <iframe title="reCAPTCHA" src="${RC}/anchor?k=x&size=normal" width="304" height="78"></iframe>
  <iframe title="reCAPTCHA" src="${RC}/anchor?k=x&size=invisible" width="256" height="60" style="position:fixed;bottom:14px;right:0"></iframe>
  <iframe id="bf" title="recaptcha challenge expires in two minutes" src="${RC}/bframe?k=x" width="400" height="580" style="position:absolute;top:-10000px;visibility:hidden"></iframe>
  <iframe id="clear" src="${RC}/bframe?k=y" width="400" height="580" style="opacity:0"></iframe>
  <script>go.onclick = () => setTimeout(() => { bf.style.top = "10px"; bf.style.visibility = "visible"; }, 400);</script>`;

const hits = [];
let S;
let P;
const servers = [];
async function listen(handler, host, port = 0) {
  const s = http.createServer(handler);
  await new Promise((resolve, reject) => s.once("error", reject).listen(port, host, resolve));
  servers.push(s);
  return s.address().port;
}
before(async () => {
  const secret = (req, res) => {
    hits.push(req.url);
    res.writeHead(200, { "content-type": "text/html", "access-control-allow-origin": "*" });
    res.end("<html><body>LOCAL-SECRET</body></html>");
  };
  S = await listen(secret, "127.0.0.1");
  await listen(secret, "::1", S).catch(() => {}); // the same service on [::1], where this machine has it
  const pages = {
    "/form": `<a href="/redirect">Next</a>`,
    "/frame": `<p>frame page</p><iframe src="http://127.0.0.1:${S}/frame"></iframe>`,
    "/fetch": `<script>fetch("http://127.0.0.1:${S}/fetch").then(r=>r.text()).then(t=>document.title="GOT "+t.slice(0,20)).catch(()=>document.title="ERR")</script>`,
    "/jsnav": `<script>setTimeout(()=>{location.href="http://127.0.0.1:${S}/jsnav"},50)</script><p>will move</p>`,
    "/img": `<img src="http://localhost:${S}/img-by-name"><img src="http://[::1]:${S}/img-v6">`,
    "/wizard": WIZARD,
    "/checks": CHECKS_PAGE,
  };
  P = await listen((req, res) => {
    if (req.url === "/redirect") {
      res.writeHead(302, { location: `http://127.0.0.1:${S}/redirect-hop` });
      return res.end();
    }
    const body = pages[req.url];
    res.writeHead(body ? 200 : 404, { "content-type": "text/html" });
    res.end(body ? `<html><head><title>public</title></head><body>${body}</body></html>` : "");
  }, "127.0.0.1");
});
after(async () => {
  await closeBrowser();
  for (const s of servers) s.close();
  fs.rmSync(TMP, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });     // its folder, up to 40 MB a run
});

// The seams: jobs.test is public at its port only, everything else is judged for real; the launch is the real one, kept.
function seams() {
  const seen = {};
  const deps = {
    lookup: async (h) => (h === "jobs.test" ? [{ address: "203.0.113.7", family: 4 }] : dns.lookup(h, { all: true })),
    judge: async (host, port) => (host === "jobs.test" ? (port === P ? { ok: true, address: "127.0.0.1" } : { ok: false }) : judgeHost(host)),
    launch: async (s, profile, wall) => (seen.ctx = await launch(s, profile, wall)),
  };
  return { seen, deps };
}

// A click of a test's own on another site's frame: the browser gives the mouse to the page around such a frame until it has drawn it, so
// the pointer goes to and fro over the place, nothing pressed, until the frame has it (20 s at most), and then the click.
const clickDrawn = async (page, x, y) => {
  const over = () => Boolean(document.querySelector("#recaptcha-anchor:hover"));
  for (let k = 0; k < 400; k++) {
    await page.mouse.move(x + (k % 2), y);
    if ((await Promise.all(page.frames().map((f) => f !== page.mainFrame() && f.evaluate(over).catch(() => false)))).some(Boolean)) break;
    await sleep(50);
  }
  await page.mouse.click(x, y);
};

for (const { engine, settings, opts } of ENGINES) {
  test(`${engine}: every connection of the room's browser goes through its wall: a redirect after a click, a frame, a fetch, the page's own navigation, a goto past every check, localhost and [::1]`, opts, async () => {
    await closeBrowser();
    const work = fs.mkdtempSync(path.join(TMP, "work-"));
    const { seen, deps } = seams();
    const call = (args) => browse(args, { work, settings, deps });
    const open = async (p) => {
      const out = await call({ action: "open", url: `http://jobs.test:${P}${p}` });
      assert.equal(typeof out, "string", JSON.stringify(out));
      return /in tab (\d+)/.exec(out)[1];
    };
    const t1 = await open("/form");
    await seen.ctx.unroute("**/*");
    const none = hits.length;
    // a click whose 302 leads to 127.0.0.1: refused at the wall, and the room's answer is the refusal with the tab closed
    const clicked = await call({ action: "click", tab: t1, label: "Next" });
    assert.match(clicked.refused ?? String(clicked), GONE);
    assert.match((await call({ action: "read", tab: t1 })).refused, /no tab/);
    assert.equal(hits.length, none, hits.join(" "));
    // a frame of 127.0.0.1 in a public page
    const t2 = await open("/frame");
    await sleep(500);
    assert.doesNotMatch(await call({ action: "read", tab: t2 }), /LOCAL-SECRET/);
    assert.equal(hits.length, none, hits.join(" "));
    // a public page's fetch to 127.0.0.1
    const t3 = await open("/fetch");
    await seen.ctx.pages().at(-1).waitForFunction(() => document.title !== "public"); // its script heard how the fetch went
    assert.match(await call({ action: "read", tab: t3 }), /title: ERR/);
    assert.equal(hits.length, none, hits.join(" "));
    // the page's own navigation to 127.0.0.1 after open: the next call is the refusal, the tab closed
    const t4 = await open("/jsnav");
    let next = await call({ action: "read", tab: t4 });
    for (let k = 0; k < 400 && !next.refused; k++) (await sleep(50), (next = await call({ action: "read", tab: t4 }))); // the page is read as it stands until it goes on
    assert.match(next.refused ?? "", GONE);
    assert.match((await call({ action: "fields", tab: t4 })).refused, /no tab/);
    assert.equal(hits.length, none, hits.join(" "));
    // a page's pictures from localhost by name and from [::1]
    await open("/img");
    await sleep(500);
    assert.equal(hits.length, none, hits.join(" "));
    // a goto the test makes past every check: 127.0.0.1, localhost by name, [::1]
    const raw = await seen.ctx.newPage();
    for (const u of [`http://127.0.0.1:${S}/direct-goto`, `http://localhost:${S}/localhost-by-name`, `http://[::1]:${S}/v6`]) {
      await raw.goto(u, { waitUntil: "domcontentloaded", timeout: 15000 }).catch(() => {});
      assert.doesNotMatch(await raw.evaluate(() => document.body?.innerText || "").catch(() => ""), /LOCAL-SECRET/, u);
      assert.equal(hits.length, none, `${u}: ${hits.join(" ")}`);
    }
    await closeBrowser();
  });

  test(`${engine}: scan numbers this scan's controls only: a step hidden in place, then a fill that reveals a field reads back its own value`, opts, async () => {
    await closeBrowser();
    const work = fs.mkdtempSync(path.join(TMP, "work-"));
    const { seen, deps } = seams();
    const call = (args) => browse(args, { work, settings, deps });
    const out = await call({ action: "open", url: `http://jobs.test:${P}/wizard` });
    const tab = /in tab (\d+)/.exec(out)[1];
    assert.match(await call({ action: "fill", tab, label: "First name", value: "Sam" }), /"First name": Sam\n/);
    assert.match(await call({ action: "click", tab, label: "Continue" }), /^web_browser clicked in tab \d+\n/);
    assert.match(await call({ action: "fill", tab, label: "Phone", value: "555-0100" }), /"Phone": 555-0100\n/);
    assert.match(await call({ action: "fill", tab, label: "City", value: "Springfield" }), /"City": Springfield\n/);
    assert.match(await call({ action: "fill", tab, label: "Country", value: "Other" }), /"Country": Other\n/);
    const page = seen.ctx.pages().find((p) => p.url().endsWith("/wizard"));
    const shown = await page.evaluate(scan);
    assert.ok(shown.some((c) => c.label === "Which country"));
    assert.equal(await page.evaluate(() => document.querySelectorAll("[data-yerk]").length), shown.length);
    assert.match(await call({ action: "fields", tab }), /text "Which country": prefilled/);
    await closeBrowser();
  });

  test(`${engine}: the check probe on a page: a hidden picture challenge, the widget's box, its badge and a see-through frame name nothing; the challenge drawn 400 ms after the send's click is named on that click, the form not gone`, opts, async () => {
    await closeBrowser();
    const work = fs.mkdtempSync(path.join(TMP, "work-"));
    const { seen, deps } = seams();
    deps.judge = async (host, port) => (host === "jobs.test" && port === P ? { ok: true, address: "127.0.0.1" } : { ok: false });
    const call = (args) => browse(args, { work, settings, deps });
    const out = await call({ action: "open", url: `http://jobs.test:${P}/checks` });
    const tab = /in tab (\d+)/.exec(out)[1];
    const page = seen.ctx.pages().find((p) => p.url().endsWith("/checks"));
    assert.equal(await page.evaluate(challenge), "");
    assert.doesNotMatch(await call({ action: "read", tab }), /robot check/);
    assert.match(await call({ action: "fill", tab, label: "Full name", value: "Sam Placeholder" }), /"Full name": Sam Placeholder\n/);
    const heard = /form check: ([0-9a-f]{8})/.exec(await call({ action: "fields", tab }))[1];
    const t0 = Date.now();
    const met = await call({ action: "click", tab, label: "Submit application", confirmed: true, heard });
    assert.match(met, new RegExp(`^web_browser clicked in tab ${tab}, the form's send, and a robot check stood up in front of it: the form has not gone\n`));
    assert.match(met, /a robot check stands in front of tab \d+: a reCAPTCHA picture challenge\./);
    assert.ok(Date.now() - t0 < settings.browserCheckWaitMs, `the click took ${Date.now() - t0} ms`);
    assert.equal(await page.evaluate(challenge), "a reCAPTCHA picture challenge");
    assert.match(await call({ action: "read", tab }), /a robot check stands in front of tab \d+: a reCAPTCHA picture challenge\./);
    // drawn but see-through, or the challenge's frame hidden again: nothing
    await page.evaluate(() => { bf.style.visibility = "hidden"; });
    assert.equal(await page.evaluate(challenge), "");
    assert.equal(hits.length, 0, hits.join(" "));
    await closeBrowser();
  });
}

// browser_hand's end on made-up pages (lib/pwhand.mjs): the exact code CODE.empty() gives, run as the browser's MCP server
// runs it (read in a context of its own, then called with the page) and read as the proxy reads it, after the person's
// tap and text went in by CODE.tap's and CODE.text's own code. The pages come from a loopback server under two names,
// 127.0.0.1 and localhost, two sites; nothing leaves this machine.
const TYPED_PW = "made-up-Secret-4417";
const TYPED_PW2 = "made-up-Other-2290";
const SWAP_JS = `window.swap = (id, type = "password") => { const o = document.getElementById(id); const n = document.createElement("input"); n.type = type; n.id = o.id; if (o.name) n.name = o.name; n.value = o.value; o.replaceWith(n); return n.value.length; };`;
const PW_PAGE = `<input type="password" id="pw" aria-label="Password"><script>${SWAP_JS}</script>`;
const inAttr = (s) => s.replace(/&/g, "&amp;").replace(/"/g, "&quot;");
// Pages served as XHTML (application/xhtml+xml), whose markup names its fields in lower case as the protocol then does;
// one with elements named input of another namespace beside its field, one of them with a prefix.
const OTHER_NS = "urn:made-up:other";
const XPAGES = {
  "/x-swap": `<input type="password" id="pw" aria-label="Password"/><script>//<![CDATA[\n${SWAP_JS}\n//]]></script>`,
  "/x-other": `<input type="password" id="pw" aria-label="Password"/><input xmlns="${OTHER_NS}" type="password" name="password"/><o:input xmlns:o="${OTHER_NS}" type="password" name="password">made-up other words</o:input>`,
};
// A page's own swap by a copy of the element (cloneNode), which copies every attribute the field had, the hand's too.
const CLONE_JS = `window.cloneSwap = (id, type) => { const o = document.getElementById(id); const c = o.cloneNode(true); if (type) c.type = type; o.replaceWith(c); return [c.getAttribute("autocomplete"), (c.value ?? c.textContent).length]; };`;
const TYPED_CODE = "246810";
const readField = (id) => { const e = document.getElementById(id); return [e.value, e.type, e.getAttribute("autocomplete"), document.querySelectorAll("[data-ac-kept]").length]; };
let W;
before(async () => {
  const pages = {
    "/swap": PW_PAGE,
    "/inner": PW_PAGE,
    "/frames": () => `<iframe id="same" srcdoc="${inAttr(PW_PAGE)}"></iframe><iframe id="other" src="http://localhost:${W}/inner"></iframe>`,
    "/shadow": `<div id="o"></div><div id="c"></div><script>
      const roots = { open: document.getElementById("o").attachShadow({ mode: "open" }), closed: document.getElementById("c").attachShadow({ mode: "closed" }) };
      for (const r of Object.values(roots)) r.innerHTML = '<input type="password" aria-label="Password">';
      window.field = (k) => roots[k].querySelector("input");
      window.swapAll = () => { for (const r of Object.values(roots)) { const o = r.querySelector("input"); const n = document.createElement("input"); n.type = "password"; n.value = o.value; o.replaceWith(n); } };</script>`,
    "/setter": `<input type="password" id="pw" aria-label="Password"><script>
      const d = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value");
      Object.defineProperty(HTMLInputElement.prototype, "value", { get: d.get, set() { throw new Error("this page's own setter refuses"); }, configurable: true });
      window.forget = () => window[Symbol.for("yerk.typed")]?.clear();</script>`,
    "/auto": `<input type="text" id="r" aria-label="Room field"><input type="text" id="p" aria-label="Person field">
      <input type="text" id="a" autocomplete="section-login Current-Password" aria-label="Shown password">
      <input type="text" id="o" inputmode="numeric" autocomplete="one-time-code" aria-label="Code">
      <script>window.fillIn = (v, c) => { document.getElementById("a").value = v; document.getElementById("o").value = c; };</script>`,
    "/named": `<form><input type="password" id="pw" name="newPassword" aria-label="New password">
      <label><input type="checkbox" name="show_password" value="shown"> Show</label>
      <input type="hidden" id="user-pwd" name="copy"><input type="text" name="passport" aria-label="Passport number"></form>
      <script>document.querySelector('[name="show_password"]').onchange = () => { const o = document.getElementById("pw"); const n = document.createElement("input"); n.type = "text"; n.id = "pw"; n.name = "newPassword"; n.value = o.value; o.replaceWith(n); document.getElementById("user-pwd").value = n.value; };</script>`,
    "/room": `<input type="password" id="rp" aria-label="Room password"><input type="text" id="p" aria-label="Person field">`,
    "/otp": `<input type="text" id="otp" inputmode="numeric" autocomplete="one-time-code" aria-label="Code"><script>${CLONE_JS}</script>`,
    "/show": `<input type="password" id="secret" aria-label="Secret"><script>${CLONE_JS}</script>`,
    "/flip": `<input type="password" id="secret" aria-label="Secret"><script>window.flip = () => { window[Symbol.for("yerk.typed")]?.clear(); const e = document.getElementById("secret"); e.type = "text"; return [e.getAttribute("autocomplete"), e.value.length]; };</script>`,
    "/copies": `<textarea id="t" aria-label="Note"></textarea><div id="c" contenteditable="true" aria-label="Editor" style="min-height:3em;border:1px solid"></div><script>${CLONE_JS}</script>`,
    "/away": `<input type="password" id="pw" aria-label="Password"><input type="text" id="p" aria-label="Other field"><div id="home"></div><script>
      const f = document.getElementById("pw"); f.addEventListener("blur", () => { window.held = f; f.remove(); });
      window.later = () => setTimeout(() => document.getElementById("home").append(window.held), 300);</script>`,
    "/gone": `<input type="text" id="p" aria-label="Person field">${["a", "b"].map((k) => `<iframe id="${k}" srcdoc="${inAttr(`<input type="password" id="pw" aria-label="Password"><script>document.getElementById("pw").onchange = () => parent.document.getElementById("${k === "a" ? "b" : "a"}")?.remove();</script>`)}"></iframe>`).join("")}`,
  };
  const serve = (req, res) => {
    if (XPAGES[req.url]) {
      res.writeHead(200, { "content-type": "application/xhtml+xml" });
      return res.end(`<?xml version="1.0" encoding="UTF-8"?>\n<html xmlns="http://www.w3.org/1999/xhtml"><head><title>made-up</title></head><body>${XPAGES[req.url]}</body></html>`);
    }
    const body = pages[req.url];
    res.writeHead(body ? 200 : 404, { "content-type": "text/html" });
    res.end(body ? `<!doctype html><html><head><title>made-up</title></head><body>${typeof body === "function" ? body() : body}</body></html>` : "");
  };
  W = await listen(serve, "127.0.0.1");
  await listen(serve, "::1", W).catch(() => {}); // localhost on [::1] too, where this machine has it
});

// A browser of the engine's own, its profile in this run's folder.
async function sweepBrowser(engine, settings) {
  const userDataDir = fs.mkdtempSync(path.join(TMP, "sweep-"));
  if (engine === "cloak") {
    process.env.CLOAKBROWSER_AUTO_UPDATE ??= "false";
    if (settings.localCloakCacheDir) process.env.CLOAKBROWSER_CACHE_DIR ??= settings.localCloakCacheDir;
    return (await import(settings.localCloakModulePath)).launchPersistentContext({ userDataDir, headless: true });
  }
  const pw = await import(settings.playwrightCorePath || "playwright-core");
  return pw.chromium.launchPersistentContext(userDataDir, { headless: true, executablePath: settings.localChromiumPath || undefined });
}
// The server's run of a code: the function read in a context of its own, called with the page; the answer as the proxy
// reads it, and the whole text the server would answer.
async function asServer(page, code) {
  const out = await vm.runInContext("(" + code + ")", vm.createContext({}))(page);
  const text = `### Ran Playwright code\n${code}\n### Result\n${JSON.stringify(out)}`;
  return { got: marked({ content: [{ type: "text", text }] }), text };
}
// The tick's look as the server runs it, read as the proxy reads it: an error its code throws, since the server rests half a
// second after code that returns.
async function lookedAt(page, code) {
  const err = await vm.runInContext("(" + code + ")", vm.createContext({}))(page).then((v) => assert.fail(`it returned (${v})`), (e) => e);
  return pwLib.looked(pwLib.thrown({ content: [{ type: "text", text: `### Error\n${err}` }], isError: true }));
}
// The person's tap on the element the page's own world names, then their text, through the hand's own code.
async function person(page, frame, find, text) {
  const box = await (await frame.evaluateHandle(find)).asElement().boundingBox();
  const tap = () => asServer(page, CODE.tap(box.x + box.width / 2, box.y + box.height / 2));
  await tap();
  if (text === undefined) return;
  // another site's frame takes a tap only once the browser has drawn it, which a person sees and this does not: again until it has the keyboard
  for (let k = 0; k < 25 && !(await frame.evaluate(() => document.hasFocus())); k++) (await sleep(80), await tap());
  await asServer(page, CODE.text(text));
}
// What was read off a page against what the page was made with, each number within a pixel: one engine gives 65.94 where another gives 66.
function drawnAt(got, want) {
  const near = (a, b) => (typeof b === "number" && typeof a === "number" && Math.abs(a - b) <= 1 ? b : Array.isArray(b) && Array.isArray(a) ? a.map((x, i) => near(x, b[i])) : a);
  const box = got?.box && want?.box ? { x: near(got.box.x, want.box.x), y: near(got.box.y, want.box.y) } : null;
  assert.deepEqual(box ? { ...got, box } : near(got, want), want);
}
const valueIn = (frame, find) => frame.evaluate(find);
const pwOf = () => document.getElementById("pw").value;

for (const { engine, settings, opts } of ENGINES) {
  const run = async (body) => {
    const context = await sweepBrowser(engine, settings);
    try {
      await body(context.pages()[0] ?? (await context.newPage()));
    } finally {
      await context.close();
    }
  };

  test(`${engine}: a hand's end empties a password field the page swapped for a new element holding what was typed, and counts it`, opts, () => run(async (page) => {
    await page.goto(`http://127.0.0.1:${W}/swap`);
    await person(page, page.mainFrame(), () => document.getElementById("pw"), TYPED_PW);
    assert.equal(await page.evaluate(() => window.swap("pw")), TYPED_PW.length);
    assert.equal(await valueIn(page.mainFrame(), pwOf), TYPED_PW);
    const { got } = await asServer(page, CODE.empty());
    assert.equal(await valueIn(page.mainFrame(), pwOf), "");
    assert.equal(got, "0:1:0:0");
  }));

  test(`${engine}: the same swap in a frame of its parent's process and in a second site's frame of its own: both emptied`, opts, () => run(async (page) => {
    await page.goto(`http://127.0.0.1:${W}/frames`);
    const same = page.frames().find((f) => f.url() === "about:srcdoc");
    const other = page.frames().find((f) => f.url() === `http://localhost:${W}/inner`);
    // the srcdoc frame is in its parent's document, the second site's in a process of its own
    await assert.rejects(page.context().newCDPSession(same), /does not have a separate CDP session/);
    await (await page.context().newCDPSession(other)).detach();
    await person(page, same, () => document.getElementById("pw"), TYPED_PW);
    await person(page, other, () => document.getElementById("pw"), TYPED_PW2);
    for (const f of [same, other]) await f.evaluate(() => window.swap("pw"));
    assert.deepEqual([await valueIn(same, pwOf), await valueIn(other, pwOf)], [TYPED_PW, TYPED_PW2]);
    const { got } = await asServer(page, CODE.empty());
    assert.equal(await valueIn(same, pwOf), "", "the srcdoc frame");
    assert.equal(await valueIn(other, pwOf), "", "the second site's frame");
    assert.equal(got, "0:2:0:0");
  }));

  test(`${engine}: a password field inside an open shadow root and one inside a closed root, each swapped: both emptied`, opts, () => run(async (page) => {
    await page.goto(`http://127.0.0.1:${W}/shadow`);
    const main = page.mainFrame();
    await person(page, main, () => window.field("open"), TYPED_PW);
    await person(page, main, () => window.field("closed"), TYPED_PW2);
    await page.evaluate(() => window.swapAll());
    assert.deepEqual(await page.evaluate(() => [window.field("open").value, window.field("closed").value]), [TYPED_PW, TYPED_PW2]);
    const { got } = await asServer(page, CODE.empty());
    assert.equal(await page.evaluate(() => window.field("open").value), "", "the open root");
    assert.equal(await page.evaluate(() => window.field("closed").value), "", "the closed root");
    assert.equal(got, "0:2:0:0");
  }));

  test(`${engine}: a page whose own value setter throws and whose script cleared the hand's marks: its password field is emptied by the sweep, and the call answers, so no blank`, opts, () => run(async (page) => {
    const at = `http://127.0.0.1:${W}/setter`;
    await page.goto(at);
    assert.equal(await page.evaluate(() => { try { document.getElementById("pw").value = "x"; return "set"; } catch { return "refused"; } }), "refused");
    await person(page, page.mainFrame(), () => document.getElementById("pw"), TYPED_PW);
    assert.equal(await page.evaluate(() => window[Symbol.for("yerk.typed")].size), 1);
    await page.evaluate(() => window.forget());
    assert.equal(await valueIn(page.mainFrame(), pwOf), TYPED_PW);
    const { got } = await asServer(page, CODE.empty());
    assert.equal(await valueIn(page.mainFrame(), pwOf), "");
    assert.equal(got, "0:1:0:0");
    assert.equal(page.url(), at);
  }));

  test(`${engine}: fields the page filled itself whose autocomplete names a password or a one-time code are emptied; a text field the room filled before the hand keeps its value`, opts, () => run(async (page) => {
    await page.goto(`http://127.0.0.1:${W}/auto`);
    await page.fill("#r", "made-up room value");
    await person(page, page.mainFrame(), () => document.getElementById("p"), "made-up person words");
    await page.evaluate(([v, c]) => window.fillIn(v, c), [TYPED_PW, "246810"]);
    const { got } = await asServer(page, CODE.empty());
    const read = () => page.evaluate(() => ["r", "p", "a", "o"].map((id) => document.getElementById(id).value));
    assert.deepEqual(await read(), ["made-up room value", "", "", ""]);
    assert.equal(got, "1:2:0:0");
  }));

  test(`${engine}: a show-password box the page swapped for plain text under a password name, and its hidden copy by id, are emptied and counted; the show box and a passport field the room filled keep theirs`, opts, () => run(async (page) => {
    await page.goto(`http://127.0.0.1:${W}/named`);
    await page.fill('[name="passport"]', "made-up passport X1234");
    const main = page.mainFrame();
    await person(page, main, () => document.getElementById("pw"), TYPED_PW);
    await person(page, main, () => document.querySelector('[name="show_password"]'));
    const read = () => page.evaluate(() => {
      const pw = document.getElementById("pw"), box = document.querySelector('[name="show_password"]');
      return [pw.type, pw.getAttribute("autocomplete"), pw.value, document.getElementById("user-pwd").value, box.checked, box.value, document.querySelector('[name="passport"]').value];
    });
    assert.deepEqual(await read(), ["text", null, TYPED_PW, TYPED_PW, true, "shown", "made-up passport X1234"]);
    const { got } = await asServer(page, CODE.empty());
    assert.deepEqual(await read(), ["text", null, "", "", true, "shown", "made-up passport X1234"]);
    assert.equal(got, "0:2:0:0");
  }));

  test(`${engine}: the emptying's answer is four numbers between the marks and no value of the page's: the marks' count, the sweep's, the frames not reached, and 1 only at about:blank`, opts, () => run(async (page) => {
    await page.goto(`http://127.0.0.1:${W}/frames`);
    const same = page.frames().find((f) => f.url() === "about:srcdoc");
    const other = page.frames().find((f) => f.url() === `http://localhost:${W}/inner`);
    await person(page, same, () => document.getElementById("pw"), TYPED_PW);
    await person(page, other, () => document.getElementById("pw"), TYPED_PW2);
    await same.evaluate(() => window.swap("pw"));
    const { got, text } = await asServer(page, CODE.empty());
    assert.match(got, /^[0-9]+:[0-9]+:[0-9]+:[01]$/);
    const [n, w, u, b] = got.split(":").map(Number);
    assert.deepEqual([n + w, w > 0, u, b], [2, true, 0, 0]);
    for (const v of [TYPED_PW, TYPED_PW2, "made-up"]) assert.ok(!text.includes(v), v);
    await page.goto("about:blank");
    assert.equal((await asServer(page, CODE.empty())).got, "0:0:0:1");
  }));

  test(`${engine}: a sweep the browser refuses partway, a frame gone under it, fails the whole call, so the proxy's blank follows`, opts, () => run(async (page) => {
    await page.goto(`http://127.0.0.1:${W}/gone`);
    await person(page, page.mainFrame(), () => document.getElementById("p"), "made-up person words");
    const frames = page.frames().filter((f) => f.url() === "about:srcdoc");
    assert.equal(frames.length, 2);
    // the page's own script fills both password fields; emptying either takes the other's frame away
    for (const f of frames) await f.evaluate((v) => (document.getElementById("pw").value = v), TYPED_PW);
    await assert.rejects(asServer(page, CODE.empty()), /Protocol error \(Page\.createIsolatedWorld\): No frame/);
  }));

  test(`${engine}: a password field the room filled before the hand, the person typing elsewhere: emptied and counted`, opts, () => run(async (page) => {
    await page.goto(`http://127.0.0.1:${W}/room`);
    await page.fill("#rp", "made-up-room-pass");
    await person(page, page.mainFrame(), () => document.getElementById("p"), "made-up person words");
    const { got } = await asServer(page, CODE.empty());
    assert.deepEqual(await page.evaluate(() => [document.getElementById("rp").value, document.getElementById("p").value]), ["", ""]);
    assert.equal(got, "1:1:0:0");
  }));

  test(`${engine}: T16: a page served as XHTML, whose fields the protocol names input in lower case, swapped its password field for a new element holding what was typed: emptied and counted`, opts, () => run(async (page) => {
    await page.goto(`http://127.0.0.1:${W}/x-swap`);
    assert.deepEqual(await page.evaluate(() => [document.contentType, document.getElementById("pw").nodeName]), ["application/xhtml+xml", "input"]);
    await person(page, page.mainFrame(), () => document.getElementById("pw"), TYPED_PW);
    assert.equal(await page.evaluate(() => window.swap("pw")), TYPED_PW.length);
    assert.equal(await valueIn(page.mainFrame(), pwOf), TYPED_PW);
    const { got } = await asServer(page, CODE.empty());
    assert.equal(await valueIn(page.mainFrame(), pwOf), "");
    assert.equal(got, "0:1:0:0");
  }));

  test(`${engine}: T16b: the same XHTML page with elements named input of another namespace beside its field: the call answers, the field emptied, no blank`, opts, () => run(async (page) => {
    const at = `http://127.0.0.1:${W}/x-other`;
    await page.goto(at);
    const others = (ns) => [...document.getElementsByTagNameNS(ns, "input")].map((e) => [e.nodeName, e.localName, e instanceof HTMLInputElement]);
    assert.deepEqual(await page.evaluate(others, OTHER_NS), [["input", "input", false], ["o:input", "input", false]]);
    await person(page, page.mainFrame(), () => document.getElementById("pw"), TYPED_PW);
    const { got } = await asServer(page, CODE.empty());
    assert.equal(await valueIn(page.mainFrame(), pwOf), "");
    assert.equal(got, "1:0:0:0");
    assert.equal(page.url(), at);
    assert.equal((await page.evaluate(others, OTHER_NS)).length, 2);
  }));

  test(`${engine}: T17: a one-time-code box (type text, no password name) the page swapped for its cloneNode copy, which carries the mark's autocomplete off: the copy emptied and counted, its autocomplete one-time-code again, no data-ac-kept left`, opts, () => run(async (page) => {
    await page.goto(`http://127.0.0.1:${W}/otp`);
    await person(page, page.mainFrame(), () => document.getElementById("otp"), TYPED_CODE);
    assert.deepEqual(await page.evaluate(() => window.cloneSwap("otp")), ["off", TYPED_CODE.length]);
    const { got } = await asServer(page, CODE.empty());
    assert.deepEqual(await page.evaluate(readField, "otp"), ["", "text", "one-time-code", 0]);
    assert.equal(got, "0:1:0:0");
  }));

  test(`${engine}: T18: a password field the page shows by a cloneNode copy as type text, with no autocomplete of its own and no password name: emptied and counted`, opts, () => run(async (page) => {
    await page.goto(`http://127.0.0.1:${W}/show`);
    await person(page, page.mainFrame(), () => document.getElementById("secret"), TYPED_PW);
    assert.deepEqual(await page.evaluate(() => window.cloneSwap("secret", "text")), ["off", TYPED_PW.length]);
    const { got } = await asServer(page, CODE.empty());
    assert.deepEqual(await page.evaluate(readField, "secret"), ["", "text", null, 0]);
    assert.equal(got, "0:1:0:0");
  }));

  test(`${engine}: T19: a page that clears the hand's marks and flips the same password field to type text, with no password name: emptied by the sweep`, opts, () => run(async (page) => {
    await page.goto(`http://127.0.0.1:${W}/flip`);
    await person(page, page.mainFrame(), () => document.getElementById("secret"), TYPED_PW);
    assert.deepEqual(await page.evaluate(() => window.flip()), ["off", TYPED_PW.length]);
    const { got } = await asServer(page, CODE.empty());
    assert.deepEqual(await page.evaluate(readField, "secret"), ["", "text", null, 0]);
    assert.equal(got, "0:1:0:0");
  }));

  test(`${engine}: T20: a textarea's cloneNode copy and a contenteditable's: both emptied and counted`, opts, () => run(async (page) => {
    const note = "made-up note words", words = "made-up editor words";
    await page.goto(`http://127.0.0.1:${W}/copies`);
    await person(page, page.mainFrame(), () => document.getElementById("t"), note);
    await person(page, page.mainFrame(), () => document.getElementById("c"), words);
    assert.deepEqual(await page.evaluate(() => [window.cloneSwap("t"), window.cloneSwap("c")]), [["off", note.length], [null, words.length]]);
    const { got } = await asServer(page, CODE.empty());
    assert.deepEqual(await page.evaluate(() => [document.getElementById("t").value, document.getElementById("c").textContent, document.querySelectorAll("[data-ac-kept]").length]), ["", "", 0]);
    assert.equal(got, "0:2:0:0");
  }));

  test(`${engine}: T21: a field the page takes out of the document on blur and puts back 300 ms after the end: empty when it is back`, opts, () => run(async (page) => {
    await page.goto(`http://127.0.0.1:${W}/away`);
    await person(page, page.mainFrame(), () => document.getElementById("pw"), TYPED_PW);
    await person(page, page.mainFrame(), () => document.getElementById("p"));
    assert.deepEqual(await page.evaluate(() => [document.getElementById("pw"), window.held.isConnected, window.held.value.length]), [null, false, TYPED_PW.length]);
    const { got } = await asServer(page, CODE.empty());
    assert.equal(got, "0:0:0:0");
    await page.evaluate(() => window.later());
    await page.waitForFunction(() => window.held.isConnected);
    assert.deepEqual(await page.evaluate(() => { const e = document.getElementById("pw"); return [e === window.held, e.isConnected, e.value]; }), [true, true, ""]);
  }));

  test(`${engine}: T22: a cloneNode copy the person types into again: at the end its autocomplete is the first field's own, never off`, opts, () => run(async (page) => {
    await page.goto(`http://127.0.0.1:${W}/otp`);
    await person(page, page.mainFrame(), () => document.getElementById("otp"), "2468");
    await page.evaluate(() => window.cloneSwap("otp"));
    await person(page, page.mainFrame(), () => document.getElementById("otp"), "10");
    assert.equal((await page.evaluate(readField, "otp"))[0].length, 6);
    const { got } = await asServer(page, CODE.empty());
    assert.deepEqual(await page.evaluate(readField, "otp"), ["", "text", "one-time-code", 0]);
    assert.equal(got, "1:0:0:0");
  }));

  // T10, the tick's look on a real page: a made-up host's form whose reCAPTCHA box frame is served at reCAPTCHA's own path
  // through page.route (every other request refused, so nothing leaves this machine), a box that checks itself on a click.
  test(`${engine}: T10: the tick's look finds a reCAPTCHA box's centre on a real page, the proxy's look reads the same, one click there checks it, and the look then says passed`, opts, () => run(async (page) => {
    const { tickFrame, tickLook, tickOnce, tickShown } = browserLib;
    await page.route("**/*", (r) => r.abort());
    await page.route("https://jobs.test/apply", (r) => r.fulfill({ contentType: "text/html", body: `<body style="margin:0"><p>Apply</p><textarea name="g-recaptcha-response" style="display:none"></textarea><iframe src="${RC}/anchor?k=x&size=normal" width="304" height="78" style="position:absolute;left:40px;top:100px;border:0"></iframe><iframe src="${RC}/anchor?k=y&size=normal" width="304" height="78" style="position:absolute;left:40px;top:300px;border:0;visibility:hidden"></iframe></body>` }));
    await page.route(`${RC}/anchor**`, (r) => r.fulfill({ contentType: "text/html", body: `<body style="margin:0"><span id="recaptcha-anchor" role="checkbox" aria-checked="false" tabindex="0" style="position:absolute;left:12px;top:24px;width:28px;height:28px;background:#ddd" onclick="this.setAttribute('aria-checked','true')"></span></body>` }));
    await page.goto("https://jobs.test/apply");
    await page.waitForFunction(() => document.querySelectorAll("iframe").length === 2);
    await Promise.all(page.frames().filter((f) => f !== page.mainFrame()).map((f) => f.waitForSelector("#recaptcha-anchor")));
    const origin = await page.evaluate(() => performance.timeOrigin);
    const look = () => tickLook(page, tickFrame, tickShown, challenge);
    drawnAt(await look(), { key: `${origin} https://jobs.test/apply`, box: { x: 66, y: 138 }, passed: false, round: false, away: false });
    drawnAt(await lookedAt(page, CODE.look()), { key: encodeURIComponent(`${origin} https://jobs.test/apply`), box: { x: 66, y: 138 }, passed: false, round: false, away: false });
    const tapped = new Set();
    const t = await tickOnce({ look, tap: (x, y) => clickDrawn(page, x, y), tapped });
    assert.equal(t.line, "Yerk ticked the robot check's box on this page once, one real click, and it passed: the page's answer field holds a value. Press the form's send again.");
    assert.deepEqual([...tapped], [`${origin} https://jobs.test/apply`]);
    const shown = page.frames().find((f) => f.url().includes("k=x"));
    assert.equal(await shown.evaluate(() => document.getElementById("recaptcha-anchor").getAttribute("aria-checked")), "true");
    assert.deepEqual(await look(), { key: `${origin} https://jobs.test/apply`, box: null, passed: true, round: false, away: false });
    assert.equal(await tickOnce({ look, tap: (x, y) => clickDrawn(page, x, y), tapped }), null);
  }));

  // The tick's scroll on a real page: T10's page made long (a block 3000 px high before its box frame, the frame at the
  // page's bottom, below the window): the plain look, web_browser's and the proxy's, takes no box, says it is
  // away and scrolls nothing; tickOnce scrolls the frame into the window (as far as the page goes: the frame at the
  // window's bottom, its last 78 points), clicks once at the box's centre there, and the look then says passed.
  test(`${engine}: tick scroll T5: a box at the bottom of a long page, below the window: tickOnce scrolls it into view, clicks once at its centre, and the look then says passed`, opts, () => run(async (page) => {
    const { tickFrame, tickLook, tickOnce, tickShown } = browserLib;
    await page.route("**/*", (r) => r.abort());
    await page.route("https://jobs.test/apply", (r) => r.fulfill({ contentType: "text/html", body: `<body style="margin:0"><p style="margin:0;height:20px">Apply</p><textarea name="g-recaptcha-response" style="display:none"></textarea><div style="height:3000px"></div><iframe src="${RC}/anchor?k=x&size=normal" width="304" height="78" style="display:block;margin-left:40px;border:0"></iframe></body>` }));
    await page.route(`${RC}/anchor**`, (r) => r.fulfill({ contentType: "text/html", body: `<body style="margin:0"><span id="recaptcha-anchor" role="checkbox" aria-checked="false" tabindex="0" style="position:absolute;left:12px;top:24px;width:28px;height:28px;background:#ddd" onclick="this.setAttribute('aria-checked','true')"></span></body>` }));
    await page.goto("https://jobs.test/apply");
    await page.waitForFunction(() => document.querySelectorAll("iframe").length === 1);
    await Promise.all(page.frames().filter((f) => f !== page.mainFrame()).map((f) => f.waitForSelector("#recaptcha-anchor")));
    const key = `${await page.evaluate(() => performance.timeOrigin)} https://jobs.test/apply`;
    const look = (scroll) => tickLook(page, tickFrame, tickShown, challenge, scroll);
    assert.deepEqual(await look(false), { key, box: null, passed: false, round: false, away: true });
    assert.deepEqual(await lookedAt(page, CODE.look()), { key: encodeURIComponent(key), box: null, passed: false, round: false, away: true });
    const high = await page.evaluate(() => innerHeight); // 720 on the plug-in's Chromium, its own on CloakBrowser
    drawnAt(await page.evaluate(() => [scrollY, document.querySelector("iframe").getBoundingClientRect().top]), [0, 3020]);
    const taps = [];
    const tapped = new Set();
    const t = await tickOnce({ look, tap: (x, y) => (taps.push([x, y]), clickDrawn(page, x, y)), tapped });
    drawnAt(await page.evaluate(() => [scrollY, document.querySelector("iframe").getBoundingClientRect().top]), [3098 - high, high - 78]);
    drawnAt(taps, [[66, high - 40]]);
    assert.equal(t?.line, "Yerk ticked the robot check's box on this page once, one real click, and it passed: the page's answer field holds a value. Press the form's send again.");
    assert.deepEqual([...tapped], [key]);
    const shown = page.frames().find((f) => f.url().includes("k=x"));
    assert.equal(await shown.evaluate(() => document.getElementById("recaptcha-anchor").getAttribute("aria-checked")), "true");
    assert.deepEqual(await look(false), { key, box: null, passed: true, round: false, away: false });
  }));

  // A dead frame on a real page: its loopback server takes the request and never answers, so nothing asked of it is ever answered. The box in the frame
  // beside it is found, by web_browser's look and by the proxy's, and the dead one is asked once on this load and once on the next.
  test(`${engine}: a frame whose server never answers holds the tick's look a second, once a load, and the box beside it is found`, opts, () => run(async (page) => {
    const { tickFrame, tickLook, tickShown } = browserLib;
    const socks = new Set();
    const mute = net.createServer((s) => (socks.add(s), s.on("error", () => {})));
    await new Promise((go) => mute.listen(0, "127.0.0.1", go));
    try {
      const at = await listen((_, res) => (res.writeHead(200, { "content-type": "text/html" }), res.end(`<body style="margin:0"><iframe src="http://localhost:${mute.address().port}/never"></iframe><iframe src="${RC}/anchor?k=x&size=normal" width="304" height="78" style="position:absolute;left:40px;top:100px;border:0"></iframe></body>`)), "127.0.0.1");
      await page.route((u) => !["127.0.0.1", "localhost"].includes(u.hostname), (r) => r.abort());
      await page.route(`${RC}/anchor**`, (r) => r.fulfill({ contentType: "text/html", body: `<body style="margin:0"><span id="recaptcha-anchor" role="checkbox" aria-checked="false" style="position:absolute;left:12px;top:24px;width:28px;height:28px"></span></body>` }));
      const asks = [];
      for (const load of [1, 2]) {
        const before = socks.size;
        await page.goto(`http://127.0.0.1:${at}/apply`, { waitUntil: "commit" });
        await page.waitForFunction(() => document.querySelectorAll("iframe").length === 2);
        const frames = () => page.frames().filter((f) => f !== page.mainFrame());
        for (const t0 = Date.now(); frames().length < 2 || !frames().some((f) => f.url().includes("k=x")) || socks.size === before; await sleep(20)) assert.ok(Date.now() - t0 < 20000, "the frames did not come");
        await frames().find((f) => f.url().includes("k=x")).waitForSelector("#recaptcha-anchor");
        const dead = frames().find((f) => !f.url().includes("k=x"));
        const real = dead.evaluate.bind(dead);
        dead.evaluate = (...a) => (asks.push(load), real(...a));
        const looks = [() => tickLook(page, tickFrame, tickShown, challenge), () => lookedAt(page, CODE.look()), () => tickLook(page, tickFrame, tickShown, challenge)];
        for (const look of looks) {
          let timer;
          const { box } = await Promise.race([look(), new Promise((_, no) => (timer = setTimeout(() => no(new Error("the look never ended")), 20000)))]).finally(() => clearTimeout(timer));
          drawnAt([box?.x, box?.y], [66, 138]);
        }
      }
      assert.deepEqual(asks, [1, 2]);
    } finally {
      for (const s of socks) s.destroy();
      mute.close();
    }
  }));

  // The mouse on a real page (CODE.point, the code the proxy sends for browser_mouse): a made-up drawing board, one
  // picture in another site's frame with no element in it to name, both pages through page.route (every other request
  // refused, so nothing leaves this machine). A drag read off a picture twice the window's size is pressed, followed and
  // let go at the scaled points inside the frame; a picture of another shape and a point off it press nothing; the
  // page's own points go in as they are.
  test(`${engine}: the mouse: a drag by points read off a picture twice the window's size is pressed, followed and let go inside another site's frame, and another shape or a point off it presses nothing`, opts, () => run(async (page) => {
    await page.setViewportSize({ width: 800, height: 600 });
    await page.route("**/*", (r) => r.abort());
    await page.route("https://boards.test/draw", (r) => r.fulfill({ contentType: "text/html", body: `<body style="margin:0"><p>Draw</p><iframe src="https://pictures.test/board" width="400" height="300" style="position:absolute;left:100px;top:80px;border:0"></iframe></body>` }));
    await page.route("https://pictures.test/board", (r) => r.fulfill({ contentType: "text/html", body: `<body style="margin:0"><canvas id="board" width="400" height="300" style="display:block"></canvas><script>window.heard = { down: [], moves: 0, up: [], twice: [] }; const b = document.getElementById("board"); b.addEventListener("mousedown", (e) => heard.down.push([e.clientX, e.clientY, e.button])); b.addEventListener("mousemove", (e) => { window.over = true; if (e.buttons === 1) heard.moves++; }); b.addEventListener("mouseup", (e) => heard.up.push([e.clientX, e.clientY, e.button])); b.addEventListener("dblclick", (e) => heard.twice.push([e.clientX, e.clientY]));</script></body>` }));
    await page.goto("https://boards.test/draw");
    await page.waitForFunction(() => document.querySelectorAll("iframe").length === 1);
    const board = page.frames().find((f) => f !== page.mainFrame());
    await board.waitForSelector("#board");
    const heard = () => board.evaluate(() => window.heard);
    const point = async (args) => (await asServer(page, pwLib.CODE.point(args))).got;
    // another site's frame gets the mouse only once the browser has drawn it, which a person sees and this does not: to and fro over it, nothing pressed, until it hears
    for (let k = 0; k < 250 && !(await board.evaluate(() => window.over)); k++) (await page.mouse.move(150 + (k % 2), 150), await sleep(20));
    // a picture 16 by 9 of a window that is 4 by 3 now, and a point off the picture: nothing reaches the board
    assert.equal(await point({ action: "drag", x: 300, y: 300, tx: 700, ty: 500, pw: 1600, ph: 900 }), "moved:800:600");
    assert.equal(await point({ action: "drag", x: 300, y: 300, tx: 1700, ty: 500, pw: 1600, ph: 1200 }), "off:800:600");
    assert.deepEqual(await heard(), { down: [], moves: 0, up: [], twice: [] });
    // the drag: 300, 300 on the picture is 150, 150 of the page and 50, 70 of the frame; 700, 500 is 350, 250 and 250, 170
    assert.equal(await point({ action: "drag", x: 300, y: 300, tx: 700, ty: 500, pw: 1600, ph: 1200 }), "ok:800:600:150:150:350:250");
    const dragged = await heard();
    assert.deepEqual([dragged.down, dragged.up, dragged.twice], [[[50, 70, 0]], [[250, 170, 0]], []]);
    assert.ok(dragged.moves >= 2 && dragged.moves <= pwLib.STEPS, `the board heard ${dragged.moves} held moves`);
    // a drag of two legs, by down and up, the page's own points as they are
    assert.equal(await point({ action: "down", x: 120, y: 100 }), "ok:800:600:120:100:120:100");
    assert.equal(await point({ action: "move", x: 300, y: 100 }), "ok:800:600:300:100:300:100");
    assert.equal(await point({ action: "up", x: 300, y: 300 }), "ok:800:600:300:300:300:300");
    const legs = await heard();
    assert.deepEqual([legs.down.at(-1), legs.up.at(-1)], [[20, 20, 0], [200, 220, 0]]);
    assert.ok(legs.moves > dragged.moves);
    // a double click at 300, 200 of the page is 200, 120 of the frame
    assert.equal(await point({ action: "click", x: 300, y: 200, count: 2 }), "ok:800:600:300:200:300:200");
    assert.deepEqual((await heard()).twice, [[200, 120]]);
  }));

  // The measure on a real page (CODE.size, the code the proxy sends when a picture of the window came as a file and
  // its answer holds none to read): the window's own picture taken as a server takes it, of which the first 24 bytes
  // alone come back. Read as any picture's, they give the size of the picture a server saves of the same window, in the
  // page's points or the screen's own pixels as the call asked and whatever kind the saved one is; never the whole page's.
  test(`${engine}: the mouse: the measure of a picture that came as a file is the size of the window's own picture taken the same way, and no more than its first 24 bytes`, opts, () => run(async (page) => {
    await page.setViewportSize({ width: 800, height: 600 });
    await page.route("**/*", (r) => r.abort());
    await page.route("https://boards.test/tall", (r) => r.fulfill({ contentType: "text/html", body: `<body style="margin:0"><p style="height:3000px">Draw</p></body>` }));
    await page.goto("https://boards.test/tall");
    for (const scale of ["css", "device"]) {
      const { got } = await asServer(page, pwLib.CODE.size(scale));
      assert.equal(Buffer.from(got, "base64").length, 24, scale);
      const saved = await page.screenshot({ type: "jpeg", quality: 90, scale }); // as a server saves its picture of the window
      assert.deepEqual(pwLib.pictureSize(got), pwLib.pictureSize(saved.toString("base64")), scale);
    }
    assert.deepEqual(pwLib.pictureSize((await asServer(page, pwLib.CODE.size())).got), { w: 800, h: 600 });
  }));
}
