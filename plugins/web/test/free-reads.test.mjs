// A room on free reads only: --free in its own web-ladder table's args (common.mjs where's `free`). Every client that books a
// spend row is stubbed and recorded here: Browserbase's Fetch API and its browser sessions (the fetch code's own seam,
// deps.fetchImpl, and any request to its host through the global fetch), Exa's search, the Exa Agent and Parallel's paid
// Search API (the global fetch). With the switch on, each of the six tools runs with every key in the private folder and the
// recorder stays empty, the ledger takes no row above zero, a page only a paid rung could read comes back as the wall the
// rungs on this machine met with one line more, and web_research and web_research_result refuse naming web_search. With
// the switch off, the same rig calls them as before (the control: the recorder sees a paid call, so its silence above is
// no accident). No network; every key, room and site is made up. Run: npm test (node --test test/).
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";
import { after, beforeEach, test } from "node:test";
import { KEY_FILES, MONEY, where } from "../lib/common.mjs";
import { SKIPPED_WHY, describeWall, skippedWall } from "../lib/fetch/ladder.js";
import { _test as local, markLocalBlocked, rememberRead } from "../lib/fetch/local.js";
import { resolveSettings } from "../lib/fetch/util.js";
import { resetCooldowns } from "../lib/search/provider.js";
import { ENGINES, FREE_ENGINES } from "../lib/search/util.js";
import { FREE, callTool } from "../lib/tools.mjs";

const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "yerk-web-free-"));
after(() => fs.rmSync(TMP, { recursive: true, force: true }));
const ROOM = "example-free-room";
const KEYS = { browserbase: "bb_live_FAKEKEY_0123456789abcdef", browserbaseProject: "fake-project-4c1d", parallel: "par_FAKEKEY_9876543210zyxw", exa: "exa_FAKEKEY_1357924680abcd" };
const SPEND_TABLE = /CREATE TABLE IF NOT EXISTS spend \([^;]*?\);/.exec(fs.readFileSync(new URL("../../../yerk_ai/ledger.py", import.meta.url), "utf8"))?.[0];
const CF = fs.readFileSync(new URL("./fixtures/cf-g2.html", import.meta.url), "utf8");
const PAGE = `<!doctype html><html><head><title>Two ponds in the example park</title></head><body><article><h1>Two ponds in the example park</h1>${"<p>The example park has two ponds, one by the gate and one by the hill, and a path goes round the two of them in half an hour.</p>".repeat(8)}</article></body></html>`;
const html = (body, status = 200) => new Response(body, { status, headers: { "content-type": "text/html; charset=utf-8" } });
const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const textOf = (r) => r.content.map((c) => c.text).join("\n");
const PAID_HOSTS = ["api.browserbase.com", "api.exa.ai", "api.parallel.ai"]; // Parallel's keyless search is search.parallel.ai

// A private folder with every key and a state folder with the harness's own ledger; `at` as server.mjs reads its command
// line: --room, and --free when `free`. YERK_TOLD_COST unset: a room with people.
let n = 0;
function room({ free = true, told = false, search = {} } = {}) {
  const dir = path.join(TMP, `room-${++n}`);
  const l = { private: path.join(dir, "private"), state: path.join(dir, "state") };
  fs.mkdirSync(path.join(l.private, "secrets"), { recursive: true });
  for (const [k, v] of Object.entries(KEYS)) fs.writeFileSync(path.join(l.private, "secrets", KEY_FILES[k]), `${v}\n`, { mode: 0o600 });
  fs.writeFileSync(path.join(l.private, "web.json"), JSON.stringify({
    fetch: { localTrawlUrl: "http://127.0.0.1:9", localBrowserEngine: "cloak", localCloakModulePath: path.join(dir, "no-cloak.js") },
    search: { searchOrder: ["exa", "parallel-paid", "you", "firecrawl"], videoLeg: false, cacheTtlMinutes: 0, ...search },
  }));
  fs.mkdirSync(l.state, { recursive: true });
  const db = new DatabaseSync(path.join(l.state, "ledger.sqlite"));
  db.exec(SPEND_TABLE);
  db.close();
  const at = where(["--private", l.private, "--state", l.state, "--room", ROOM, ...(free ? ["--free"] : [])], told ? { YERK_TOLD_COST: "1" } : {}, "/anywhere");
  const fetchSettings = resolveSettings({ stateDir: path.join(l.state, "web", "fetch") });
  const rows = () => {
    const d = new DatabaseSync(path.join(l.state, "ledger.sqlite"));
    try {
      return d.prepare("SELECT tool, engine, usd FROM spend ORDER BY id").all().map((r) => ({ ...r }));
    } finally {
      d.close();
    }
  };
  return { at, l, fetchSettings, rows, unledgered: () => fs.existsSync(path.join(l.state, "web", "spend-unledgered.jsonl")) };
}

