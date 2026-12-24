// The page reader's clock (lib/fetch/extract.js, extract-thread.js): each page is read in a thread of its own, so a slow one holds neither
// the room's web server nor its own call for long, and every other page reads as it does in place. The slow pages are the shapes that
// held a server for 13 s to over 100 s: tags nested deep, as an old page with thousands of unclosed tags nests them. The threads are counted as
// Node itself announces them (its worker_threads channel). No network; every page here is made up but the one under fixtures/.
import assert from "node:assert/strict";
import { subscribe, unsubscribe } from "node:diagnostics_channel";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, test } from "node:test";
import { setTimeout as sleep } from "node:timers/promises";
import { pathToFileURL } from "node:url";
import { Worker } from "node:worker_threads";
import * as reader from "../lib/fetch/extract.js";
import { runFetchPlus } from "../lib/fetch/ladder.js";

const FETCH = new URL("../lib/fetch/", import.meta.url);
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "yerk-web-reader-"));
const URL_ = "https://www.example.com/page";
const WORDS = "Plain words for the reader to keep, long enough to count as an article. ";
const para = `<p>${WORDS.repeat(8)}</p>`;
const inBody = (body) => `<html><body>${body}</body></html>`;
const nested = (depth, n, leaf = "<i><span></span></i>") => "<div>".repeat(depth) + leaf.repeat(n) + para;
const SLOW = {
  "800 spans inside 800 nested divs": inBody(nested(800, 800)),
  "2,200 spans inside 2,200 nested divs": inBody(nested(2200, 2200)),
  "2,000 spans inside 512 nested divs": inBody(nested(512, 2000, "<i><span>x</span></i>")),
  "20,000 nested <b>": inBody(`${"<b>".repeat(20000)}hello${para}`),
};
const ARTICLE = `<!doctype html><html lang="en"><head><title>A quiet harbour</title><script>var a = "<p>no</p>";</script></head><body><nav>${"menu ".repeat(40)}</nav>
<article><h1>A quiet harbour</h1>${`<p>The <a href="/boats">boats</a> came in <em>early</em> and the <strong>market</strong> opened at 7 &amp; closed at 9, with <code>two</code> stalls<sup>1</sup>.</p>`.repeat(12)}
<ul><li>one</li><li>two<ol><li>inner</li></ol></li></ul><blockquote><p>${WORDS}</p></blockquote><pre>a  b\n c</pre><img src="/boat.png" alt="a boat"></article><footer>the end</footer></body></html>`;

const threads = new Set(); // the ones still running
let started = 0;
subscribe("worker_threads", ({ worker }) => {
  started++;
  threads.add(worker);
  worker.once("exit", () => threads.delete(worker));
});
after(async () => {
  await Promise.all([...threads].map((w) => w.terminate())); // a red test leaves none to hold the run
  fs.rmSync(TMP, { recursive: true, force: true });
});
async function noThreadLeft() {
  for (let i = 0; i < 50 && threads.size; i++) await sleep(20);
  assert.equal(threads.size, 0, "a thread outlived its read");
}
async function timed(read) {
  const t = performance.now();
  const ex = await read();
  return { ex, ms: performance.now() - t };
}

// ---- T1, T2: the clock, and the server while a slow page is read -----------------------------------
for (const [name, html] of Object.entries(SLOW)) {
  test(`a slow page comes back within its clock and a second, its own words in the answer, its thread ended: ${name}`, async () => {
    const { ex, ms } = await timed(() => reader.extractHtml(html, { url: URL_, clockMs: 1000 }));
    assert.ok(ms < 2000, `${ms.toFixed(0)} ms`);
    assert.equal(ex.extractor, "regex");
    assert.ok(ex.content.includes(WORDS.trim()), ex.content.slice(0, 200));
    assert.equal(ex.htmlLength, html.length);
    await noThreadLeft();
  });
}

