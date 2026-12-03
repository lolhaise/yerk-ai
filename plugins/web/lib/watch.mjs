// The web watch: one yes or no question a script job with deliver = "tell" (a watch) asks of the web on its timer, its
// line `yerk web-watch "QUESTION"` (yerk_ai/cli.py runs ../watch.mjs under node, which runs this). Each run is ONE paid
// Exa search that also asks the engine the question about its own results (engines.js `decisions`), and no model; never
// the ladder, since no other engine answers a question and a watch that fell back to a plain search would be silent for
// ever. It prints nothing until the reading is yes at or above its line, then ONE line that no page wrote (the results'
// host names, never a title, a snippet or a path: a room is told a watch's output as a note of its own), and from then on
// it never searches for that question again, so a reading that dips and comes back cannot wake the room twice. It keeps
// one file a question in YERK_WATCH_STATE, the job's own folder, the same every run. A failure is one line on stderr and
// an exit code, which the daemon alerts: 2 an argument or not a watch, 3 the engine would not answer, 4 the search
// failed, 5 no key. Every call the engine answered books one `web_watch` spend row. Imports node's own modules,
// common.mjs and the engines alone, so it runs with no package installed.
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { PRICE, readKey, scrub, spend, where } from "./common.mjs";
import { exaDomainEntry, searchExa } from "./search/engines.js";

export const LINE = 0.9;
const COUNT = 8;
const TIMEOUT_MS = 20000;
const HOST = /^[a-z0-9-]+(\.[a-z0-9-]+)+$/;
const JOB = /^[a-z0-9][a-z0-9-]{0,59}$/; // yerk_ai/jobs.py NAME: a job's name is the only word of the line not ours or the room's
const TAKES = { "--query": "query", "--site": "site", "--days": "days", "--line": "line", "--private": "private", "--state": "state", "--room": "room" };

export const USAGE = `yerk web-watch QUESTION [--query TEXT] [--site HOST]... [--days N] [--line P] [--show]
A watch's line (a script job with deliver = "tell"): each run is one paid Exa search that asks the engine QUESTION, a yes
or no question of 10 to 300 characters, about its own results, and no model. It prints nothing until the reading is yes at
or above the line, then one line, and never searches for that question again.
  --query TEXT  the words to search with, 3 to 300 characters (default: the question)
  --site HOST   keep the search to this host; repeat for each
  --days N      only pages with a publish date in the last N days, 1 to 365; a page with no publish date is left out
  --line P      the reading at or above which it speaks, above 0.5 and below 1, two decimals kept (default 0.9)
  --show        by hand: print the reading whatever it is and keep nothing; refused in a watch's own run
  --private, --state, --room  the folders and the room, else YERK_PRIVATE, YERK_STATE and YERK_ROOM
Exit: 0 silent or spoke, 2 an argument or not a watch, 3 the engine would not answer, 4 the search failed, 5 no Exa key.
`;
export const NOT_A_WATCH = 'web-watch: this command is a watch\'s line (a script job with deliver "tell", which sets YERK_WATCH_STATE and YERK_JOB) or is run by hand with --show; nothing was searched.';
export const REFUSED = "web-watch: the search engine would not read the question as a yes or no one (no reading from 0 to 1); reword it as a yes or no question.";
export const SHOW_IN_A_WATCH = "web-watch: --show is a run by hand and this is a watch's own run (YERK_WATCH_STATE is set): take --show out of the job's line; nothing was searched.";

const chars = (s) => [...s].length;
const clean = (s) => String(s ?? "").replace(/\s+/g, " ").trim();
const two = (x) => x.toFixed(2);
const oneLine = (err) => clean(String(err?.message ?? err).split("\n")[0]).slice(0, 200);

