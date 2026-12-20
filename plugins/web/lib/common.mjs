// yerk-web's shared reads and writes, used by tools.mjs, research.mjs, watch.mjs and the fetch and search code: where the install
// lives, the keys from the private folder's secrets (read on every call, kept in this process's memory only and never
// written to a file, a log, a tool result or the environment: the search code spawns children for YouTube), the
// optional settings file, a lock for the small state files every room's process shares, the per-minute window those
// processes book together, and the spend row each paid call leaves in Yerk's ledger at its list price or its bill.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

// ---- where the install lives ------------------------------------------------------------------
// --private names the private folder (its secrets/ and web.json), else YERK_PRIVATE. --state, else YERK_STATE, else
// $XDG_STATE_HOME/yerk, else ~/.local/state/yerk, as yerk_ai/config.py finds it. --room, else YERK_ROOM, else the room
// whose work folder this process runs in (Claude Code starts a room's servers in <state>/rooms/<room>/work). `work`, where
// web_image saves a picture for the room's Read: the folder this process runs in when it is that room's work folder, else
// <state>/rooms/<room>/work; with no room, the folder it runs in. `limit`: the room's own limit on a call to this server,
// in ms, from YERK_TOOL_TIMEOUT, which Yerk sets from the server's `timeout` in rooms.toml (Claude Code cuts a call there
// and drops its answer, and ignores one under a second); null when none is set. `own`, where this process writes its
// state: <state>/web whenever this process can write the state folder (a room's process, and a people worker's add-ons,
// which run in an open unit of their own: so no state of theirs, and no fetch browser's profile, is ever in a folder
// their shell can write). Only for a Yerk worker (YERK_WORKER its id, hex, at most 12 characters, and YERK_WORK_DIR its
// own folder, as Yerk's worker start sets them) that cannot, an owner worker's add-ons inside its unit, whose state
// folder is mounted read-only (need 109 of 2026-11-18: every web_fetch in a worker failed on the rate window's lock), is
// it <its folder>/web; <state>/web stays `web` there, read for what every room's process booked and learned (takeWindow's
// `also`, the site memory) and never written. `writable` asks once, for a worker only; the tests stand in for it.
// `told`: this room is told what a call cost, YERK_TOLD_COST set to 1, the daemon's own answer (yerk_ai/config.py
// owner_alone: a room that answers the owner alone), which it writes after the table's own env at each start of the room
// or of its worker. Anything else there, or nothing, is a room with people: no answer of this add-on names a figure or says a
// word of MONEY (below). `free`: this room reads the web the free way only, `--free` in its own web-ladder table's args beside
// its --room (an argument, never an env key: a process's arguments are its own table's line alone, where an env key comes in
// from whatever started it, so no other room and no parent can turn it on or off). A Yerk worker's add-on is the room's own
// table with its args as written (yerk_ai/workers.py room_addons), so a room's workers read it too. Absent, every tool is as
// before; on, no rung or engine that books a spend row runs and web_research refuses (tools.mjs).
const canWrite = (dir) => {
  try {
    fs.accessSync(dir, fs.constants.W_OK);
    return true;
  } catch {
    return false;
  }
};
export function where(argv = process.argv.slice(2), env = process.env, cwd = process.cwd(), writable = canWrite) {
  const arg = (name) => {
    const i = argv.indexOf(`--${name}`);
    return i >= 0 && argv[i + 1] ? argv[i + 1] : undefined;
  };
  const home = (p) => (p === "~" ? os.homedir() : p?.startsWith("~/") ? path.join(os.homedir(), p.slice(2)) : p);
  const priv = home(arg("private") ?? env.YERK_PRIVATE);
  const state = path.resolve(home(arg("state") ?? env.YERK_STATE ?? path.join(env.XDG_STATE_HOME || path.join(os.homedir(), ".local/state"), "yerk")));
  const base = env.CLAUDE_PROJECT_DIR || cwd;
  const own = /\/rooms\/([^/]+)\/work\/?$/.exec(base)?.[1];
  const room = arg("room") ?? env.YERK_ROOM ?? own;
  const work = path.resolve(room && own !== room ? path.join(state, "rooms", room, "work") : base);
  const limit = Number(env.YERK_TOOL_TIMEOUT);
  const folder = String(env.YERK_WORK_DIR || "");
  const worker = /^[0-9a-f]{1,12}$/.test(String(env.YERK_WORKER || "")) && path.isAbsolute(folder) ? String(env.YERK_WORKER) : null;
  const web = path.join(state, "web");
  // people: an add-on of a Yerk worker from a room with people (its add-ons unit sets YERK_PEOPLE_WORKER after the table's own env)
  const people = env.YERK_PEOPLE_WORKER === "1" ? { people: true } : {};
  const told = env.YERK_TOLD_COST === "1" ? { told: true } : {};
  const free = argv.includes("--free") ? { free: true } : {};
  return { private: priv ? path.resolve(priv) : "", state, web, own: worker && !writable(state) ? path.join(path.resolve(folder), "web") : web, worker, room: room || null, work, limit: Number.isInteger(limit) && limit >= 1000 ? limit : null, ...people, ...told, ...free };
}