test("while a slow page is read the server goes on: a 50 ms timer never waits 500 ms, and an ordinary page asked for in the middle is answered first", async () => {
  let last = performance.now();
  let worst = 0;
  const beat = () => {
    const now = performance.now();
    worst = Math.max(worst, now - last);
    last = now;
  };
  const beats = setInterval(beat, 50);
  const answered = [];
  const slow = reader.extractHtml(SLOW["2,200 spans inside 2,200 nested divs"], { url: URL_, clockMs: 2000 }).then(() => answered.push("the slow page"));
  await sleep(300);
  const ex = await reader.extractHtml(ARTICLE, { url: URL_ });
  answered.push("the ordinary page");
  await slow;
  beat();
  clearInterval(beats);
  assert.ok(worst < 500, `the timer waited ${worst.toFixed(0)} ms`);
  assert.deepEqual(answered, ["the ordinary page", "the slow page"]);
  assert.match(ex.content, /The \[boats\]\(https:\/\/www\.example\.com\/boats\) came in _early_/);
  await noThreadLeft();
});

// ---- T3: every other page as it reads in place -----------------------------------------------------
const hidden = `<div aria-hidden="true" inert><main><h1>A flat by the park</h1>${`<p>The main bedroom has a wide bed and a desk by the window, and the kitchen has all it needs for a week.</p>`.repeat(14)}</main></div>`;
const PAGES = [
  ["an article", ARTICLE, {}, (ex) => assert.deepEqual([ex.extractor, ex.title], ["readability", "A quiet harbour"])],
  ["an article asked for as text", ARTICLE, { extractMode: "text" }, (ex) => assert.doesNotMatch(ex.content, /\]\(|\*\*/)],
  ["a table", inBody(`<main><h1>Prices</h1><table><tr><th>What</th><th>How much</th></tr>${"<tr><td>a lamp | brass</td><td>12</td></tr>".repeat(30)}</table></main>`), {}, (ex) => assert.match(ex.content, /\| a lamp \/ brass \| 12 \|/)],
  ["a page under a dialog", inBody(`${hidden}<div role="dialog" aria-modal="true"><h2>Translation on</h2></div>`), {}, (ex) => assert.match(ex.extractor, /\+lift$/)],
  ["a login page", `<html><head><title>Sign in</title></head><body><form><label>Password</label><input name="p" type="password"><button>Sign in</button></form></body></html>`, {}, (ex) => assert.equal(ex.hasPasswordInput, true)],
  ["an empty body", inBody(""), {}, (ex) => assert.deepEqual([ex.content, ex.articleChars], ["", 0])],
  ["a bare fragment", "<p>hi <b>there</b></p>", {}, (ex) => assert.equal(ex.content, "hi **there**")],
  ["an app's shell", inBody(`<noscript>Please enable JavaScript.</noscript><div id="root"></div>${"<script src=a.js></script>".repeat(4)}`), {}, (ex) => assert.deepEqual([ex.scriptCount, ex.noscriptText], [4, "Please enable JavaScript."])],
  ["a bot check (the fixture)", fs.readFileSync(new URL("fixtures/cf-g2.html", import.meta.url), "utf8"), {}, (ex) => assert.ok(ex.htmlLength > 1000)],
  ["characters no page should hold", inBody(`<p>one \ud83d half of a pair, a \ud83d\udea2 whole one, a \u0000 and a \u202e turned</p>`), {}, (ex) => assert.ok(ex.content.includes("\ud83d half") && ex.content.includes("\ud83d\udea2 whole"))],
  ["a page nested past the stack", inBody(`${"<b>".repeat(5000)}hello${para}`), {}, (ex) => assert.equal(ex.extractor, "regex")],
];
for (const [kind, html, opts, holds] of PAGES) {
  test(`read in a thread, a page is what it is in place, field for field: ${kind}`, async () => {
    const before = started;
    const ex = await reader.extractHtml(html, { url: URL_, ...opts });
    assert.deepStrictEqual(ex, await reader.readPage(html, { url: URL_, ...opts }));
    holds(ex);
    assert.equal(started - before, 1, "one thread a read");
    await noThreadLeft();
  });
}

