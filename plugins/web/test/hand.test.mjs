// web_browser's hand (lib/hand.mjs): the live view of one tab, served on loopback to a stand-in page, through a plain node
// http client; no Chromium, no network, no tailscale.
import assert from "node:assert/strict";
import http from "node:http";
import net from "node:net";
import { test } from "node:test";
import { handHost, handPublic, handWhere, judgeInput, KEYS, lan, MOST_BAD_KEYS, startHand, tailnet, viewServer } from "../lib/hand.mjs";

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

// One request written as it goes on the wire, on a connection of its own the server closes after its answer: all of
// what came back, "" when nothing came within 5 s. A request no http client sends (a target no URL parse takes) goes
// this way.
function raw(port, text) {
  return new Promise((resolve, reject) => {
    const s = net.connect(port, "127.0.0.1", () => s.write(text));
    const parts = [];
    s.setTimeout(5000, () => s.destroy());
    s.on("data", (b) => parts.push(b));
    s.on("close", () => resolve(Buffer.concat(parts).toString()));
    s.on("error", reject);
  });
}
const statusOf = (answer) => answer.split("\r\n")[0];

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

// need 191: the link was the view's own address alone, which a person on no network of the owner's cannot open; the
// owner's front (a tunnel or a reverse proxy at an https address of their own) carries the view to any network instead.
test("the owner's front, browserHandPublic: an https address of a host alone, with browserHandPort set, is taken; anything else is named in words, and the link stays the view's own", () => {
  assert.deepEqual(handPublic("", 41000), { origin: "" });
  assert.deepEqual(handPublic(undefined, 41000), { origin: "" });
  assert.deepEqual(handPublic("https://hand.example.org", 41000), { origin: "https://hand.example.org" });
  assert.deepEqual(handPublic(" https://Hand.Example.org/ ", 41000), { origin: "https://hand.example.org" });
  assert.deepEqual(handPublic("https://hand.example.org:8443", 41000), { origin: "https://hand.example.org:8443" });
  for (const bad of ["http://hand.example.org", "hand.example.org", "https://hand.example.org/view", "https://hand.example.org/?a=1", "https://hand.example.org?", "https://hand.example.org/#top", ["https://someone", "hand.example.org"].join("@"), "ftp://hand.example.org"]) {
    assert.deepEqual(handPublic(bad, 41000), { origin: "", why: `browserHandPublic ${bad} is no https address of a host alone, so the link is the view's own address` }, bad);
  }
  assert.deepEqual(handPublic("https://hand.example.org", 0), { origin: "", why: "browserHandPublic needs browserHandPort, the range its front forwards, so the link is the view's own address" });
});

test("where the room's answer says a link opens: anywhere through the front, else where the view's own address reaches, a front not taken named", () => {
  const front = "https://hand.example.org";
  assert.equal(handWhere({ host: "127.0.0.1", front }), "on any phone or computer, on any network (through the front web.json's browserHandPublic names)");
  assert.equal(handWhere({ host: "100.64.0.7", front }), "on any phone or computer, on any network (through the front web.json's browserHandPublic names)");
  assert.equal(handWhere({ host: "100.64.0.7", front: "" }), "on a phone or computer on this machine's tailnet");
  assert.equal(handWhere({ host: "192.168.1.20", front: "" }, "", "a front not taken"), "on a phone or computer on this machine's network (a front not taken)");
  assert.equal(handWhere({ host: "127.0.0.1", front: "" }), "on this machine alone (it has no tailnet address: tailscale is not up, or web.json's browserHandListen keeps it there)");
  assert.equal(handWhere({ host: "127.0.0.1", front: "" }, "a listen not taken", "a front not taken"), "on this machine alone (a listen not taken; a front not taken)");
});

