// A person in a room is never told what a call cost, from this add-on's side: the daemon says which room is told by
// YERK_TOLD_COST in the add-on's env (yerk_ai/config.py TOLD_COST), 1 for a room that answers the owner alone; anything else
// there, or nothing, is a room with people. The refusals and the tool list are asked of server.mjs itself, started over stdio
// as a room's Claude Code starts it; a finished run is a stand-in Exa's. Every text it can be handed is read by the add-on's
// own MONEY (lib/common.mjs), each from where the code keeps it and never retyped: every tool with every parameter, as the
// server lists them, and every row of the tables its first lines, no-key lines and walls are made from (T15). So a tool, an
// engine, a rung or a wall added later with a price in it is red here. No network; every room, run and key is made up.
// Run: npm test (node --test test/).
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { after, test } from "node:test";
import { fileURLToPath } from "node:url";
import { MONEY, where } from "../lib/common.mjs";
import { imageWall, runImage } from "../lib/fetch/image.js";
import { WALLS, describeWall, runFetchPlus } from "../lib/fetch/ladder.js";
import { _test as local } from "../lib/fetch/local.js";
import { resolveSettings } from "../lib/fetch/util.js";
import { dayStamp } from "../lib/research.mjs";
import { resetCooldowns } from "../lib/search/provider.js";
import { ENGINES } from "../lib/search/util.js";
import { SAID, saidOf, webFetch, webImage, webResearch, webResearchResult, webSearch } from "../lib/tools.mjs";

const SERVER = fileURLToPath(new URL("../server.mjs", import.meta.url));
const ROOM = "example-room";
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "yerk-web-told-"));
after(() => fs.rmSync(TMP, { recursive: true, force: true }));

// A made-up private folder with an Exa key and a state folder; `booked`: what the day's research runs are booked at already.
function layer(name, booked) {
  const l = { private: path.join(TMP, name, "private"), state: path.join(TMP, name, "state") };
  fs.mkdirSync(path.join(l.private, "secrets"), { recursive: true });
  fs.writeFileSync(path.join(l.private, "secrets", "exa.key"), "exa_FAKEKEY_1357924680abcd\n", { mode: 0o600 });
  fs.mkdirSync(path.join(l.state, "web", "research"), { recursive: true });
  if (booked !== undefined) fs.writeFileSync(path.join(l.state, "web", "research", "daily"), `${dayStamp()} ${booked}\n`);
  return l;
}

// server.mjs started for ROOM with `told` in YERK_TOLD_COST (undefined: not set), asked `calls` ([method, params]) in order.
async function asked(l, told, calls) {
  const env = { PATH: process.env.PATH, HOME: TMP, ...(told === undefined ? {} : { YERK_TOLD_COST: told }) };
  const child = spawn(process.execPath, [SERVER, "--private", l.private, "--state", l.state, "--room", ROOM], { env, stdio: ["pipe", "pipe", "inherit"] });
  const gone = new Promise((resolve) => child.on("close", resolve));
  const lines = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
  const ask = async (id, method, params) => {
    child.stdin.write(`${JSON.stringify({ jsonrpc: "2.0", id, method, params })}\n`);
    const { value, done } = await lines.next();
    assert.ok(!done, "the server ended with no answer");
    const got = JSON.parse(value);
    assert.equal(got.id, id);
    return got.result;
  };
  try {
    await ask(0, "initialize", { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "test", version: "0" } });
    child.stdin.write(`${JSON.stringify({ jsonrpc: "2.0", method: "notifications/initialized" })}\n`);
    const out = [];
    for (const [i, [method, params]] of calls.entries()) out.push(await ask(i + 1, method, params));
    return out;
  } finally {
    child.stdin.end();
    await gone;
  }
}

