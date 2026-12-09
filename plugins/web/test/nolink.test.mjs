// lib/nolink.mjs, the one way yerk-web opens a folder a room or its worker can write: part by part through the open
// folder above (/proc/self/fd), never following a link. Each test on folders of its own under the temp folder; the
// "owner" folder beside them holds a marker and is compared whole (names, sizes, mtimes) after each call.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, test } from "node:test";
import { LINKED, NO_PROC, lstat, mkdirs, pinned, readFile, readdir, writeAtomic, writeNew } from "../lib/nolink.mjs";

const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "yerk-nolink-test-"));
after(() => fs.rmSync(TMP, { recursive: true, force: true }));
let n = 0;

// A state folder with rooms/r/work/web in it, and an owner folder beside it holding a marker and the same parts below.
function tree() {
  const base = path.join(TMP, `t${++n}`);
  const state = path.join(base, "state");
  const web = path.join(state, "rooms", "r", "work", "web");
  fs.mkdirSync(web, { recursive: true });
  const owner = path.join(base, "owner");
  fs.mkdirSync(path.join(owner, "r", "work", "web"), { recursive: true });
  fs.writeFileSync(path.join(owner, "marker"), "the owner's own\n");
  fs.writeFileSync(path.join(owner, "r", "work", "web", "a.txt"), "the owner's a.txt\n");
  return { base, state, web, owner };
}

// Every entry under a folder, by its path from there: its kind, size and mtime, links not followed.
function snapshot(dir) {
  const out = {};
  const walk = (d) => {
    for (const name of fs.readdirSync(d).sort()) {
      const p = path.join(d, name);
      const st = fs.lstatSync(p);
      out[path.relative(dir, p)] = [st.isSymbolicLink() ? "link" : st.isDirectory() ? "dir" : "file", st.size, st.mtimeMs];
      if (st.isDirectory() && !st.isSymbolicLink()) walk(p);
    }
  };
  walk(dir);
  return out;
}

const linkedErr = (err) => err?.code === "ELINKED" && err.message === LINKED;

test("pinned opens plain folders part by part; a link at any part below the root is refused whole and the owner folder is untouched", () => {
  const t = tree();
  const h = pinned(t.web, { root: t.state });
  assert.ok(fs.fstatSync(h.fd).isDirectory());
  assert.deepEqual(fs.readdirSync(h.path), []);
  h.close();
  const parts = ["rooms", "rooms/r", "rooms/r/work", "rooms/r/work/web"];
  for (const part of parts) {
    const s = tree();
    const at = path.join(s.state, part);
    fs.renameSync(at, `${at}.real`);
    // the owner folder holds what follows the link, so a call that followed it would read and write there
    fs.symlinkSync(path.join(s.owner, ...part.split("/").slice(1)), at);
    const before = snapshot(s.owner);
    for (const call of [
      () => pinned(s.web, { root: s.state }),
      () => pinned(path.join(s.web, "deeper"), { root: s.state, make: true }),
      () => writeAtomic(path.join(s.web, "a.txt"), "the room's\n", { root: s.state, make: true }),
      () => writeNew(path.join(s.web, "b.txt"), "the room's\n", { root: s.state, make: true }),
      () => readFile(path.join(s.web, "a.txt"), { root: s.state }),
      () => readdir(s.web, { root: s.state }),
      () => lstat(path.join(s.web, "a.txt"), { root: s.state }),
      () => mkdirs(path.join(s.web, "x"), { root: s.state }),
    ]) assert.throws(call, linkedErr, part);
    assert.deepEqual(snapshot(s.owner), before, part);
  }
});

test("a part that is a file is refused; make makes missing parts 0700; a name that is not one plain part is refused", () => {
  const t = tree();
  fs.writeFileSync(path.join(t.state, "rooms", "r", "work", "file"), "x");
  assert.throws(() => pinned(path.join(t.state, "rooms", "r", "work", "file", "web"), { root: t.state, make: true }), linkedErr);
  const deep = path.join(t.state, "rooms", "q", "work", "web");
  mkdirs(deep, { root: t.state });
  for (const p of ["rooms/q", "rooms/q/work", "rooms/q/work/web"]) assert.equal(fs.statSync(path.join(t.state, p)).mode & 0o777, 0o700, p);
  const h = pinned(t.web, { root: t.state });
  try {
    for (const bad of ["a/b", ".", "..", ""]) assert.throws(() => h.at(bad), { code: "EINVAL" }, JSON.stringify(bad));
  } finally {
    h.close();
  }
  assert.throws(() => pinned(path.join(t.base, "elsewhere"), { root: t.state }), { code: "EINVAL" });
});

