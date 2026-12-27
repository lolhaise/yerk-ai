// The keeper for outside sites (lib/sites.mjs) as the ladder and the room's browser meet it: now.json read, never the
// keeper's database; a paused family's host rests from this machine; a local rung's wall and a named check told, an
// application's navigation told, each by a made-up command on a side road nothing waits on. Every family, host, room and
// number is made up, and nothing leaves this machine: the rungs are the fetch code's own seams and the browser a stand-in.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, test } from "node:test";
import { browse, challenge, closeBrowser, scan } from "../lib/browser.mjs";
import { runFetchPlus } from "../lib/fetch/ladder.js";
import { _test as local } from "../lib/fetch/local.js";
import { familyOf, inflightKeeper, keeperOf, restsFor, spawned, tellKeeper } from "../lib/sites.mjs";

const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "yerk-sites-test-"));
after(() => fs.rmSync(TMP, { recursive: true, force: true }));
const CF = fs.readFileSync(new URL("./fixtures/cf-g2.html", import.meta.url), "utf8");
const WORDS = Array.from({ length: 160 }, (_, i) => `The made-up posting's line ${i} says what the role is and where it sits.`).join(" ");
const ARTICLE = `<!doctype html><html><head><title>A made-up posting</title></head><body><article><h1>A made-up posting</h1><p>${WORDS}</p></article></body></html>`;
const HOUR = 3600000;
const iso = (ms) => new Date(ms).toISOString();
const html = (body, status = 200) => new Response(body, { status, headers: { "content-type": "text/html; charset=utf-8" } });
let n = 0;

// A made-up keeper: its now.json in a folder of its own (`off` its own switch), its command a node script that writes its
// arguments to a file and then sleeps `sleep` seconds (its pid written first, so the test ends it).
function keeperWith({ paused = 0, yielded = 0, sleep = 0, off = false, kept = false } = {}) {
  const dir = path.join(TMP, `k${++n}`);
  fs.mkdirSync(path.join(dir, "sites"), { recursive: true });
  const fam = (p, y) => ({ suffixes: ["heronboard.example", "heron-apply.example"], kept, paused_until: p ? iso(p) : null, yield_until: y ? iso(y) : null, pace_s: 4 });
  fs.writeFileSync(path.join(dir, "sites", "now.json"), JSON.stringify({ off, families: { heronboard: fam(paused, yielded), quillpost: { suffixes: ["quillpost.example"], kept: false, paused_until: null, yield_until: null, pace_s: null } } }));
  const script = path.join(dir, "made-up-keeper.mjs");
  fs.writeFileSync(script, `import fs from "node:fs";\nfs.writeFileSync(${JSON.stringify(path.join(dir, "pid"))}, String(process.pid));\nfs.appendFileSync(${JSON.stringify(path.join(dir, "args.jsonl"))}, JSON.stringify(process.argv.slice(2)) + "\\n");\nsetTimeout(() => {}, ${sleep * 1000});\n`);
  const keeper = { ...keeperOf({ state: dir, room: "made-up-room" }, {}), command: [process.execPath, script], tail: [] };
  return { dir, keeper, args: (kind) => waitFor(path.join(dir, "args.jsonl"), kind), end: () => {
      try {
        process.kill(Number(fs.readFileSync(path.join(dir, "pid"), "utf8")), "SIGKILL");
      } catch {}
    },
  };
}
// The arguments of the made-up command's run of `kind`, once it has written them: a wait for the line itself, which
// fails after 5 s (a command never run) rather than hang the file.
async function waitFor(file, kind) {
  for (const end = Date.now() + 5000; Date.now() < end; ) {
    const lines = fs.existsSync(file) ? fs.readFileSync(file, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l)) : [];
    const hit = lines.find((a) => a[0] === kind);
    if (hit) return hit;
    await new Promise((r) => setTimeout(r, 10));
  }
  throw new Error(`the made-up command never ran ${kind}`);
}
// The ladder on the fetch code's own seams: this machine's rungs and Browserbase stand-ins, each call written down.
function ladder(keeper, { f1 = () => html(CF, 403), f2 = null, l1 = ARTICLE } = {}) {
  const seen = { local: 0, f2: 0, bb: 0 };
  const deps = {
    keeper,
    localFetchImpl: async () => (seen.local++, f1()),
    localBrowserRung: async ({ url }) => (seen.f2++, f2 ? f2(url) : { rung: "F2", ok: false, wall: "challenge", verdict: "challenge", outcome: "challenge:fixture", status: 403, ms: 3, next: "BB" }),
    trawlFetchImpl: async () => {
      throw Object.assign(new TypeError("fetch failed"), { cause: { code: "ECONNREFUSED" } });
    },
    fetchImpl: async (u) => {
      seen.bb++;
      return new Response(JSON.stringify(String(u).endsWith("/v1/fetch") ? { statusCode: 200, headers: { "content-type": "text/html" }, content: l1, contentType: "text/html" } : {}), { status: String(u).endsWith("/v1/fetch") ? 200 : 404, headers: { "content-type": "application/json" } });
    },
    credentials: { apiKey: "made-up-key", projectId: "made-up-project" },
    settingsOverrides: { l3Enabled: false, localTrawlEnabled: false },
  };
  const read = (url, how = {}) => {
    local.resetGuards();
    return runFetchPlus({ url }, { config: { stateDir: path.join(TMP, `fetch${++n}`) } }, how, deps);
  };
  return { seen, read };
}
const OK_F2 = (url) => ({ rung: "F2", ok: true, status: 200, finalUrl: url, ctype: "text/html", ex: { title: "Read by the browser", content: WORDS }, ms: 3, outcome: "ok" });