test("a page with nothing in it starts no thread and is the empty answer it was", async () => {
  const before = started;
  for (const none of ["", " \n", null, undefined]) assert.deepStrictEqual(await reader.extractHtml(none, { url: URL_ }), { title: undefined, content: "", visibleText: "", articleChars: 0, extractor: "empty", htmlLength: 0, scriptCount: 0, hasPasswordInput: false, noscriptText: "" });
  assert.equal(started, before);
});

// ---- T4, T5: a thread that cannot start, and one that dies -----------------------------------------
// A copy of the reader in a folder of its own, its thread's file as `thread` says, or none at all.
fs.writeFileSync(path.join(TMP, "package.json"), `{ "type": "module" }`);
fs.symlinkSync(new URL("../node_modules", import.meta.url), path.join(TMP, "node_modules"));
async function readerWith(name, thread) {
  const dir = path.join(TMP, name);
  fs.mkdirSync(dir);
  fs.copyFileSync(new URL("extract.js", FETCH), path.join(dir, "extract.js"));
  if (thread) fs.writeFileSync(path.join(dir, "extract-thread.js"), thread);
  return import(pathToFileURL(path.join(dir, "extract.js")));
}

test("where no thread can start the page is read in place, as before: the thread's file is missing", async () => {
  const lone = await readerWith("no-thread-file");
  const before = started;
  assert.deepStrictEqual(await lone.extractHtml(ARTICLE, { url: URL_ }), await reader.readPage(ARTICLE, { url: URL_ }));
  assert.equal(started - before, 1, "a thread was tried");
});

test("where no thread can start the page is read in place, as before: Node refuses to make one", async () => {
  const before = started;
  const opts = { url: URL_, note: () => {} }; // a function crosses to no thread, so `new Worker` throws, as it does at the limit on threads
  assert.deepStrictEqual(await reader.extractHtml(ARTICLE, opts), await reader.readPage(ARTICLE, opts));
  assert.equal(started, before);
});

const dyingBy = (name, line) => readerWith(name, `import { parentPort, workerData } from "node:worker_threads";
import { extractHtmlRegex } from "./extract.js";
parentPort.postMessage({ begun: true });
if (!workerData.plain) ${line};
parentPort.postMessage({ read: extractHtmlRegex(workerData.html, workerData.opts.extractMode) });
`);
function endedFromOutside() { // the reader's own thread, ended at its first word, which says that it has begun (over a slow page: it reads an
  // ordinary one to its end before a busy machine has heard that word)
  const first = ({ worker }) => {
    unsubscribe("worker_threads", first);
    worker.once("message", () => worker.terminate());
  };
  subscribe("worker_threads", first);
  return reader;
}
for (const [how, make, page = ARTICLE, words = "The boats came in early"] of [
  ["it throws", () => dyingBy("throws", `throw new Error("the reader broke")`)],
  ["it ends with no word", () => dyingBy("ends", "process.exit(1)")],
  ["the reader's own thread, ended over the page", endedFromOutside, SLOW["2,000 spans inside 512 nested divs"], WORDS.trim()],
]) {
  test(`a page whose thread died is read by the plain-text reader, never in place: ${how}`, async () => {
    const dying = await make();
    const before = started;
    const { ex, ms } = await timed(() => dying.extractHtml(page, { url: URL_ }));
    assert.deepStrictEqual(ex, reader.extractHtmlRegex(page));
    assert.equal(ex.extractor, "regex");
    assert.ok(ex.content.includes(words), ex.content.slice(0, 200));
    assert.equal(started - before, 2, "one thread for the page, one for its plain text");
    assert.ok(ms < 5000, `${ms.toFixed(0)} ms: it waited for a clock`);
    await noThreadLeft();
  });
}