const XHIGH = ["tools/call", { name: "web_research", arguments: { query: "x", effort: "xhigh" } }];
const MEDIUM = ["tools/call", { name: "web_research", arguments: { query: "x" } }];
const LIST = ["tools/list", {}];
const textOf = (r) => r.content.map((c) => c.text).join("\n");
const said = (tools, name) => JSON.stringify(tools.tools.find((t) => t.name === name)); // a tool as the model is handed it

const PEOPLE_XHIGH = "web_research refused: effort xhigh needs the owner's yes, ask him in words; minimal, low, medium and high run without it.";
const OWNER_XHIGH = "web_research refused: effort xhigh (US$1.00 a run) needs the owner's yes, ask him in words; minimal, low, medium and high run without it.";
const PEOPLE_CAP = "web_research refused: today's research runs at medium are done (one daily limit, every room together); use web_search instead, and the limit resets at midnight.";
const OWNER_CAP = "web_research refused: this run (US$0.10 at medium) would pass the US$2.00 daily cap on Exa Agent runs (US$1.95 booked today, every room together); use web_search instead, and the cap resets at midnight.";

test("T8: effort xhigh's refusal in a room with people says it needs the owner's yes, with no figure and no word of price, cost or money; an owner room's names its price as before", async () => {
  const l = layer("t8");
  const [people] = await asked(l, "0", [XHIGH]);
  assert.doesNotMatch(textOf(people), MONEY);
  assert.deepEqual([people.isError, textOf(people)], [true, PEOPLE_XHIGH]);
  const [owner] = await asked(l, "1", [XHIGH]);
  assert.deepEqual([owner.isError, textOf(owner)], [true, OWNER_XHIGH]);
});

test("T9: the daily cap's refusal in a room with people says today's runs are done, use web_search, with no figure and no word of money; an owner room's names its three figures as before; nothing is booked by either", async () => {
  const l = layer("t9", 1.95);
  const [people] = await asked(l, "0", [MEDIUM]);
  assert.doesNotMatch(textOf(people), MONEY);
  assert.deepEqual([people.isError, textOf(people)], [true, PEOPLE_CAP]);
  const [owner] = await asked(l, "1", [MEDIUM]);
  assert.deepEqual([owner.isError, textOf(owner)], [true, OWNER_CAP]);
  assert.equal(fs.readFileSync(path.join(l.state, "web", "research", "daily"), "utf8"), `${dayStamp()} 1.95\n`);
});

test("T10: a room whose answer cannot be read is a room with people: nothing said, an empty word or any word but 1 gives no figure in either refusal or in the tool list", async () => {
  const l = layer("t10", 1.95);
  for (const told of [undefined, "", "yes"]) {
    const [xhigh, cap, tools] = await asked(l, told, [XHIGH, MEDIUM, LIST]);
    assert.doesNotMatch(textOf(xhigh) + textOf(cap) + said(tools, "web_research") + said(tools, "web_research_result"), MONEY, `YERK_TOLD_COST ${told}`);
    assert.deepEqual([textOf(xhigh), textOf(cap)], [PEOPLE_XHIGH, PEOPLE_CAP]);
  }
  const told = (v) => where([], v === undefined ? {} : { YERK_TOLD_COST: v }, "/anywhere").told;
  assert.deepEqual([undefined, "", "0", "true", "owner", "01", " 1", "1 ", "11"].map(told), Array(9).fill(undefined));
  assert.equal(told("1"), true);
});

