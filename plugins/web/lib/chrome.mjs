// web_browser on a real Chrome (browserEngine "chrome" in web.json's fetch section): the room's own browser is the owner's
// own Google Chrome on the computer the box runs on (the PC, the box in WSL beside it), started with a profile of the
// room's own, one folder a room under browserChromeProfiles, and driven over its debug port by playwright-core's
// connectOverCDP, so a site sees the browser a person uses, its window, its fonts and its fingerprint, never a headless
// one, and nothing is paid for. It is never the owner's own profile and never another room's: each room's folder is
// named by the room, and the connection goes to the address its own profile's DevToolsActivePort names, the port and the
// browser's own id, which no other Chrome answers. Every connection it makes goes through the room's wall, as the
// headless one's do (--proxy-server with loopback named); a Chrome of the room's own still running from an earlier
// process (its wall gone with it) is closed first, so each start is on this process's wall. Its port is the first of the
// range browserChromePort and browserChromePortCount name that no Chrome answers, the room's own last one first. The box
// reaches it at browserChromeHost (WSL's mirrored networking shares the PC's loopback), or, with browserChromeBridge
// naming the PC's PowerShell, through a bridge over WSL's interop to the PC's loopback (reachOf), which NAT needs.
import { spawn } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import path from "node:path";

// A room's name as a folder of its own: never ".", "..", a slash or a drive's colon.
const ROOM_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;
// The flags a room's Chrome starts with. Never --enable-automation or --headless: they are what a site reads as a robot.
export const CHROME_FLAGS = [
  "--no-first-run",
  "--no-default-browser-check",
  "--disable-session-crashed-bubble",
  "--hide-crash-restore-bubble",
  "--disable-background-timer-throttling",
  "--disable-backgrounding-occluded-windows",
  "--disable-renderer-backgrounding",
  "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
];

// A folder of the PC's drive as the box sees it (/mnt/c/...) in Windows' own words (C:\...), as Chrome takes it.
export function winPath(p) {
  const m = /^\/mnt\/([a-z])(\/.*)?$/i.exec(String(p));
  if (!m) throw new Error("browserChromeProfiles is a folder on the PC's drive as the box sees it, under /mnt/<drive>/");
  return `${m[1].toUpperCase()}:${(m[2] || "/").replaceAll("/", "\\")}`;
}

// The room's own profile on the PC: one folder a room under browserChromeProfiles, as the box reads it and as Chrome does.
export function chromeProfile(settings, room, toWin = winPath) {
  const root = String(settings?.browserChromeProfiles || "");
  if (!root) throw new Error("web.json's browserChromeProfiles names no folder on the PC for the rooms' Chrome profiles");
  if (!ROOM_NAME.test(String(room || ""))) throw new Error("this room has no name a profile folder of its own can take");
  const box = path.join(root, String(room));
  return { box, win: toWin(box) };
}

export function chromeArgs(profileWin, port, wall) {
  if (!wall?.server) throw new Error("the room's browser never starts without its wall");
  return [`--user-data-dir=${profileWin}`, `--remote-debugging-port=${port}`, `--proxy-server=${wall.server}`, "--proxy-bypass-list=<-loopback>", ...CHROME_FLAGS, "about:blank"];
}

// What the room's profile says its Chrome listens on: Chrome writes the port and its browser's own path there at its start.
export function activePort(box) {
  try {
    const [port, at] = fs.readFileSync(path.join(box, "DevToolsActivePort"), "utf8").split(/\r?\n/);
    const n = Number(port);
    return Number.isInteger(n) && n > 0 && n < 65536 && /^\/devtools\/browser\/[\w-]+$/.test(at || "") ? { port: n, at } : null;
  } catch {
    return null;
  }
}

// The browser's own path on a port, or "" when nothing answers there as a Chrome.
async function answering(reach, port, fetchImpl) {
  try {
    const r = await fetchImpl(`http://${await reach.at(port)}/json/version`, { signal: AbortSignal.timeout(5000) });
    const ws = String((await r.json())?.webSocketDebuggerUrl || "");
    return /\/devtools\/browser\/[\w-]+$/.exec(ws)?.[0] || "?";
  } catch {
    return "";
  }
}

