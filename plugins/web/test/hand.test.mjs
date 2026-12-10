// web_browser's hand (lib/hand.mjs): the live view of one tab, served on loopback to a stand-in page, through a plain node
// http client; no Chromium, no network, no tailscale.
import assert from "node:assert/strict";
import http from "node:http";
import { test } from "node:test";
import { handHost, judgeInput, KEYS, lan, MOST_BAD_KEYS, startHand, tailnet } from "../lib/hand.mjs";

// A stand-in tab: what the view asks of it is written down; it draws a 1366 by 900 frame of a few bytes.
function fakeTab({ draws = true } = {}) {
  const did = [];
  return {
    did,
    async screenshot(o) {
      if (!draws) throw new Error("not drawn");
      did.push(["screenshot", o.type]);
      return Buffer.from("a jpeg's bytes");
    },
    async evaluate() { return [1366, 900]; },
    mouse: { click: async (x, y) => did.push(["click", x, y]), wheel: async (x, y) => did.push(["wheel", y]) },
    keyboard: { insertText: async (t) => did.push(["insertText", t]), press: async (k) => did.push(["press", k]) },
  };
}

function ask(hand, method, path, { key, body, host } = {}) {
  return new Promise((resolve, reject) => {
    const headers = { host: host ?? `127.0.0.1:${hand.port}` };
    if (key !== undefined) headers["x-yerk-hand"] = key;
    if (body !== undefined) headers["content-type"] = "application/json";
    const r = http.request({ host: "127.0.0.1", port: hand.port, method, path, headers, agent: false }, (res) => {
      const parts = [];
      res.on("data", (b) => parts.push(b));
      res.on("end", () => resolve({ status: res.statusCode, headers: res.headers, text: Buffer.concat(parts).toString() }));
    });
    r.on("error", reject);
    r.end(body === undefined ? undefined : JSON.stringify(body));
  });
}

const keyOf = (hand) => new URL(hand.link).hash.slice("#key=".length);

test("the view's address: the box's tailnet one, else loopback; a tailnet or LAN address set is taken, 127.0.0.1 keeps it on loopback, anything else is refused in words", async () => {
  assert.deepEqual(await handHost("", async () => "100.64.0.7"), { host: "100.64.0.7" });
  assert.deepEqual(await handHost("", async () => ""), { host: "" });
  assert.deepEqual(await handHost("", async () => "198.51.100.4"), { host: "" });
  assert.deepEqual(await handHost("", async () => { throw new Error("no tailscale"); }), { host: "" });
  let asked = 0;
  assert.deepEqual(await handHost("127.0.0.1", async () => { asked++; return "100.64.0.7"; }), { host: "" });
  assert.deepEqual(await handHost("192.168.1.20"), { host: "192.168.1.20" });
  assert.deepEqual(await handHost("100.64.0.9"), { host: "100.64.0.9" });
  assert.equal(asked, 0);
  for (const bad of ["0.0.0.0", "198.51.100.4", "box.example.org", "::", "100.128.0.1"]) {
    assert.deepEqual(await handHost(bad), { host: "", why: `browserHandListen ${bad} is no tailnet or LAN address, so the view is on this machine alone` });
  }
  assert.ok(tailnet("100.64.0.1") && tailnet("100.127.255.254") && !tailnet("100.63.0.1") && !tailnet("10.0.0.1"));
  assert.ok(lan("10.1.2.3") && lan("172.16.0.1") && lan("192.168.0.1") && !lan("172.32.0.1") && !lan("100.64.0.1"));
});

test("an input is a tap inside the last frame, text, a named key or a scroll, one at a time; anything else is refused before it reaches the tab", () => {
  const size = [1366, 900];
  assert.equal(judgeInput({ tap: [10, 20] }, size), "");
  assert.equal(judgeInput({ tap: [0, 0] }, size), "");
  assert.equal(judgeInput({ tap: [10, 20] }, [0, 0]), "no frame was shown yet");
  assert.equal(judgeInput({ tap: [1367, 20] }, size), "that tap is outside the page");
  assert.equal(judgeInput({ tap: [-1, 20] }, size), "that tap is outside the page");
  assert.equal(judgeInput({ tap: "10,20" }, size), "that tap is outside the page");
  assert.equal(judgeInput({ text: "Sam Placeholder" }, size), "");
  assert.equal(judgeInput({ text: "" }, size), "text is 1 to 500 characters");
  assert.equal(judgeInput({ text: "x".repeat(501) }, size), "text is 1 to 500 characters");
  for (const k of KEYS) assert.equal(judgeInput({ key: k }, size), "");
  assert.equal(judgeInput({ key: "F12" }, size), `a key is one of ${KEYS.join(", ")}`);
  assert.equal(judgeInput({ key: "Control+L" }, size), `a key is one of ${KEYS.join(", ")}`);
  assert.equal(judgeInput({ scroll: 400 }, size), "");
  assert.equal(judgeInput({ scroll: 2001 }, size), "a scroll is a whole number of pixels, 2000 at most either way");
  for (const bad of [null, [], "tap", {}, { tap: [1, 1], text: "a" }, { url: "https://example.org" }, { script: "1" }]) {
    assert.equal(judgeInput(bad, size), "an input is one of tap, text, key or scroll");
  }
});