test("the tool list: web_research and web_research_result as a room with people is handed them name no price and no cost; an owner room's say them as before, and every other tool is the same for both", async () => {
  const l = layer("list");
  const [[people], [owner]] = [await asked(l, "0", [LIST]), await asked(l, "1", [LIST])];
  for (const name of ["web_research", "web_research_result"]) assert.doesNotMatch(said(people, name), MONEY);
  const words = (r, name) => r.tools.find((t) => t.name === name).description; // the two say the same but for the figure: a change to one is seen in the other
  assert.equal(words(people, "web_research"), words(owner, "web_research").replace(/About US\$.* else US\$\d+\./, "A run takes up to 15 minutes, and every room shares one daily limit."));
  assert.equal(words(people, "web_research_result"), words(owner, "web_research_result").replace(", sources and cost,", " and sources,"));
  assert.match(said(people, "web_research"), /with sources; a single fact or page is web_search or web_fetch\. A run takes up to 15 minutes, and every room shares one daily limit\. A run still going after about 3 minutes comes back as a run id for web_research_result\./);
  assert.match(said(people, "web_research"), /"How far a run digs, the least first: minimal, low, medium \(default\), high\."/);
  assert.match(said(people, "web_research_result"), /then returns its answer and sources, or says it is still running\./);
  assert.match(said(owner, "web_research"), /web_fetch\. About US\$0\.10 a run at medium, up to 15 minutes; every room shares one daily cap, the one web\.json sets, else US\$2\. A run still going/);
  assert.match(said(owner, "web_research"), /"Fixed price a run: minimal US\$0\.012, low US\$0\.025, medium US\$0\.10 \(default\), high US\$0\.50\."/);
  assert.match(said(owner, "web_research_result"), /then returns its answer, sources and cost, or says it is still running\./);
  const rest = (r) => r.tools.filter((t) => !["web_fetch", "web_search", "web_image", "web_research", "web_research_result"].includes(t.name));
  assert.deepEqual(rest(people), rest(owner));
  assert.deepEqual(people.tools.map((t) => [t.name, Object.keys(t.inputSchema.properties)]), owner.tools.map((t) => [t.name, Object.keys(t.inputSchema.properties)]));
});

test("a finished run's answer, the file it is kept in and the list of kept answers name no cost in a room with people, each as before in an owner room; the day, the run's row and its spend are booked the same", async () => {
  const query = "Which parks in the example city have a pond?";
  const run = (status) => ({
    id: "agent_run_pond01", object: "agent_run", status, request: { query, effort: "medium" },
    output: { text: "Two parks have a pond.", structured: null, grounding: [] }, costDollars: { total: 0.12 },
  });
  const real = globalThis.fetch;
  globalThis.fetch = async (url, init) => new Response(JSON.stringify(run(init.method === "POST" ? "queued" : "completed")), { status: 200 });
  const got = {};
  try {
    for (const [who, told] of [["people", "0"], ["owner", "1"]]) {
      const l = layer(`run-${who}`);
      const at = where(["--private", l.private, "--state", l.state, "--room", ROOM], { YERK_TOLD_COST: told }, "/anywhere");
      const answer = textOf(await webResearch({ query }, { at, deps: { every: 1 } }));
      const collected = textOf(await webResearchResult({ run_id: "agent_run_pond01" }, { at, deps: { every: 1 } }));
      const dir = path.join(l.state, "rooms", ROOM, "work", "research");
      const file = path.join(dir, fs.readdirSync(dir).find((n) => n.endsWith(".md")));
      const row = JSON.parse(fs.readFileSync(path.join(l.state, "web", "research", "runs.jsonl"), "utf8"));
      const spend = JSON.parse(fs.readFileSync(path.join(l.state, "web", "spend-unledgered.jsonl"), "utf8")); // no ledger in a made-up state
      got[who] = {
        answer, collected, file, kept: fs.readFileSync(file, "utf8"), list: textOf(await webResearchResult({}, { at })),
        booked: [fs.readFileSync(path.join(l.state, "web", "research", "daily"), "utf8"), { ...row, ts: 0 }, { ...spend, t: 0 }],
      };
    }
  } finally {
    globalThis.fetch = real;
  }
  const { people, owner } = got;
  for (const k of ["answer", "collected", "kept", "list"]) assert.doesNotMatch(people[k], MONEY, k);
  for (const k of ["answer", "collected"]) {
    assert.equal(people[k].split("\n").at(-1), "[run agent_run_pond01 · completed · effort medium]");
    assert.equal(owner[k].split("\n").at(-1), "[run agent_run_pond01 · completed · effort medium · cost US$0.120]");
  }
  const facts = (t) => t.split("\n").slice(2, 8).map((x) => x.replace(/^Saved: .*/, "Saved"));
  assert.deepEqual(facts(people.kept), [`Question: ${query}`, "Run: agent_run_pond01", "Effort: medium", "Status: completed", "Saved", ""]);
  assert.deepEqual(facts(owner.kept), [`Question: ${query}`, "Run: agent_run_pond01", "Effort: medium", "Cost: US$0.120", "Status: completed", "Saved"]);
  assert.equal(people.list.split("\n")[1], `- ${dayStamp()} · medium · "${query}" · ${people.file}`);
  assert.equal(owner.list.split("\n")[1], `- ${dayStamp()} · medium · US$0.120 · "${query}" · ${owner.file}`);
  assert.deepEqual(people.booked, owner.booked);
  assert.deepEqual([people.booked[0], people.booked[1].cost, people.booked[2].usd], [`${dayStamp()} 0.12\n`, 0.12, 0.12]);
});