test("the view through the owner's front: its link is on the front with its port in the path, and it answers what the front forwards, under that path and the front's host, as at its own address", async () => {
  const tab = fakeTab();
  const ends = [];
  const hand = await startHand(tab, { front: "https://hand.example.org", onEnd: (why) => ends.push(why) });
  const plain = await startHand(fakeTab(), {});
  try {
    assert.match(hand.link, new RegExp(`^https://hand\\.example\\.org/${hand.port}/hand#key=[A-Za-z0-9_-]{43}$`));
    assert.equal(hand.front, "https://hand.example.org");
    const key = keyOf(hand);
    const via = { host: "hand.example.org" }; // a tunnel keeps the Host and the path the person's browser sent
    const page = await ask(hand, "GET", `/${hand.port}/hand`, via);
    assert.equal(page.status, 200);
    assert.ok(!page.text.includes(key));
    // its calls are relative to its own page, so under the front's /PORT/ they stay under it
    assert.ok(page.text.includes('call("hand/frame")') && page.text.includes('call("hand/input", b)') && !page.text.includes('"/hand'));
    const frame = await ask(hand, "GET", `/${hand.port}/hand/frame`, { key, ...via });
    assert.deepEqual([frame.status, frame.text], [200, "a jpeg's bytes"]);
    assert.equal((await ask(hand, "POST", `/${hand.port}/hand/input`, { key, body: { tap: [300, 420] }, ...via })).status, 204);
    assert.equal((await ask(hand, "GET", `/${hand.port}/hand/frame`, { key, host: "Hand.Example.org" })).status, 200);
    // a front that took the path off sends it bare, and the view's own address answers as before
    assert.equal((await ask(hand, "GET", "/hand/frame", { key, ...via })).status, 200);
    assert.equal((await ask(hand, "GET", "/hand/frame", { key })).status, 200);
    // the key is still asked, another name in Host is still refused, and another port's path is no path of this view
    assert.equal((await ask(hand, "GET", `/${hand.port}/hand/frame`, via)).status, 403);
    assert.equal((await ask(hand, "GET", `/${hand.port}/hand/frame`, { key, host: "rebound.example.org" })).status, 421);
    assert.equal((await ask(hand, "GET", `/${hand.port + 1}/hand/frame`, { key, ...via })).status, 404);
    // with no front, neither the front's host nor the port's path is the view's
    assert.equal((await ask(plain, "GET", "/hand/frame", { key: keyOf(plain), host: "hand.example.org" })).status, 421);
    assert.equal((await ask(plain, "GET", `/${plain.port}/hand/frame`, { key: keyOf(plain) })).status, 404);
    assert.equal(plain.front, "");
    assert.equal((await ask(hand, "POST", `/${hand.port}/hand/done`, { key, body: {}, ...via })).status, 204);
    assert.deepEqual(ends, ["the person pressed Done"]);
    assert.deepEqual(tab.did.filter((d) => d[0] !== "screenshot"), [["click", 300, 420]]);
  } finally {
    await hand.close();
    await plain.close();
  }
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

// A target no URL parse takes, with no key: before, the view's handler threw at its first line, and the rejection ended
// the plug-in's process, the room's every web tool with it.
test("a request the view cannot read, with no key, is refused alone: the view, its tab and the process go on", async () => {
  const tab = fakeTab();
  const ends = [];
  const hand = await startHand(tab, { onEnd: (why) => ends.push(why) });
  try {
    const at = `Host: 127.0.0.1:${hand.port}\r\nConnection: close\r\n`;
    for (const target of ["//a:99999", "//:", "http://[", "//[::1/hand/frame", "*"]) {
      assert.equal(statusOf(await raw(hand.port, `GET ${target} HTTP/1.1\r\n${at}\r\n`)), "HTTP/1.1 404 Not Found", target);
      assert.equal(statusOf(await raw(hand.port, `POST ${target} HTTP/1.1\r\n${at}Content-Length: 2\r\n\r\n{}`)), "HTTP/1.1 404 Not Found", target);
      assert.equal(statusOf(await raw(hand.port, `GET ${target} HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n`)), "HTTP/1.1 421 Misdirected Request", target);
    }
    // the view's own paths are as they were: its page, and its frame to the key alone
    assert.equal(statusOf(await raw(hand.port, `GET /hand?x=1 HTTP/1.1\r\n${at}\r\n`)), "HTTP/1.1 200 OK");
    assert.equal(statusOf(await raw(hand.port, `GET /hand/frame HTTP/1.1\r\n${at}\r\n`)), "HTTP/1.1 403 Forbidden");
    assert.equal((await ask(hand, "GET", "/hand/frame", { key: keyOf(hand) })).status, 200);
    assert.equal(hand.ended(), "");
    assert.deepEqual(ends, []);
    assert.deepEqual(tab.did.filter((d) => d[0] !== "screenshot"), []);
  } finally {
    await hand.close();
  }
});

test("whatever answering one request meets ends that request alone, and an error the server meets once listening reaches nothing", async () => {
  const server = viewServer((req, res) => {
    if (req.url === "/throws") throw new Error("a fault while answering");
    if (req.url === "/rejects") return Promise.reject(new Error("a fault later"));
    if (req.url === "/half") {
      res.writeHead(200, { "content-type": "text/plain" });
      res.write("a part");
      throw new Error("a fault after the head went out");
    }
    res.end("answered");
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    const port = server.address().port;
    const get = (p) => raw(port, `GET ${p} HTTP/1.1\r\nHost: 127.0.0.1:${port}\r\nConnection: close\r\n\r\n`);
    for (const p of ["/throws", "/rejects"]) {
      const answer = await get(p);
      assert.equal(statusOf(answer), "HTTP/1.1 500 Internal Server Error", p);
      assert.ok(answer.includes("\r\nthe view could not answer that; try again\r\n"), answer);
    }
    // its head gone out, the connection is cut: the answer never ends as a whole one does
    const half = await get("/half");
    assert.equal(statusOf(half), "HTTP/1.1 200 OK");
    assert.ok(!half.endsWith("\r\n0\r\n\r\n"), half);
    // a connection the server could not take (EMFILE at its accept) is emitted on it; an emit with no listener throws
    assert.doesNotThrow(() => server.emit("error", Object.assign(new Error("accept EMFILE"), { code: "EMFILE" })));
    assert.ok((await get("/")).endsWith("\r\n\r\nanswered"));
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});

// browserHandPort fixes the port: before, an ended view kept it for its minute, so a hand within it met EADDRINUSE.
test("an ended view's port is the next hand's at once, and its old link still reads that it ended, never a wrong key, for its minute", async () => {
  let t = 1_000_000;
  const now = () => t;
  const first = await startHand(fakeTab(), { now });
  const { port } = first;
  const k1 = keyOf(first);
  first.end("the room took it back");
  const told = (r) => [r.status, r.text];
  assert.deepEqual(told(await ask(first, "GET", "/hand/frame", { key: k1 })), [410, "this view has ended: the room took it back"]);
  const tab = fakeTab();
  const ends = [];
  const second = await startHand(tab, { port, now, onEnd: (why) => ends.push(why) });
  let third;
  try {
    assert.equal(second.port, port);
    const k2 = keyOf(second);
    assert.notEqual(k2, k1);
    // the first key is told its view ended, as many times as it asks, and counts as no wrong key
    for (let i = 0; i < MOST_BAD_KEYS; i++) assert.deepEqual(told(await ask(second, "GET", "/hand/frame", { key: k1 })), [410, "this view has ended: the room took it back"]);
    assert.deepEqual(told(await ask(second, "POST", "/hand/input", { key: k1, body: { key: "Enter" } })), [410, "this view has ended: the room took it back"]);
    assert.equal(second.ended(), "");
    assert.equal((await ask(second, "GET", "/hand/frame", { key: k2 })).status, 200);
    assert.equal((await ask(second, "POST", "/hand/input", { key: k2, body: { key: "Enter" } })).status, 204);
    assert.equal((await ask(second, "GET", "/hand/frame", { key: "x".repeat(43) })).status, 403);
    assert.deepEqual(tab.did.filter((d) => d[0] !== "screenshot"), [["press", "Enter"]]);
    // a third hand on that port after the second's Done answers both keys that ended there, each with its own why
    assert.equal((await ask(second, "POST", "/hand/done", { key: k2, body: {} })).status, 204);
    assert.deepEqual(ends, ["the person pressed Done"]);
    third = await startHand(fakeTab(), { port, now });
    assert.equal(third.port, port);
    assert.deepEqual(told(await ask(third, "GET", "/hand/frame", { key: k1 })), [410, "this view has ended: the room took it back"]);
    assert.deepEqual(told(await ask(third, "GET", "/hand/frame", { key: k2 })), [410, "this view has ended: the person pressed Done"]);
    assert.equal((await ask(third, "GET", "/hand/frame", { key: keyOf(third) })).status, 200);
    // past its minute a key that ended is a wrong one, as on any other view
    t += 60001;
    assert.equal((await ask(third, "GET", "/hand/frame", { key: k1 })).status, 403);
    assert.equal(third.ended(), "");
  } finally {
    await third?.close();
    await second.close();
    await first.close();
  }
});

// `n` ports in a row held by plain servers the test opens (another room's views or another program, from here), the
// port after them free when it returns.
async function heldRun(n) {
  const on = (p) => new Promise((resolve) => {
    const s = net.createServer();
    s.once("error", () => resolve(null));
    s.listen(p, "127.0.0.1", () => resolve(s));
  });
  const off = (s) => new Promise((r) => s.close(() => r()));
  for (;;) {
    const any = await on(0);
    const first = any.address().port;
    await off(any);
    if (first + n > 65535) continue;
    const held = [];
    for (let p = first; p <= first + n; p++) {
      const s = await on(p);
      if (!s) break;
      held.push(s);
    }
    if (held.length === n + 1) {
      await off(held.pop());
      return { first, held };
    }
    for (const s of held) await off(s);
  }
}

test("this process's own ended view on the range's second port, the first held by another: the next hand takes the second over, and the old key reads ended", async () => {
  const { first, held } = await heldRun(1);
  const tab = fakeTab();
  const one = await startHand(tab, { port: first, last: first + 1 });
  let two;
  try {
    assert.equal(one.port, first + 1);
    const k1 = keyOf(one);
    one.end("the person pressed Done");
    two = await startHand(tab, { port: first, last: first + 1 });
    assert.equal(two.port, first + 1);
    const r = await ask(two, "GET", "/hand/frame", { key: k1 });
    assert.deepEqual([r.status, r.text], [410, "this view has ended: the person pressed Done"]);
    assert.equal((await ask(two, "GET", "/hand/frame", { key: keyOf(two) })).status, 200);
  } finally {
    await two?.close();
    await one.close();
    for (const s of held) await new Promise((r) => s.close(r));
  }
});

// A set port is a range: a port in use is skipped, but any other listen error ends the start at once. 198.51.100.4 is a
// documentation address no machine has, so its listen fails with EADDRNOTAVAIL at the range's first port.
test("a listen error other than a port in use ends the start at once, at the range's first port, no other port tried", async () => {
  await assert.rejects(startHand(fakeTab(), { host: "198.51.100.4", port: 41000, last: 41003 }), (err) => {
    assert.deepEqual([err.code, err.port], ["EADDRNOTAVAIL", 41000]);
    return true;
  });
});

// Port 1023 is under the start of the ports a user may listen on (1024 on the box), so a listen there fails with
// EACCES: a refusal, never a port in use. Where this user may listen on 1023, the case has nothing to show and skips
// itself.
test("a listen error of EACCES ends the start at once at the range's first port, never taken as a port in use", async (t) => {
  const low = await new Promise((resolve) => {
    const s = net.createServer();
    s.once("error", (e) => resolve(e.code));
    s.listen(1023, "127.0.0.1", () => s.close(() => resolve("free")));
  });
  if (low !== "EACCES") return t.skip(`a listen on port 1023 here: ${low}`);
  await assert.rejects(startHand(fakeTab(), { port: 1023, last: 1030 }), (err) => {
    assert.deepEqual([err.code, err.port], ["EACCES", 1023]);
    return true;
  });
});

test("a range of one port in use is refused naming that one port", async () => {
  const { first, held } = await heldRun(1);
  try {
    await assert.rejects(startHand(fakeTab(), { port: first }), { message: `every port it may use (${first}) is in use, by another room's view or another program: try again in a few minutes` });
  } finally {
    for (const s of held) await new Promise((r) => s.close(r));
  }
});

// Before, a try that failed left its listening callback on the server, so a walk past ten ports in use printed Node's
// MaxListenersExceededWarning on the plug-in's stderr.
test("a range of twelve, the first eleven in use: the view lands on the twelfth, and no listener of a failed try is left behind to warn", async () => {
  const { first, held } = await heldRun(11);
  const warned = [];
  const heard = (w) => warned.push(`${w.name}: ${w.message}`);
  process.on("warning", heard);
  let hand;
  try {
    hand = await startHand(fakeTab(), { port: first, last: first + 11 });
    assert.equal(hand.port, first + 11);
    assert.equal((await ask(hand, "GET", "/hand/frame", { key: keyOf(hand) })).status, 200);
    await new Promise((r) => setTimeout(r, 50));
    assert.deepEqual(warned.filter((w) => w.includes("MaxListeners")), []);
  } finally {
    process.off("warning", heard);
    await hand?.close();
    for (const s of held) await new Promise((r) => s.close(r));
  }
});

// Before, a keyed body past 4 KB had its request destroyed, which fires neither end nor error: its read never settled.
test("a keyed body over 4 KB is answered 413 and its connection closed; the view then takes the next input as before", async () => {
  const tab = fakeTab();
  const hand = await startHand(tab, {});
  try {
    const key = keyOf(hand);
    const big = JSON.stringify({ text: "x".repeat(5120) });
    const t0 = Date.now();
    const answer = await raw(hand.port, `POST /hand/input HTTP/1.1\r\nHost: 127.0.0.1:${hand.port}\r\nx-yerk-hand: ${key}\r\nContent-Type: application/json\r\nContent-Length: ${Buffer.byteLength(big)}\r\n\r\n${big}`);
    assert.equal(statusOf(answer), `HTTP/1.1 413 ${http.STATUS_CODES[413]}`);
    assert.ok(answer.includes("\r\nan input is 4 KB at most\r\n"), answer);
    assert.match(answer, /\r\nconnection: close\r\n/i);
    assert.ok(Date.now() - t0 < 2000, `its connection stayed open ${Date.now() - t0} ms`);
    assert.equal((await ask(hand, "POST", "/hand/input", { key, body: { key: "Enter" } })).status, 204);
    assert.deepEqual(tab.did, [["press", "Enter"]]);
    assert.equal(hand.ended(), "");
  } finally {
    await hand.close();
  }
});

test("a keyed body of exactly 4 KB is read and judged; one byte more is answered 413", async () => {
  const tab = fakeTab();
  const hand = await startHand(tab, {});
  try {
    const key = keyOf(hand);
    const sized = (n) => JSON.stringify({ text: "y".repeat(n - Buffer.byteLength(JSON.stringify({ text: "" }))) });
    const post = (body) => raw(hand.port, `POST /hand/input HTTP/1.1\r\nHost: 127.0.0.1:${hand.port}\r\nx-yerk-hand: ${key}\r\nContent-Type: application/json\r\nConnection: close\r\nContent-Length: ${Buffer.byteLength(body)}\r\n\r\n${body}`);
    assert.deepEqual([sized(4096), sized(4097)].map((b) => Buffer.byteLength(b)), [4096, 4097]);
    const at = await post(sized(4096));
    assert.equal(statusOf(at), `HTTP/1.1 400 ${http.STATUS_CODES[400]}`, at);
    assert.ok(at.includes("\r\ntext is 1 to 500 characters"), at);
    const past = await post(sized(4097));
    assert.equal(statusOf(past), `HTTP/1.1 413 ${http.STATUS_CODES[413]}`, past);
    assert.deepEqual(tab.did, []);
    assert.equal(hand.ended(), "");
  } finally {
    await hand.close();
  }
});
