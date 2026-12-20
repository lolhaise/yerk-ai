// A rendered page that only says it is not there (lib/fetch/detect.js saysNotThere, local.js judgeRendered): a 200 whose
// script shell renders one sentence, that the page does not exist, ends the climb at the free browser with the site's own
// words, where it once climbed to Browserbase to be handed the same sentence. The rule only ends a climb sooner: a page
// that reads, a challenge, an empty render and a 404 are what they were. F2 is a stand-in that judges its page as F2 does
// (judgeRendered); F3 is the real trawl rung on its seam. Every host is made up, the key is made up, nothing leaves here.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, test } from "node:test";
import { MONEY } from "../lib/common.mjs";
import { saysNotThere } from "../lib/fetch/detect.js";
import { runFetchPlus } from "../lib/fetch/ladder.js";
import { judgeRendered, _test as local } from "../lib/fetch/local.js";
import { resolveSettings } from "../lib/fetch/util.js";
import { webFetch } from "../lib/tools.mjs";

const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "yerk-not-there-test-"));
after(() => fs.rmSync(TMP, { recursive: true, force: true }));
const LINE = "fetch-plus: the site answered that this page does not exist, in its own words below";
const SHORT = "fetch-plus: the rendered page is short; it may be partial";
const CF = fs.readFileSync(new URL("./fixtures/cf-g2.html", import.meta.url), "utf8");
const html = (body, status = 200) => new Response(body, { status, headers: { "content-type": "text/html; charset=utf-8" } });
const json = (obj, status = 200) => new Response(JSON.stringify(obj), { status, headers: { "content-type": "application/json" } });
const BUNDLE = `<script>/* ${"the app's bundle ".repeat(700)} */</script>`;
// A script shell as the plain fetch gets it (no words), and as a browser renders it (one sentence).
const SHELL = `<!doctype html><html><head><title>Made-up Jobs</title></head><body><div id="root"></div>${BUNDLE}</body></html>`;
const rendered = (words, title = "Made-up Jobs") => `<!doctype html><html><head><title>${title}</title></head><body><div id="root"><main><h1>${words}</h1></main></div>${BUNDLE}</body></html>`;
const NOT_THERE = "The page you are looking for does not exist. It may have been moved, or the link you followed may be broken.";
const FRENCH = "Cette page n’existe plus. Elle a peut-être été déplacée, ou le lien que vous avez suivi est rompu.";
const WORDS = Array.from({ length: 40 }, (_, i) => `Line ${i} of a made-up article says what the article is about, and why page not found errors happen on old links.`).join(" ");
let n = 0;

// The ladder on its seams. F2 renders `f2Page` ({ html, text, status, title, challengeWait }) and judges it as F2 does;
// F3, the real trawl rung, is answered by `f3Page`; every Browserbase call (deps.fetchImpl) is counted.
function rig({ f1 = () => html(SHELL), f2Page = null, f2Wall = null, f3Page = null } = {}) {
  const seen = { f1: 0, f2: 0, f3: 0, bb: 0 };
  const state = path.join(TMP, `state-${++n}`);
  const deps = {
    localFetchImpl: async () => (seen.f1++, f1()),
    localBrowserRung: async ({ url, settings, extractMode }) => {
      seen.f2++;
      if (f2Wall) return f2Wall;
      const pg = f2Page;
      const r = await judgeRendered({ p: { status: pg.status ?? 200, finalUrl: url, title: pg.title ?? "Made-up Jobs", html: pg.html, innerText: pg.text ?? "", challengeWait: pg.challengeWait }, url, settings, extractMode, rung: "F2" });
      if (r.ok) return { ...r, ms: 5 };
      return { ...r, ms: 5, next: r.verdict === "not_found" ? "stop" : "BB", wall: r.verdict === "not_found" ? `http_${pg.status}` : r.wall, partial: String(r.ex?.content ?? "").trim() && r.verdict === "thin" ? { status: pg.status ?? 200, finalUrl: url, ctype: "text/html", ex: r.ex } : undefined };
    },
    trawlFetchImpl: async (u, init) => {
      seen.f3++;
      if (!f3Page) throw Object.assign(new TypeError("fetch failed"), { cause: { code: "ECONNREFUSED" } });
      return json({ html: f3Page.html, url: JSON.parse(init.body).url, statusCode: f3Page.status ?? 200 });
    },
    fetchImpl: async (u) => {
      seen.bb++;
      return String(u).endsWith("/v1/fetch") ? json({ statusCode: 200, headers: { "content-type": "text/html" }, content: rendered(NOT_THERE), contentType: "text/html" }) : json({}, 404);
    },
    credentials: { apiKey: "made-up-key", projectId: "made-up-project" },
    settingsOverrides: { l3Enabled: false },
  };
  const read = (url) => {
    local.resetGuards();
    return runFetchPlus({ url }, { config: { stateDir: state } }, {}, deps);
  };
  const lastRow = () => JSON.parse(fs.readFileSync(path.join(state, "calls.jsonl"), "utf8").trim().split("\n").at(-1));
  return { seen, read, deps, state, lastRow };
}
const CHALLENGED = { rung: "F2", ok: false, wall: "challenge", verdict: "challenge", outcome: "challenge:fixture", status: 403, ms: 3, next: "BB" };