test("a page whose thread died is never read in place when its error is heard ahead of the word that it had begun", async () => {
  // The order Node gives now and then on a busy machine: the two come by ports of their own, and all it said is handed over before "exit".
  const dying = await dyingBy("error-first", `throw new Error("the reader broke")`);
  const heard = [];
  const errorFirst = ({ worker }) => {
    unsubscribe("worker_threads", errorFirst);
    const { emit } = worker;
    const words = [];
    worker.emit = function (name, ...args) {
      if (name === "message" && !heard.includes("error")) return words.push(args);
      if (["message", "error", "exit"].includes(name)) heard.push(name);
      const told = emit.call(this, name, ...args);
      if (name === "error") for (const m of words.splice(0)) this.emit("message", ...m);
      return told;
    };
  };
  subscribe("worker_threads", errorFirst);
  const before = started;
  assert.deepStrictEqual(await dying.extractHtml(ARTICLE, { url: URL_ }), reader.extractHtmlRegex(ARTICLE));
  assert.deepEqual(heard, ["error", "message", "exit"]);
  assert.equal(started - before, 2, "one thread for the page, one for its plain text");
  await noThreadLeft();
});

const asks = typeof Worker.prototype.getHeapStatistics === "function";
test("a thread that holds too much memory is ended before its clock, and its page read by the plain-text reader", asks ? {} : { skip: "this Node cannot be asked what a thread holds" }, async (t) => {
  const real = Worker.prototype.getHeapStatistics; // the thread's own answer, in the middle of its page, told as a hundredfold
  t.mock.method(Worker.prototype, "getHeapStatistics", function ask() {
    return real.call(this).then((h) => ({ ...h, used_heap_size: h.used_heap_size * 100 }));
  });
  const { ex, ms } = await timed(() => reader.extractHtml(SLOW["2,200 spans inside 2,200 nested divs"], { url: URL_ }));
  assert.ok(ms < 5000, `${ms.toFixed(0)} ms: only its clock ended it`);
  assert.equal(ex.extractor, "regex");
  assert.ok(ex.content.includes(WORDS.trim()));
  await noThreadLeft();
});

// ---- T6: the plain-text reader's own clock ---------------------------------------------------------
test("a page both readers are slow on is the empty answer, named slow, after both clocks: 800 deep, then 100,000 unclosed <script", async () => {
  const { ex, ms } = await timed(() => reader.extractHtml(inBody(nested(800, 800) + "<script>".repeat(100000)), { url: URL_, clockMs: 1000 }));
  assert.ok(ms >= 2000 && ms < 3000, `${ms.toFixed(0)} ms`);
  assert.deepStrictEqual(ex, { title: undefined, content: "", visibleText: "", articleChars: 0, extractor: "slow", htmlLength: 0, scriptCount: 0, hasPasswordInput: false, noscriptText: "" });
  await noThreadLeft();
});