// The recorder: every request to a client that books a spend row, by the ladder's Browserbase seam or the global fetch.
// A paid client that is asked answers as it would, so a slip reads a page and books a row, which the tests would see too.
let paid = [];
let real;
beforeEach(() => {
  paid = [];
  local.resetGuards();
  resetCooldowns();
  real ??= globalThis.fetch;
  globalThis.fetch = async (url, init = {}) => {
    const u = new URL(String(url));
    if (PAID_HOSTS.includes(u.hostname)) {
      paid.push(`${u.hostname}${u.pathname}`);
      if (u.hostname === "api.exa.ai" && u.pathname.startsWith("/agent")) return json({ id: "agent_run_pond01", status: "completed", request: { effort: "medium" }, output: { text: "Two ponds." }, costDollars: { total: 0.1 } });
      if (u.hostname === "api.exa.ai") return json({ requestId: "r1", results: [{ title: "Two ponds", url: "https://park.example/ponds", highlights: ["Two ponds."] }], costDollars: { total: 0.007 } });
      if (u.hostname === "api.parallel.ai") return json({ search_id: "s1", results: [{ url: "https://park.example/ponds", title: "Two ponds", excerpts: ["Two ponds."] }] });
      return json({}, 404);
    }
    if (u.hostname === "api.firecrawl.dev") return json({ success: true, data: [{ url: "https://park.example/ponds", title: "Two ponds in the example park", description: "The park has two ponds." }] });
    if (u.hostname === "api.you.com") return json({ error: "down for repair" }, 503);
    return json({}, 404);
  };
});
after(() => {
  if (real) globalThis.fetch = real;
});

// This machine's rungs walled (F1 a Cloudflare challenge, F2 the same, trawl not running) and Browserbase reading the page.
const rig = (over = {}) => ({
  localFetchImpl: async () => html(CF, 403),
  localBrowserRung: async () => ({ rung: "F2", ok: false, wall: "challenge", verdict: "challenge", outcome: "challenge:cloudflare", status: 403, ms: 3, next: "BB" }),
  trawlFetchImpl: async () => { throw Object.assign(new TypeError("fetch failed"), { cause: { code: "ECONNREFUSED" } }); },
  fetchImpl: async (url) => {
    paid.push(`browserbase ${new URL(String(url)).pathname.replace(/\/projects\/[^/]+/, "/projects/<id>")}`);
    if (String(url).endsWith("/v1/fetch")) return json({ statusCode: 200, headers: { "content-type": "text/html" }, content: PAGE, contentType: "text/html" });
    return json({}, 404);
  },
  keeper: null,
  ...over,
});
const nothingPaid = (r, what) => {
  assert.deepEqual(paid, [], `${what}: a client that books a spend row was called`);
  assert.deepEqual(r.rows().filter((x) => x.usd > 0), [], `${what}: a spend row above zero was booked`);
  assert.equal(r.unledgered(), false, `${what}: a spend row went past the ledger`);
};

test("where: --free in the room's own args is the switch; without it where() is as before, with no `free` key at all, and an env key does not turn it on", () => {
  const args = ["--private", "/srv/p", "--state", "/srv/s", "--room", "customer-room"];
  assert.equal(where([...args, "--free"], {}, "/anywhere").free, true);
  assert.equal(where(["--free", ...args], {}, "/anywhere").room, "customer-room"); // anywhere among the args, --room read as before
  const off = where(args, { YERK_FREE: "1", YERK_WEB_FREE: "1", FREE: "1" }, "/anywhere");
  assert.deepEqual(off, { private: "/srv/p", state: "/srv/s", web: "/srv/s/web", own: "/srv/s/web", worker: null, room: "customer-room", work: "/srv/s/rooms/customer-room/work", limit: null });
});

