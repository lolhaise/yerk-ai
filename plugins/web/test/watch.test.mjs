// The web watch's tests (lib/watch.mjs, watch.mjs) and the one thing it adds to the Exa call (engines.js `decisions`),
// offline: the search is always a stand-in (deps.search, or a stubbed global fetch for searchExa itself) that counts its
// calls; a temp folder holds the private folder, the state folder with a ledger made from the harness's own CREATE TABLE
// spend, and each watch's own folder; the key, the questions, the hosts and the titles are made up.
// Run: npm test (node --test test/), or node --test test/watch.test.mjs.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, test } from "node:test";
import { buildExaBody, searchExa } from "../lib/search/engines.js";

const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "yerk-web-watch-test-"));
after(() => fs.rmSync(TMP, { recursive: true, force: true }));
const FAKE_EXA = "exa_FAKEKEY_watch_0246813579";

// ---- the Exa body and reply: `decisions` when asked, nothing else moved ----
const NOW = new Date("2026-06-15T12:00:00.000Z");
const BODY_OPTS = {
  query: "example widget launch", count: 8, domainFilter: ["News.Example.com", "-spam.example.org", "blog.example.net/posts"],
  freshness: "week", dateAfter: "2026-06-01", dateBefore: "2026-06-30", country: "us",
};
// What buildExaBody gives for BODY_OPTS on main before the watch, key for key and in its order.
const MAIN_BODY = {
  query: "example widget launch", type: "auto", numResults: 8, contents: { highlights: true },
  includeDomains: ["news.example.com", "blog.example.net/posts"], startPublishedDate: "2026-06-08T00:00:00.000Z",
  endPublishedDate: "2026-06-30T00:00:00.000Z", userLocation: "US",
};
const DECISIONS = { questions: { yes: { type: "noul", instructions: "Has the example company shipped its widget?" } } };

test("buildExaBody with no decisions is main's body whole, and with decisions it is that body plus the one key, as given", () => {
  const plain = buildExaBody(BODY_OPTS, NOW);
  assert.deepEqual(plain, MAIN_BODY);
  assert.deepEqual(Object.keys(plain), Object.keys(MAIN_BODY));
  const asked = buildExaBody({ ...BODY_OPTS, decisions: DECISIONS }, NOW);
  assert.deepEqual(asked, { ...MAIN_BODY, decisions: DECISIONS });
  assert.equal(asked.decisions, DECISIONS);
  for (const not of [null, "yes", ["yes"], 7]) assert.deepEqual(buildExaBody({ ...BODY_OPTS, decisions: not }, NOW), MAIN_BODY, String(not));
});

function stubFetch(reply) {
  const real = globalThis.fetch;
  const seen = [];
  globalThis.fetch = async (url, init = {}) => {
    seen.push({ url: String(url), body: JSON.parse(init.body) });
    return new Response(JSON.stringify(reply), { status: 200, headers: { "content-type": "application/json" } });
  };
  return { seen, restore: () => (globalThis.fetch = real) };
}

const EXA_REPLY = {
  requestId: "req-example-1",
  results: [{ title: "Example widget ships", url: "https://news.example.com/widget", publishedDate: "2026-06-10T00:00:00.000Z", highlights: ["The example widget shipped."] }],
  costDollars: { total: 0.007 },
};

test("searchExa hands back a reply's decisions as decisions, and a reply without them gives today's two keys and no third", async () => {
  const answers = { answers: { yes: { type: "noul", noul: 0.42 } } };
  const opts = { query: "example widget launch", count: 8, snippetChars: 200, apiKey: FAKE_EXA, timeoutMs: 5000 };
  let f = stubFetch({ ...EXA_REPLY, decisions: answers });
  try {
    const r = await searchExa({ ...opts, decisions: DECISIONS });
    assert.deepEqual(r.decisions, answers);
    assert.deepEqual(Object.keys(r), ["results", "costDollars", "decisions"]);
    assert.equal(r.costDollars, 0.007);
    assert.deepEqual(f.seen[0].body.decisions, DECISIONS);
  } finally {
    f.restore();
  }
  f = stubFetch(EXA_REPLY);
  try {
    const r = await searchExa(opts);
    assert.deepEqual(Object.keys(r), ["results", "costDollars"]);
    assert.equal(r.results[0].url, "https://news.example.com/widget");
    assert.equal("decisions" in f.seen[0].body, false);
  } finally {
    f.restore();
  }
  for (const odd of [null, "yes", [answers]]) {
    f = stubFetch({ ...EXA_REPLY, decisions: odd });
    try {
      assert.deepEqual(Object.keys(await searchExa(opts)), ["results", "costDollars"], String(odd));
    } finally {
      f.restore();
    }
  }
});