// The room's work folder, as where() names it; an `at` made by hand (the tests) gives the folder its room implies.
// web_image saves a picture there and web_research keeps an answer there.
export const workOf = (at) => at.work || (at.room ? path.join(at.state, "rooms", at.room, "work") : process.cwd());

// The root a room's folders are opened from without following a link (nolink.mjs): the state folder when the work folder
// lies inside it (by its path, or by the state folder's real path), so every part from there down (rooms, the room,
// work, web) is opened that way; else the work folder itself, so every part below it is. A Yerk worker's process
// (`worker`) whose work folder lies outside the state folder (its own, under a workers root set elsewhere) roots at the
// folder above it instead: the worker's shell writes the folder holding its work folder and can put a link where the work
// folder was, so the work folder itself is opened that way too, never by its path.
export function rootOf(at) {
  const work = path.resolve(workOf(at));
  const holds = (root) => Boolean(root) && work.startsWith(root + path.sep);
  const state = at.state ? path.resolve(at.state) : "";
  if (holds(state)) return state;
  let real = "";
  try {
    real = state && fs.realpathSync(state);
  } catch {}
  return holds(real) ? real : at.worker ? path.dirname(work) : work;
}

// ---- keys and settings, read on every call --------------------------------------------------------
// One file per key in <private>/secrets/, its first line, as the harness keeps its own (secrets/openai.key).
export const KEY_FILES = { exa: "exa.key", parallel: "parallel.key", browserbase: "browserbase.key", browserbaseProject: "browserbase-project.id" };

// `why` says what is missing, for the one no-key line; it never carries a value.
export function readKey(at, name) {
  const file = `secrets/${KEY_FILES[name]}`;
  if (!at.private) return { value: "", why: `${file} was not read: no private folder was given (--private)` };
  try {
    const value = fs.readFileSync(path.join(at.private, file), "utf8").split("\n")[0].trim();
    return value ? { value } : { value: "", why: `${file} is empty` };
  } catch (err) {
    return { value: "", why: err?.code === "ENOENT" ? `${file} is not in the private folder` : `${file} could not be read (${err?.code || "error"})` };
  }
}

// <private>/web.json, optional: {"fetch": {...}, "search": {...}, "research": {...}}, each with the keys its code reads
// (lib/fetch/util.js and lib/search/util.js DEFAULTS, research.mjs dailyUsd). Keys never go here: a key field in it is
// dropped (tools.mjs), so the secrets folder stays the one place a key lives.
export function readSettings(at) {
  if (!at.private) return { conf: {} };
  try {
    const conf = JSON.parse(fs.readFileSync(path.join(at.private, "web.json"), "utf8"));
    return { conf: conf && typeof conf === "object" && !Array.isArray(conf) ? conf : {} };
  } catch (err) {
    if (err?.code === "ENOENT") return { conf: {} };
    return { conf: {}, note: `web.json in the private folder could not be read (${err?.code || "not JSON"}), so every setting ran on its default.` };
  }
}

export function section(conf, name) {
  const c = conf?.[name];
  return c && typeof c === "object" && !Array.isArray(c) ? c : {};
}

export function scrub(text, secrets) {
  let t = String(text);
  for (const s of secrets) if (s && s.length >= 6) t = t.split(s).join("<key>");
  return t;
}

// ---- what a call cost, and who is told it ---------------------------------------------------------
// A figure, or a word of price, cost, money or a provider's bill. In a room that is not told what a call cost (where's
// `told`) no line and no description of this add-on's own holds one, and a provider's words on a failed request pass only
// without one (plainly). test/people-cost.test.mjs reads every text by this same MONEY.
export const MONEY = /US\$|\$\s?\d|\b(?:usd|costs?|prices?|priced|pricing|paid|unpaid|prepaid|pay-per-\w+|spen[dt]s?|free|dollars?|cents?|money|bill(?:s|ed|ing)?|charge[sd]?|fees?|cheap(?:er|est)?|credits?|budgets?|balance|quotas?|subscriptions?|invoices?|metered)\b/i;

export const firstLine = (err) => String(err?.message || err).split("\n")[0].slice(0, 300);

// A provider's own `words`, as this room reads them: whole in a room told what a call cost; in any other only when they hold
// no word of MONEY and answer no HTTP 402, which is a bill whatever it says, else `instead`.
export const plainly = (words, { told, status, instead = "" }) => (told || (status !== 402 && !MONEY.test(words)) ? words : instead);

// A failed request as this room reads it: the error's first line by `plainly`, else the HTTP status alone.
export const worded = (err, told) => {
  const status = err?.status ?? err?.httpStatus;
  return plainly(firstLine(err), { told, status, instead: status ? `HTTP ${status}` : "the request failed" });
};

// ---- one writer at a time on a shared state file ------------------------------------------------
const pause = (ms) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);