test("the reader finds a host's family by now.json's suffixes, reads a missing or broken file as none, and a yield stops no single read", () => {
  const now = Date.now();
  const k = keeperWith({ yielded: now + HOUR });
  assert.deepEqual(familyOf(k.keeper, "jobs.heron-apply.example", now), { family: "heronboard", kept: false, pausedUntil: 0, yieldUntil: now + HOUR });
  assert.equal(familyOf(k.keeper, "heronboard.example.elsewhere.example", now), null);
  assert.equal(restsFor(k.keeper, "north.heronboard.example", now), null);
  const p = keeperWith({ paused: now + HOUR });
  assert.equal(restsFor(p.keeper, "north.heronboard.example", now)?.family, "heronboard");
  fs.writeFileSync(p.keeper.file, "{half a file");
  assert.equal(restsFor(p.keeper, "north.heronboard.example", now + 1500), null);
  fs.rmSync(p.keeper.file);
  assert.equal(familyOf(p.keeper, "north.heronboard.example", now + 3000), null);
  assert.equal(keeperOf({ state: "/made/up/state", room: "made-up-room" }, {}).command, null);
  assert.deepEqual(keeperOf({ state: "/made/up/state", private: "/made/up/private", room: "made-up-room" }, { YERK_PYTHON: "/made/up/python" }),
    { file: "/made/up/state/sites/now.json", command: ["/made/up/python", "-P", "-m", "yerk_ai.cli", "sites"], tail: ["--state", "/made/up/state", "--private", "/made/up/private"], caller: "yerk.room.made-up-room", room: "made-up-room" });
});

test("keeper.off beside a now.json still holding a pause, or now.json's own off, reads as no pause and no yield at the next read", () => {
  const now = Date.now();
  const k = keeperWith({ paused: now + HOUR, yielded: now + HOUR });
  assert.equal(restsFor(k.keeper, "north.heronboard.example", now)?.family, "heronboard");
  fs.writeFileSync(path.join(k.dir, "sites", "keeper.off"), "");
  assert.equal(restsFor(k.keeper, "north.heronboard.example", now + 500)?.family, "heronboard"); // read at most once a second
  assert.equal(restsFor(k.keeper, "north.heronboard.example", now + 1500), null);
  assert.deepEqual(familyOf(k.keeper, "jobs.heron-apply.example", now + 1500), { family: "heronboard", kept: false, pausedUntil: 0, yieldUntil: 0 });
  fs.rmSync(path.join(k.dir, "sites", "keeper.off"));
  assert.equal(restsFor(k.keeper, "north.heronboard.example", now + 3000)?.family, "heronboard");
  const off = keeperWith({ paused: now + HOUR, yielded: now + HOUR, off: true });
  assert.equal(restsFor(off.keeper, "north.heronboard.example", now), null);
  assert.deepEqual(familyOf(off.keeper, "jobs.heron-apply.example", now), { family: "heronboard", kept: false, pausedUntil: 0, yieldUntil: 0 });
});

test("a host of a paused family runs no rung on this machine and is read on a remote one; a yield alone leaves the free rungs to it", async () => {
  const k = keeperWith({ paused: Date.now() + HOUR });
  const r = ladder(k.keeper);
  const p = await r.read("https://north.heronboard.example/jobs/9");
  assert.equal(p.extractor, "fetch-plus:L1");
  assert.deepEqual([r.seen.local, r.seen.f2], [0, 0]);
  const y = ladder(keeperWith({ yielded: Date.now() + HOUR }).keeper, { f1: () => html(ARTICLE) });
  assert.equal((await y.read("https://north.heronboard.example/jobs/9")).extractor, "fetch-plus:F1");
  assert.equal(y.seen.local, 1);
});