// ---- the ladder's clock near the end of a climb ----------------------------------------------------
// Browserbase's API and its browser as stand-ins, both handing over a slow page. The clocks are the test's to move, so nothing waits.
const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const PLAYWRIGHT = path.join(TMP, "playwright-stand-in.mjs");
fs.writeFileSync(PLAYWRIGHT, `const html = ${JSON.stringify(SLOW["800 spans inside 800 nested divs"])};
const page = { route: async () => {}, on: () => {}, mainFrame: () => null, url: () => "${URL_}", waitForLoadState: async () => {}, goto: async () => ({ status: () => 200 }),
  evaluate: async (js) => (String(js).includes("textLen") ? { title: "", head: html, textLen: 5000, text: "words" } : { html, title: "", url: "${URL_}", text: "" }) };
export const chromium = { connectOverCDP: async () => ({ contexts: () => [{ pages: () => [page] }], close: async () => {} }) };
`);
for (const [rung, capMs, tick, overrides] of [["L1", 1, 5000, { l3Enabled: false }], ["L3", 9000, 9000, { l3FirstHosts: ["www.example.com"] }]]) {
  test(`a slow page a paid rung brought near the end of the climb is read on what is left of it, never the whole 15 s: ${rung}`, async (t) => {
    t.mock.timers.enable({ apis: ["setTimeout"] });
    const deps = {
      credentials: { apiKey: "bb_live_FAKE_0123456789", projectId: "fake-project" },
      fetchImpl: async (url, init = {}) => {
        if (String(url).endsWith("/v1/fetch")) return json({ statusCode: 200, headers: { "content-type": "text/html" }, content: SLOW["800 spans inside 800 nested divs"], contentType: "text/html" });
        return init.method === "POST" ? json({ id: "s-1", connectUrl: "wss://connect.example/s-1" }, 201) : json({ id: "s-1", status: "COMPLETED", proxyBytes: 0 });
      },
      settingsOverrides: { stateDir: path.join(TMP, `state-${rung}`), localEnabled: false, siteMemory: false, contextStrategy: "none", usageSyncMinutes: 0, _settleDelaysMs: [0], playwrightCorePath: PLAYWRIGHT, ...overrides },
    };
    let done = null;
    const before = started;
    runFetchPlus({ url: URL_ }, {}, { capMs }, deps).then((r) => (done = r));
    const until = async (what, holds) => {
      for (const t0 = performance.now(); !holds(); await new Promise((r) => setImmediate(r))) assert.ok(performance.now() - t0 < 3000, `3 s and ${what}`);
    };
    await until("no thread reads the page", () => started > before);
    assert.equal(done, null);
    t.mock.timers.tick(tick);
    await until("the read goes on past what the climb had left", () => done);
    assert.equal(done.extractor, `fetch-plus:${rung}`);
    assert.ok(done.text.includes(WORDS.trim()), done.text.slice(0, 300));
  });
}

// What still runs over a whole page on the server's own thread once it is read (local.js judgeRendered, ladder.js sessionRung).
const collapseWas = (s) => s.replace(/[ \t\f\v\u00a0]+/g, " ").replace(/\s*\n\s*/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
const titlesWere = (html) => [...html.matchAll(/<title[^>]*>([\s\S]*?)<\/title>/gi), ...html.matchAll(/<meta[^>]+(?:property|name)=["']og:title["'][^>]+content=["']([^"']*)["']/gi)].map((m) => m[1]);

test("the blanks and the titles of a page built for the old patterns are read in no time", () => {
  const t0 = performance.now();
  assert.equal(reader.collapse(`a${"\u2003".repeat(300_000)}b`).length, 300_002);
  assert.deepEqual(reader.titlesOf(`<script>${"<title>".repeat(300_000)}</script>`), []);
  assert.deepEqual(reader.titlesOf(`<script>${'<meta property="og:title" '.repeat(80_000)}</script>`), []);
  const ms = performance.now() - t0;
  assert.ok(ms < 1000, `${ms.toFixed(0)} ms`);
});

test("and they are what the old patterns made them, on 4,000 texts put together at random", () => {
  let seed = 20261223;
  const pick = (of) => of[(seed = (seed * 1103515245 + 12345) % 2147483648) % of.length];
  const blanks = [" ", "\t", "\n", "\r\n", "\n\n\n", "\u2003", "\u00a0", "\u3000", "a", "b.", ""];
  const tags = ["<title>", "<title lang='en'>", "<TITLE>", "</title>", "</Title>", "A shop", " undefined | A shop", "\n", "<p>", "</p>", "<script>", "</script>",
    '<meta charset="utf-8">', '<meta property="og:title" content="A > B">', "<meta name='og:title' data-x='1' content='undefined | C'>", '<meta content="D" property="og:title">', '<META PROPERTY="og:title"\n CONTENT="E">'];
  let titled = 0;
  for (let i = 0; i < 2000; i++) {
    const text = Array.from({ length: 1 + (i % 14) }, () => pick(blanks)).join("");
    assert.equal(reader.collapse(text), collapseWas(text), JSON.stringify(text));
    const html = Array.from({ length: 1 + (i % 14) }, () => pick(tags)).join("");
    const was = titlesWere(html);
    titled += was.length > 0;
    assert.deepEqual(reader.titlesOf(html), was, html);
  }
  assert.ok(titled > 500, `${titled} of the pages had a title`);
});
