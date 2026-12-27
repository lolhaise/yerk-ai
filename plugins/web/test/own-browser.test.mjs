// The install's own-browser list (ownBrowserHosts, lib/fetch/util.js): a site on it is read only in the owner's own browser,
// so no door of this add-on reads it. The page (the ladder) and the picture refuse it before any rung, the key's check,
// site memory, the keeper's pause, the cooldown and the rate slot; nothing leaves this machine for it and no file of its
// state changes. Every rung is one of the fetch code's own seams, counted; the Browserbase key is made up, every host is an
// .example name, the keeper is a made-up one, and nothing here reaches the network.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import http from "node:http";
import { after, test } from "node:test";
import { browse, closeBrowser, scan } from "../lib/browser.mjs";
import { MONEY } from "../lib/common.mjs";
import { runImage } from "../lib/fetch/image.js";
import { describeWall, runFetchPlus, WALLS } from "../lib/fetch/ladder.js";
import { judgeRendered, _test as local } from "../lib/fetch/local.js";
import { DEFAULTS, flushPending, ownBrowserHost, resolveSettings } from "../lib/fetch/util.js";
import { keeperOf, spawned } from "../lib/sites.mjs";
import { webFetch, webImage } from "../lib/tools.mjs";
import { judgeHost, OWN_REFUSAL, REFUSAL, startWall } from "../lib/wall.mjs";

const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "yerk-own-browser-test-"));
after(() => fs.rmSync(TMP, { recursive: true, force: true }));
const HOUR = 3600000;
const WHAT = "This site is on the install's own-browser list (ownBrowserHosts): no rung of this tool reads it, on this machine or at Browserbase.";
const NEXT = "In an owner room, open the page in the owner's own browser with the hands plug-in; in any other room, say that this site is not read from here. Do not call web_fetch, web_image or web_browser on this site again.";
const WORDS = Array.from({ length: 160 }, (_, i) => `The made-up page's line ${i} says what the page is about and where it sits.`).join(" ");
const ARTICLE = `<!doctype html><html><head><title>A made-up page</title></head><body><article><h1>A made-up page</h1><p>${WORDS}</p></article></body></html>`;
const CF = fs.readFileSync(new URL("./fixtures/cf-g2.html", import.meta.url), "utf8");
const html = (body, status = 200) => new Response(body, { status, headers: { "content-type": "text/html; charset=utf-8" } });
const json = (obj, status = 200) => new Response(JSON.stringify(obj), { status, headers: { "content-type": "application/json" } });
// A small png: its first bytes, then filler, as a picture's own bytes.
const PNG = Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13, 0x49, 0x48, 0x44, 0x52, 0, 0, 0, 2, 0, 0, 0, 2, 8, 2, 0, 0, 0]), Buffer.alloc(64, 1)]);
const png = () => new Response(PNG, { status: 200, headers: { "content-type": "image/png" } });
let n = 0;

// Every file under a folder, by its path, with its bytes: a state folder before and after a call.
function files(dir) {
  const out = {};
  const walk = (d) => {
    for (const e of fs.existsSync(d) ? fs.readdirSync(d, { withFileTypes: true }) : []) {
      const p = path.join(d, e.name);
      if (e.isDirectory()) walk(p);
      else out[path.relative(dir, p)] = fs.readFileSync(p).toString("base64");
    }
  };
  walk(dir);
  return out;
}
const rows = (state) => (fs.existsSync(path.join(state, "calls.jsonl")) ? fs.readFileSync(path.join(state, "calls.jsonl"), "utf8").trim().split("\n").filter(Boolean).map((l) => JSON.parse(l)) : []);

// The ladder on its seams, each counted: F1 (the plain fetch), F2 (this machine's browser), F3 (the solver), and every
// Browserbase call (deps.fetchImpl: a usage sync, a Fetch rung, a session). `own` is the fetch section's list.
function rig({ own = ["listed.example"], f1 = () => html(ARTICLE), f2 = null, keeper = null, key = true, overrides = {} } = {}) {
  const seen = { f1: 0, f2: 0, f3: 0, bb: 0, f1Urls: [], bbUrls: [] };
  const state = path.join(TMP, `state-${++n}`);
  const deps = {
    keeper,
    localFetchImpl: async (u) => (seen.f1++, seen.f1Urls.push(String(u)), f1(String(u))),
    localBrowserRung: async ({ url }) => (seen.f2++, f2 ? f2(url) : { rung: "F2", ok: false, wall: "challenge", verdict: "challenge", outcome: "challenge:fixture", status: 403, ms: 3, next: "BB" }),
    trawlFetchImpl: async () => {
      seen.f3++;
      throw Object.assign(new TypeError("fetch failed"), { cause: { code: "ECONNREFUSED" } });
    },
    fetchImpl: async (u) => {
      seen.bb++;
      seen.bbUrls.push(String(u));
      return String(u).endsWith("/v1/fetch") ? json({ statusCode: 200, headers: { "content-type": "text/html" }, content: ARTICLE, contentType: "text/html" }) : json({}, 404);
    },
    ...(key ? { credentials: { apiKey: "made-up-key", projectId: "made-up-project" } } : {}),
    settingsOverrides: { l3Enabled: false, ...overrides },
  };
  const read = (url, ctx = {}) => {
    local.resetGuards();
    return runFetchPlus({ url }, { config: { stateDir: state, ownBrowserHosts: own } }, ctx, deps);
  };
  const image = (url) => {
    local.resetGuards();
    return runImage({ url, settings: resolveSettings({ stateDir: state, ownBrowserHosts: own }, deps.settingsOverrides), creds: deps.credentials, deps });
  };
  const none = () => assert.deepEqual([seen.f1, seen.f2, seen.f3, seen.bb], [0, 0, 0, 0], `a seam was called: ${JSON.stringify(seen)}`);
  return { seen, read, image, state, deps, none };
}
const OK_F2 = (url) => ({ rung: "F2", ok: true, status: 200, finalUrl: url, ctype: "text/html", ex: { title: "Read by the browser", content: WORDS }, ms: 3, outcome: "ok" });