test("web_fetch with the switch on: a page only a paid rung could read comes back as the wall this machine's rungs met plus the room's one line, with no key hint, no word of price, nothing paid and nothing booked", async () => {
  const r = room();
  const out = await callTool("web_fetch", { url: "https://walled.example/listing" }, { at: r.at, deps: rig() });
  const t = textOf(out);
  nothingPaid(r, "web_fetch");
  const lines = t.split("\n");
  assert.match(lines[0], /^web_fetch could not read https:\/\/walled\.example\/listing: wall captcha_unsolved, rungs F1:challenge[^,]*,F2:challenge:cloudflare(,F3:[^.]*)?\.$/);
  assert.equal(lines[1], FREE.web_fetch[0]);
  assert.match(t, /fetch-plus could not read this page\. wall=captcha_unsolved host=walled\.example rungs=F1:challenge/);
  assert.doesNotMatch(t, /Browserbase key|secrets\/browserbase|Ceiling:|\bL[123]n?\b:/);
  assert.equal(t.split(FREE.web_fetch[0]).length, 2, "the room's line once");
  assert.doesNotMatch(t, MONEY);
  assert.equal(out.isError, undefined);
});

test("web_fetch with the switch on never starts a paid rung on any path: site memory's L3, bbFetchAfterLocal off, the hopeless rule, a login wall, a document, an off-site landing, l3FirstHosts, a rest, the rate cap and the free rungs turned off", async () => {
  const offsite = async ({ url }) => ({ rung: "F2", ok: true, status: 200, finalUrl: "https://ads.example.net/landing", ctype: "text/html", ex: { title: "An ad", content: "Buy now." }, ms: 3, outcome: "ok", verdict: "ok", url });
  const login = async () => html(`<html><head><title>Sign in</title></head><body><form><input type="password" name="p"></form><p>Sign in to continue</p></body></html>`, 200);
  const shell = async () => ({ rung: "F2", ok: false, wall: "thin", verdict: "thin", outcome: "thin:shell", status: 200, ms: 3, next: "BB" });
  const cases = [
    ["the hopeless rule", "https://walled.example/b", {}],
    ["site memory says L3", "https://remembered.example/page", { localBrowserRung: shell }, (r) => rememberRead(r.fetchSettings, "remembered.example", { win: "L3", url: "https://remembered.example/page" })],
    ["bbFetchAfterLocal off", "https://walled.example/a", { localBrowserRung: shell, settingsOverrides: { bbFetchAfterLocal: false } }],
    ["a login wall", "https://login.example/account", { localFetchImpl: login, localBrowserRung: async () => ({ rung: "F2", ok: false, wall: "login_required", verdict: "login", outcome: "login:form", status: 200, ms: 3, next: "BB" }) }],
    ["a document", "https://docs.example/report.pdf", {}],
    ["an off-site landing", "https://hop.example/page", { localBrowserRung: offsite }],
    ["l3FirstHosts", "https://shop.example/item", { settingsOverrides: { l3FirstHosts: ["shop.example"] } }, null, "l3first"],
    ["a rest", "https://rested.example/page", {}, (r) => markLocalBlocked(r.fetchSettings, "rested.example", "challenge", "all"), "rest"],
    ["the rate cap", "https://capped.example/page", { settingsOverrides: { localMaxPerMinute: 1 } }, async (r) => callTool("web_fetch", { url: "https://other.example/x" }, { at: r.at, deps: rig({ settingsOverrides: { localMaxPerMinute: 1 } }) }), "cap"],
    ["the free rungs off", "https://off.example/page", { settingsOverrides: { localEnabled: false } }, null, "off"],
  ];
  for (const [what, url, over, before, why] of cases) for (const free of [false, true]) {
    const r = room({ free });
    await before?.(r);
    paid = [];
    const t = textOf(await callTool("web_fetch", { url }, { at: r.at, deps: rig(over) }));
    if (!free) { // the control: this path asks a paid client with the switch off, so its silence below is the switch's doing
      assert.ok(paid.length > 0, `${what}, the switch off: no paid client was asked, so this case would prove nothing: ${t}`);
      continue;
    }
    nothingPaid(r, what);
    assert.equal(t.split("\n")[1], FREE.web_fetch[0], what);
    assert.doesNotMatch(t, MONEY, what);
    assert.doesNotMatch(t, /Browserbase key|Ceiling:/, what);
    if (why) {
      assert.match(t.split("\n")[0], /: wall local_skipped, rungs none\.$/, what);
      assert.ok(t.includes(`What stopped it: ${skippedWall(why)[0].slice(0, 40)}`), `${what}: ${t}`);
    }
  }
});

