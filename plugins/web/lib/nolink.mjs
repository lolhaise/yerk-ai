// A room's work folder is one its shell can write: a room with people's, or its worker's. yerk-web runs outside those walls,
// as the owner's user, so a link put there would turn the plug-in's own reads and writes onto a folder of the writer's
// choosing. Every file the plug-in makes, reads, lists or renames in a room's work folder goes through here: from a root
// (the state folder, else the work folder itself: common.mjs rootOf) each folder on the way is opened in turn through
// the open one above it (/proc/self/fd/<fd>/<part>) with O_NOFOLLOW, so a link anywhere below the root is refused by
// construction, never by a check made before the use, and every call after the open acts in the folder that was opened,
// wherever it is moved meanwhile. A link at or above the root is the install's own. Node's own modules only; Linux.
import { randomBytes } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

export const LINKED = "a folder on the way is a link or not a plain folder, so nothing was read or written";
export const NO_PROC = "this machine cannot open a folder without following a link, so nothing was read or written";
export const NOT_FILE = "it is not a regular file, so nothing was read";
export const PROC = "/proc/self/fd";
const { O_RDONLY, O_WRONLY, O_DIRECTORY, O_NOFOLLOW, O_CREAT, O_EXCL, O_NONBLOCK } = fs.constants;
const refused = (message, code = "ELINKED") => Object.assign(new Error(message), { code });

// On this kernel O_NOFOLLOW|O_DIRECTORY on a link answers ENOTDIR, O_NOFOLLOW alone ELOOP: a link, or not a plain folder.
function folder(at) {
  try {
    return fs.openSync(at, O_RDONLY | O_DIRECTORY | O_NOFOLLOW);
  } catch (err) {
    throw err?.code === "ENOTDIR" || err?.code === "ELOOP" ? refused(LINKED) : err;
  }
}

// One part of a path: never empty, ".", ".." or one holding a "/".
function plain(name) {
  if (typeof name !== "string" || !name || name === "." || name === ".." || name.includes("/") || name.includes("\0")) throw refused("a name must be one plain part of a path", "EINVAL");
  return name;
}

// `dir` held open, as { fd, path, at(name), close() }: `path` is the open folder itself and at(name) a name in it, each
// through the fd, so neither follows what the folder's own path names later. The root is opened by its path (made first,
// 0700, with `make`), then each part of `dir` below it through the folder above's fd; with `make` a missing part is made
// 0700 through the same fd path (mkdir never follows a link at its last part) and opened the same way. `proc` is the fd
// folder, /proc/self/fd (the tests point it at a missing one).
export function pinned(dir, { root, make = false, proc = PROC } = {}) {
  if (!fs.existsSync(proc)) throw refused(NO_PROC);
  const top = path.resolve(root ?? dir);
  const rel = path.relative(top, path.resolve(dir));
  if (rel === ".." || rel.startsWith(`..${path.sep}`) || path.isAbsolute(rel)) throw refused("the folder is not under its root", "EINVAL");
  if (make) fs.mkdirSync(top, { recursive: true, mode: 0o700 });
  let fd = fs.openSync(top, O_RDONLY | O_DIRECTORY);
  try {
    for (const part of rel ? rel.split(path.sep) : []) {
      const at = `${proc}/${fd}/${plain(part)}`;
      let next;
      try {
        next = folder(at);
      } catch (err) {
        if (err?.code !== "ENOENT" || !make) throw err;
        try {
          fs.mkdirSync(at, { mode: 0o700 });
        } catch (e) {
          if (e?.code !== "EEXIST") throw e;
        }
        next = folder(at);
      }
      const above = fd;
      fd = next;
      fs.closeSync(above);
    }
  } catch (err) {
    fs.closeSync(fd);
    throw err;
  }
  const held = fd;
  return { fd: held, path: `${proc}/${held}`, at: (name) => `${proc}/${held}/${plain(name)}`, close: () => fs.closeSync(held) };
}

// The drop-ins, each for the fs call it is named for: a whole path and { root, proc }, the path's folder pinned, the
// name acted on through it, the folder's fd closed in a finally.
function within(file, opts, fn) {
  const h = pinned(path.dirname(file), opts);
  try {
    return fn(h, plain(path.basename(file)));
  } finally {
    h.close();
  }
}

// A regular file open for reading, as { fd, size }, the caller closing it: a link at its name is refused (ELINKED), so is
// anything but a regular file (ENOTFILE: O_NONBLOCK, so a FIFO never holds the call), and one past `max` bytes (EFBIG,
// with its `size`) before a byte is read.
export function openFile(file, opts = {}) {
  return within(file, opts, (h, name) => {
    let fd;
    try {
      fd = fs.openSync(h.at(name), O_RDONLY | O_NOFOLLOW | O_NONBLOCK);
    } catch (err) {
      throw err?.code === "ELOOP" ? refused(LINKED) : err;
    }
    try {
      const st = fs.fstatSync(fd);
      if (!st.isFile()) throw refused(NOT_FILE, "ENOTFILE");
      if (opts.max !== undefined && st.size > opts.max) throw Object.assign(refused("it is past the cap, so nothing was read", "EFBIG"), { size: st.size });
      return { fd, size: st.size };
    } catch (err) {
      fs.closeSync(fd);
      throw err;
    }
  });
}

export function readFile(file, opts = {}) {
  const { fd } = openFile(file, opts);
  try {
    return fs.readFileSync(fd, opts.encoding ? { encoding: opts.encoding } : undefined);
  } finally {
    fs.closeSync(fd);
  }
}

// The folder's entries as they are (Dirents): a link is never isFile().
export function readdir(dir, opts = {}) {
  const h = pinned(dir, opts);
  try {
    return fs.readdirSync(h.path, { withFileTypes: true });
  } finally {
    h.close();
  }
}

export const lstat = (file, opts = {}) => within(file, opts, (h, name) => fs.lstatSync(h.at(name)));

export const mkdirs = (dir, opts = {}) => pinned(dir, { ...opts, make: true }).close();

function create(at, data, mode) {
  const fd = fs.openSync(at, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, mode);
  try {
    fs.writeFileSync(fd, data);
  } finally {
    fs.closeSync(fd);
  }
}

// A new file only: EEXIST when anything is at its name, a link too, which is never followed.
export const writeNew = (file, data, { mode = 0o600, ...opts } = {}) => within(file, opts, (h, name) => create(h.at(name), data, mode));

// writeNew of <name>.<pid>.<8 random hex>.tmp, then a rename of both names through the folder's fd: a link at the final
// name is replaced, never followed. Something at the fresh tmp name is a link put there (ELINKED); the tmp is removed on
// any failure after it was made.
export function writeAtomic(file, data, { mode = 0o600, ...opts } = {}) {
  return within(file, opts, (h, name) => {
    const tmp = h.at(`${name}.${process.pid}.${randomBytes(4).toString("hex")}.tmp`);
    try {
      create(tmp, data, mode);
    } catch (err) {
      if (err?.code !== "EEXIST" && err?.code !== "ELOOP") {
        try {
          fs.unlinkSync(tmp);
        } catch {}
      }
      throw err?.code === "EEXIST" || err?.code === "ELOOP" ? refused(LINKED) : err;
    }
    try {
      fs.renameSync(tmp, h.at(name));
    } catch (err) {
      try {
        fs.unlinkSync(tmp);
      } catch {}
      throw err;
    }
  });
}