test("the view: its page carries no key, every call needs the key from the link's fragment and the address it came to; a frame, then taps, text, keys and a scroll reach the one tab", async () => {
  const tab = fakeTab();
  const ends = [];
  const hand = await startHand(tab, { onEnd: (why) => ends.push(why) });
  try {
    assert.match(hand.link, /^http:\/\/127\.0\.0\.1:\d+\/hand#key=[A-Za-z0-9_-]{43}$/);
    const key = keyOf(hand);
    const page = await ask(hand, "GET", "/hand");
    assert.equal(page.status, 200);
    assert.ok(!page.text.includes(key));
    assert.match(page.headers["content-security-policy"], /default-src 'none'; script-src 'nonce-[0-9a-f]{32}'/);
    assert.equal(page.headers["cache-control"], "no-store");
    assert.equal(page.headers["referrer-policy"], "no-referrer");
    assert.equal(page.headers["x-frame-options"], "DENY");
    // no key, a wrong key, another address in Host, another path
    assert.equal((await ask(hand, "GET", "/hand/frame")).status, 403);
    assert.equal((await ask(hand, "GET", "/hand/frame", { key: "x".repeat(43) })).status, 403);
    assert.equal((await ask(hand, "GET", "/hand/frame", { key, host: `rebound.example.org:${hand.port}` })).status, 421);
    assert.equal((await ask(hand, "GET", "/hand/frame", { key, host: `localhost:${hand.port}` })).status, 200);
    assert.equal((await ask(hand, "GET", "/", { key })).status, 404);
    // a tap before any frame is refused; after a frame, inside it, it lands
    const early = await startHand(fakeTab(), {});
    assert.deepEqual(await ask(early, "POST", "/hand/input", { key: keyOf(early), body: { tap: [5, 5] } }).then((r) => [r.status, r.text]), [400, "no frame was shown yet"]);
    await early.close();
    const frame = await ask(hand, "GET", "/hand/frame", { key });
    assert.equal(frame.status, 200);
    assert.equal(frame.headers["content-type"], "image/jpeg");
    assert.deepEqual([frame.headers["x-yerk-width"], frame.headers["x-yerk-height"]], ["1366", "900"]);
    assert.equal(frame.text, "a jpeg's bytes");
    for (const body of [{ tap: [300, 420] }, { text: "Sam Placeholder" }, { key: "Enter" }, { scroll: 400 }]) {
      assert.equal((await ask(hand, "POST", "/hand/input", { key, body })).status, 204);
    }
    const refused = await ask(hand, "POST", "/hand/input", { key, body: { tap: [2000, 20] } });
    assert.deepEqual([refused.status, refused.text], [400, "that tap is outside the page"]);
    assert.equal((await ask(hand, "POST", "/hand/input", { key, body: { key: "F5" } })).status, 400);
    assert.equal((await ask(hand, "POST", "/hand/input", { body: { tap: [1, 1] } })).status, 403);
    assert.deepEqual(tab.did.filter((d) => d[0] !== "screenshot"), [["click", 300, 420], ["insertText", "Sam Placeholder"], ["press", "Enter"], ["wheel", 400]]);
    assert.deepEqual(ends, []);
  } finally {
    await hand.close();
  }
});

test("the view ends on the person's Done, on its time and after 50 wrong keys; an ended view says why, and nothing more reaches the tab", async () => {
  const tab = fakeTab();
  const ends = [];
  const hand = await startHand(tab, { onEnd: (why) => ends.push(why) });
  const key = keyOf(hand);
  await ask(hand, "GET", "/hand/frame", { key });
  assert.equal((await ask(hand, "POST", "/hand/done", { key, body: {} })).status, 204);
  assert.deepEqual(ends, ["the person pressed Done"]);
  assert.equal(hand.ended(), "the person pressed Done");
  const after = await ask(hand, "POST", "/hand/input", { key, body: { tap: [1, 1] } });
  assert.deepEqual([after.status, after.text], [410, "this view has ended: the person pressed Done"]);
  assert.equal((await ask(hand, "GET", "/hand/frame", { key })).status, 410);
  hand.end("again");
  assert.deepEqual(ends, ["the person pressed Done"]);
  assert.deepEqual(tab.did.filter((d) => d[0] !== "screenshot"), []);
  await hand.close();

  const timed = [];
  const brief = await startHand(fakeTab(), { minutes: 0.001, onEnd: (why) => timed.push(why) });
  await new Promise((r) => setTimeout(r, 150));
  assert.deepEqual(timed, ["its 0.001 minutes ran out"]);
  await brief.close();

  const guessed = [];
  const g = await startHand(fakeTab(), { onEnd: (why) => guessed.push(why) });
  for (let i = 0; i < MOST_BAD_KEYS; i++) await ask(g, "GET", "/hand/frame", { key: `guess-${i}` });
  assert.deepEqual(guessed, [`${MOST_BAD_KEYS} calls came with a wrong key`]);
  assert.equal((await ask(g, "GET", "/hand/frame", { key: keyOf(g) })).status, 410);
  await g.close();
});

test("a tab that does not draw answers a retry, never the view's end", async () => {
  const hand = await startHand(fakeTab({ draws: false }), {});
  const r = await ask(hand, "GET", "/hand/frame", { key: keyOf(hand) });
  assert.deepEqual([r.status, r.text], [503, "the tab did not draw; trying again"]);
  assert.equal(hand.ended(), "");
  await hand.close();
});