export function withLock(file, fn) {
  const lock = `${file}.lock`;
  fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 });
  for (let i = 0; i < 50; i++) {
    let fd;
    try {
      fd = fs.openSync(lock, "wx", 0o600);
    } catch (err) {
      if (err?.code !== "EEXIST") throw err;
      try {
        if (Date.now() - fs.statSync(lock).mtimeMs > 5000) fs.unlinkSync(lock); // a crashed holder's lock
      } catch {}
      pause(10);
      continue;
    }
    fs.closeSync(fd);
    try {
      return fn();
    } finally {
      try {
        fs.unlinkSync(lock);
      } catch {}
    }
  }
  return fn(); // held past half a second: book without it rather than stall the call
}

// ---- the per-minute caps, one window for every room's process -----------------------------------
// Each room that attaches yerk-web starts its own process, so a cap kept in one process's memory would grow with the
// rooms. Every cap is booked here instead, in one file the processes share: null when a slot was booked, else "all"
// (the window holds perMinute already) or "key" (it holds perKey for this key, a host). `also`: windows counted with
// this one and never written, the shared one an owner worker reads but may not write (where's `own`), so its reads keep
// to the caps with every room's; the rooms do not count an owner worker's, since its shell can write its folder. A people
// worker's add-ons book in the shared window itself (where's `own`), so its bookings count with the rooms'.
const inWindow = (file, now) => {
  try {
    const t = JSON.parse(fs.readFileSync(file, "utf8")).t;
    return Array.isArray(t) ? t.filter((e) => Array.isArray(e) && e[0] > now - 60000) : [];
  } catch {
    return [];
  }
};

export function takeWindow(file, { key = "", perMinute = 0, perKey = 0, now = Date.now(), also = [] }) {
  if (!(perMinute > 0) && !(perKey > 0)) return null;
  return withLock(file, () => {
    const w = inWindow(file, now);
    const all = [...w, ...also.flatMap((f) => inWindow(f, now))];
    if (perMinute > 0 && all.length >= perMinute) return "all";
    if (perKey > 0 && all.filter((e) => e[1] === key).length >= perKey) return "key";
    w.push([now, key]);
    const tmp = `${file}.${process.pid}.tmp`;
    fs.writeFileSync(tmp, JSON.stringify({ t: w }) + "\n", { mode: 0o600 });
    fs.renameSync(tmp, file);
    return null;
  });
}

// ---- spend: one row per paid call in Yerk's ledger ------------------------------------------------
// List prices for the spend rows, US$ (October 2026: Browserbase's Developer plan, Exa's and Parallel's pricing pages).
// A call whose answer carries its bill (Exa's costDollars) books the bill. Browserbase's plan includes 1,000 Fetch
// calls, 100 browser hours and 1 GB of proxy traffic a month, so its rows are list prices, not the month's bill.
// Parallel's basic mode is not on the page that was read; it books at advanced's price, the dearer. Here, not in
// tools.mjs, so the web watch (watch.mjs) books at the same price without importing the fetch code's packages.
export const PRICE = {
  fetch: 0.001, fetchProxied: 0.004, browserHour: 0.12, proxyGb: 12,
  exa: 0.007, parallel: { turbo: 0.001, fast: 0.001, basic: 0.005, advanced: 0.005 },
};

// <state>/ledger.sqlite, table spend (t, room, tool, engine, usd, note), made by the harness's own schema
// (yerk_ai/ledger.py), so the morning diff carries the day's spend (DECISIONS 32). usd is what the provider billed when
// its answer says, else the call's list price. A ledger that cannot take the rows (none at this state folder, a harness
// from before the table, a lock held past 5 s) gets them in <state>/web/spend-unledgered.jsonl, and stderr says so once.
let sqlite;
let said = false;

export async function spend(at, tool, rows) {
  if (!rows.length) return;
  const t = Date.now() / 1000;
  const full = rows.map((r) => ({ t, room: at.room, tool, engine: r.engine, usd: Math.round(r.usd * 1e6) / 1e6, note: r.note ?? null }));
  const ledger = path.join(at.state, "ledger.sqlite");
  try {
    if (!fs.existsSync(ledger)) throw Object.assign(new Error("no ledger"), { code: "ENOENT" });
    sqlite ??= await import("node:sqlite");
    const db = new sqlite.DatabaseSync(ledger);
    try {
      db.exec("PRAGMA busy_timeout = 5000");
      const add = db.prepare("INSERT INTO spend (t, room, tool, engine, usd, note) VALUES (?, ?, ?, ?, ?, ?)");
      for (const r of full) add.run(r.t, r.room, r.tool, r.engine, r.usd, r.note);
    } finally {
      db.close();
    }
  } catch (err) {
    try {
      fs.mkdirSync(at.web, { recursive: true, mode: 0o700 });
      fs.appendFileSync(path.join(at.web, "spend-unledgered.jsonl"), full.map((r) => JSON.stringify(r) + "\n").join(""), { mode: 0o600 });
    } catch {}
    if (!said) {
      said = true;
      process.stderr.write(`yerk-web: spend rows went to web/spend-unledgered.jsonl, the ledger did not take them (${err?.code || String(err?.message || err).slice(0, 80)})\n`);
    }
  }
}