// The arguments, or { bad: the one line naming the one that is wrong }.
export function parseArgs(argv) {
  const o = { sites: [] };
  const bad = (why) => ({ bad: `web-watch: ${why}; nothing was searched.` });
  for (let i = 0; i < argv.length; i++) {
    const a = String(argv[i]);
    if (a === "--show" || a === "--help" || a === "-h") {
      o[a === "--show" ? "show" : "help"] = true;
      continue;
    }
    const name = a.startsWith("--") && a.includes("=") ? a.slice(0, a.indexOf("=")) : a;
    if (name in TAKES) {
      const v = name !== a ? a.slice(name.length + 1) : argv[++i];
      if (v === undefined) return bad(`${name} needs a value`);
      if (TAKES[name] === "site") o.sites.push(String(v));
      else if (TAKES[name] in o) return bad(`${name} was given twice`);
      else o[TAKES[name]] = String(v);
    } else if (a.startsWith("-")) return bad(`${name.slice(0, 40)} is not an argument it takes (yerk web-watch --help)`);
    else if ("question" in o) return bad("one question only, in quotes; the words to search with go in --query");
    else o.question = a;
  }
  if (o.help) return { help: true };
  const question = clean(o.question);
  if (!question) return bad("the question is missing: a yes or no question of 10 to 300 characters, in quotes");
  if (chars(question) < 10 || chars(question) > 300) return bad(`the question must be 10 to 300 characters, and it is ${chars(question)}`);
  const query = "query" in o ? clean(o.query) : question;
  if (chars(query) < 3 || chars(query) > 300) return bad(`--query must be 3 to 300 characters, and it is ${chars(query)}`);
  const sites = [];
  for (const s of o.sites) {
    const host = exaDomainEntry(s);
    if (!host || !HOST.test(host) || host.startsWith("-")) return bad(`--site takes a host name such as news.example.com, not ${JSON.stringify(s.slice(0, 40))}`);
    sites.push(host);
  }
  const days = "days" in o ? (/^\d+$/.test(o.days) ? Number(o.days) : NaN) : null;
  if (days !== null && !(days >= 1 && days <= 365)) return bad("--days takes a whole number from 1 to 365");
  const line = "line" in o ? (/^\d*\.?\d+$/.test(o.line) ? Math.round(Number(o.line) * 100) / 100 : NaN) : LINE;
  if (!(line > 0.5 && line < 1)) return bad("--line takes a reading above 0.5 and below 1 (two decimals kept)");
  return { question, query, sites, days, line, show: Boolean(o.show), at: ["private", "state", "room"].flatMap((k) => (k in o ? [`--${k}`, o[k]] : [])) };
}

// One file a question: the question, the query, the sites and the days name it; the line does not, so a room that moves
// the line on the same question keeps its history.
export function stateName({ question, query, sites, days }) {
  const key = JSON.stringify([question, query, [...new Set(sites)].sort(), days]);
  return `web-watch-${createHash("sha256").update(key).digest("hex").slice(0, 12)}.json`;
}

const isTime = (v) => typeof v === "string" && Number.isFinite(Date.parse(v));
const shaped = (s) => Boolean(s) && typeof s === "object" && !Array.isArray(s) && typeof s.question === "string" && typeof s.line === "number" &&
  (s.last === null || typeof s.last === "number") && (s.at === null || isTime(s.at)) && (s.spoke === null || isTime(s.spoke));

function readState(file) {
  try {
    const s = JSON.parse(fs.readFileSync(file, "utf8"));
    if (shaped(s)) return { state: s };
  } catch (err) {
    if (err?.code === "ENOENT") return { state: null };
  }
  return { state: null, note: `web-watch: ${path.basename(file)} could not be read as a watch's state, so it counts as none and this run keeps a new one.` };
}