// A made-up keeper (as test/sites.test.mjs makes one): its now.json in a folder of its own, one family of .example
// suffixes, its command a node script that writes its arguments down.
function keeperWith({ paused = 0 } = {}) {
  const dir = path.join(TMP, `keeper-${++n}`);
  fs.mkdirSync(path.join(dir, "sites"), { recursive: true });
  fs.writeFileSync(path.join(dir, "sites", "now.json"), JSON.stringify({ off: false, families: { wrenboard: { suffixes: ["wrenboard.example"], kept: false, paused_until: paused ? new Date(paused).toISOString() : null, yield_until: null, pace_s: 4 } } }));
  const script = path.join(dir, "made-up-keeper.mjs");
  fs.writeFileSync(script, `import fs from "node:fs";\nfs.appendFileSync(${JSON.stringify(path.join(dir, "args.jsonl"))}, JSON.stringify(process.argv.slice(2)) + "\\n");\n`);
  return { dir, keeper: { ...keeperOf({ state: dir, room: "made-up-room" }, {}), command: [process.execPath, script], tail: [] } };
}

// ---- D1: the setting and its one helper ------------------------------------------------------------------------------

test("ownBrowserHosts ships empty; a list from settings is trimmed, lowered, its leading *. or . and its trailing dot dropped; anything but a list is the default", () => {
  assert.deepEqual(DEFAULTS.ownBrowserHosts, []);
  assert.deepEqual(resolveSettings({}).ownBrowserHosts, []);
  assert.deepEqual(resolveSettings({ ownBrowserHosts: [" Listed.Example ", "*.wild.example", ".dot.example", "trail.example.", "", "  ", 7, null, "."] }).ownBrowserHosts, ["listed.example", "wild.example", "dot.example", "trail.example"]);
  assert.deepEqual(resolveSettings({ ownBrowserHosts: "listed.example" }).ownBrowserHosts, []);
  assert.deepEqual(resolveSettings({ ownBrowserHosts: { a: "listed.example" } }).ownBrowserHosts, []);
});

test("ownBrowserHost: a listed name, a host under it and the host with a trailing dot are listed; a name that only ends with the same letters, or an empty list, is not", () => {
  const s = resolveSettings({ ownBrowserHosts: ["listed.example"] });
  assert.equal(ownBrowserHost(s, "listed.example"), true);
  assert.equal(ownBrowserHost(s, "jobs.listed.example"), true);
  assert.equal(ownBrowserHost(s, "a.b.listed.example"), true);
  assert.equal(ownBrowserHost(s, "listed.example."), true);
  assert.equal(ownBrowserHost(s, "jobs.listed.example."), true);
  assert.equal(ownBrowserHost(s, "LISTED.Example"), true);
  assert.equal(ownBrowserHost(s, "notlisted.example"), false);
  assert.equal(ownBrowserHost(s, "listed.example.org"), false);
  assert.equal(ownBrowserHost(s, "example"), false);
  assert.equal(ownBrowserHost(s, ""), false);
  assert.equal(ownBrowserHost(resolveSettings({}), "listed.example"), false);
  assert.equal(ownBrowserHost(resolveSettings({ ownBrowserHosts: [] }), "listed.example"), false);
  assert.equal(ownBrowserHost({}, "listed.example"), false);
  assert.equal(ownBrowserHost({ ownBrowserHosts: ["Listed.Example."] }, "listed.example"), true); // a list not yet resolved reads the same
});

// ---- D2: a page ---------------------------------------------------------------------------------------------------------

test("a page on a listed site reaches no seam: no plain fetch, no browser, no solver, no Browserbase; the answer names the wall with both of its sentences whole", async () => {
  const r = rig();
  const p = await r.read("https://listed.example/jobs/9");
  r.none();
  assert.equal(p.extractor, "fetch-plus:failed:own_browser_only");
  assert.equal(p.title, "fetch-plus: own_browser_only");
  assert.equal(p.warning, "fetch-plus wall=own_browser_only rungs=none");
  assert.deepEqual(p.paid, []);
  const lines = p.text.split("\n");
  assert.equal(lines[0], "fetch-plus could not read this page. wall=own_browser_only host=listed.example rungs=none retry=no");
  assert.ok(lines.includes(`What stopped it: ${WHAT}`), p.text);
  assert.ok(lines.includes("Rungs tried: none."), p.text);
  assert.ok(lines.includes(`Next move: ${NEXT}`), p.text);
  assert.deepEqual(describeWall("own_browser_only"), [WHAT, "no", NEXT]);
  assert.deepEqual(describeWall("own_browser_only", true), [WHAT, "no", NEXT]);
  assert.ok(WALLS.includes("own_browser_only"));
  // a host under a listed name, the same
  const sub = await r.read("https://careers.listed.example/apply");
  assert.equal(sub.extractor, "fetch-plus:failed:own_browser_only");
  r.none();
});

