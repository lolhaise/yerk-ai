// The two looks of the waits' shadow (lib/settle.mjs) on real pages, in each engine this machine has: the plug-in's own
// Chromium, and CloakBrowser where YERK_WEB_CLOAK_MODULE names its module, as browser-engine.test.mjs has it (CloakBrowser
// answers the protocol otherwise than Chromium does in places the looks go through, so both are asked). The very code the
// proxy sends (CODE.before, CODE.after) is run as the browser's MCP server runs it, on pages from a loopback server under two
// names, 127.0.0.1 and localhost, two sites. Nothing leaves this machine.
import assert from "node:assert/strict";
import http from "node:http";
import { after, before, describe, test } from "node:test";
import vm from "node:vm";
import { localBrowserPresent } from "../lib/fetch/local.js";
import { resolveSettings } from "../lib/fetch/util.js";
import { CODE } from "../lib/pwhand.mjs";
import { waitLine, watched } from "../lib/settle.mjs";

const CLOAK = process.env.YERK_WEB_CLOAK_MODULE || "";
const ENGINES = ["chromium", "cloak"].map((engine) => {
  const settings = resolveSettings({}, { localBrowserEngine: engine, localCloakModulePath: engine === "cloak" ? CLOAK : "" });
  const skip = engine === "cloak" && !CLOAK ? "set YERK_WEB_CLOAK_MODULE to CloakBrowser's module to run it" : `no ${engine} engine on this machine`;
  return { engine, settings, opts: localBrowserPresent(settings) ? {} : { skip } };
});
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const LONG = 1900; // what a wait runs on after its change: the longest rest fits in it with most of a second to spare, on a busy machine too
const MARK = ["YERK", "HAND"].join("");
const EVENTS = ["request", "requestfinished", "requestfailed", "framenavigated", "framedetached"];