test("saysNotThere: the phrases that say the page does not exist or is gone, English and French, straight and curly apostrophes; nothing else", () => {
  for (const t of ["Page not found", "Oops! PAGE NOT FOUND.", "The page you are looking for does not exist.", "The page you're looking for doesn't exist", "The page you’re looking for doesn’t exist", "The page you requested could not be found.", "The page requested cannot be found", "The page you are looking for can't be found", "The page you are looking for can’t be found", "The page you are looking for no longer exists", "The page you requested is no longer available.", "The page you are looking for has been removed", "404 Not Found", "404 - Not found", "Error 404: not found", "Not Found (404)", "Page introuvable", "Cette page n'existe pas.", "Cette page n’existe plus", "Cette page n'est plus disponible", "Cette page est introuvable", "La page que vous recherchez n’existe pas", "La page que vous recherchez est introuvable"]) {
    assert.equal(saysNotThere(t), true, t);
  }
  for (const t of ["", "No results found", "0 results. Try another search.", "This content is not available in your region", "Sign in to continue", "Product not found", "404 people found this useful", "The page you are looking for is right here", "Nothing was found", "Error 404 happened", "Cette page existe", "Aucun résultat", "Not found yet? Sign in to see more", "the user you requested does not exist"]) {
    assert.equal(saysNotThere(t), false, t);
  }
});

test("a shell whose rendered text is one not-there sentence ends at F2, F2:ok:not_there, with the site's sentence and the line that says what it is; no paid seam", async () => {
  const r = rig({ f2Page: { html: rendered(NOT_THERE), text: NOT_THERE } });
  const p = await r.read("https://jobs.example.org/listing/77");
  assert.equal(p.extractor, "fetch-plus:F2");
  assert.equal(r.seen.bb, 0);
  assert.deepEqual([r.seen.f1, r.seen.f2, r.seen.f3], [1, 1, 0]);
  assert.match(p.text, /The page you are looking for does not exist\. It may have been moved/);
  assert.equal(p.warning, `fetch-plus read this at F2 after F1:thin:js_shell; ${LINE}`);
  assert.doesNotMatch(p.warning, /short; it may be partial/);
  assert.equal(r.lastRow().rungs, "F1:thin:js_shell,F2:ok:not_there");
  assert.equal(r.lastRow().rung, "F2");
  assert.deepEqual(p.paid, []);
  assert.doesNotMatch(LINE, MONEY);
});

test("the same at F3, the solver, when F2 met a challenge; and one French page", async () => {
  const r = rig({ f2Wall: CHALLENGED, f3Page: { html: rendered(NOT_THERE) } });
  const p = await r.read("https://jobs.example.org/listing/78");
  assert.equal(p.extractor, "fetch-plus:F3");
  assert.equal(r.seen.bb, 0);
  assert.equal(r.lastRow().rungs, "F1:thin:js_shell,F2:challenge:fixture,F3:ok:not_there");
  assert.equal(p.warning, `fetch-plus read this at F3 after F1:thin:js_shell,F2:challenge:fixture; ${LINE}`);
  const fr = rig({ f2Page: { html: rendered(FRENCH, "Emplois inventés"), text: FRENCH, title: "Emplois inventés" } });
  const q = await fr.read("https://emplois.example.org/offre/12");
  assert.equal(q.extractor, "fetch-plus:F2");
  assert.equal(fr.seen.bb, 0);
  assert.match(q.text, /Cette page n’existe plus\./);
  assert.equal(fr.lastRow().rungs, "F1:thin:js_shell,F2:ok:not_there");
});

test("a long article that mentions the phrase is read as before: ok, no such line", async () => {
  const r = rig({ f2Page: { html: rendered(WORDS, "Old links"), text: WORDS } });
  const p = await r.read("https://news.example.org/old-links");
  assert.equal(p.extractor, "fetch-plus:F2");
  assert.equal(r.lastRow().rungs, "F1:thin:js_shell,F2:ok");
  assert.equal(p.warning, "fetch-plus read this at F2 after F1:thin:js_shell");
});

test("a thin page with no such phrase climbs as before, and a page that says it only in the plain fetch's HTML still goes on to F2", async () => {
  const thin = rig({ f2Page: { html: rendered("Loading the listing, a moment."), text: "Loading the listing, a moment." } });
  const p = await thin.read("https://jobs.example.org/listing/79");
  assert.equal(p.extractor, "fetch-plus:failed:empty");
  assert.ok(thin.seen.bb > 0);
  assert.match(thin.lastRow().rungs, /^F1:thin:js_shell,F2:thin:\w+,L1:thin:\w+,L2:thin:\w+$/); // L1 and L2, Browserbase's fetches, keep no such rule
  // the plain fetch's HTML says it, the free browser renders a page: F1 never ends the climb on these words
  const plain = rig({ f1: () => html(rendered(NOT_THERE)), f2Page: { html: rendered(WORDS), text: WORDS } });
  const q = await plain.read("https://jobs.example.org/listing/80");
  assert.equal(plain.seen.f2, 1);
  assert.equal(q.extractor, "fetch-plus:F2");
  assert.match(plain.lastRow().rungs, /^F1:thin:[\w]+,F2:ok$/);
});