test("web_fetch with the switch on reads at a rung on this machine exactly as before, with no extra line; a wall the site itself gave (a 404) stops where it did, with no extra line either", async () => {
  const r = room();
  const read = textOf(await callTool("web_fetch", { url: "https://park.example/ponds" }, { at: r.at, deps: rig({ localFetchImpl: async () => html(PAGE) }) }));
  assert.match(read.split("\n")[0], /^web_fetch read https:\/\/park\.example\/ponds at F1 \(a plain fetch from this machine\): HTTP 200, \d+ characters\.$/);
  assert.ok(!read.includes(FREE.web_fetch[0]));
  assert.doesNotMatch(read, /Browserbase key/);
  const gone = textOf(await callTool("web_fetch", { url: "https://park.example/gone" }, { at: r.at, deps: rig({ localFetchImpl: async () => html("<html><head><title>404 Not Found</title></head><body><h1>Not Found</h1></body></html>", 404) }) }));
  assert.match(gone.split("\n")[0], /wall http_404, rungs F1:/);
  assert.ok(!gone.includes(FREE.web_fetch[0]));
  nothingPaid(r, "web_fetch read here");
});

test("web_fetch with the switch on in a room told what a call cost: the same wall, its line says so in its own words", async () => {
  const r = room({ told: true });
  const t = textOf(await callTool("web_fetch", { url: "https://walled.example/listing" }, { at: r.at, deps: rig() }));
  nothingPaid(r, "web_fetch told");
  assert.equal(t.split("\n")[1], FREE.web_fetch[1]);
});