// ---- every text of the add-on's own a room with people is handed ----------------------------------------------------

test("T15: every tool server.mjs hands a room with people, with each parameter, names no price; web_fetch, web_search and web_image say the order they try things in, and an owner room's say what each step costs as before", async () => {
  const l = layer("t15");
  const [[people], [owner]] = [await asked(l, undefined, [LIST]), await asked(l, "1", [LIST])];
  assert.deepEqual(people.tools.map((t) => t.name), owner.tools.map((t) => t.name));
  for (const t of people.tools) assert.doesNotMatch(JSON.stringify(t), MONEY, t.name);
  const words = (r, name) => r.tools.find((t) => t.name === name).description;
  const cut = (name, ...pairs) => pairs.reduce((t, [a, b]) => {
    assert.equal(t.split(a).length, 2, `an owner room's ${name} says "${a}" once`);
    return t.replace(a, b);
  }, words(owner, name)); // a change to one of the two is seen in the other
  assert.equal(words(people, "web_fetch"), cut("web_fetch", ["then its stealth browser and trawl when installed (all free), then Browserbase (paid) only when a site blocks those.",
    "then its stealth browser and trawl when installed, then Browserbase only when a site blocks those."], ["(F1 to F3 free, L1 to L3 Browserbase)", "(F1 to F3 on this machine, L1 to L3 Browserbase)"]));
  assert.equal(words(people, "web_search"), cut("web_search", ["Exa first, then Parallel's paid Search API (each with its key)", "Exa first, then Parallel's Search API (each with its key)"]));
  assert.equal(words(people, "web_image"), cut("web_image", ["read by a plain fetch from this machine first (free) and Browserbase Fetch (paid) only when a site refuses that.",
    "read by a plain fetch from this machine first and by Browserbase Fetch only when a site refuses that."]));
});

// The add-on's tables as an owner room reads them: today's words, each whole (the control).
const OWNER = {
  rung: {
    F1: "a plain fetch from this machine, free", F2: "this machine's own stealth browser, free", F3: "trawl's browser on this machine, free", L1: "Browserbase Fetch, paid",
    L2: "Browserbase Fetch with proxies, paid", L3n: "a Browserbase browser session without proxies, paid", L3: "a Browserbase browser session, paid",
  },
  engine: {
    exa: "Exa, paid", "parallel-paid": "Parallel's paid Search API", you: "You.com's keyless search, free", parallel: "Parallel's keyless search, free",
    firecrawl: "Firecrawl keyless, free", duckduckgo: "DuckDuckGo, free",
  },
  no_key: {
    web_fetch: "only the free rungs on this machine can run", web_image: "only the free rung on this machine can run", web_search: "paid Parallel was skipped",
  },
  oebb: { read: "plain reads from this machine, free" },
};