function writeState(file, s) {
  const tmp = `${file}.${process.pid}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(s) + "\n", { mode: 0o600 });
  fs.chmodSync(tmp, 0o600);
  fs.renameSync(tmp, file);
}

// A result's host: from its http(s) address, lower-cased, a plain name of at most 60 characters whose last part is not a
// number (an address in digits is no site's name); anything else is left out. Never a path, a title or a snippet.
export function hostOf(url) {
  const m = /^https?:\/\/(?:[^@/?#\s]*@)?([^/?#:\s]+)(?::\d+)?(?:[/?#]|$)/i.exec(String(url ?? ""));
  const host = m?.[1].toLowerCase();
  return host && host.length <= 60 && HOST.test(host) && !/\.\d+$/.test(host) ? host : undefined;
}

export function seenOn(results) {
  const hosts = [];
  for (const r of Array.isArray(results) ? results : []) {
    const host = hostOf(r?.url);
    if (host && !hosts.includes(host)) hosts.push(host);
    if (hosts.length === 3) break;
  }
  return hosts.length ? `Seen on: ${hosts.join(", ")}.` : "Seen on: no site named.";
}

// One run: { code, out, err }, never process.exit. `at` is where() of the --private, --state and --room given and the
// environment unless handed in; `deps.search` stands in for searchExa in the tests; `now` is the install's clock.
export async function webWatch(args = [], { at, deps = {}, env = process.env, now = new Date() } = {}) {
  const p = parseArgs(args);
  if (p.help) return { code: 0, out: USAGE, err: "" };
  if (p.bad) return { code: 2, out: "", err: `${p.bad}\n` };
  if (p.show && env.YERK_WATCH_STATE) return { code: 2, out: "", err: `${SHOW_IN_A_WATCH}\n` }; // a job's line with --show would wake its room at every run
  const job = String(env.YERK_JOB ?? "");
  if (!p.show && !(env.YERK_WATCH_STATE && JOB.test(job))) return { code: 2, out: "", err: `${NOT_A_WATCH}\n` };
  at ??= where(p.at, env);
  const said = [];
  const end = (code, out = "", line = "") => ({ code, out, err: [...said, line].filter(Boolean).map((x) => `${x}\n`).join("") });
  const file = p.show ? "" : path.join(env.YERK_WATCH_STATE, stateName(p));
  const { state, note } = p.show ? {} : readState(file);
  if (note) said.push(note);
  if (state?.spoke) return end(0); // it has spoken: no search, no spend, nothing said, ever again
  const kept = { question: p.question, line: p.line, last: null, at: null, spoke: null, ...state };
  const keep = (last, more = {}) => p.show || writeState(file, { ...kept, last, at: now.toISOString(), ...more });
  const fail = (code, line) => (keep(null), end(code, "", line)); // the state untouched but for `last` and `at`

  const key = readKey(at, "exa");
  if (!key.value) return fail(5, `web-watch: no Exa key (${key.why}), so nothing was searched.`);
  let r;
  try {
    r = await (deps.search ?? searchExa)({
      query: p.query, count: COUNT, snippetChars: 200, domainFilter: p.sites, apiKey: key.value, timeoutMs: TIMEOUT_MS,
      ...(p.days ? { dateAfter: new Date(now.getTime() - p.days * 86400000).toISOString().slice(0, 10) } : {}),
      decisions: { questions: { yes: { type: "noul", instructions: p.question } } },
    });
  } catch (err) {
    return fail(4, scrub(`web-watch: the search failed (${oneLine(err)}); no reading this run.`, [key.value]));
  }
  const billed = typeof r?.costDollars === "number" && Number.isFinite(r.costDollars);
  await spend(at, "web_watch", [{ engine: "exa", usd: billed ? r.costDollars : PRICE.exa, note: billed ? "billed" : "list price" }]);
  const answer = r?.decisions?.answers?.yes;
  if (!answer || typeof answer !== "object") return fail(4, "web-watch: the search failed (its reply held no reading of the question); no reading this run.");
  const yes = answer.noul;
  if (answer.type === "refusal" || typeof yes !== "number" || !(yes >= 0 && yes <= 1)) return fail(3, REFUSED);
  const seen = seenOn(r.results);
  if (p.show) return end(0, `web-watch: the web reads yes at ${two(yes)} to: "${p.question}" ${seen} (its line would be ${two(p.line)}; nothing kept)\n`);
  kept.line = p.line;
  if (yes < p.line) return keep(yes), end(0);
  keep(yes, { spoke: now.toISOString() });
  return end(0, `[web watch ${job}] the web now reads yes at ${two(yes)} (its line ${two(p.line)}) to: "${p.question}" ${seen} This is a search engine's reading, not a fact: look before you say it. This watch has stopped searching: remove job ${job}.\n`);
}
