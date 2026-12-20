// The wall of the room's own browser (web_browser, browser.mjs): an HTTP proxy in this process, on 127.0.0.1 at a port the
// system picks, started with the browser and closed with it. Every connection the browser makes goes through it: a page,
// a redirect's next hop, a frame, a page's own fetch or later navigation, a picture, an https tunnel (CONNECT). For each it
// resolves the host once (an IP literal is itself), refuses a host that is private by name or that resolves to any private
// address (this machine, its network; isPrivateHost, the rule openable uses) or does not resolve, and connects to the very
// address it judged, never a second lookup, so a name cannot turn private between the judging and the connecting. A refusal
// is a 403 with one plain line naming the wall. It asks no credential: Chromium under CloakBrowser never sends one to a
// proxy (measured), and the wall reaches public addresses only, which any process on this machine reaches anyway.
import dns from "node:dns/promises";
import http from "node:http";
import net from "node:net";
import { isPrivateHost } from "./fetch/util.js";

export const REFUSAL = "refused by the room's browser wall: a private address (this machine, its network) never opens here";
// A host on the install's own-browser list (ownBrowserHosts, fetch/util.js ownBrowserHost), refused by name before any lookup.
export const OWN_REFUSAL = "refused by the room's browser wall: this site is on the install's own-browser list (ownBrowserHosts), read only in the owner's own browser";

// The default judge: a host may be reached when it is public by name and every address it resolves to is public; it is
// reached at the first IPv4 one of those addresses, else the first (a machine without IPv6 still reaches a host that has
// both). An IP literal is judged as itself.
export async function judgeHost(host, lookup = (h) => dns.lookup(h, { all: true })) {
  const h = String(host ?? "").replace(/^\[|\]$/g, "");
  if (!h || isPrivateHost(h)) return { ok: false };
  if (net.isIP(h)) return { ok: true, address: h };
  let all;
  try {
    all = await lookup(h);
  } catch {
    return { ok: false };
  }
  if (!Array.isArray(all) || !all.length || all.some((a) => isPrivateHost(a?.address))) return { ok: false };
  return { ok: true, address: (all.find((a) => a.family === 4) ?? all[0]).address };
}

const HOP = new Set(["proxy-authorization", "proxy-connection", "proxy-authenticate"]);

// Starts the wall. `judge(host, port)` answers { ok, address }; the tests pass one that calls a loopback test server public
// by its port. `own(host)` is true for a host on the install's own-browser list: refused with its own line, before the
// judge, so no lookup and no connection is made for it. Answers { port, server, close }.
export async function startWall({ judge = (host) => judgeHost(host), own = () => false } = {}) {
  const sockets = new Set();
  const listed = (host) => {
    try {
      return own(host) === true;
    } catch {
      return true; // a list that cannot be read refuses
    }
  };
  const refuse = (res, line = REFUSAL) => {
    res.writeHead(403, { "content-type": "text/plain; charset=utf-8", "x-yerk-wall": "refused", connection: "close" });
    res.end(line + "\n");
  };
  const server = http.createServer(async (req, res) => {
    let u;
    try {
      u = new URL(req.url);
    } catch {
      res.writeHead(400, { "content-type": "text/plain; charset=utf-8", connection: "close" });
      return res.end("this is the room's browser wall: it takes a proxy request only\n");
    }
    if (u.protocol !== "http:") return refuse(res);
    const port = Number(u.port || 80);
    const host = u.hostname.replace(/^\[|\]$/g, "");
    if (listed(host)) return refuse(res, OWN_REFUSAL);
    const j = await Promise.resolve(judge(host, port)).catch(() => ({ ok: false }));
    if (!j?.ok || !j.address) return refuse(res);
    const headers = Object.fromEntries(Object.entries(req.headers).filter(([k]) => !HOP.has(k)));
    const up = http.request({ host: j.address, port, method: req.method, path: u.pathname + u.search, headers, setHost: false }, (r) => {
      res.writeHead(r.statusCode ?? 502, r.headers);
      r.pipe(res);
    });
    up.on("error", () => {
      if (!res.headersSent) {
        res.writeHead(502, { "content-type": "text/plain; charset=utf-8" });
        res.end("the room's browser wall could not reach that address\n");
      } else res.destroy();
    });
    req.pipe(up);
  });
  server.on("connect", async (req, sock, head) => {
    sock.on("error", () => {});
    const m = /^\[?([^\]]+?)\]?:(\d{1,5})$/.exec(req.url || "");
    const host = m ? m[1] : "";
    const port = m ? Number(m[2]) : 0;
    if (m && listed(host)) return sock.end(`HTTP/1.1 403 Forbidden\r\nContent-Type: text/plain\r\nX-Yerk-Wall: refused\r\nConnection: close\r\n\r\n${OWN_REFUSAL}\n`);
    const j = m ? await Promise.resolve(judge(host, port)).catch(() => ({ ok: false })) : { ok: false };
    if (!j?.ok || !j.address) return sock.end(`HTTP/1.1 403 Forbidden\r\nContent-Type: text/plain\r\nX-Yerk-Wall: refused\r\nConnection: close\r\n\r\n${REFUSAL}\n`);
    const up = net.connect(port, j.address, () => {
      sock.write("HTTP/1.1 200 Connection Established\r\n\r\n");
      if (head?.length) up.write(head);
      up.pipe(sock);
      sock.pipe(up);
    });
    up.on("error", () => sock.destroy());
    sock.on("close", () => up.destroy());
  });
  server.on("upgrade", (req, sock) => sock.destroy());
  server.on("connection", (s) => {
    sockets.add(s);
    s.on("close", () => sockets.delete(s));
  });
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });
  const { port } = server.address();
  let closing = null;
  return {
    port,
    server: `http://127.0.0.1:${port}`,
    close() {
      closing ??= new Promise((resolve) => {
        server.close(() => resolve());
        for (const s of sockets) s.destroy();
      });
      return closing;
    },
  };
}