test("T15: every row an answer's first line, no-key line and wall line is made from names no price in a room with people, and is today's to the byte in an owner room", () => {
  const rows = Object.entries(SAID).flatMap(([part, t]) => Object.entries(t).map(([id, said]) => [part, id, said]));
  assert.ok(rows.length >= 17);
  for (const [part, id, said] of rows) {
    assert.equal(said.length, 2, `${part} ${id}: one line a room with people, one a room told`);
    assert.doesNotMatch(saidOf(part, id, undefined), MONEY, `${part} ${id}`);
  }
  for (const id of ENGINES) assert.doesNotMatch(saidOf("engine", id), MONEY, `an engine searchOrder can name, ${id}`); // one with no row is said by its id
  assert.deepEqual(Object.fromEntries(Object.entries(SAID).map(([part, t]) => [part, Object.fromEntries(Object.keys(t).map((id) => [id, saidOf(part, id, true)]))])), OWNER);
  // the walls: the ladder's table, the picture's own cases off its source, and the walls made from a status or an unknown word
  const pictures = [...imageWall.toString().matchAll(/case "(\w+)"/g)].map((m) => m[1]);
  assert.ok(WALLS.length >= 20 && pictures.length >= 8 && pictures.includes("no_key"));
  for (const wall of [...WALLS, ...pictures, "http_402", "http_404", "http_429", "http_503", "bb_http_500", "another_wall"]) {
    assert.doesNotMatch(describeWall(wall).join(" "), MONEY, wall);
    for (const p of [{ wall }, { wall, outcome: wall, type: "text/html" }]) assert.doesNotMatch(imageWall(p).join(" "), MONEY, `web_image: ${wall}`);
  }
  assert.deepEqual(describeWall("no_key", true), ["No Browserbase API key is configured, so no rung could run.", "no", "Put a Browserbase key in the private folder's secrets/browserbase.key, or turn the free rungs on (localEnabled)."]);
  assert.deepEqual(describeWall("bb_quota", true), ["Browserbase says the plan quota is used up.", "no", "Check the Browserbase billing page; overage may be switched off."]);
  assert.deepEqual(imageWall({ wall: "no_key" }, undefined, true), ["The free rung did not get the picture, and there is no Browserbase key for the paid ones.", "Put a Browserbase key in the private folder's secrets/browserbase.key, or ask the owner for a screenshot."]);
  const same = [...new Set([...WALLS, ...pictures])].filter((w) => !["no_key", "bb_quota"].includes(w)); // every other wall says the same in both
  for (const wall of same) assert.deepEqual([describeWall(wall), imageWall({ wall })], [describeWall(wall, true), imageWall({ wall }, undefined, true)], wall);
});

const CF = fs.readFileSync(new URL("./fixtures/cf-g2.html", import.meta.url), "utf8");
const PAGE = `<!doctype html><html><head><title>Two ponds in the example park</title></head><body><article><h1>Two ponds in the example park</h1>${"<p>The example park has two ponds, one by the gate and one by the hill, and a path goes round the two of them in half an hour.</p>".repeat(8)}</article></body></html>`;
const html = (body, status = 200) => new Response(body, { status, headers: { "content-type": "text/html; charset=utf-8" } });
const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const CREDITS = "You have run out of credits. Top up at the billing page.";

