// The keeper for outside sites (yerk_ai/sites.py, `yerk sites`) as this add-on meets it. It reads one file and never the
// keeper's database: <state>/sites/now.json, which the keeper rewrites at every change, read at most once a second, a
// missing or unreadable file reading as no family and no pause. familyOf finds a host's family by the suffixes in it.
// keeper.off beside it, read with each read, or now.json's own `off`, is the keeper off: no family kept or paused and no yield,
// at once, though no command has rewritten now.json since the switch was touched.
// A read of a host whose family is paused, or kept (a night's budget and a pace of its own), is a host resting from this
// machine (ladder.js: no F rung, the L rungs as before): one plain read that met a check paused a kept family for every
// room, three times in a week (2026-12-27); a yield holds the keeper's batches, never a single read. Two tells, each the command run on a side road nothing
// waits on (detached, killed after 2 s, its answer never read): `tell` beside markLocalBlocked, for a local rung's
// challenge or 429 on a family's host, and where the room's browser names a check (browser.mjs); `inflight` on the room's
// browser's navigation to a family's host. A host in no family runs nothing, and a remote rung (L1 to L3) tells nothing:
// it did not leave from this connection. The command is the Python that runs Yerk, which this process knows only by
// YERK_PYTHON, an absolute path its rooms.toml table's env names: unset, nothing is run and the reader still reads.
import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const READ_MS = 1000;
const CAP_MS = 2000;
const AGAIN_MS = 60000; // one inflight, and one tell of a kind, a family a minute from this process
const reads = new Map();
const told = new Map();
export const spawned = { count: 0 }; // runs of the command this process started, for its tests

// The keeper as this process reaches it: its file, the command (null with no YERK_PYTHON), the caller's name.
export function keeperOf(at, env = process.env) {
  if (!at?.state) return null;
  const python = String(env.YERK_PYTHON || "");
  return {
    file: path.join(at.state, "sites", "now.json"),
    command: path.isAbsolute(python) ? [python, "-P", "-m", "yerk_ai.cli", "sites"] : null,
    tail: ["--state", at.state, ...(at.private ? ["--private", at.private] : [])],
    caller: at.worker ? `yerk.worker.${at.worker}` : `yerk.room.${at.room || "none"}`,
    room: at.room || `worker-${at.worker || "none"}`,
  };
}

function families(keeper, now) {
  const seen = reads.get(keeper.file);
  if (seen && now - seen.at < READ_MS && now >= seen.at) return seen.families;
  let found = {};
  try {
    const doc = JSON.parse(fs.readFileSync(keeper.file, "utf8"));
    const f = doc?.families;
    if (f && typeof f === "object") found = f;
    if (doc?.off === true || fs.existsSync(path.join(path.dirname(keeper.file), "keeper.off"))) {
      found = Object.fromEntries(Object.entries(found).map(([family, at]) => [family, { ...at, kept: false, paused_until: null, yield_until: null }]));
    }
  } catch {}
  reads.set(keeper.file, { at: now, families: found });
  return found;
}

// The family of `host`, whether it is kept, and its pause's and its yield's ends in ms (0: none); null for a host in no family.
export function familyOf(keeper, host, now = Date.now()) {
  if (!keeper || !host) return null;
  const h = String(host).toLowerCase().replace(/\.$/, "");
  const ms = (v) => (typeof v === "string" ? Date.parse(v) || 0 : 0);
  for (const [family, f] of Object.entries(families(keeper, now))) {
    if ((Array.isArray(f?.suffixes) ? f.suffixes : []).some((s) => h === s || h.endsWith(`.${s}`))) return { family, kept: f.kept === true, pausedUntil: ms(f.paused_until), yieldUntil: ms(f.yield_until) };
  }
  return null;
}

// A single read rests from this machine while its family is paused, and always where the family is kept; never for a yield.
export function restsFor(keeper, host, now = Date.now()) {
  const f = familyOf(keeper, host, now);
  return f && (f.kept || f.pausedUntil > now) ? f : null;
}

function run(keeper, args) {
  try {
    const [cmd, ...pre] = keeper.command;
    const child = spawn(cmd, [...pre, ...args, ...keeper.tail], { stdio: "ignore", detached: true });
    const cap = setTimeout(() => {
      try {
        if (child.pid > 0) process.kill(-child.pid, "SIGKILL"); // its own group, never this one's
      } catch {}
    }, CAP_MS);
    cap.unref();
    child.on("error", () => clearTimeout(cap));
    child.on("exit", () => clearTimeout(cap));
    child.unref();
    spawned.count++;
    return true;
  } catch {
    return false;
  }
}

function once(keeper, url, kind, args, now) {
  let host = "";
  try {
    host = new URL(url).hostname;
  } catch {
    return false;
  }
  const f = keeper?.command ? familyOf(keeper, host, now) : null;
  const key = `${keeper?.file} ${f?.family} ${kind}`;
  if (!f || now - (told.get(key) ?? -Infinity) < AGAIN_MS) return false;
  told.set(key, now);
  return run(keeper, args(f));
}

// A wall met from this connection: `what` "429" or "challenge", `rung` F1 to F3, or "" for the room's browser.
export function tellKeeper(keeper, url, what, rung = "", now = Date.now()) {
  if (/^L/i.test(rung) || !["429", "challenge"].includes(what)) return false;
  return once(keeper, url, what, () => ["tell", "--url", url, "--what", what, "--caller", keeper.caller, ...(rung ? ["--rung", rung] : [])], now);
}

// The room's browser on a family's host: an application in flight, which the keeper's batches yield to.
export function inflightKeeper(keeper, url, now = Date.now()) {
  return once(keeper, url, "inflight", () => ["inflight", "--room", keeper.room, "--url", url], now);
}