test("readFile: a link refused, a FIFO refused at once, a file's bytes; writeNew never follows a link; writeAtomic replaces one", () => {
  const t = tree();
  const opts = { root: t.state };
  const target = path.join(t.owner, "marker");
  fs.symlinkSync(target, path.join(t.web, "ln"));
  assert.throws(() => readFile(path.join(t.web, "ln"), opts), { code: "ELOOP" });
  fs.writeFileSync(path.join(t.web, "plain.txt"), "the room's bytes\n");
  assert.equal(readFile(path.join(t.web, "plain.txt"), { ...opts, encoding: "utf8" }), "the room's bytes\n");
  assert.deepEqual(readFile(path.join(t.web, "plain.txt"), opts), Buffer.from("the room's bytes\n"));
  // a FIFO with no writer: a plain open would wait for one forever, so the call runs in a child with a 5 s limit
  const fifo = path.join(t.web, "fifo");
  assert.equal(spawnSync("mkfifo", [fifo]).status, 0);
  const lib = new URL("../lib/nolink.mjs", import.meta.url).href;
  const code = `import { readFile } from ${JSON.stringify(lib)}; try { readFile(${JSON.stringify(fifo)}, { root: ${JSON.stringify(t.state)} }); console.log("read"); } catch (e) { console.log(e.code); }`;
  const r = spawnSync(process.execPath, ["--input-type=module", "-e", code], { timeout: 5000, encoding: "utf8" });
  assert.equal(r.signal, null, "the read of a FIFO held the call");
  assert.equal(r.stdout.trim(), "ENOTFILE");
  const before = snapshot(t.owner);
  assert.throws(() => writeNew(path.join(t.web, "ln"), "the room's\n", opts), { code: "EEXIST" });
  writeAtomic(path.join(t.web, "ln"), "the room's\n", opts);
  assert.ok(fs.lstatSync(path.join(t.web, "ln")).isFile());
  assert.equal(fs.readFileSync(path.join(t.web, "ln"), "utf8"), "the room's\n");
  // a link put at today's tmp name (<name>.<pid>.tmp) is not followed: the tmp name is a fresh random one
  fs.symlinkSync(target, path.join(t.web, `c.txt.${process.pid}.tmp`));
  writeAtomic(path.join(t.web, "c.txt"), "the room's c\n", opts);
  assert.equal(fs.readFileSync(path.join(t.web, "c.txt"), "utf8"), "the room's c\n");
  assert.ok(fs.lstatSync(path.join(t.web, `c.txt.${process.pid}.tmp`)).isSymbolicLink());
  assert.deepEqual(snapshot(t.owner), before);
  assert.deepEqual(fs.readdirSync(t.web).filter((x) => x.endsWith(".tmp")), [`c.txt.${process.pid}.tmp`]);
});

test("the construction: a pinned folder moved away and a link to the owner folder put at its name; every call through the handle acts in the moved folder", () => {
  const t = tree();
  const h = pinned(t.web, { root: t.state });
  const moved = `${t.web}.moved`;
  try {
    fs.renameSync(t.web, moved);
    fs.symlinkSync(path.join(t.owner, "r", "work", "web"), t.web);
    const before = snapshot(t.owner);
    const { O_WRONLY, O_CREAT, O_EXCL, O_NOFOLLOW, O_RDONLY, O_DIRECTORY } = fs.constants;
    fs.mkdirSync(h.at("sub"), { mode: 0o700 });
    fs.closeSync(fs.openSync(h.at("sub"), O_RDONLY | O_DIRECTORY | O_NOFOLLOW));
    const fd = fs.openSync(h.at("a.txt.tmp"), O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0o600);
    fs.writeFileSync(fd, "the room's\n");
    fs.closeSync(fd);
    fs.renameSync(h.at("a.txt.tmp"), h.at("a.txt"));
    assert.deepEqual(fs.readdirSync(h.path).sort(), ["a.txt", "sub"]);
    fs.writeFileSync(path.join(moved, "gone"), "");
    fs.unlinkSync(h.at("gone"));
    assert.deepEqual(fs.readdirSync(moved).sort(), ["a.txt", "sub"]);
    assert.equal(fs.readFileSync(path.join(moved, "a.txt"), "utf8"), "the room's\n");
    assert.deepEqual(snapshot(t.owner), before);
    // the drop-ins pin afresh on every call, so the link now at the name is refused
    assert.throws(() => writeAtomic(path.join(t.web, "a.txt"), "x", { root: t.state }), linkedErr);
    assert.throws(() => readdir(t.web, { root: t.state }), linkedErr);
    assert.throws(() => mkdirs(path.join(t.web, "y"), { root: t.state }), linkedErr);
    assert.deepEqual(snapshot(t.owner), before);
  } finally {
    h.close();
  }
});

test("a machine with no /proc/self/fd: every call refused with its own line, nothing written", () => {
  const t = tree();
  const proc = path.join(t.base, "no-proc");
  const opts = { root: t.state, proc };
  const before = snapshot(t.state);
  for (const call of [
    () => pinned(t.web, opts),
    () => mkdirs(path.join(t.web, "x"), opts),
    () => writeAtomic(path.join(t.web, "a"), "x", opts),
    () => writeNew(path.join(t.web, "b"), "x", opts),
    () => readFile(path.join(t.web, "a"), opts),
    () => readdir(t.web, opts),
    () => lstat(path.join(t.web, "a"), opts),
  ]) assert.throws(call, (e) => e.code === "ELINKED" && e.message === NO_PROC);
  assert.equal(NO_PROC, "this machine cannot open a folder without following a link, so nothing was read or written");
  assert.equal(LINKED, "a folder on the way is a link or not a plain folder, so nothing was read or written");
  assert.deepEqual(snapshot(t.state), before);
});