// The add-on's answers to one call, in a room with people and in an owner room, each on a layer of its own with `keys` there.
async function both(name, keys, call) {
  const out = {};
  for (const [who, told] of [["people", undefined], ["owner", true]]) {
    local.resetGuards();
    resetCooldowns();
    const l = layer(`${name}-${who}`);
    fs.rmSync(path.join(l.private, "secrets", "exa.key"));
    for (const k of keys) fs.writeFileSync(path.join(l.private, "secrets", k), "FAKEKEY_1357924680abcd\n", { mode: 0o600 });
    fs.writeFileSync(path.join(l.private, "web.json"), JSON.stringify({ search: { videoLeg: false, cacheTtlMinutes: 0 } }));
    const at = { private: l.private, state: l.state, web: path.join(l.state, "web"), room: ROOM, ...(told ? { told } : {}) };
    out[who] = textOf(await call(at)).replaceAll(path.join(TMP, `${name}-${who}`), "<layer>").replace(/\b\d+ ms\b/g, "N ms");
  }
  return out;
}
const rig = (over = {}) => ({
  localFetchImpl: async () => html(CF, 403),
  localBrowserRung: async () => ({ rung: "F2", ok: false, wall: "challenge", verdict: "challenge", outcome: "challenge:cloudflare", status: 403, ms: 3, next: "BB" }),
  trawlFetchImpl: async () => { throw Object.assign(new TypeError("fetch failed"), { cause: { code: "ECONNREFUSED" } }); },
  fetchImpl: async () => json({}, 404),
  settingsOverrides: { l3Enabled: false },
  ...over,
});

test("T15: the answers themselves, page and picture: read here, read by Browserbase, refused with no key, refused by Browserbase's own limit and capped by the minute name no price in a room with people; an owner room's are today's words", async () => {
  const bb = (url) => (String(url).endsWith("/v1/fetch") ? json({ statusCode: 200, headers: { "content-type": "text/html" }, content: PAGE, contentType: "text/html" }) : json({}, 404));
  const url = "https://park.example/ponds";
  const here = await both("f1", [], (at) => webFetch({ url }, { at, deps: rig({ localFetchImpl: async () => html(PAGE) }) }));
  const there = await both("l1", ["browserbase.key"], (at) => webFetch({ url }, { at, deps: rig({ localBrowserRung: async () => ({ rung: "F2", ok: false, wall: "thin", verdict: "thin", outcome: "thin:shell", status: 200, ms: 3, next: "BB" }), fetchImpl: async (u) => bb(u) }) }));
  const walled = await both("walled", [], (at) => webFetch({ url }, { at, deps: rig() }));
  const bill = await both("bill", ["browserbase.key"], (at) => webFetch({ url }, { at, deps: rig({ localFetchImpl: async () => html("<p>x</p>"), localBrowserRung: async () => ({ rung: "F2", ok: false, wall: "thin", verdict: "thin", outcome: "thin:shell", status: 200, ms: 3, next: "BB" }), fetchImpl: async () => json({ message: CREDITS }, 402) }) }));
  const picture = await both("picture", [], (at) => webImage({ url: "https://park.example/pond.png" }, { at, deps: rig() }));
  for (const [k, got] of Object.entries({ here, there, walled, bill, picture })) assert.doesNotMatch(got.people, MONEY, k);
  assert.match(here.people, /^web_fetch read https:\/\/park\.example\/ponds at F1 \(a plain fetch from this machine\): HTTP 200, \d+ characters\.\nNo Browserbase key \(secrets\/browserbase\.key is not in the private folder\): only the rungs on this machine can run\.\n/);
  assert.match(here.owner, /^web_fetch read https:\/\/park\.example\/ponds at F1 \(a plain fetch from this machine, free\): HTTP 200, \d+ characters\.\nNo Browserbase key \(secrets\/browserbase\.key is not in the private folder\): only the free rungs on this machine can run\.\n/);
  assert.match(there.people, / at L1 \(Browserbase Fetch\): HTTP 200, /);
  assert.match(there.owner, / at L1 \(Browserbase Fetch, paid\): HTTP 200, /);
  assert.match(walled.people, /\nCeiling: two rungs met the same cloudflare wall, so the fetch rungs L1 and L2 were skipped/);
  assert.match(walled.owner, /\nCeiling: two free rungs met the same cloudflare wall, so the fetch rungs L1 and L2 were skipped/);
  assert.match(bill.people, /wall bb_quota.*What stopped it: Browserbase says its limit for this account is used up\.\n.*\nNext move: Read another source, or tell the owner, who can see to it at Browserbase\./s);
  assert.match(bill.owner, /wall bb_quota.*What stopped it: Browserbase says the plan quota is used up\.\n.*\nNext move: Check the Browserbase billing page; overage may be switched off\./s);
  assert.match(picture.people, /only the rung on this machine can run\.\nWhat stopped it: The plain fetch did not get the picture, and there is no Browserbase key for the rungs after it\.\n/);
  assert.match(picture.owner, /only the free rung on this machine can run\.\nWhat stopped it: The free rung did not get the picture, and there is no Browserbase key for the paid ones\.\n/);
  // the picture's line when this machine's reads are at their cap for the minute, the one it allows taken by the first
  const settings = resolveSettings({ stateDir: path.join(TMP, "capped"), localMaxPerMinute: 1 });
  const pond = (told) => runImage({ url: "https://park.example/pond.png", settings, told, deps: rig() });
  assert.equal((await pond()).skipped, "");
  for (const [told, word] of [[undefined, "plain"], [true, "free"]]) {
    const r = await pond(told);
    assert.equal(r.skipped, `F1 skipped: this machine's ${word} reads are at their per-minute cap, shared by every room.`);
  }
});

