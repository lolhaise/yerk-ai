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
import { createRequire } from "node:module";
import os from "node:os";
import path from "node:path";
import { after, before, test } from "node:test";
import { browse, challenge, closeBrowser, launch, scan } from "../lib/browser.mjs";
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
    await sleep(700);
    assert.match(await call({ action: "read", tab: t3 }), /title: ERR/);
    assert.equal(hits.length, none, hits.join(" "));
    // the page's own navigation to 127.0.0.1 after open: the next call is the refusal, the tab closed
    const t4 = await open("/jsnav");
    await sleep(900);
    assert.match((await call({ action: "read", tab: t4 })).refused ?? "", GONE);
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
