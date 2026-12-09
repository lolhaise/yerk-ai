// The engine F2 and web_browser run, as a stranger's install resolves it: defaults that name no machine's folders, "auto"
// turned into cloak or chromium by what is there, playwright-core's own Chromium when no path is set, and web_browser's
// open refused before any launch where no engine is installed. Stand-ins for playwright-core and CloakBrowser in a temp
// folder; nothing launches a browser, nothing leaves this machine.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { localBrowserPresent } from "../lib/fetch/local.js";
import { DEFAULTS, resolveSettings } from "../lib/fetch/util.js";
import { webBrowser } from "../lib/tools.mjs";

const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "yerk-web-engine-"));
const PUBLIC = async () => [{ address: "203.0.113.7", family: 4 }];

// A stand-in for playwright-core whose chromium.executablePath() names `chrome` (or throws, with `chrome` null).
function standIn(name, chrome) {
  const file = path.join(TMP, `${name}.cjs`);
  const body = chrome === null ? `() => { throw new Error("no registry here"); }` : `() => ${JSON.stringify(chrome)}`;
  fs.writeFileSync(file, `module.exports = { chromium: { executablePath: ${body} } };\n`);
  return file;
}

test("the engine defaults name no machine: auto, and no module, cache or Chromium path; no folder under a home but the state's", () => {
  assert.equal(DEFAULTS.localBrowserEngine, "auto");
  assert.equal(DEFAULTS.localCloakModulePath, "");
  assert.equal(DEFAULTS.localCloakCacheDir, "");
  assert.equal(DEFAULTS.localChromiumPath, "");
  const home = os.homedir();
  const homed = Object.entries(DEFAULTS).filter(([, v]) => typeof v === "string" && (v.startsWith("~") || v.startsWith(home) || /^\/(home|root|Users)\//.test(v)));
  assert.deepEqual(homed.map(([k]) => k), ["stateDir"]);
});

test("chromium with no path set is playwright-core's own Chromium: there, the engine is present; gone, it is not", () => {
  const chrome = path.join(TMP, "chrome");
  fs.writeFileSync(chrome, "");
  const s = resolveSettings({}, { playwrightCorePath: standIn("pw-a", chrome), stateDir: path.join(TMP, "state") });
  assert.equal(s.localBrowserEngine, "chromium");
  assert.equal(s.localChromiumPath, chrome);
  assert.equal(localBrowserPresent(s), true);
  fs.rmSync(chrome);
  const gone = resolveSettings({}, { playwrightCorePath: standIn("pw-b", chrome), stateDir: path.join(TMP, "state") });
  assert.equal(gone.localChromiumPath, chrome);
  assert.equal(localBrowserPresent(gone), false);
  // playwright-core missing, or throwing: no path, so no engine
  assert.equal(resolveSettings({}, { playwrightCorePath: path.join(TMP, "no-playwright.cjs") }).localChromiumPath, "");
  assert.equal(resolveSettings({}, { playwrightCorePath: standIn("pw-throws", null) }).localChromiumPath, "");
  // a path set in web.json stays as set
  assert.equal(resolveSettings({ localChromiumPath: "/opt/chromium/chrome" }, { playwrightCorePath: standIn("pw-c", chrome) }).localChromiumPath, "/opt/chromium/chrome");
});

test("auto is cloak when the module named is there, else chromium; an engine named in web.json stays as named", () => {
  const cloak = path.join(TMP, "cloak.mjs");
  fs.writeFileSync(cloak, "export async function launchPersistentContext() {}\n");
  const pw = standIn("pw-d", path.join(TMP, "no-chrome"));
  assert.equal(resolveSettings({ localCloakModulePath: cloak }, { playwrightCorePath: pw }).localBrowserEngine, "cloak");
  assert.equal(resolveSettings({ localBrowserEngine: "auto", localCloakModulePath: cloak }).localBrowserEngine, "cloak");
  const none = resolveSettings({ localCloakModulePath: path.join(TMP, "no-cloak.mjs") }, { playwrightCorePath: pw });
  assert.equal(none.localBrowserEngine, "chromium");
  assert.equal(none.localChromiumPath, path.join(TMP, "no-chrome"));
  const named = resolveSettings({ localBrowserEngine: "cloak" }, { playwrightCorePath: pw });
  assert.deepEqual([named.localBrowserEngine, named.localCloakModulePath, named.localChromiumPath, localBrowserPresent(named)], ["cloak", "", "", false]);
  assert.equal(resolveSettings({ localBrowserEngine: "chromium", localCloakModulePath: cloak }, { playwrightCorePath: pw }).localBrowserEngine, "chromium");
  assert.equal(resolveSettings({ localBrowserEngine: "webkit", localCloakModulePath: cloak }).localBrowserEngine, "cloak");
});

test("web_browser open with no engine on this machine is refused before any launch, naming the command; with one, it launches", async () => {
  const launched = [];
  const launch = async () => {
    launched.push(1);
    throw new Error("the stand-in starts nothing");
  };
  const at = { private: path.join(TMP, "no-private"), work: path.join(TMP, "work") };
  const absent = { localBrowserEngine: "cloak", localCloakModulePath: path.join(TMP, "no-cloak.mjs"), stateDir: path.join(TMP, "state") };
  const r = await webBrowser({ action: "open", url: "https://jobs.example.org/apply" }, { deps: { launch, lookup: PUBLIC, settingsOverrides: absent }, at });
  assert.equal(r.isError, true);
  assert.equal(r.content[0].text, "the room's browser is not installed on this machine: the owner installs it with `yerk setup on browser`");
  assert.deepEqual(launched, []);
  const cloak = path.join(TMP, "cloak-there.mjs");
  fs.writeFileSync(cloak, "export async function launchPersistentContext() {}\n");
  const there = { ...absent, localCloakModulePath: cloak };
  const r2 = await webBrowser({ action: "open", url: "https://jobs.example.org/apply" }, { deps: { launch, lookup: PUBLIC, settingsOverrides: there }, at });
  assert.deepEqual(launched, [1]);
  assert.match(r2.content[0].text, /^the room's browser did not start: the stand-in starts nothing/);
});