// Each page's change is made when the test calls it, never by a clock of the page's own.
const PAGES = {
  "/page": `<p id="p">a</p><script>window.change = () => { p.textContent += "b"; }; window.ask = (u) => { change(); fetch(u).catch(() => {}); };</script>`,
  "/busy": `<p id="p">a</p><script>setInterval(() => { p.setAttribute("data-n", Math.random()); }, 50);</script>`,
  "/next": `<p id="p">c</p><script>window.change = () => { p.textContent += "d"; };</script>`,
  "/frames": () => `<p>top</p><iframe src="/page"></iframe><iframe src="http://localhost:${port}/page"></iframe>`,
  "/shadow": `<div id="h"></div><script>const r = h.attachShadow({ mode: "open" }); r.innerHTML = "<p>a</p>"; window.change = () => { r.querySelector("p").textContent += "b"; };
    window.late = () => { const e = document.createElement("div"); const s = e.attachShadow({ mode: "open" }); s.innerHTML = "<p>a</p>"; document.body.append(e); window.change = () => { s.querySelector("p").textContent += "b"; }; };</script>`,
  "/spy": `<p id="p">a</p><script>window.seen = []; for (const k of ["MutationObserver", "setTimeout", "addEventListener"]) { const real = window[k]; window[k] = function (...a) { window.seen.push(k); return new.target ? new real(...a) : real.apply(this, a); }; } window.names = () => [...Object.getOwnPropertyNames(window), ...Object.getOwnPropertySymbols(window).map(String)].sort().join(); window.change = () => { p.textContent += "b"; };</script>`,
};
let port;
let server;
const browsers = {};
const held = new Map(); // the answers the server keeps back, by path, until the test sends them
const arrived = async (path_) => {
  for (let k = 0; !held.has(path_); k++) (assert.ok(k < 1000, `${path_} never came`), await sleep(5));
};
before(async () => {
  server = http.createServer((req, res) => {
    if (req.url.startsWith("/held")) return void held.set(req.url, () => res.writeHead(200).end("x"));
    const body = PAGES[req.url];
    res.writeHead(body ? 200 : 404, { "content-type": "text/html" });
    res.end(`<!doctype html><title>made-up</title><link rel="icon" href="data:,"><body>${typeof body === "function" ? body() : (body ?? "")}</body>`);
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  port = server.address().port;
  await Promise.all(ENGINES.filter((e) => !e.opts.skip).map(async ({ engine, settings }) => {
    if (engine === "cloak") {
      process.env.CLOAKBROWSER_AUTO_UPDATE ??= "false";
      browsers.cloak = await (await import(settings.localCloakModulePath)).launch({ headless: true });
    } else browsers.chromium = await (await import(settings.playwrightCorePath || "playwright-core")).chromium.launch({ headless: true, executablePath: settings.localChromiumPath || undefined });
  }));
});
after(async () => {
  await Promise.all(Object.values(browsers).map((b) => b.close()));
  server.closeAllConnections();
  server.close();
});

// The code as the server runs it, with the globals it lends; the looks answer by an error of their own, read here.
async function look(page, code) {
  const err = await vm.runInContext(`(${code})`, vm.createContext({ setTimeout, clearTimeout }))(page).then((v) => assert.fail(`it returned (${v}), and the server rests half a second after that`), (e) => e);
  const got = new RegExp(`${MARK}:(.*):${MARK}`, "s").exec(err.message);
  assert.ok(got, err.message);
  return got[1];
}
// One wait round what the test does in it, `rest` ms more of it after that, and its line. `during(does)` makes each thing by
// does(name, fn), which keeps when it began and was over, in seconds from the wait's start.
async function wait(page, rest, during = async () => {}) {
  assert.equal(await look(page, CODE.before(30000)), "ok");
  const from = performance.now();
  const now = () => (performance.now() - from) / 1000;
  const at = {};
  await during(async (name, fn) => {
    const began = now();
    await fn();
    at[name] = [began, now()];
  });
  await sleep(rest);
  const taken = now();
  const text = await look(page, CODE.after());
  return { line: waitLine({ at: 0, asked: taken + 1, taken, seen: watched(text) }), at };
}
// `got` is a moment of the thing made from `at[0]` to `at[1]`, a little more for the way there and back
const when = (got, at, what) => assert.ok(got !== null && got >= at[0] - 0.05 && got <= at[1] + 0.25, `${what}: ${got}, not in ${at}`);
// A held request answered, and over: until the page says its request has ended, the event the look goes by, which a busy machine may give late.
const answered = async (page, path_) => {
  const over = page.waitForEvent("requestfinished");
  held.get(path_)();
  await over;
};
// where each rest ends the wait, when the stretch the page came to rest in begins at `rest`
const endsFrom = (rest) => Object.fromEntries([0.5, 0.7, 1].map((r) => [r.toFixed(1), Math.max(1, Math.round((rest + r) * 100) / 100)]));
const counts = (page) => EVENTS.map((e) => page.listenerCount(e));
async function onPage(engine, path_, body) {
  const context = await browsers[engine].newContext();
  try {
    const page = await context.newPage();
    await page.goto(`http://127.0.0.1:${port}${path_}`, { waitUntil: "load" });
    await body(page);
  } finally {
    await context.close();
  }
}

// The observers alive in the worlds the looks made in the process of `target`, the page or a frame of another process, read by a
// session of the test's own.
async function observers(page, target = page) {
  const c = await page.context().newCDPSession(target);
  const worlds = [];
  c.on("Runtime.executionContextCreated", ({ context }) => context.name === "yerk-settle" && worlds.push(context.id));
  await c.send("Runtime.enable");
  let n = 0;
  for (const contextId of worlds) {
    const { result } = await c.send("Runtime.evaluate", { contextId, expression: "MutationObserver.prototype" });
    const { objects } = await c.send("Runtime.queryObjects", { prototypeObjectId: result.objectId });
    n += (await c.send("Runtime.callFunctionOn", { objectId: objects.objectId, functionDeclaration: "function () { return this.length; }", returnByValue: true })).result.value;
  }
  await c.detach();
  return { worlds: worlds.length, n };
}

for (const { engine, opts } of ENGINES) describe(`${engine}: the waits' shadow on real pages`, { concurrency: 4 }, () => {
  const on = (path_, body) => onPage(engine, path_, body);
  test("E1 a page that changes once and rests: the wait would have ended that long after the change", opts, () => on("/page", async (page) => {
    const { line, at } = await wait(page, LONG, async (does) => {
      await sleep(400);
      await does("change", () => page.evaluate(() => window.change()));
    });
    when(line.first, at.change, "first");
    assert.deepEqual(line, { ...line, last: line.first, quiet: [[0, line.first], [line.first, line.taken]], begun: 0, open: 0, before: 0, navs: 0, ends: endsFrom(line.first) });
  }));

  test("E2 a page that never rests: no rest of any length, and the wait would have run its full time", opts, () => on("/busy", async (page) => {
    const { line } = await wait(page, 1300);
    assert.deepEqual(line.ends, { "0.5": null, "0.7": null, "1.0": null });
    assert.ok(line.first < 0.5 && line.last > line.taken - 0.5 && line.quiet.every(([a, b]) => b - a < 0.5), JSON.stringify(line)); // a change each 50 ms, seen from one end to the other
  }));

  test("E3 a request in flight past the change holds the page from its rest until it has ended, and one never answered to the wait's end", opts, () => on("/page", async (page) => {
    const { line, at } = await wait(page, LONG, async (does) => {
      await does("change", () => page.evaluate(() => window.ask("/held-1")));
      await arrived("/held-1");
      await sleep(600);
      await does("answer", () => answered(page, "/held-1"));
    });
    when(line.last, at.change, "last");
    assert.deepEqual([line.begun, line.open], [1, 0]);
    const rests = line.quiet.filter(([a]) => a >= line.last);
    assert.equal(rests.length, 1, JSON.stringify(line)); // none from the change to the answer
    when(rests[0][0], at.answer, "the rest begins");
    assert.deepEqual(line.ends, endsFrom(rests[0][0]));
    const open = await wait(page, 900, async (does) => {
      await does("change", () => page.evaluate(() => window.ask("/held-2")));
      await arrived("/held-2");
    });
    assert.deepEqual([open.line.begun, open.line.open, open.line.quiet.filter(([a]) => a >= open.line.last), open.line.ends["0.5"]], [1, 1, [], null]);
    // the same request, begun before this wait and ended in it, counts from the wait's start
    const old = await wait(page, 700, async (does) => {
      await sleep(400);
      await does("answer", () => answered(page, "/held-2"));
    });
    assert.deepEqual([old.line.begun, old.line.before, old.line.open, old.line.quiet.length], [0, 1, 0, 1]);
    when(old.line.quiet[0][0], old.at.answer, "the rest begins");
  }));

  test("E3 an address changed in place, a page's own way of going on, is a navigation that ends none of its requests", opts, () => on("/page", async (page) => {
    const { line } = await wait(page, 50, async () => {
      await page.evaluate(() => window.ask("/held-3"));
      await arrived("/held-3");
      await page.evaluate(() => history.pushState({}, "", "/page?step=2"));
    });
    assert.deepEqual([line.navs, line.begun, line.open], [1, 1, 1]);
  }));

  test("E4 a page that never changes: one stretch of rest, no first change, and the wait would have run its full time", opts, () => on("/page", async (page) => {
    const { line } = await wait(page, 1200);
    assert.deepEqual([line.first, line.last, line.quiet, line.ends], [null, null, [[0, line.taken]], { "0.5": null, "0.7": null, "1.0": null }]);
  }));

  for (const [site, host] of [["the same site", "127.0.0.1"], ["another site, another process", "localhost"]]) {
    test(`E5 a page that navigates inside the wait to ${site}: a change, the old document's kept, and the new one is watched from its start`, opts, () => on("/page", async (page) => {
      const { line, at } = await wait(page, 700, async (does) => {
        await does("change", () => page.evaluate(() => window.ask("/held-gone"))); // a request the page leaves behind
        await sleep(500);
        await does("goes", () => page.goto(`http://${host}:${port}/next`));
        await sleep(1000);
        await does("later", () => page.evaluate(() => window.change()));
      });
      when(line.first, at.change, "first"); // the document it left
      when(line.last, at.later, "last"); // the one it went to
      assert.deepEqual([line.navs, line.begun, line.open], [1, 2, 0]); // the one left behind is over with its page
      const rest = line.quiet.find(([, b]) => b === line.last); // at rest from the new page's coming to its own change
      when(rest?.[0] ?? null, at.goes, `the new page at rest ${JSON.stringify([line, at])}`);
    }));
  }

  test("E6 a page that changes in a frame, one of its own process and one of another site's, and in an open shadow root, one that came in the wait too", opts, async () => {
    await on("/frames", async (page) => {
      const frames = page.frames().filter((f) => f !== page.mainFrame());
      assert.deepEqual(frames.map((f) => new URL(f.url()).hostname).sort(), ["127.0.0.1", "localhost"]);
      for (const f of frames) {
        const { line, at } = await wait(page, 100, async (does) => {
          await sleep(300);
          await does("change", () => f.evaluate(() => window.change()));
        });
        when(line.first, at.change, f.url());
        assert.equal(line.first, line.last);
      }
      // an observer in each document while a look is on, the page's and its site's frame in one process and the other site's in its own; none in any after it
      const own = frames.find((f) => new URL(f.url()).hostname === "localhost");
      const alive = async () => [(await observers(page)).n, (await observers(page, own)).n];
      assert.equal(await look(page, CODE.before(20000)), "ok");
      assert.deepEqual(await alive(), [2, 1]);
      watched(await look(page, CODE.after()));
      assert.deepEqual(await alive(), [0, 0]);
      // what the frames asked for is over with them, when the page takes one away and when it goes to another document
      const { line } = await wait(page, 50, async () => {
        for (const [k, f] of frames.entries()) {
          await f.evaluate((u) => window.ask(u), `/held-frame-${k}`);
          await arrived(`/held-frame-${k}`);
        }
        await page.evaluate(() => document.querySelector("iframe").remove());
        await page.goto(`http://127.0.0.1:${port}/next`);
      });
      assert.deepEqual([line.begun, line.open], [3, 0]);
    });
    await on("/shadow", async (page) => {
      const { line, at } = await wait(page, 100, async (does) => {
        await sleep(300);
        await does("change", () => page.evaluate(() => window.change()));
        await sleep(400); // far enough from it that the next change, in the open page, is not taken for it
        await page.evaluate(() => window.late());
        await sleep(400);
        await does("late", () => page.evaluate(() => window.change()));
      });
      when(line.first, at.change, "in the root that was there");
      when(line.last, at.late, "in the root that came");
    });
  });

  test("E7 after the wait no listener and no observer is left, none after a look whose after never came, and a second look ends the first", opts, () => on("/page", async (page) => {
    const none = counts(page);
    assert.deepEqual(await observers(page), { worlds: 0, n: 0 });
    assert.equal(await look(page, CODE.before(20000)), "ok");
    assert.deepEqual(counts(page), none.map((n) => n + 1));
    assert.deepEqual(await observers(page), { worlds: 1, n: 1 }); // the test sees an observer where there is one
    assert.equal(await look(page, CODE.before(20000)), "ok"); // the first one's after never came
    assert.deepEqual([counts(page), (await observers(page)).n], [none.map((n) => n + 1), 1]);
    watched(await look(page, CODE.after()));
    assert.deepEqual([counts(page), (await observers(page)).n], [none, 0]);
    await assert.rejects(look(page, CODE.after()), /no look went before this one/);
    assert.equal(await look(page, CODE.before(100)), "ok"); // one that ends by itself
    for (let k = 0; k < 100 && (await observers(page)).n; k++) await sleep(20);
    assert.deepEqual([counts(page), (await observers(page)).n], [none, 0]);
    // a page that went to another document in the wait has none left there either
    await wait(page, 50, () => page.goto(`http://127.0.0.1:${port}/next`));
    assert.deepEqual([counts(page), (await observers(page)).n], [none, 0]);
  }));

  test("E8 a page reads nothing of it: no name on its window, and none of its own functions called", opts, () => on("/spy", async (page) => {
    const names = await page.evaluate(() => window.names());
    const { line } = await wait(page, 50, async () => {
      assert.equal(await page.evaluate(() => window.names()), names);
      await page.evaluate(() => window.change());
    });
    assert.ok(line.first !== null);
    assert.equal(await page.evaluate(() => window.names()), names);
    assert.deepEqual(await page.evaluate(() => window.seen), []);
  }));
});
