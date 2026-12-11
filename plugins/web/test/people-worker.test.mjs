// web_browser in an add-on of a Yerk worker from a room with people (its add-ons unit sets YERK_PEOPLE_WORKER after the table's
// own env, workers.serve_addons): with no room named it is refused in words before anything is made (no `browser` folder, no
// profile, no KEEP, no wall, no launch), its words naming no path; with a room named, and with no key (an owner's worker, a
// room's own session), it starts as it always did. The launch is a stand-in that starts nothing, as engine.test.mjs's; the
// engine a CloakBrowser stand-in in a temp folder; every folder made up.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { where } from "../lib/common.mjs";
import { webBrowser } from "../lib/tools.mjs";

const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "yerk-web-people-"));
const PUBLIC = async () => [{ address: "203.0.113.7", family: 4 }];
const STATE = path.join(TMP, "state");
const REFUSED =
  "web_browser does not start in this worker: a worker from a room with people opens the room's browser only with its room named, and this add-on names none (the owner names it with --room in the room's add-on table)";

function engine() {
  const cloak = path.join(TMP, "cloak-there.mjs");
  fs.writeFileSync(cloak, "export async function launchPersistentContext() {}\n");
  return { localBrowserEngine: "cloak", localCloakModulePath: cloak, stateDir: STATE };
}

// A worker's own work folder (`<root>/<id>/work`, its add-on's working folder) and its add-on's where(), from `env`.
function worker(id, env) {
  const work = path.join(TMP, "workers", id, "work");
  fs.mkdirSync(work, { recursive: true });
  const at = where([], { YERK_STATE: STATE, YERK_WORKER: id, YERK_WORK_DIR: work, ...env }, work);
  return { work, at };
}

async function open(at) {
  const launched = [];
  const launch = async (settings, profile) => {
    launched.push(profile);
    throw new Error("the stand-in starts nothing");
  };
  const r = await webBrowser({ action: "open", url: "https://forms.example.org/apply" }, { deps: { launch, lookup: PUBLIC, settingsOverrides: engine() }, at });
  return { r, launched };
}

test("a people worker's add-on with no room named: refused in words, nothing made under its work folder, nothing launched", async () => {
  const { work, at } = worker("0a1b2c", { YERK_PEOPLE_WORKER: "1" });
  assert.deepEqual([at.room, at.work], [null, work], "the road was not driven: where() named a room, or another work folder");
  const { r, launched } = await open(at);
  assert.deepEqual(launched, [], "a browser was launched for a people worker's add-on with no room named");
  assert.deepEqual(fs.readdirSync(work), [], "a people worker's add-on with no room named made a folder in the worker's own work folder");
  assert.equal(r.isError, true);
  assert.deepEqual(r.content.map((c) => c.text), [REFUSED]);
  assert.equal(r.content[0].text.includes(path.sep), false, "the refusal names a path");
});

test("a people worker's add-on with its room named, and a worker's add-on with no key, start the browser as they always did", async () => {
  const named = worker("1b2c3d", { YERK_PEOPLE_WORKER: "1", YERK_ROOM: "family-room" });
  const owners = worker("2c3d4e", {});
  assert.deepEqual([named.at.room, owners.at.room, "people" in owners.at], ["family-room", null, false], "the road was not driven");
  for (const [at, home] of [[named.at, path.join(STATE, "rooms", "family-room", "work")], [owners.at, owners.work]]) {
    const { r, launched } = await open(at);
    assert.deepEqual(launched, [path.join(home, "browser", "profile")]);
    assert.match(r.content[0].text, /^the room's browser did not start: the stand-in starts nothing/);
  }
  assert.deepEqual(fs.readdirSync(named.work), [], "the named room's browser was made in the worker's own folder");
  assert.deepEqual(fs.readdirSync(owners.work), ["browser"]);
});