const search = async (handler, call) => {
  const real = globalThis.fetch;
  globalThis.fetch = async (url) => handler(String(url));
  try {
    return await call();
  } finally {
    globalThis.fetch = real;
  }
};
const EXA = { results: [{ title: "Two ponds", url: "https://park.example/ponds", highlights: ["Two ponds in the example park."] }] };

test("T15: web_search's answers, by Exa, by Parallel after Exa failed, with no key and with nothing found, name no price in a room with people, the engines tried among them; an owner room's are today's words", async () => {
  const ask = (name, keys, handler) => search(handler, () => both(name, keys, (at) => webSearch({ query: "example ponds" }, { at })));
  const parallel = { search_id: "s1", results: [{ url: "https://park.example/ponds", title: "Two ponds", excerpts: ["Two ponds in the example park."] }] };
  const exa = await ask("exa", ["exa.key", "parallel.key"], () => json(EXA));
  const second = await ask("second", ["exa.key", "parallel.key"], (url) => (url.includes("exa.ai") ? json({ error: CREDITS }, 402) : json(parallel)));
  const nothing = await ask("nothing", ["exa.key", "parallel.key"], (url) => (url.includes("exa.ai") || url.includes("api.parallel.ai") ? json({ results: [] }) : json({}, 500)));
  for (const [k, got] of Object.entries({ exa, second, nothing })) assert.doesNotMatch(got.people, MONEY, k);
  const first = (t) => t.split("\n")[0];
  assert.deepEqual([first(exa.people), first(exa.owner)], ['web_search "example ponds": 1 results from Exa.', 'web_search "example ponds": 1 results from Exa, paid.']);
  assert.deepEqual(second.people.split("\n").slice(0, 2), ['web_search "example ponds": 1 results from Parallel\'s Search API.', "Engines tried: Exa http, Parallel's Search API answered 1."]);
  assert.deepEqual(second.owner.split("\n").slice(0, 2), ['web_search "example ponds": 1 results from Parallel\'s paid Search API.', "Engines tried: exa http, parallel-paid answered 1."]);
  assert.match(first(nothing.people), /^web_search "example ponds": no results \(Exa empty, Parallel's Search API empty, You\.com's keyless search \w+, Parallel's keyless search \w+\)\.$/);
  assert.match(first(nothing.owner), /^web_search "example ponds": no results \(exa empty, parallel-paid empty, you \w+, parallel \w+\)\.$/);
  const none = await ask("none", [], (url) => (url.includes("you.com") ? json({}, 500) : json({}, 500)));
  assert.doesNotMatch(none.people, MONEY);
  assert.ok(none.people.includes("\nNo Parallel key (secrets/parallel.key is not in the private folder): Parallel's Search API was skipped.\n"));
  assert.ok(none.owner.includes("\nNo Parallel key (secrets/parallel.key is not in the private folder): paid Parallel was skipped.\n"));
});

test("T16: a provider's own words on a failed request pass in a room with people only with no word of money in them: a 402 gives its status alone, in web_research, in a collect and in web_search; an owner room reads them as they came", async () => {
  const key = ["exa.key"];
  const refused = (status, message) => (call) => search(() => json({ error: { type: "x", code: "X", message } }, status), call);
  const start = (at) => webResearch({ query: "example ponds" }, { at, deps: { every: 1 } });
  const bill = await refused(402, CREDITS)(() => both("t16", key, start));
  assert.doesNotMatch(bill.people, MONEY);
  assert.deepEqual([bill.people, bill.owner], ["web_research could not run: HTTP 402", `web_research could not run: HTTP 402 on POST /agent/runs: ${CREDITS}`]);
  const plain = await refused(402, "Request refused.")(() => both("t16-plain", key, start)); // a 402 is a bill whatever it says
  assert.equal(plain.people, "web_research could not run: HTTP 402");
  const other = await refused(400, "outputSchema is not valid.")(() => both("t16-other", key, start));
  assert.deepEqual([other.people, other.owner], Array(2).fill("web_research could not run: HTTP 400 on POST /agent/runs: outputSchema is not valid."));
  const collect = await refused(429, "Monthly budget reached.")(() => both("t16-collect", key, (at) => webResearchResult({ run_id: "agent_run_pond01" }, { at, deps: { every: 1 } })));
  assert.deepEqual([collect.people, collect.owner], ["web_research_result could not run: HTTP 429", "web_research_result could not run: HTTP 429 on GET /agent/runs/agent_run_pond01: Monthly budget reached."]);
  // a run Exa ended for its price, and one it ended for its time
  const ended = (message) => () => json({ id: "agent_run_pond01", status: "failed", request: { effort: "medium" }, error: { message } });
  const over = await search(ended("The run passed its spend limit."), () => both("t16-ended", key, (at) => webResearchResult({ run_id: "agent_run_pond01" }, { at, deps: { every: 1 } })));
  assert.deepEqual([over.people.split("\n")[0], over.owner.split("\n")[0]], ["The run failed.", "The run failed: The run passed its spend limit."]);
  const late = await search(ended("The run took too long."), () => both("t16-late", key, (at) => webResearchResult({ run_id: "agent_run_pond01" }, { at, deps: { every: 1 } })));
  assert.equal(late.people.split("\n")[0], "The run failed: The run took too long.");
  // every engine refused: each by its name, the two that named a bill by their status alone, the others in their own words
  const down = await search((url) => (url.includes("exa.ai") ? json({ error: CREDITS }, 402) : url.includes("api.parallel.ai") ? json({ error: { message: "key budget reached" } }, 403) : json({ error: "down for repair" }, 503)),
    () => both("t16-search", ["exa.key", "parallel.key"], (at) => webSearch({ query: "example ponds" }, { at })));
  assert.doesNotMatch(down.people, MONEY);
  assert.match(down.people, /^web_search could not run: All search engines failed \(Exa: HTTP 402; Parallel's Search API: HTTP 403; You\.com's keyless search: HTTP 503: .*down for repair.*; Parallel's keyless search: HTTP 503: .*down for repair.*\)\.$/);
  assert.match(down.owner, /^web_search could not run: All search engines failed \(exa: exa HTTP 402: .*run out of credits.*; parallel-paid: parallel-paid HTTP 403: .*key budget reached.*; you: you HTTP 503: .*; parallel: parallel HTTP 503: .*\)\.$/);
});
