// web_browser's hand (need 169): one tab of the room's own browser put on the person's own screen, a live view served by
// this process, so the person passes a robot check in front of a form the room filled and presses its send themselves. The
// browser never solves a check or passes itself off as a person: the view only shows the tab as it is drawn now and passes
// the person's own taps, typing and scrolling to it, through the browser's own input. One hand at a time, for one tab,
// browserHandMinutes at most (15 unless set); it ends on the room's take, the person's Done, the tab's or the browser's
// close, or its time, and a view still open then says it ended.
// Its address is one: browserHandListen when set (a tailnet or LAN address; 127.0.0.1 keeps it on this machine alone),
// else the box's own tailnet address as `tailscale ip -4` prints it, else loopback; never a wildcard, a public address or
// a host name, as yerkd's live page is kept. With browserHandPublic (need 191) the link is on the owner's own front
// instead, an https address of a host alone that a tunnel or a reverse proxy of the owner's forwards to the view, path
// /PORT/ to each port of browserHandPort's range (so it needs browserHandPort): a person on any network opens it, and the
// view, still on its one address, answers under /PORT/ and takes the front's host in Host too. Its key, 32 random bytes,
// rides in the link's fragment, which a browser never sends and a link preview never reads; the view keeps it in its
// tab's session storage, takes it out of the address bar and sends it in the x-yerk-hand header on each call. A request
// whose Host is not the address it came to (a name made to point at it) is refused, and so is every call once 50 came
// with a wrong key. The view reaches that one tab alone: a tap at a point inside its last frame, text typed into what
// has focus, a few named keys and a scroll; never an address, a script or another tab, and the wall stays on every
// connection the tab makes.
// The process serves the room's every web tool, so nothing a caller sends, with a key or none, ends it: a request the
// view cannot read is refused alone, a body past 4 KB is answered 413 and its connection closed, and a fault met
// answering one ends that one request (viewServer). An ended view answers "ended" for a minute. With browserHandPort set
// the view takes the first port of its range it can have (browserHandPortCount ports from it, which the install's rooms
// share, each room's web tools a process of their own): a port this process's own ended view is on is taken at once and
// its old keys told "ended" by the new view; a port another room's view or another program holds is skipped.
import { execFile } from "node:child_process";
import { randomBytes, randomUUID, timingSafeEqual } from "node:crypto";
import http from "node:http";
import net from "node:net";

export const KEYS = ["Enter", "Tab", "Backspace", "Delete", "Escape", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"];
export const MOST_TEXT = 500;
export const MOST_BAD_KEYS = 50;
const BODY_CAP = 4096;
const FRAME_MS = 10000;
const GONE_MS = 60000; // an ended view keeps answering "ended" this long, so the person reads why rather than a dead link
// This process's ended views still answering "ended", by the address and port they are on: { close, past }, `past` each
// key that ended there with its why and until when it is answered. A hand whose range reaches one of those ports closes
// that server and answers those keys "ended" itself, each until its own time, so a port is this room's next hand's the
// moment its view ends, and a key that ended there never counts as a wrong one. Another process's views are not here:
// their ports are in use, and skipped.
const lingering = new Map();

const quad = (ip) => ip.split(".").map(Number);
export const tailnet = (ip) => net.isIPv4(ip) && quad(ip)[0] === 100 && quad(ip)[1] >= 64 && quad(ip)[1] <= 127;
export const lan = (ip) => {
  if (!net.isIPv4(ip)) return false;
  const [a, b] = quad(ip);
  return a === 10 || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168);
};

// The box's own tailnet address as `tailscale ip -4` prints it, "" when it is on none (no tailscale, or it is down).
export function tailnetAddress() {
  return new Promise((resolve) => {
    execFile("tailscale", ["ip", "-4"], { timeout: 5000 }, (err, out) => resolve(err ? "" : (String(out).split(/\s+/).find(tailnet) ?? "")));
  });
}

// The one address the view is served on: { host, why }, host "" for loopback, `why` a setting that was not taken.
export async function handHost(listen, ask = tailnetAddress) {
  const want = String(listen ?? "").trim();
  if (want === "127.0.0.1") return { host: "" };
  if (want) return tailnet(want) || lan(want) ? { host: want } : { host: "", why: `browserHandListen ${want} is no tailnet or LAN address, so the view is on this machine alone` };
  const ip = await ask().catch(() => "");
  return { host: tailnet(ip) ? ip : "" };
}