test("web_image with the switch on: a picture only Browserbase could fetch comes back as this machine's wall plus the room's one line; no key hint, nothing paid, nothing booked", async () => {
  const r = room();
  const t = textOf(await callTool("web_image", { url: "https://park.example/pond.png" }, { at: r.at, deps: rig() }));
  nothingPaid(r, "web_image");
  const lines = t.split("\n");
  assert.match(lines[0], /^web_image could not save https:\/\/park\.example\/pond\.png: wall \S+, rungs F1:[^,]*\.$/);
  assert.equal(lines[1], FREE.web_image[0]);
  assert.doesNotMatch(t, /Browserbase key|secrets\/browserbase/);
  assert.doesNotMatch(t, MONEY);
  // this machine's read at its cap: nothing ran, the skip is named, and still nothing paid
  const c = room();
  const capped = rig({ settingsOverrides: { localMaxPerMinute: 1 } });
  await callTool("web_image", { url: "https://park.example/first.png" }, { at: c.at, deps: capped });
  paid = [];
  const t2 = textOf(await callTool("web_image", { url: "https://park.example/second.png" }, { at: c.at, deps: capped }));
  nothingPaid(c, "web_image at its cap");
  assert.match(t2, /^web_image could not save https:\/\/park\.example\/second\.png: wall local_skipped, rungs none\.\nF1 skipped: this machine's plain reads are at their per-minute cap, shared by every room\.\n/);
  assert.ok(t2.includes(FREE.web_image[0]));
});

test("web_search with the switch on searches with the keyless engines alone: Exa and Parallel's paid API are never asked, keys or not, and no key line is said", async () => {
  const r = room();
  const t = textOf(await callTool("web_search", { query: "example ponds" }, { at: r.at }));
  nothingPaid(r, "web_search");
  assert.deepEqual(t.split("\n").slice(0, 2), ['web_search "example ponds": 1 results from Firecrawl keyless.', "Engines tried: You.com's keyless search http, Firecrawl keyless answered 1."]);
  assert.doesNotMatch(t, /Exa|Parallel|key \(/);
  assert.doesNotMatch(t, MONEY);
});

test("web_search with the switch on: an install whose order names no keyless engine still searches with the default order's keyless ones; when none answers, one plain refusal line", async () => {
  const r = room({ search: { searchOrder: ["exa", "parallel-paid"] } });
  const before = globalThis.fetch;
  globalThis.fetch = async (url, init) => (String(url).includes("firecrawl") || String(url).includes("search.parallel.ai") ? json({ error: "down for repair" }, 503) : before(url, init));
  try {
    const out = await callTool("web_search", { query: "example ponds" }, { at: r.at });
    const t = textOf(out);
    nothingPaid(r, "web_search, no engine answering");
    assert.equal(out.isError, true);
    assert.equal(t.split("\n").length, 1, t);
    assert.match(t, /^web_search could not run: All search engines failed \(You\.com's keyless search: HTTP 503[^;]*; Parallel's keyless search: HTTP 503[^)]*\)\.$/);
    assert.doesNotMatch(t, MONEY);
  } finally {
    globalThis.fetch = before;
  }
  assert.deepEqual(FREE_ENGINES.filter((e) => !ENGINES.includes(e)), []);
  assert.deepEqual(ENGINES.filter((e) => !FREE_ENGINES.includes(e)), ["exa", "parallel-paid"]); // the two tools.mjs searchRows books
});

test("web_research and web_research_result with the switch on refuse in one line naming web_search, before any key is read or Exa is asked, with a run id or without", async () => {
  const r = room();
  const asks = [["web_research", { query: "Which parks have a pond?" }], ["web_research", { query: "x", effort: "high" }], ["web_research_result", { run_id: "agent_run_pond01" }], ["web_research_result", {}]];
  for (const [name, args] of asks) {
    const out = await callTool(name, args, { at: r.at, deps: { every: 1 } });
    assert.deepEqual([out.isError, textOf(out)], [true, FREE[name]], name);
    assert.match(textOf(out), /web_search/);
    assert.doesNotMatch(textOf(out), MONEY);
  }
  nothingPaid(r, "web_research");
  assert.equal(fs.existsSync(path.join(r.l.state, "web", "research")), false); // no run's state, no daily line
});

test("web_browser with the switch on is the room's own browser as before: its answer is today's and it asks no paid client", async () => {
  const r = room();
  const out = await callTool("web_browser", { action: "read", tab: "t9" }, { at: r.at, deps: { keeper: null } });
  assert.equal(out.isError, true);
  assert.match(textOf(out), /^there is no tab t9 in this room's browser/);
  nothingPaid(r, "web_browser");
});

test("with the switch off nothing changes: the same rigs ask Browserbase, Exa, Parallel's paid API and the Exa Agent as before and book their rows (the control for every test above)", async () => {
  const r = room({ free: false });
  assert.equal(r.at.free, undefined);
  const shell = async () => ({ rung: "F2", ok: false, wall: "thin", verdict: "thin", outcome: "thin:shell", status: 200, ms: 3, next: "BB" });
  const f = textOf(await callTool("web_fetch", { url: "https://walled.example/listing" }, { at: r.at, deps: rig({ localBrowserRung: shell }) }));
  assert.match(f.split("\n")[0], /^web_fetch read https:\/\/walled\.example\/listing at L1 \(Browserbase Fetch\): HTTP 200, /);
  assert.ok(paid.some((p) => p.startsWith("browserbase ")), paid.join(" "));
  assert.ok(!f.includes(FREE.web_fetch[0]));
  paid = [];
  const i = textOf(await callTool("web_image", { url: "https://park.example/pond.png" }, { at: r.at, deps: rig() }));
  assert.ok(paid.some((p) => p.startsWith("browserbase ")), i);
  paid = [];
  const s = textOf(await callTool("web_search", { query: "example ponds" }, { at: r.at }));
  assert.deepEqual(paid, ["api.exa.ai/search"], s);
  paid = [];
  await callTool("web_research", { query: "Which parks have a pond?" }, { at: r.at, deps: { every: 1 } });
  assert.ok(paid.some((p) => p.startsWith("api.exa.ai/agent")), paid.join(" "));
  const engines = new Set(r.rows().filter((x) => x.usd > 0).map((x) => x.engine.replace(/-L\d$/, "")));
  for (const e of ["browserbase", "exa", "exa-agent"]) assert.ok(engines.has(e), `${e}: ${[...engines]}`);
  // and a room with the key but with no paid search answer first still goes on to Parallel's paid API as before
  paid = [];
  const p = room({ free: false, search: { searchOrder: ["parallel-paid", "firecrawl"] } });
  await callTool("web_search", { query: "example ponds" }, { at: p.at });
  assert.deepEqual(paid, ["api.parallel.ai/v1/search"]);
});

test("the switch's words: the room's line in a room with people and every reason no rung on this machine ran name no figure and say no word of price, cost or money; each wall says the same in both kinds of room", () => {
  for (const tool of ["web_fetch", "web_image"]) {
    assert.doesNotMatch(FREE[tool][0], MONEY, tool);
    assert.match(FREE[tool][1], /--free/);
  }
  for (const tool of ["web_research", "web_research_result"]) assert.doesNotMatch(FREE[tool], MONEY, tool);
  assert.deepEqual(SKIPPED_WHY, ["off", "l3first", "rest", "cap"]);
  for (const why of [...SKIPPED_WHY, "", "another"]) assert.doesNotMatch(skippedWall(why, Date.UTC(2026, 11, 20, 18, 30)).join(" "), MONEY, why);
  assert.equal(skippedWall("rest", Date.UTC(2026, 11, 20, 18, 30))[0], "This site refused this machine's reads, so they rest from it until 2026-12-20 18:30 UTC.");
  assert.equal(skippedWall("rest", "not a time")[0], "This site refused this machine's reads, so they rest from it for now.");
  assert.deepEqual(describeWall("local_skipped"), describeWall("local_skipped", true));
  assert.deepEqual(skippedWall(""), describeWall("local_skipped"));
});