// The bridge (browserChromeBridge, the PC's powershell.exe as the box runs it): Chrome takes its debug port on the PC's
// loopback alone, which the box under WSL's NAT networking cannot reach, so each connection to it rides a PowerShell
// started on the PC over WSL's interop, its stdin and stdout piped to 127.0.0.1:PORT there. No relay, no firewall rule
// and no port on any network: the way in is a listener on this machine's loopback, one a port, closed with the browser.
export const BRIDGE_PS = (port) =>
  `$c=New-Object Net.Sockets.TcpClient('127.0.0.1',${Number(port)});$c.NoDelay=$true;$n=$c.GetStream();` +
  "$o=[Console]::OpenStandardOutput();$i=[Console]::OpenStandardInput();$t=$n.CopyToAsync($o);" +
  "try{$i.CopyTo($n)}finally{$c.Client.Shutdown(1);[void]$t.Wait(5000);$c.Close()}";
export const bridgeCommand = (ps, port) => [ps, ["-NoLogo", "-NoProfile", "-NonInteractive", "-Command", BRIDGE_PS(port)]];

export function reachOf(settings, deps = {}) {
  const host = String(settings?.browserChromeHost || "127.0.0.1");
  const ps = String(settings?.browserChromeBridge || "");
  if (!ps && !deps.bridge) return { at: async (port) => `${host}:${port}`, keep() {}, close() {} };
  const open = new Map();
  const command = deps.bridge || ((port) => bridgeCommand(ps, port));
  const start = (port) =>
    new Promise((resolve, reject) => {
      const kids = new Set();
      const server = net.createServer((sock) => {
        const [cmd, args] = command(port);
        const kid = (deps.bridgeSpawn || spawn)(cmd, args, { stdio: ["pipe", "pipe", "ignore"], windowsHide: true });
        kids.add(kid);
        const end = () => {
          kids.delete(kid);
          sock.destroy();
          kid.kill?.();
        };
        sock.on("error", end).on("close", end);
        kid.on?.("error", end);
        kid.on?.("exit", end);
        kid.stdin?.on?.("error", () => {});
        sock.pipe(kid.stdin);
        kid.stdout.pipe(sock);
      });
      server.once("error", reject);
      server.listen(0, "127.0.0.1", () => resolve({ server, kids, local: server.address().port }));
    });
  const shut = (b) => {
    b.server.close();
    for (const k of b.kids) k.kill?.();
  };
  return {
    async at(port) {
      if (!open.has(port)) open.set(port, start(port));
      return `127.0.0.1:${(await open.get(port)).local}`;
    },
    // Only the chosen port's way in stays open; the others the start looked at are closed.
    async keep(port) {
      for (const [p, b] of open) {
        if (p === port) continue;
        open.delete(p);
        shut(await b);
      }
    },
    async close() {
      for (const [p, b] of open) {
        open.delete(p);
        shut(await b);
      }
    },
  };
}

