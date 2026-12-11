// A Yerk worker's own work folder outside the state folder (a workers root set elsewhere): the worker's shell writes the
// folder holding it, so it can move `work` aside and put a link there. What the plug-in writes in the work folder (a kept
// research answer, a saved page or picture) is opened from rootOf without following a link at `work` itself: a link
// planted there keeps nothing, and the folder it names is never written. Made-up folders and words.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, test } from "node:test";

import { rootOf, workOf } from "../lib/common.mjs";
import { writeAtomic } from "../lib/nolink.mjs";
import { keepRun } from "../lib/research.mjs";

const RUN = { id: "trun_0001", status: "completed", request: { query: "how to sort recipes" }, output: { content: "Sort them by meal." } };

function layout() {
  const top = fs.mkdtempSync(path.join(os.tmpdir(), "yerk-web-worker-"));
  after(() => fs.rmSync(top, { recursive: true, force: true }));
  const state = path.join(top, "state");
  const mine = path.join(top, "elsewhere", "workers", "a1b2c3");
  const owner = path.join(top, "owner-notes");
  for (const d of [state, path.join(mine, "work"), owner]) fs.mkdirSync(d, { recursive: true });
  fs.writeFileSync(path.join(owner, "notes.txt"), "the owner's own notes\n");
  const at = { state, web: path.join(state, "web"), own: path.join(state, "web"), worker: "a1b2c3", room: null, work: path.join(mine, "work") };
  return { top, state, mine, owner, at };
}

const entries = (dir) => fs.readdirSync(dir).sort();

test("a worker's own work folder outside the state folder is opened from the folder above it, a room's process's from itself", () => {
  const { mine, at } = layout();
  assert.equal(rootOf(at), mine);
  assert.equal(rootOf({ ...at, worker: null }), path.join(mine, "work"));
  assert.equal(rootOf({ ...at, work: path.join(at.state, "rooms", "family-room", "work") }), at.state);
});

for (const kind of ["control", "linked"]) {
  test(`a link planted at a worker's own work folder keeps nothing there and writes nothing where it points [${kind}]`, () => {
    const { mine, owner, at } = layout();
    const work = workOf(at);
    if (kind === "linked") {
      fs.renameSync(work, path.join(mine, "work.old"));     // what `mv work work.old && ln -s <that folder> work` makes
      fs.symlinkSync(owner, work);
    }
    const kept = keepRun(RUN, { effort: "fast", query: "how to sort recipes", work, root: rootOf(at) });
    let saved = "";
    try {
      writeAtomic(path.join(work, "web", "page.txt"), "a page\n", { root: rootOf(at), make: true, mode: 0o600 });
      saved = "saved";
    } catch (err) {
      saved = err?.code || String(err);
    }
    if (kind === "control") {
      assert.ok(kept?.file && fs.existsSync(kept.file), `the road was not driven: ${JSON.stringify(kept)}`);
      assert.equal(saved, "saved");
      assert.deepEqual(entries(path.join(mine, "work")), ["research", "web"]);
      return;
    }
    assert.deepEqual(entries(owner), ["notes.txt"], "the plug-in wrote in a folder a link at the worker's work folder named");
    assert.ok(kept?.failed && !kept.file, `a research answer was kept through a link at the work folder: ${JSON.stringify(kept)}`);
    assert.equal(saved, "ELINKED", "a page was saved through a link at the work folder");
  });
}