// The owner's front the link is on, web.json's browserHandPublic: { origin, why }, origin "" when none is set or it is
// not taken, `why` a setting that was not taken. It is an https address of a host alone (no path, query, fragment or
// login), and it needs `port`, browserHandPort: the front forwards /PORT/ to each port of that fixed range.
export function handPublic(front, port) {
  const want = String(front ?? "").trim();
  if (!want) return { origin: "" };
  let u = null;
  try {
    u = new URL(want);
  } catch {}
  const bare = u?.protocol === "https:" && u.hostname && !u.username && !u.password && u.pathname === "/" && !/[?#]/.test(want);
  if (!bare) return { origin: "", why: `browserHandPublic ${want} is no https address of a host alone, so the link is the view's own address` };
  if (!port) return { origin: "", why: "browserHandPublic needs browserHandPort, the range its front forwards, so the link is the view's own address" };
  return { origin: u.origin };
}

// Where the room's answer says a hand's link opens: anywhere through the owner's front, else where the view's own
// address reaches. `why` is a browserHandListen not taken, `off` a browserHandPublic not taken.
export function handWhere(hand, why = "", off = "") {
  if (hand.front) return "on any phone or computer, on any network (through the front web.json's browserHandPublic names)";
  if (hand.host === "127.0.0.1") return `on this machine alone (${[why || "it has no tailnet address: tailscale is not up, or web.json's browserHandListen keeps it there", off].filter(Boolean).join("; ")})`;
  return `on a phone or computer on this machine's ${tailnet(hand.host) ? "tailnet" : "network"}${off ? ` (${off})` : ""}`;
}

// The view: no key, room or page in it; the key comes from the link's fragment.
const VIEW = (nonce) => `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>The form, live</title>
<style nonce="${nonce}">body{margin:0;font:15px system-ui,sans-serif;background:#16181c;color:#eee}#bar{position:sticky;top:0;padding:8px;display:flex;gap:6px;flex-wrap:wrap;align-items:center;background:#16181c}#s{flex-basis:100%}#t{flex:1;min-width:8em;font:inherit}button{font:inherit}#v{display:block;max-width:100%;touch-action:manipulation;cursor:pointer}</style>
<div id="bar"><span id="s">connecting</span><input id="t" placeholder="type here, then Send" autocomplete="off"><button id="go">Send</button><button data-k="Enter">Enter</button><button data-k="Tab">Tab</button><button data-k="Backspace">Delete</button><button id="up">Up</button><button id="dn">Down</button><button id="done">Done</button></div>
<img id="v" alt="the room's browser tab">
<script nonce="${nonce}">
const got = new URLSearchParams(location.hash.slice(1)).get("key");
if (got) { sessionStorage.setItem("yerk-hand", got); history.replaceState(null, "", location.pathname); }
const key = sessionStorage.getItem("yerk-hand") || "";
const s = document.getElementById("s"), v = document.getElementById("v"), t = document.getElementById("t");
let size = [0, 0], live = Boolean(key);
if (!key) s.textContent = "this link has no key: open the whole link the room gave";
const call = (p, body) => fetch(p, { method: body ? "POST" : "GET", cache: "no-store", headers: body ? { "x-yerk-hand": key, "content-type": "application/json" } : { "x-yerk-hand": key }, body: body ? JSON.stringify(body) : undefined });
const end = (why) => { live = false; s.textContent = why; };
async function frame() {
  if (!live) return;
  try {
    const r = await call("hand/frame");
    if (r.status === 410 || r.status === 403) return end(await r.text());
    if (r.ok) {
      size = [Number(r.headers.get("x-yerk-width")), Number(r.headers.get("x-yerk-height"))];
      const u = URL.createObjectURL(await r.blob());
      v.onload = () => URL.revokeObjectURL(u);
      v.src = u;
      s.textContent = "live: tap the page as you would your own; press Done when it is sent";
    }
  } catch { s.textContent = "reconnecting"; }
  setTimeout(frame, 700);
}
const send = async (b) => { if (!live) return; try { const r = await call("hand/input", b); if (!r.ok) s.textContent = await r.text(); } catch { s.textContent = "reconnecting"; } };
v.addEventListener("click", (e) => { const r = v.getBoundingClientRect(); if (r.width && size[0]) send({ tap: [Math.round((e.clientX - r.left) * size[0] / r.width), Math.round((e.clientY - r.top) * size[1] / r.height)] }); });
document.getElementById("go").onclick = () => { if (t.value) { send({ text: t.value }); t.value = ""; } };
t.addEventListener("keydown", (e) => { if (e.key === "Enter") document.getElementById("go").click(); });
for (const b of document.querySelectorAll("[data-k]")) b.onclick = () => send({ key: b.dataset.k });
document.getElementById("up").onclick = () => send({ scroll: -400 });
document.getElementById("dn").onclick = () => send({ scroll: 400 });
document.getElementById("done").onclick = async () => { if (!live) return; try { await call("hand/done", {}); } catch {} end("handed back: the room reads the page next"); };
frame();
</script></html>`;

const HEADERS = { "cache-control": "no-store", "referrer-policy": "no-referrer", "x-frame-options": "DENY", "x-content-type-options": "nosniff" };

function reply(res, status, body = "", type = "text/plain; charset=utf-8", extra = {}) {
  res.writeHead(status, { ...HEADERS, "content-type": type, ...extra });
  res.end(body);
}

// The view's server: `serve(req, res)` answers each request. Whatever it throws or rejects with ends that request alone
// (a 500, or its connection cut once its head went out), and an error the server meets once listening (a connection it
// could not take) is that connection's alone; neither reaches the process. The listen's own error still reaches the
// listener startHand puts on it.
export function viewServer(serve) {
  const server = http.createServer((req, res) => {
    new Promise((resolve) => resolve(serve(req, res))).catch(() => {
      try {
        if (res.headersSent) res.destroy();
        else reply(res, 500, "the view could not answer that; try again");
      } catch {
        res.destroy();
      }
    });
  });
  server.on("error", () => {});
  return server;
}

// A keyed call's body, settled on every way its request ends: its JSON; null when it is no JSON or the request went away
// before its end; OVER once it passed BODY_CAP (the rest is let through unread, and the call answered 413).
const OVER = Symbol("over the cap");
function bodyOf(req) {
  return new Promise((resolve) => {
    const parts = [];
    let n = 0;
    req.on("data", (b) => {
      if (n > BODY_CAP) return;
      n += b.length;
      if (n > BODY_CAP) resolve(OVER);
      else parts.push(b);
    });
    req.on("end", () => {
      try {
        resolve(JSON.parse(Buffer.concat(parts).toString("utf8") || "{}"));
      } catch {
        resolve(null);
      }
    });
    req.on("error", () => resolve(null));
    req.on("close", () => resolve(null));
  });
}

// What one input asks of the tab, judged before it reaches it: "" when it is fine, else why not.
export function judgeInput(b, size) {
  if (!b || typeof b !== "object" || Array.isArray(b)) return "an input is one of tap, text, key or scroll";
  const kinds = ["tap", "text", "key", "scroll"].filter((k) => k in b);
  if (kinds.length !== 1 || Object.keys(b).length !== 1) return "an input is one of tap, text, key or scroll";
  if ("tap" in b) {
    const [x, y] = Array.isArray(b.tap) ? b.tap : [];
    if (!size?.[0]) return "no frame was shown yet";
    if (!Number.isFinite(x) || !Number.isFinite(y) || x < 0 || y < 0 || x > size[0] || y > size[1]) return "that tap is outside the page";
    return "";
  }
  if ("text" in b) return typeof b.text === "string" && b.text.length && b.text.length <= MOST_TEXT ? "" : `text is 1 to ${MOST_TEXT} characters`;
  if ("key" in b) return KEYS.includes(b.key) ? "" : `a key is one of ${KEYS.join(", ")}`;
  return Number.isInteger(b.scroll) && Math.abs(b.scroll) <= 2000 ? "" : "a scroll is a whole number of pixels, 2000 at most either way";
}

// One hand of `page`: the server on `host` (loopback when ""), on the first port from `port` to `last` it can have (any
// free one when `port` is 0), its link on `front` when that is set (handPublic's origin). In order: a port this
// process's own ended view is still on is taken over (that view closed, its keys answered here); one in use by anything
// else (another room's view, another program) is skipped; any other listen error ends the start at once; every port in
// use is refused in words. `onEnd(why)` runs once, when it ends.
// Returns { link, host, port, front, minutes, until, took, end(why), ended(), close() }, `took` true when it answers the
// keys of an ended view it took over.
export async function startHand(page, { host = "", port = 0, last = port, minutes = 15, front = "", onEnd = () => {}, key = randomBytes(32).toString("base64url"), now = Date.now } = {}) {
  const at = host || "127.0.0.1";
  const want = Buffer.from(key);
  const past = [];
  let ended = "";
  let bad = 0;
  let size = [0, 0];
  let framing = null;
  let timer = null;
  let gone = null;
  let bound = 0;
  const keyedWith = (req, k) => {
    const got = Buffer.from(String(req.headers["x-yerk-hand"] ?? ""));
    return got.length === k.length && timingSafeEqual(got, k);
  };
  const server = viewServer(async (req, res) => {
    // the path as it came, up to its query, never parsed: a target no URL parse takes (`//a:99999`) is a path not served;
    // through the front it comes under /PORT/, this view's own port, which is taken off (a front that took it off already
    // sends it bare)
    let pathname = String(req.url ?? "").split("?")[0];
    if (front && pathname.startsWith(`/${bound}/`)) pathname = pathname.slice(`/${bound}`.length);
    const named = [`${at}:${bound}`, ...(host ? [] : [`localhost:${bound}`]), ...(front ? [new URL(front).host] : [])];
    if (!named.includes(String(req.headers.host ?? "").toLowerCase())) return reply(res, 421, "this view answers only at the address in its link");
    if (req.method === "GET" && pathname === "/hand") {
      const nonce = randomUUID().replace(/-/g, "");
      return reply(res, 200, VIEW(nonce), "text/html; charset=utf-8", {
        "content-security-policy": `default-src 'none'; script-src 'nonce-${nonce}'; style-src 'nonce-${nonce}'; img-src blob:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`,
      });
    }
    if (!["/hand/frame", "/hand/input", "/hand/done"].includes(pathname)) return reply(res, 404, "not found");
    if (ended) return reply(res, 410, `this view has ended: ${ended}`);
    const old = past.find((p) => p.until > now() && keyedWith(req, p.want));
    if (old) return reply(res, 410, `this view has ended: ${old.why}`);
    if (!keyedWith(req, want)) {
      bad++;
      if (bad >= MOST_BAD_KEYS) end(`${MOST_BAD_KEYS} calls came with a wrong key`);
      return reply(res, 403, "this view needs the whole link the room gave, its key included");
    }
    if (pathname === "/hand/frame" && req.method === "GET") {
      try {
        framing ??= (async () => {
          const shot = await page.screenshot({ type: "jpeg", quality: 60, timeout: FRAME_MS });
          const seen = await page.evaluate(() => [window.innerWidth, window.innerHeight]);
          return { shot, seen };
        })().finally(() => (framing = null));
        const { shot, seen } = await framing;
        size = seen;
        return reply(res, 200, shot, "image/jpeg", { "x-yerk-width": String(seen[0]), "x-yerk-height": String(seen[1]) });
      } catch {
        return reply(res, 503, "the tab did not draw; trying again");
      }
    }
    if (req.method !== "POST") return reply(res, 405, "not this way");
    const b = await bodyOf(req);
    if (b === OVER) return reply(res, 413, `an input is ${BODY_CAP / 1024} KB at most`, undefined, { connection: "close" });
    if (pathname === "/hand/done") {
      end("the person pressed Done");
      return reply(res, 204);
    }
    const why = judgeInput(b, size);
    if (why) return reply(res, 400, why);
    try {
      if ("tap" in b) await page.mouse.click(b.tap[0], b.tap[1]);
      else if ("text" in b) await page.keyboard.insertText(b.text);
      else if ("key" in b) await page.keyboard.press(b.key);
      else await page.mouse.wheel(0, b.scroll);
    } catch {
      return reply(res, 503, "the tab did not take that; try again");
    }
    return reply(res, 204);
  });
  // The server closed now, its connections cut; resolves once it is.
  function shut() {
    clearTimeout(timer);
    clearTimeout(gone);
    if (lingering.get(`${at}:${bound}`)?.close === shut) lingering.delete(`${at}:${bound}`);
    return new Promise((r) => {
      server.close(() => r());
      server.closeAllConnections?.();
    });
  }
  function end(why) {
    if (ended) return;
    ended = why;
    clearTimeout(timer);
    past.push({ want, why, until: now() + GONE_MS });
    lingering.set(`${at}:${bound}`, { close: shut, past });
    gone = setTimeout(shut, GONE_MS);
    gone.unref?.();
    server.closeIdleConnections?.();
    onEnd(why);
  }
  for (let p = port; ; p++) {
    const before = p ? lingering.get(`${at}:${p}`) : undefined;
    if (before) await before.close();
    try {
      // a try that fails takes its own two listeners off, so a long walk leaves none behind on the server
      await new Promise((resolve, reject) => {
        const up = () => (server.off("error", no), resolve());
        const no = (err) => (server.off("listening", up), reject(err));
        server.once("error", no);
        server.once("listening", up);
        server.listen(p, at);
      });
      past.push(...(before?.past ?? []).filter((x) => x.until > now()));
      break;
    } catch (err) {
      if (err?.code !== "EADDRINUSE" || !p) throw err;
      if (p >= last) throw new Error(`every port it may use (${port === last ? port : `${port} to ${last}`}) is in use, by another room's view or another program: try again in a few minutes`);
    }
  }
  server.unref?.();
  bound = server.address().port;
  const hand = {
    host: at,
    port: bound,
    front,
    minutes,
    until: now() + minutes * 60000,
    took: past.length > 0,
    end,
    ended: () => ended,
    close: shut,
  };
  hand.link = front ? `${front}/${hand.port}/hand#key=${key}` : `http://${at}:${hand.port}/hand#key=${key}`;
  timer = setTimeout(() => end(`its ${minutes} minutes ran out`), minutes * 60000);
  timer.unref?.();
  return hand;
}