test("a kept family's host is never read by this machine's own rungs, paused or not: a remote rung reads it, or a room on free reads is sent to its browser", async () => {
  const k = keeperWith({ kept: true });
  const before = spawned.count;
  const r = ladder(k.keeper, { f1: () => html(ARTICLE), f2: OK_F2 });
  assert.equal((await r.read("https://north.heronboard.example/jobs/9")).extractor, "fetch-plus:L1");
  assert.deepEqual([r.seen.local, r.seen.f2], [0, 0]);
  const free = ladder(k.keeper, { f1: () => html(ARTICLE), f2: OK_F2 });
  const p = await free.read("https://north.heronboard.example/jobs/9", { free: true });
  assert.equal(p.extractor, "fetch-plus:failed:local_skipped");
  assert.match(p.text, /No plain read of this site leaves this machine/);
  assert.match(p.text, /Open the page in this room's own browser/);
  assert.doesNotMatch(p.text, /1970|for now/);
  assert.deepEqual([free.seen.local, free.seen.f2, free.seen.bb], [0, 0, 0]);
  const both = ladder(keeperWith({ kept: true, paused: Date.now() + HOUR }).keeper);
  assert.match((await both.read("https://north.heronboard.example/jobs/9", { free: true })).text, /No plain read of this site leaves this machine/);
  const beside = ladder(k.keeper, { f1: () => html(ARTICLE) });
  assert.equal((await beside.read("https://jobs.quillpost.example/9")).extractor, "fetch-plus:F1"); // a watched family's host, as before
  fs.writeFileSync(path.join(k.dir, "sites", "keeper.off"), "");
  assert.equal(restsFor(k.keeper, "north.heronboard.example", Date.now() + 1500), null); // the keeper off: this machine's rungs again
  assert.equal(spawned.count, before);
});

test("a local rung's challenge on a family's host runs the keeper's tell; on a host in no family, or on a remote rung, it runs none", async () => {
  const k = keeperWith();
  const before = spawned.count;
  const r = ladder(k.keeper, { f2: OK_F2 });
  assert.equal((await r.read("https://north.heronboard.example/jobs/9")).extractor, "fetch-plus:F2");
  assert.equal(spawned.count, before + 1);
  assert.deepEqual(await k.args("tell"), ["tell", "--url", "https://north.heronboard.example/jobs/9", "--what", "challenge", "--caller", "yerk.room.made-up-room", "--rung", "F1"]);
  const none = ladder(keeperWith().keeper, { f2: OK_F2 });
  assert.equal((await none.read("https://jobs.elsewhere.example/9")).extractor, "fetch-plus:F2");
  const remote = keeperWith({ paused: Date.now() + HOUR });
  const walled = ladder(remote.keeper, { l1: CF });
  await walled.read("https://north.heronboard.example/jobs/10");
  assert.equal(walled.seen.bb > 0 && walled.seen.local === 0, true);
  assert.equal(tellKeeper(keeperWith().keeper, "https://north.heronboard.example/x", "challenge", "L3"), false);
  assert.equal(spawned.count, before + 1);
});

// The room's browser on a stand-in: a page whose check is what `view.check` says.
function stand() {
  const view = { check: "" };
  const page = {
    at: "",
    async goto(url) {
      this.at = url;
      return url.endsWith("/the-wall-check") ? { status: () => 403, headers: () => ({ "x-yerk-wall": "refused" }) } : null;
    },
    url() {
      return this.at;
    },
    async title() {
      return "A made-up form";
    },
    async evaluate(fn) {
      if (fn === scan) return [];
      if (fn === challenge) return view.check;
      return fn.length ? false : "A made-up form's text";
    },
    on() {},
    isClosed: () => false,
    async close() {},
  };
  const ctx = { async route() {}, on() {}, newPage: async () => page, pages: () => [page], async close() {} };
  return { view, deps: { launch: async () => ctx, lookup: async () => [{ address: "203.0.113.7", family: 4 }] } };
}

test("the room's browser tells inflight on a family's host without waiting on it, tells a named check, and runs nothing elsewhere", async () => {
  const work = fs.mkdtempSync(path.join(TMP, "room-work-"));
  const slow = keeperWith({ sleep: 10 });
  const b = stand();
  await closeBrowser();
  try {
    const s0 = spawned.count;
    const t0 = Date.now();
    const out = await browse({ action: "open", url: "https://apply.heron-apply.example/form/3" }, { work, settings: {}, deps: { ...b.deps, keeper: slow.keeper } });
    assert.ok(Date.now() - t0 < 1000, `the open took ${Date.now() - t0} ms`);
    assert.match(out, /^web_browser opened https:\/\/apply\.heron-apply\.example\/form\/3 in tab \d+/);
    assert.equal(spawned.count, s0 + 1);
    assert.deepEqual(await slow.args("inflight"), ["inflight", "--room", "made-up-room", "--url", "https://apply.heron-apply.example/form/3"]);
    const k = keeperWith();
    b.view.check = "Cloudflare's check";
    const tab = /in tab (\d+)/.exec(out)[1];
    assert.match(await browse({ action: "read", tab }, { work, settings: {}, deps: { ...b.deps, keeper: k.keeper } }), /a robot check stands in front of tab/);
    assert.ok(spawned.count > s0 + 1);
    assert.deepEqual(await k.args("tell"), ["tell", "--url", "https://apply.heron-apply.example/form/3", "--what", "challenge", "--caller", "yerk.room.made-up-room"]);
    const before = spawned.count;
    const none = keeperWith();
    await browse({ action: "open", url: "https://jobs.elsewhere.example/apply" }, { work, settings: {}, deps: { ...b.deps, keeper: none.keeper } });
    assert.equal(inflightKeeper(none.keeper, "https://jobs.elsewhere.example/apply"), false);
    assert.equal(spawned.count, before);
  } finally {
    slow.end();
    await closeBrowser();
  }
});