test("a challenge whose text holds the words stays a challenge, and so does a thin page whose challenge wait timed out", async () => {
  const cf = CF.replace("</body>", "<p>Page not found</p></body>");
  const r = rig({ f2Page: { html: cf, text: "Page not found. Checking your browser before accessing the site." } });
  await r.read("https://jobs.example.org/listing/81");
  assert.match(r.lastRow().rungs, /^F1:thin:js_shell,F2:challenge:[\w]+,L1:/);
  assert.ok(r.seen.bb > 0);
  const waited = rig({ f2Page: { html: rendered(NOT_THERE), text: NOT_THERE, challengeWait: { timedOut: true } } });
  await waited.read("https://jobs.example.org/listing/82");
  assert.match(waited.lastRow().rungs, /^F1:thin:js_shell,F2:challenge:\w+,L1:/);
});

test("render_empty stays what it is, and HTTP 404 and 410 stop as before", async () => {
  const empty = rig({ f2Page: { html: rendered(NOT_THERE, "undefined | Made-up Shop"), text: NOT_THERE, title: "undefined | Made-up Shop" } });
  await empty.read("https://shop.example.org/p/1");
  assert.match(empty.lastRow().rungs, /^F1:thin:js_shell,F2:thin:render_empty,L1:/);
  for (const status of [404, 410]) {
    const gone = rig({ f1: () => html(rendered(NOT_THERE), status) });
    const p = await gone.read("https://jobs.example.org/listing/83");
    assert.equal(p.extractor, `fetch-plus:failed:http_${status}`);
    assert.deepEqual([gone.seen.f2, gone.seen.bb], [0, 0]);
    const late = rig({ f2Page: { html: rendered(NOT_THERE), text: NOT_THERE, status } });
    const q = await late.read("https://jobs.example.org/listing/84");
    assert.equal(q.extractor, `fetch-plus:failed:http_${status}`);
    assert.equal(late.lastRow().rungs, `F1:thin:js_shell,F2:not_found:http_${status}`);
    assert.equal(late.seen.bb, 0);
  }
});

test("a short page that is no not-there page keeps the line it had, and judgeRendered says not_there only for thin with some text", async () => {
  const settings = resolveSettings({ stateDir: path.join(TMP, "judge") });
  const judge = (p) => judgeRendered({ p: { status: 200, finalUrl: "https://jobs.example.org/x", title: "Made-up Jobs", ...p }, url: "https://jobs.example.org/x", settings, extractMode: "markdown", rung: "F2" });
  const yes = await judge({ html: rendered(NOT_THERE), innerText: NOT_THERE });
  assert.deepEqual([yes.ok, yes.outcome, yes.short], [true, "ok:not_there", true]);
  // F3 has no innerText: the rendered HTML's own words
  assert.equal((await judge({ html: rendered(NOT_THERE), innerText: "" })).outcome, "ok:not_there");
  // the words in the HTML, a rendered page that does not say them
  assert.match((await judge({ html: rendered("Loading the listing, a moment."), innerText: "Loading the listing, a moment." })).outcome, /^thin:\w+$/);
  assert.equal(SHORT, "fetch-plus: the rendered page is short; it may be partial");
});

test("through web_fetch: the line that says what it is, whole, the same in a room told what a call cost and in one not told", async () => {
  const lines = [];
  for (const told of [true, false]) {
    const r = rig({ f2Page: { html: rendered(NOT_THERE), text: NOT_THERE } });
    const state = path.join(TMP, `tools-state-${++n}`);
    const at = { private: "", state, web: path.join(state, "web"), room: "made-up-room", told };
    local.resetGuards();
    const { localFetchImpl, localBrowserRung, trawlFetchImpl, fetchImpl, credentials } = r.deps;
    const t = (await webFetch({ url: "https://jobs.example.org/listing/85" }, { deps: { localFetchImpl, localBrowserRung, trawlFetchImpl, fetchImpl, credentials, keeper: null, settingsOverrides: { l3Enabled: false } }, at })).content[0].text;
    assert.equal(r.seen.bb, 0);
    const line = t.split("\n").find((l) => l.includes(LINE));
    assert.equal(line, `fetch-plus read this at F2 after F1:thin:js_shell; ${LINE}`, t);
    assert.match(t, /The page you are looking for does not exist\./);
    lines.push(line);
  }
  assert.equal(lines[0], lines[1]);
  assert.doesNotMatch(lines[1], MONEY);
});