export function portRange(settings) {
  const first = Number(settings?.browserChromePort) || 9300;
  const count = Number(settings?.browserChromePortCount) || 16;
  return Array.from({ length: Math.max(0, Math.min(count, 65536 - first)) }, (_, i) => first + i);
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// The process that started the room's Chrome, beside its profile.
const HOLDER = "yerk-holder";
function holderOf(box) {
  try {
    const n = Number(fs.readFileSync(path.join(box, HOLDER), "utf8").trim());
    return Number.isInteger(n) && n > 0 ? n : 0;
  } catch {
    return 0;
  }
}
function alive(pid) {
  try {
    process.kill(pid, 0);
    return true;
  } catch (err) {
    return err?.code === "EPERM";
  }
}

// The room's Chrome, started on its own profile behind `wall`, as the browser context the room's browser drives. `deps`:
// spawn, fetch, connect (playwright-core's chromium.connectOverCDP), sleep, toWin, alive, bridge and bridgeSpawn, each
// replaced in the tests.
export async function launchChrome(settings, wall, { room, deps = {} } = {}) {
  const chrome = String(settings?.browserChromePath || "");
  if (!chrome) throw new Error("web.json's browserChromePath names no Chrome on the PC");
  const profile = chromeProfile(settings, room, deps.toWin);
  fs.mkdirSync(profile.box, { recursive: true, mode: 0o700 });
  const reach = reachOf(settings, deps);
  try {
    return await started(settings, wall, profile, reach, chrome, deps);
  } catch (err) {
    await reach.close();
    throw err;
  }
}

async function started(settings, wall, profile, reach, chrome, deps) {
  const get = deps.fetch || fetch;
  const wait = deps.sleep || sleep;
  const range = portRange(settings);
  const own = activePort(profile.box);
  // The room's own Chrome from an earlier process: its proxy is a wall that is gone, so it is closed before this start;
  // one a live process of this room holds (the room's own beside its worker's) is that process's, and this start refuses.
  if (own && (await answering(reach, own.port, get)) === own.at) {
    const holder = holderOf(profile.box);
    if (holder && holder !== process.pid && (deps.alive || alive)(holder)) throw new Error("another process of this room holds its Chrome");
    const old = await (deps.connect || (await connector(settings)))(`ws://${await reach.at(own.port)}${own.at}`);
    const cdp = await old.newBrowserCDPSession();
    await cdp.send("Browser.close").catch(() => {});
    for (let i = 0; i < 20 && (await answering(reach, own.port, get)); i++) await wait(500);
  }
  let port = 0;
  for (const p of own && range.includes(own.port) ? [own.port, ...range.filter((q) => q !== own.port)] : range) {
    if (!(await answering(reach, p, get))) {
      port = p;
      break;
    }
  }
  if (!port) throw new Error(`a Chrome answers on every port of browserChromePort's range (${range[0]} to ${range.at(-1)}), so no room's Chrome can start`);
  await reach.keep(port);
  fs.rmSync(path.join(profile.box, "DevToolsActivePort"), { force: true });
  const child = (deps.spawn || spawn)(chrome, chromeArgs(profile.win, port, wall), { detached: true, stdio: "ignore" });
  child?.on?.("error", () => {});
  child?.unref?.();
  const ms = Number(settings?.browserChromeStartMs) || 20000;
  let now = null;
  for (let t = 0; t <= ms && !now; t += 250) {
    const seen = activePort(profile.box);
    if (seen?.port === port) now = seen;
    else await wait(250);
  }
  if (!now) throw new Error(`the room's Chrome did not open its debug port in ${Math.round(ms / 1000)} s`);
  const browser = await (deps.connect || (await connector(settings)))(`ws://${await reach.at(port)}${now.at}`);
  const ctx = browser.contexts()[0];
  if (!ctx) throw new Error("the room's Chrome gave no browser window to drive");
  const cdp = await browser.newBrowserCDPSession();
  // Nothing is saved on the PC's own disk by a page: a file the room keeps comes through the room's tools.
  await cdp.send("Browser.setDownloadBehavior", { behavior: "deny" });
  fs.writeFileSync(path.join(profile.box, HOLDER), `${process.pid}\n`);
  // The room's browser closing quits this Chrome, its profile kept on the PC for the next start, and closes its way in.
  ctx.close = async () => {
    await cdp.send("Browser.close").catch(() => {});
    await browser.close().catch(() => {});
    await reach.close();
  };
  return ctx;
}

async function connector(settings) {
  const pw = await import(settings?.playwrightCorePath || "playwright-core");
  return (url) => pw.chromium.connectOverCDP(url, { timeout: 15000 });
}

// Whether a room's Chrome can start here: the Chrome named and its folder named.
export const chromePresent = (settings) => Boolean(settings?.browserChromeProfiles) && Boolean(settings?.browserChromePath) && fs.existsSync(settings.browserChromePath);