test("a refused page leaves one call-log row (the wall, an empty trail) and the site memory, cooldown and rate files byte for byte as they were", async () => {
  // first, the list empty: the site climbs and its state is written (F1 met a check, F2 read it: a cooldown, a memory, a rate slot)
  const open = rig({ own: [], f1: () => html(CF, 403), f2: OK_F2 });
  assert.equal((await open.read("https://listed.example/jobs/9")).extractor, "fetch-plus:F2");
  await flushPending();
  const state = open.state;
  for (const f of ["local-cooldown.json", "local-rate.json", "calls.jsonl"]) assert.ok(fs.existsSync(path.join(state, f)), f);
  assert.match(fs.readFileSync(path.join(state, "local-cooldown.json"), "utf8"), /listed\.example/);
  const before = files(state);
  const rowsBefore = rows(state).length;
  // then the same site listed, on the same state folder
  const r = rig({ f1: () => html(CF, 403), f2: OK_F2 });
  r.deps.settingsOverrides = { ...r.deps.settingsOverrides };
  local.resetGuards();
  const p = await runFetchPlus({ url: "https://listed.example/jobs/9" }, { config: { stateDir: state, ownBrowserHosts: ["listed.example"] } }, {}, r.deps);
  await flushPending();
  r.none();
  assert.equal(p.extractor, "fetch-plus:failed:own_browser_only");
  const now = files(state);
  const { "calls.jsonl": calls0, ...rest0 } = before;
  const { "calls.jsonl": calls1, ...rest1 } = now;
  assert.deepEqual(rest1, rest0, "a state file changed");
  assert.equal(rows(state).length, rowsBefore + 1);
  const { ts, ms, ...row } = rows(state).at(-1);
  assert.deepEqual(row, { host: "listed.example", rung: "none", outcome: "fail", wall: "own_browser_only", status: null, rungs: "" });
  assert.ok(Buffer.from(calls1, "base64").toString().startsWith(Buffer.from(calls0, "base64").toString()));
  // a fresh state folder: the call log's row and nothing else
  const fresh = rig();
  await fresh.read("https://listed.example/jobs/9");
  await flushPending();
  assert.deepEqual(Object.keys(files(fresh.state)), ["calls.jsonl"]);
});

test("l3FirstHosts naming the site with l3Enabled on, no key with the free rungs off, and a trailing dot after its name: still no rung, and own_browser_only, never no_key", async () => {
  const l3 = rig({ overrides: { l3Enabled: true, l3FirstHosts: ["listed.example"] } });
  assert.equal((await l3.read("https://listed.example/p/1")).extractor, "fetch-plus:failed:own_browser_only");
  l3.none();
  const bare = rig({ key: false, overrides: { localEnabled: false } });
  const p = await bare.read("https://listed.example/p/1");
  assert.equal(p.extractor, "fetch-plus:failed:own_browser_only");
  bare.none();
  // the same call off the list is no_key: the list stands above the key's check
  const offList = rig({ own: [], key: false, overrides: { localEnabled: false } });
  assert.equal((await offList.read("https://listed.example/p/1")).extractor, "fetch-plus:failed:no_key");
  const dot = rig();
  const d = await dot.read("https://listed.example./p/1");
  assert.equal(d.extractor, "fetch-plus:failed:own_browser_only");
  assert.equal((await dot.read("https://WWW.Listed.Example./p/1")).extractor, "fetch-plus:failed:own_browser_only");
  dot.none();
});

test("a listed host whose family the made-up keeper has paused: no rung, Browserbase's seam untouched, the keeper's command never run; with the list emptied it starts at Browserbase as today", async () => {
  const k = keeperWith({ paused: Date.now() + HOUR });
  const s0 = spawned.count;
  const r = rig({ own: ["north.wrenboard.example"], keeper: k.keeper, f1: () => html(CF, 403) });
  const p = await r.read("https://north.wrenboard.example/jobs/9");
  assert.equal(p.extractor, "fetch-plus:failed:own_browser_only");
  r.none();
  assert.equal(spawned.count, s0);
  // the list emptied: the keeper's rule, unchanged (no free rung, Browserbase at once)
  const open = rig({ own: [], keeper: k.keeper, f1: () => html(CF, 403) });
  assert.equal((await open.read("https://north.wrenboard.example/jobs/9")).extractor, "fetch-plus:L1");
  assert.deepEqual([open.seen.f1, open.seen.f2, open.seen.f3], [0, 0, 0]);
  assert.ok(open.seen.bb > 0);
  assert.equal(fs.existsSync(path.join(k.dir, "args.jsonl")), false);
});

test("a listed host in an unpaused family: the keeper is told nothing; with the list emptied its free rung's check is told as today", async () => {
  const k = keeperWith();
  const s0 = spawned.count;
  const r = rig({ own: ["wrenboard.example"], keeper: k.keeper, f1: () => html(CF, 403), f2: OK_F2 });
  assert.equal((await r.read("https://north.wrenboard.example/jobs/9")).extractor, "fetch-plus:failed:own_browser_only");
  r.none();
  assert.equal(spawned.count, s0);
  const open = rig({ own: [], keeper: k.keeper, f1: () => html(CF, 403), f2: OK_F2 });
  assert.equal((await open.read("https://north.wrenboard.example/jobs/9")).extractor, "fetch-plus:F2");
  assert.equal(spawned.count, s0 + 1);
});

