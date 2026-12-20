// The install's own-browser list (ownBrowserHosts, lib/fetch/util.js): a site on it is read only in the owner's own browser,
// so no door of this add-on reads it. The page (the ladder) and the picture refuse it before any rung, the key's check,
// site memory, the keeper's pause, the cooldown and the rate slot; nothing leaves this machine for it and no file of its
// state changes. Every rung is one of the fetch code's own seams, counted; the Browserbase key is made up, every host is an
// .example name, the keeper is a made-up one, and nothing here reaches the network.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, test } from "node:test";
import { MONEY } from "../lib/common.mjs";
import { runImage } from "../lib/fetch/image.js";
import { describeWall, runFetchPlus, WALLS } from "../lib/fetch/ladder.js";
import { _test as local } from "../lib/fetch/local.js";
import { DEFAULTS, flushPending, ownBrowserHost, resolveSettings } from "../lib/fetch/util.js";
import { keeperOf, spawned } from "../lib/sites.mjs";
import { webFetch, webImage } from "../lib/tools.mjs";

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
  fs.writeFileSync(path.join(dir, "sites", "now.json"), JSON.stringify({ off: false, families: { wrenboard: { suffixes: ["wrenboard.example"], kept: true, paused_until: paused ? new Date(paused).toISOString() : null, yield_until: null, pace_s: 4 } } }));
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
