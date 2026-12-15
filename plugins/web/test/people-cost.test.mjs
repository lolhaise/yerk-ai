// A person in a room is never told what a call cost, from this add-on's side: the daemon says which room is told by
// YERK_TOLD_COST in the add-on's env (yerk_ai/config.py TOLD_COST), 1 for a room that answers the owner alone; anything else
// there, or nothing, is a room with people. The refusals and the tool list are asked of server.mjs itself, started over stdio
// as a room's Claude Code starts it; a finished run is a stand-in Exa's. No network; every room, run and key is made up.
// Run: npm test (node --test test/).
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { after, test } from "node:test";
import { fileURLToPath } from "node:url";
import { where } from "../lib/common.mjs";
import { dayStamp } from "../lib/research.mjs";
import { webResearch, webResearchResult } from "../lib/tools.mjs";

const SERVER = fileURLToPath(new URL("../server.mjs", import.meta.url));
const ROOM = "example-room";
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "yerk-web-told-"));
after(() => fs.rmSync(TMP, { recursive: true, force: true }));
// A figure, or a word of price, cost or money (tests/test_people_cost.py's MONEY, and what a provider's bill adds to it).
const MONEY = /US\$|\$\s?\d|\b(?:usd|costs?|prices?|paid|spen[dt]s?|free|dollars?|cents?|money|bill(?:s|ed)?)\b/i;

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
  const rest = (r) => r.tools.filter((t) => !["web_research", "web_research_result"].includes(t.name));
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