test("with the list emptied a site climbs as before, and a site off the list climbs as before beside a listed one", async () => {
  const open = rig({ own: [] });
  const p = await open.read("https://listed.example/jobs/9");
  assert.equal(p.extractor, "fetch-plus:F1");
  assert.equal(open.seen.f1, 1);
  const beside = rig({ own: ["listed.example"], f1: () => html(CF, 403), f2: OK_F2 });
  const q = await beside.read("https://notlisted.example/jobs/9");
  assert.equal(q.extractor, "fetch-plus:F2");
  assert.deepEqual([beside.seen.f1, beside.seen.f2], [1, 1]);
  assert.match(q.text, /made-up page's line 3/);
});

test("through web_fetch: the room's text carries the wall and its next move, the same in a room told what a call cost and in one not told, with no word of price in it", async () => {
  const priv = path.join(TMP, `private-${++n}`);
  fs.mkdirSync(path.join(priv, "secrets"), { recursive: true });
  fs.writeFileSync(path.join(priv, "web.json"), JSON.stringify({ fetch: { ownBrowserHosts: ["listed.example"] } }));
  fs.writeFileSync(path.join(priv, "secrets", "browserbase.key"), "made-up-key\n");
  const r = rig();
  const { localFetchImpl, localBrowserRung, trawlFetchImpl, fetchImpl } = r.deps;
  const texts = [];
  for (const told of [true, false]) {
    const state = path.join(TMP, `tools-state-${++n}`);
    const at = { private: priv, state, web: path.join(state, "web"), room: "made-up-room", told };
    local.resetGuards();
    const t = (await webFetch({ url: "https://listed.example/jobs/9" }, { deps: { localFetchImpl, localBrowserRung, trawlFetchImpl, fetchImpl, keeper: null }, at })).content[0].text;
    assert.equal(t.split("\n")[0], "web_fetch could not read https://listed.example/jobs/9: wall own_browser_only, rungs none.");
    assert.ok(t.split("\n").includes(`What stopped it: ${WHAT}`), t);
    assert.ok(t.split("\n").includes(`Next move: ${NEXT}`), t);
    assert.deepEqual(Object.keys(files(state)), [path.join("web", "fetch", "calls.jsonl")], "no spend row, no state file but the call log");
    texts.push(t.replace(/id="[0-9a-f]+"/g, 'id="x"'));
  }
  r.none();
  assert.equal(texts[0], texts[1]);
  assert.doesNotMatch(texts[1], MONEY);
});

// ---- D2: a picture ------------------------------------------------------------------------------------------------------

test("a picture on a listed site: the same refusal with no seam called, the wall's words, a trailing dot the same; a site off the list as before", async () => {
  const r = rig({ f1: () => png() });
  const p = await r.image("https://img.listed.example/a.png");
  r.none();
  assert.equal(p.ok, false);
  assert.equal(p.wall, "own_browser_only");
  assert.equal(p.rungs, "");
  assert.deepEqual(p.paid, []);
  const { ts, ms, ...row } = rows(r.state).at(-1);
  assert.deepEqual(row, { host: "img.listed.example", tool: "web_image", rung: "none", outcome: "fail", wall: "own_browser_only", status: null, rungs: "" });
  assert.equal((await r.image("https://img.listed.example./a.png")).wall, "own_browser_only");
  r.none();
  await flushPending();
  assert.deepEqual(Object.keys(files(r.state)), ["calls.jsonl"]);
  const off = await r.image("https://img.notlisted.example/a.png");
  assert.equal(off.ok, true);
  assert.equal(off.rung, "F1");
  assert.equal(r.seen.f1, 1);
  // through web_image: the wall's own words, the same in both kinds of room
  const priv = path.join(TMP, `private-${++n}`);
  fs.mkdirSync(path.join(priv, "secrets"), { recursive: true });
  fs.writeFileSync(path.join(priv, "web.json"), JSON.stringify({ fetch: { ownBrowserHosts: ["listed.example"] } }));
  fs.writeFileSync(path.join(priv, "secrets", "browserbase.key"), "made-up-key\n");
  const said = [];
  for (const told of [true, false]) {
    const state = path.join(TMP, `tools-state-${++n}`);
    const at = { private: priv, state, web: path.join(state, "web"), room: "made-up-room", told, work: path.join(state, "work") };
    const q = rig({ f1: () => png() });
    const out = await webImage({ url: "https://img.listed.example/a.png" }, { deps: { localFetchImpl: q.deps.localFetchImpl, fetchImpl: q.deps.fetchImpl }, at });
    q.none();
    const t = out.content.map((c) => c.text ?? "").join("\n");
    assert.equal(t, `web_image could not save https://img.listed.example/a.png: wall own_browser_only, rungs none.\nWhat stopped it: ${WHAT}\nNext move: ${NEXT}`);
    said.push(t);
  }
  assert.equal(said[0], said[1]);
  assert.doesNotMatch(said[1], MONEY);
});

// ---- D5: the room's own browser -----------------------------------------------------------------------------------------
// A stand-in browser (as test/browser.test.mjs makes one, copied, never imported): each goto and each launch written down,
// a page's address moved by `redirect` (url -> where it lands) or by a click, its text in `view`.
const PUBLIC = async () => [{ address: "203.0.113.7", family: 4 }];
const OWN_BROWSER = (what) => `web_browser did not open ${what}: this site is on the install's own-browser list (ownBrowserHosts). ${NEXT}`;
function standIn({ redirect = {}, text = "Apply for the role", onClick = null } = {}) {
  const gotos = [];
  const launched = [];
  const handlers = {};
  let wallPort = 0;
  // the wall's own check before the browser is handed out (browser.mjs proveWall): sent to the wall as a proxy request
  const viaProxy = (url) => new Promise((resolve) => {
    const r = http.request({ host: "127.0.0.1", port: wallPort, path: url }, (res) => {
      res.resume();
      resolve({ status: () => res.statusCode, headers: () => res.headers });
    });
    r.on("error", () => resolve(null));
    r.end();
  });
  const pages = [];
  const view = { text, title: "A made-up form" };
  const controls = [{ i: 0, kind: "link", tag: "a", type: "a", label: "Where it goes", name: "", id: "", autocomplete: "", required: false, value: "" }];
  const makePage = () => {
    const page = {
      at: "",
      shut: false,
      async goto(url) {
        if (wallPort && url.startsWith(`http://127.0.0.1:${wallPort}/`)) return viaProxy(url);
        if (url !== "about:blank") gotos.push(url);
        this.at = redirect[url] ?? url;
        return null;
      },
      url() { return this.at; },
      async title() { return view.title; },
      async evaluate(fn, arg) {
        if (fn === scan) return structuredClone(controls);
        return arg === undefined ? view.text : view.text.trim() === arg;
      },
      locator() {
        return { click: async () => onClick?.(page, view) };
      },
      on(ev, fn) { (this.ons ??= {})[ev] = fn; },
      isClosed() { return this.shut; },
      async close() {
        this.shut = true;
        this.ons?.close?.();
      },
    };
    pages.push(page);
    return page;
  };
  const ctx = {
    async route() {},
    on(ev, fn) { handlers[ev] = fn; },
    async newPage() {
      const p = makePage();
      handlers.page?.(p);
      return p;
    },
    pages: () => pages.filter((p) => !p.shut),
    async close() { handlers.close?.(); },
  };
  // the wall the browser started with, kept so a test can send a request through it as the browser would
  const launch = async (settings, profile, wall) => (launched.push({ profile, wall }), (wallPort = wall.port), ctx);
  return { gotos, launched, pages, view, deps: { launch, lookup: PUBLIC } };
}
const roomWork = () => fs.mkdtempSync(path.join(TMP, "room-work-"));
const LISTED = { ownBrowserHosts: ["listed.example"] };

test("web_browser: an open of a listed host is refused in words before anything else: no browser started for a fresh room, no tab, no keeper's tell, no request", async () => {
  await closeBrowser();
  const work = roomWork();
  const k = keeperWith();
  const b = standIn();
  const s0 = spawned.count;
  const url = "https://apply.wrenboard.example/form/3";
  const r = await browse({ action: "open", url }, { work, settings: { ownBrowserHosts: ["wrenboard.example"] }, deps: { ...b.deps, keeper: k.keeper } });
  assert.deepEqual(r, { refused: OWN_BROWSER(url) });
  const dot = await browse({ action: "open", url: "https://apply.wrenboard.example./form/3" }, { work, settings: { ownBrowserHosts: ["wrenboard.example"] }, deps: { ...b.deps, keeper: k.keeper } });
  assert.deepEqual(dot, { refused: OWN_BROWSER("https://apply.wrenboard.example./form/3") });
  assert.deepEqual([b.launched.length, b.pages.length, b.gotos.length], [0, 0, 0]);
  assert.equal(fs.existsSync(path.join(work, "browser")), false);
  assert.equal(spawned.count, s0);
  assert.equal(fs.existsSync(path.join(k.dir, "args.jsonl")), false);
  await closeBrowser();
});

test("web_browser: a tab that a redirect, a link or the page's own navigation takes to a listed host is closed and the call refused in the same words, none of its page read", async () => {
  // a redirect at the open
  await closeBrowser();
  const b = standIn({ redirect: { "https://jobs.example.org/go": "https://www.listed.example/landing" }, text: "A listed page that says quokka" });
  const r = await browse({ action: "open", url: "https://jobs.example.org/go" }, { work: roomWork(), settings: LISTED, deps: b.deps });
  assert.deepEqual(Object.keys(r), ["refused"]);
  assert.equal(r.refused.replace(/^web_browser did not open the page tab \d+ went/, "web_browser did not open the page tab N went"), OWN_BROWSER("the page tab N went on to (the tab is closed)"));
  assert.doesNotMatch(JSON.stringify(r), /quokka|landing/);
  assert.equal(b.pages[0].shut, true);
  // a link clicked
  await closeBrowser();
  const work = roomWork();
  const c = standIn({ onClick: (page, view) => ((page.at = "https://listed.example./after-the-link"), (view.text = "A listed page that says quokka")) });
  const out = await browse({ action: "open", url: "https://jobs.example.org/apply" }, { work, settings: LISTED, deps: c.deps });
  const tab = /in tab (\d+)/.exec(out)[1];
  const clicked = await browse({ action: "click", tab, label: "Where it goes" }, { work, settings: LISTED, deps: c.deps });
  assert.deepEqual(clicked, { refused: OWN_BROWSER(`the page tab ${tab} went on to (the tab is closed)`) });
  assert.doesNotMatch(JSON.stringify(clicked), /quokka|after-the-link/);
  assert.equal(c.pages[0].shut, true);
  assert.match((await browse({ action: "read", tab }, { work, settings: LISTED, deps: c.deps })).refused, /no tab/);
  // the page's own navigation, met before a read
  const out2 = await browse({ action: "open", url: "https://jobs.example.org/apply" }, { work, settings: LISTED, deps: c.deps });
  const tab2 = /in tab (\d+)/.exec(out2)[1];
  c.pages.at(-1).at = "https://jobs.listed.example/moved";
  c.view.text = "A listed page that says quokka";
  const read = await browse({ action: "read", tab: tab2 }, { work, settings: LISTED, deps: c.deps });
  assert.deepEqual(read, { refused: OWN_BROWSER(`the page tab ${tab2} went on to (the tab is closed)`) });
  assert.equal(c.pages.at(-1).shut, true);
  await closeBrowser();
});

test("web_browser: a host off the list opens as before beside a listed one, and with the list emptied the listed host opens", async () => {
  await closeBrowser();
  const b = standIn();
  const work = roomWork();
  assert.match(await browse({ action: "open", url: "https://notlisted.example/apply" }, { work, settings: LISTED, deps: b.deps }), /^web_browser opened https:\/\/notlisted\.example\/apply in tab \d+/);
  assert.match(await browse({ action: "open", url: "https://listed.example/apply" }, { work, settings: { ownBrowserHosts: [] }, deps: b.deps }), /^web_browser opened https:\/\/listed\.example\/apply in tab \d+/);
  assert.match(await browse({ action: "open", url: "https://listed.example/apply" }, { work, settings: {}, deps: b.deps }), /^web_browser opened https:\/\/listed\.example\/apply in tab \d+/);
  assert.deepEqual(b.gotos, ["https://notlisted.example/apply", "https://listed.example/apply", "https://listed.example/apply"]);
  await closeBrowser();
});

async function served(handler) {
  const srv = http.createServer(handler);
  await new Promise((r) => srv.listen(0, "127.0.0.1", r));
  return srv;
}
function viaWall(port, target) {
  return new Promise((resolve) => {
    const r = http.request({ host: "127.0.0.1", port, path: target, headers: { host: new URL(target).host } }, (res) => {
      let body = "";
      res.on("data", (d) => (body += d));
      res.on("end", () => resolve({ status: res.statusCode, wall: res.headers["x-yerk-wall"], body }));
    });
    r.on("error", (e) => resolve({ status: 0, body: String(e.message) }));
    r.end();
  });
}
function tunnel(port, target) {
  return new Promise((resolve) => {
    const r = http.request({ host: "127.0.0.1", port, method: "CONNECT", path: target });
    r.on("connect", (res, sock, head) => {
      if (res.statusCode !== 200) {
        let body = head?.toString() ?? "";
        sock.on("data", (d) => (body += d));
        sock.on("end", () => resolve({ status: res.statusCode, wall: res.headers["x-yerk-wall"], body }));
        sock.on("error", () => resolve({ status: res.statusCode, wall: res.headers["x-yerk-wall"], body }));
        return;
      }
      sock.write("GET /tunnelled HTTP/1.1\r\nHost: jobs.test\r\nConnection: close\r\n\r\n");
      let body = "";
      sock.on("data", (d) => (body += d));
      sock.on("end", () => resolve({ status: 200, body }));
    });
    r.on("error", (e) => resolve({ status: 0, body: String(e.message) }));
    r.end();
  });
}

test("the wall: a plain request and a tunnel to a listed host get its 403 and its own line, judged by no lookup; a host off the list passes as before", async () => {
  const hits = [];
  const pub = await served((req, res) => {
    hits.push(req.url);
    res.end(`public ${req.url}`);
  });
  const P = pub.address().port;
  const judged = [];
  // every name here is the loopback test server's, public by its port: a listed host let through would reach it
  const judge = async (host, port) => (judged.push(host), port === P ? { ok: true, address: "127.0.0.1" } : judgeHost(host, PUBLIC));
  const wall = await startWall({ judge, own: (h) => ownBrowserHost(LISTED, h) });
  try {
    for (const target of [`http://listed.example:${P}/x`, `http://www.listed.example:${P}/x`, `http://listed.example.:${P}/x`]) {
      assert.deepEqual(await viaWall(wall.port, target), { status: 403, wall: "refused", body: `${OWN_REFUSAL}\n` }, target);
    }
    for (const target of [`listed.example:${P}`, `jobs.listed.example:${P}`]) {
      assert.deepEqual(await tunnel(wall.port, target), { status: 403, wall: "refused", body: `${OWN_REFUSAL}\n` }, target);
    }
    assert.deepEqual(judged, []);
    assert.deepEqual(hits, []);
    const ok = await viaWall(wall.port, `http://jobs.test:${P}/form`);
    assert.deepEqual([ok.status, ok.body], [200, "public /form"]);
    const through = await tunnel(wall.port, `notlisted.example:${P}`);
    assert.equal(through.status, 200);
    assert.match(through.body, /public \/tunnelled/);
    assert.deepEqual(hits, ["/form", "/tunnelled"]);
    // a private address is still the wall's other refusal
    assert.deepEqual(await viaWall(wall.port, `http://127.0.0.1:${P + 1 === 65536 ? P - 1 : P + 1}/x`), { status: 403, wall: "refused", body: `${REFUSAL}\n` });
  } finally {
    await wall.close();
    pub.close();
  }
  // with no list the wall is as it was: the listed name is judged and reaches the test server
  const pub2 = await served((req, res) => res.end("public"));
  const P2 = pub2.address().port;
  const plain = await startWall({ judge: async (host, port) => (port === P2 ? { ok: true, address: "127.0.0.1" } : { ok: false }) });
  try {
    assert.equal((await viaWall(plain.port, `http://listed.example:${P2}/x`)).status, 200);
  } finally {
    await plain.close();
    pub2.close();
  }
});

test("the room's browser starts its wall with the list it read: a listed host is refused at its wall, a host off the list passes", async () => {
  await closeBrowser();
  const pub = await served((req, res) => res.end(`public ${req.url}`));
  const P = pub.address().port;
  const b = standIn();
  const judge = async (host, port) => (port === P ? { ok: true, address: "127.0.0.1" } : { ok: false });
  try {
    assert.match(await browse({ action: "open", url: "https://jobs.example.org/apply" }, { work: roomWork(), settings: LISTED, deps: { ...b.deps, judge } }), /^web_browser opened/);
    const { wall } = b.launched[0];
    assert.deepEqual(await viaWall(wall.port, `http://cdn.listed.example:${P}/x.js`), { status: 403, wall: "refused", body: `${OWN_REFUSAL}\n` });
    assert.equal((await tunnel(wall.port, `listed.example:${P}`)).status, 403);
    assert.deepEqual((await viaWall(wall.port, `http://cdn.notlisted.example:${P}/x.js`)).body, "public /x.js");
  } finally {
    await closeBrowser();
    pub.close();
  }
});

// ---- D3: where a climb lands ----------------------------------------------------------------------------------------------
const THIN = '<!doctype html><html><head><title>A made-up app</title></head><body><main><p>Loading the app, a moment.</p></main><script>/* the app */</script></body></html>';
const LANDED_TEXT = `The listed site's own page, which says quokka. ${WORDS}`;
const redirect = (to, status = 302) => new Response(null, { status, headers: { location: to } });
// The plain fetch's seam as a small web: a URL answers a redirect (a string) or a page.
const web = (pages) => (u) => (typeof pages[u] === "string" ? redirect(pages[u]) : pages[u] ? pages[u]() : html("<p>not here</p>", 404));

test("the plain fetch: a redirect to a listed host is refused before its request, the call ends own_browser_only, no browser and no Browserbase after it", async () => {
  const r = rig({ f1: web({ "https://short.example/r/1": "https://hop.example/via", "https://hop.example/via": "https://www.listed.example/jobs/9", "https://www.listed.example/jobs/9": () => html(ARTICLE) }), f2: OK_F2 });
  const p = await r.read("https://short.example/r/1");
  assert.deepEqual(r.seen.f1Urls, ["https://short.example/r/1", "https://hop.example/via"]);
  assert.deepEqual([r.seen.f2, r.seen.f3, r.seen.bb], [0, 0, 0]);
  assert.equal(p.extractor, "fetch-plus:failed:own_browser_only");
  assert.equal(p.warning, "fetch-plus wall=own_browser_only rungs=F1:net:own_browser_only");
  assert.ok(p.text.split("\n").includes(`Next move: ${NEXT}`), p.text);
  // a trailing dot on the hop's host, the same
  const dot = rig({ f1: web({ "https://short.example/r/2": "https://listed.example./x" }), f2: OK_F2 });
  assert.equal((await dot.read("https://short.example/r/2")).extractor, "fetch-plus:failed:own_browser_only");
  assert.deepEqual(dot.seen.f1Urls, ["https://short.example/r/2"]);
  assert.deepEqual([dot.seen.f2, dot.seen.bb], [0, 0]);
});

test("a picture: a redirect to a listed host is refused before its request, and no Browserbase rung runs", async () => {
  const r = rig({ f1: web({ "https://cdn.example/a.png": "https://img.listed.example/a.png", "https://img.listed.example/a.png": png }) });
  const p = await r.image("https://cdn.example/a.png");
  assert.deepEqual(r.seen.f1Urls, ["https://cdn.example/a.png"]);
  assert.equal(r.seen.bb, 0);
  assert.deepEqual([p.ok, p.wall, p.rungs], [false, "own_browser_only", "F1:net:own_browser_only"]);
});

test("a redirect between two sites off the list is followed as before, for a page and for a picture", async () => {
  const r = rig({ f1: web({ "https://short.example/r/3": "https://news.example/story", "https://news.example/story": () => html(ARTICLE), "https://cdn.example/b.png": "https://img.notlisted.example/b.png", "https://img.notlisted.example/b.png": png }) });
  const p = await r.read("https://short.example/r/3");
  assert.equal(p.extractor, "fetch-plus:F1");
  assert.equal(p.finalUrl, "https://news.example/story");
  const i = await r.image("https://cdn.example/b.png");
  assert.equal(i.ok, true);
  assert.deepEqual(r.seen.f1Urls, ["https://short.example/r/3", "https://news.example/story", "https://cdn.example/b.png", "https://img.notlisted.example/b.png"]);
});

test("F2 that lands on a listed host: its text dropped, the call ends own_browser_only there, nothing after it; a failed verdict there ends it too", async () => {
  const landed = (url) => ({ rung: "F2", ok: true, status: 200, finalUrl: "https://jobs.listed.example/landing", ctype: "text/html", ex: { title: "Landed", content: LANDED_TEXT }, ms: 3, outcome: "ok" });
  const r = rig({ f1: () => html(THIN), f2: landed });
  const p = await r.read("https://app.example/page");
  assert.equal(p.extractor, "fetch-plus:failed:own_browser_only");
  assert.doesNotMatch(JSON.stringify(p), /quokka/);
  assert.deepEqual([r.seen.f1, r.seen.f2, r.seen.f3, r.seen.bb], [1, 1, 0, 0]);
  assert.match(p.warning, /^fetch-plus wall=own_browser_only rungs=F1:thin:[\w:]+,F2:landed:own_browser_only$/);
  // a challenge met on the listed landing (judgeRendered says where it landed): the same end, no solver and no Browserbase
  const walled = rig({ f1: () => html(THIN), f2: () => ({ rung: "F2", ok: false, wall: "challenge", verdict: "challenge", outcome: "challenge:fixture", status: 403, ms: 3, next: "BB", finalUrl: "https://listed.example/check", partial: { status: 403, finalUrl: "https://listed.example/check", ex: { content: LANDED_TEXT } } }) });
  const q = await walled.read("https://app.example/page");
  assert.equal(q.extractor, "fetch-plus:failed:own_browser_only");
  assert.doesNotMatch(JSON.stringify(q), /quokka/);
  assert.deepEqual([walled.seen.f3, walled.seen.bb], [0, 0]);
  const judged = await judgeRendered({ p: { status: 200, finalUrl: "https://listed.example/check", title: "Hold on", html: CF, innerText: "" }, url: "https://app.example/page", settings: resolveSettings({ stateDir: path.join(TMP, "judge") }), extractMode: "markdown", rung: "F2" });
  assert.deepEqual([judged.ok, judged.finalUrl], [false, "https://listed.example/check"]);
});

test("F2 that lands off-site on a host off the list is refused as before and the climb goes on to the next rung", async () => {
  const r = rig({ f1: () => html(THIN), f2: () => ({ rung: "F2", ok: true, status: 200, finalUrl: "https://ads.elsewhere.example/landing", ctype: "text/html", ex: { title: "Landed", content: LANDED_TEXT }, ms: 3, outcome: "ok" }) });
  const p = await r.read("https://app.example/page");
  assert.equal(p.extractor, "fetch-plus:L1");
  assert.ok(r.seen.bb > 0);
  assert.match(p.warning, /F2:offsite:elsewhere\.example/);
});

// The Browserbase session's seams, as test/fetch.test.mjs makes them: a stand-in playwright-core that loads what
// `sessions(n)` answers, and the API's calls written down.
const MOCK_PLAYWRIGHT = path.join(TMP, "mock-playwright-core.mjs");
fs.writeFileSync(MOCK_PLAYWRIGHT, `export const chromium = {
  async connectOverCDP(connectUrl) {
    let land = { url: "about:blank", title: "", html: "", text: "" };
    const page = {
      route: async () => {},
      on: () => {},
      mainFrame: () => null,
      url: () => land.url,
      waitForLoadState: async () => {},
      goto: async (url) => {
        land = await globalThis.mockSessionPage(connectUrl, url);
        return { status: () => land.status ?? 200 };
      },
      evaluate: async (js) => (String(js).includes("textLen") ? { title: land.title, head: land.html, textLen: land.text.length, text: land.text } : { html: land.html, title: land.title, url: land.url, text: land.text }),
    };
    const context = { pages: () => [page], newPage: async () => page };
    return { contexts: () => [context], newContext: async () => context, close: async () => {} };
  },
};
`);
function sessionRig({ sessions, keeper = null, overrides = {} }) {
  const state = path.join(TMP, `session-${++n}`);
  fs.mkdirSync(state, { recursive: true });
  const made = new Map();
  globalThis.mockSessionPage = async (connectUrl) => made.get(connectUrl)();
  const deps = {
    keeper,
    credentials: { apiKey: "made-up-key", projectId: "made-up-project" },
    localFetchImpl: async () => html(THIN),
    localBrowserRung: async () => ({ rung: "F2", ok: false, wall: "challenge", verdict: "challenge", outcome: "challenge:fixture", status: 403, ms: 3, next: "BB" }),
    fetchImpl: async (url, init = {}) => {
      const u = String(url);
      if (u.endsWith("/v1/fetch")) return json({ statusCode: 200, headers: { "content-type": "text/html" }, content: THIN, contentType: "text/html" });
      if (u.endsWith("/v1/sessions") && init.method === "POST") {
        const id = `session-${made.size + 1}`;
        const connectUrl = `wss://connect.example/${id}`;
        const k = made.size;
        made.set(connectUrl, () => sessions(k));
        return json({ id, connectUrl }, 201);
      }
      if (/\/v1\/sessions\/[^/]+$/.test(u)) return json({ id: u.split("/").at(-1), status: "COMPLETED", proxyBytes: 0 });
      return json({}, 404);
    },
    settingsOverrides: { stateDir: state, localEnabled: false, siteMemory: false, contextStrategy: "none", usageSyncMinutes: 0, _settleDelaysMs: [0], playwrightCorePath: MOCK_PLAYWRIGHT, ...overrides },
  };
  const read = (url) => {
    local.resetGuards();
    return runFetchPlus({ url, extractMode: "markdown" }, { config: { ownBrowserHosts: ["listed.example"] } }, {}, deps);
  };
  return { made, read };
}
const LANDING = { url: "https://www.listed.example/landing", title: "Landed", html: `<!doctype html><html><head><title>Landed</title></head><body><main><p>${LANDED_TEXT}</p></main></body></html>`, text: LANDED_TEXT };

test("L3n that lands on a listed host: its text dropped, the call ends own_browser_only, no L3 after it, and the session is still booked", async () => {
  const r = sessionRig({ sessions: () => LANDING });
  const p = await r.read("https://app.example/page");
  assert.equal(r.made.size, 1, "L3n only, no L3 after it");
  assert.equal(p.extractor, "fetch-plus:failed:own_browser_only");
  assert.doesNotMatch(JSON.stringify(p), /quokka/);
  assert.match(p.warning, /rungs=L1:thin:[\w:]+,L2:thin:[\w:]+,L3n:landed:own_browser_only$/);
  assert.deepEqual(p.paid.map((x) => x.rung), ["L1", "L2", "L3n"]);
});

test("a host the made-up keeper has paused, off the list, with bbFetchAfterLocal off: the session that lands on a listed host ends the call, no L3 after it", async () => {
  const k = keeperWith({ paused: Date.now() + HOUR });
  const r = sessionRig({ sessions: () => LANDING, keeper: k.keeper, overrides: { localEnabled: true, bbFetchAfterLocal: false } });
  const p = await r.read("https://north.wrenboard.example/jobs/9");
  assert.equal(r.made.size, 1);
  assert.equal(p.extractor, "fetch-plus:failed:own_browser_only");
  assert.doesNotMatch(JSON.stringify(p), /quokka/);
  assert.equal(p.warning, "fetch-plus wall=own_browser_only rungs=L3n:landed:own_browser_only");
  // the same session landing on the URL's own host is read as before
  const own = sessionRig({ sessions: () => ({ ...LANDING, url: "https://north.wrenboard.example/jobs/9" }), keeper: k.keeper, overrides: { localEnabled: true, bbFetchAfterLocal: false } });
  const q = await own.read("https://north.wrenboard.example/jobs/9");
  assert.equal(q.extractor, "fetch-plus:L3n");
  assert.match(q.text, /quokka/);
});
