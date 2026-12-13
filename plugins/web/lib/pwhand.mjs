// The browser_ tools' hand (need 190): a room whose browser is a Playwright MCP server (browser_navigate, browser_click,
// browser_fill_form and the rest, as Microsoft's @playwright/mcp names them) runs it behind this proxy, which passes every
// message between the room's Claude Code and that server through as it came and adds one tool, browser_hand: the server's
// current tab put on the person's own screen as the live view web_browser's hand serves (hand.mjs), so the person passes a
// robot check in front of a form the room filled there and presses its send themselves. The browser never solves a check.
// The view draws and drives the tab through the server's own browser_run_code_unsafe, with code this proxy writes from five
// fixed shapes (a frame, a tap at a point, text typed, one named key, a scroll), the person's text and the point as data in
// them, never code of the room's; that tool stays out of the room's allow. One hand a process, browserHandMinutes at most
// (web.json's fetch section, as web_browser's); it ends on take, the person's Done, its time or the server's end. While it
// is live every browser_ call of the room's but a read is refused in words, and the first answer after an end says why it
// ended. A worker never hands: it has no person to hand to.
import { handHost, startHand, tailnet } from "./hand.mjs";

export const HAND = "browser_hand";
export const DRIVE = "browser_run_code_unsafe";
export const CALL_MS = 15000;
export const HAND_TOOL = {
  name: HAND,
  description:
    "Hands this browser's current tab to the person's own screen when a robot check (a picture puzzle) stands in front of a form's send: a live view of the tab at a link you give the person in this room, which passes their own taps, typing, a few named keys and scrolling to it, so they pass the check and press the send themselves; the browser never solves a check. action hand (the default) starts it, take ends it; one tab at a time, 15 minutes at most, and it ends on the person's Done too. Until it ends this browser's other tools wait, but for its reads; after, browser_snapshot says whether the form went, never taken as sent before that. Never from a worker.",
  inputSchema: { type: "object", properties: { action: { type: "string", enum: ["hand", "take"] } }, additionalProperties: false },
};
export const TAKEN = "the room took it back";
const MARK = "YERK" + "HAND"; // the answer's mark: the code below builds it at run time, so an echo of the code never holds it

const num = (v) => {
  const n = Number(v);
  if (!Number.isFinite(n)) throw new Error("not a number");
  return String(n);
};
const shape = (body) => `async (page) => { const m = ["YERK", "HAND"].join(""); ${body} }`;
const OK = `return m + ":ok:" + m;`;
// The five shapes, each a function of page: data goes in as a number or a JSON string, which JavaScript reads as a literal.
export const CODE = {
  frame: () => shape(`const b = await page.screenshot({ type: "jpeg", quality: 60, timeout: 10000 }); const v = page.viewportSize() || await page.evaluate(() => ({ width: innerWidth, height: innerHeight })); return m + ":" + v.width + ":" + v.height + ":" + b.toString("base64") + ":" + m;`),
  tap: (x, y) => shape(`await page.mouse.click(${num(x)}, ${num(y)}); ${OK}`),
  text: (t) => shape(`await page.keyboard.insertText(${JSON.stringify(String(t))}); ${OK}`),
  key: (k) => shape(`await page.keyboard.press(${JSON.stringify(String(k))}); ${OK}`),
  scroll: (n) => shape(`await page.mouse.wheel(0, ${num(n)}); ${OK}`),
};

// The reason a text gives, 200 characters at most: its first non-blank line that is no markdown header (one or more #,
// then a space), as the server's error answers open with one over the line that says why; when every line is a header,
// the first one's own words.
const HEADER = /^#+ /;
const firstLine = (t) => {
  const lines = String(t ?? "").split("\n").map((l) => l.trimStart()).filter((l) => l.trim()); // a header's space kept to read
  return (lines.find((l) => !HEADER.test(l)) ?? lines[0]?.replace(HEADER, "") ?? "").trim().slice(0, 200);
};

// What one answer of the server's carries between the marks; a refusal, an error or an answer with no mark throws.
export function marked(result) {
  const text = (result?.content ?? []).filter((c) => c?.type === "text").map((c) => String(c.text)).join("\n");
  const m = new RegExp(`${MARK}:(.*?):${MARK}`, "s").exec(text);
  if (result?.isError || !m) throw new Error(firstLine(text) || "the browser's server gave no answer");
  return m[1];
}

// A page as hand.mjs's view asks one (screenshot, evaluate for its size, mouse and keyboard), over `run`, one call of
// browser_run_code_unsafe with the code given; the size is the frame's own, read with it.
export function mcpPage(run) {
  let size = [0, 0];
  const act = async (code) => void marked(await run(code));
  return {
    async screenshot() {
      const [w, h, b64] = marked(await run(CODE.frame())).split(":");
      size = [Number(w), Number(h)];
      return Buffer.from(String(b64 ?? ""), "base64");
    },
    async evaluate() {
      return size;
    },
    mouse: { click: (x, y) => act(CODE.tap(x, y)), wheel: (_x, y) => act(CODE.scroll(y)) },
    keyboard: { insertText: (t) => act(CODE.text(t)), press: (k) => act(CODE.key(k)) },
  };
}

const said = (text, refused = false) => ({ content: [{ type: "text", text }], ...(refused ? { isError: true } : {}) });

// The proxy: `toClient(line)` and `toServer(line)` write one message each; `client(line)` and `server(line)` take one
// line from each side. Returns { client, server, end(why) }. A line that is no JSON goes on as it came.
export function proxy({ toClient, toServer, settings = {}, worker = false, deps = {} }) {
  const lists = new Set(); // the client's tools/list calls, whose answers get browser_hand
  const mine = new Map(); // this proxy's own calls, by id: { resolve, reject, timer }
  const notes = new Map(); // a client call's id: the note put before its answer
  const asked = new Map(); // the room's calls on their way to the server, by id: the tool's name
  let pending = ""; // why the last hand ended, for the next answer
  let n = 0;
  let slot = null; // { hand, cut, why, starting }

  function run(code) {
    const id = `yerk-hand-${++n}`;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => (mine.delete(id), reject(new Error(`the browser did not answer in ${CALL_MS / 1000} s`))), deps.callMs ?? CALL_MS);
      timer.unref?.();
      mine.set(id, { resolve, reject, timer });
      toServer(JSON.stringify({ jsonrpc: "2.0", id, method: "tools/call", params: { name: DRIVE, arguments: { code } } }));
    });
  }

  function ended(s, why) {
    if (slot !== s) return;
    slot = null;
    if (why !== TAKEN) pending = `the tab is back from the person's screen: ${why}; read it with browser_snapshot to see whether the form went, never taken as sent before that`;
  }

  async function cut(s, why) {
    if (s.hand) s.hand.end(why);
    else s.cut ||= why;
    await s.starting;
  }

  function claim() {
    const s = { hand: null, cut: "", why: "" };
    slot = s;
    pending = ""; // a new hand's start: the end the kept note tells of is over, never said while this one is live or starting
    s.starting = (async () => {
      let no = "";
      let hand = null;
      try {
        const page = (deps.page || mcpPage)(run);
        try {
          await page.screenshot(); // the first frame before any link: the server draws the tab, or the hand is refused with why
        } catch (err) {
          throw new Error(`the browser's server did not draw its tab through ${DRIVE}: ${firstLine(err?.message || err)}`);
        }
        const { host, why } = await handHost(settings.browserHandListen, deps.tailnet);
        s.why = why ?? "";
        const port = Number(settings.browserHandPort) || 0;
        const last = port && Math.min(65535, port + (Number(settings.browserHandPortCount) || 8) - 1);
        if (!s.cut) hand = await (deps.startHand || startHand)(page, { host, port, last, minutes: Number(settings.browserHandMinutes) || 15, onEnd: (w) => ended(s, w) });
      } catch (err) {
        no = `browser_hand: the view did not start: ${firstLine(err?.message || err)}`;
      }
      if (s.cut) {
        await hand?.close();
        hand = null;
        no = `browser_hand: the tab was not handed: ${s.cut} before its view started`;
      }
      s.hand = hand;
      if (!hand && slot === s) slot = null;
      return no;
    })();
    return s;
  }

  function handed(s) {
    const { hand, why } = s;
    const gone = hand.ended();
    if (gone) return said(`browser_hand: the tab was not handed: its view ended before the room was told of its link: ${gone}`, true);
    const left = Math.max(1, Math.round((hand.until - Date.now()) / 60000));
    const where = hand.host === "127.0.0.1"
      ? `on this machine alone (${why || "it has no tailnet address: tailscale is not up, or web.json's browserHandListen keeps it there"})`
      : `on a phone or computer on this machine's ${tailnet(hand.host) ? "tailnet" : "network"}`;
    return said([
      `the browser's tab is on the person's screen for ${left} min at most. Give the person whose form it is this link, in this room, to open ${where}:`,
      hand.link,
      "It shows the tab live and passes their own taps, typing and scrolling to it, so they pass its robot check and press its send themselves; Done there hands it back. Until then this browser's other tools wait, but for its reads (browser_hand take ends it now); browser_snapshot after says whether it went, never taken as sent before that.",
    ].join("\n"));
  }

  async function hand(args) {
    const keys = Object.keys(args ?? {});
    const action = args?.action ?? "hand";
    if (keys.some((k) => k !== "action") || !["hand", "take"].includes(action)) return said("browser_hand: action is hand or take, and nothing else", true);
    if (action === "take") {
      const s = slot;
      if (!s) return said("browser_hand take: no tab is on the person's screen", true);
      await cut(s, TAKEN);
      return said("the tab is back: the person's view of it ended. Read it with browser_snapshot to see whether the form went, never taken as sent before that");
    }
    if (worker) return said("browser_hand: a tab is never handed from a worker: a worker has no person to hand it to; leave this form's send to the room's own turn, where the person is", true);
    const s = slot ?? claim();
    const no = await s.starting;
    return no ? said(no, true) : handed(s);
  }

  const answer = (id, result) => toClient(JSON.stringify({ jsonrpc: "2.0", id, result }));
  // While a hand holds the tab, starting, live or ending, every call of the room's but browser_hand is refused, its reads
  // too, and so is the answer to one already on its way: no word of the page is in it.
  const waits = (name) => said(`${name} waits: the tab is on the person's screen. browser_hand with action take ends that now; until then this browser's every other tool waits, its reads too`, true);

  async function client(line) {
    let msg;
    try {
      msg = JSON.parse(line);
    } catch {
      return toServer(line);
    }
    const asks = msg && typeof msg === "object" && msg.id !== undefined && msg.id !== null;
    if (asks && msg.method === "tools/list") lists.add(msg.id);
    if (asks && msg.method === "tools/call") {
      const name = msg.params?.name;
      if (name === HAND) {
        // whatever the hand meets is its answer's refusal, never a fault that ends the proxy and the room's browser with it
        const out = await hand(msg.params?.arguments).catch((err) => said(`browser_hand: ${firstLine(err?.message || err) || "it failed"}`, true));
        return answer(msg.id, out);
      }
      if (slot) return answer(msg.id, waits(name));
      asked.set(msg.id, String(name));
      if (pending) notes.set(msg.id, pending);
      pending = "";
    }
    return toServer(line);
  }

  function server(line) {
    let msg;
    try {
      msg = JSON.parse(line);
    } catch {
      return toClient(line);
    }
    const reply = msg && typeof msg === "object" && msg.id !== undefined && msg.id !== null && msg.method === undefined;
    if (reply && mine.has(msg.id)) {
      const { resolve, reject, timer } = mine.get(msg.id);
      mine.delete(msg.id);
      clearTimeout(timer);
      return msg.error ? reject(new Error(String(msg.error.message ?? "the browser's server refused the call"))) : resolve(msg.result);
    }
    const name = reply ? asked.get(msg.id) : undefined;
    if (name !== undefined) asked.delete(msg.id);
    if (name !== undefined && slot) {
      notes.delete(msg.id); // the note of an end before this hand, over now
      return answer(msg.id, waits(name));
    }
    if (reply && lists.delete(msg.id) && Array.isArray(msg.result?.tools) && !msg.result.tools.some((t) => t?.name === HAND)) {
      msg.result.tools.push(HAND_TOOL);
      return toClient(JSON.stringify(msg));
    }
    if (reply && notes.has(msg.id)) {
      const note = notes.get(msg.id);
      notes.delete(msg.id);
      if (Array.isArray(msg.result?.content)) msg.result.content.unshift({ type: "text", text: note });
      return toClient(JSON.stringify(msg));
    }
    return toClient(line);
  }

  // The server or the client went away: a live hand ends, and every call of this proxy's own still waiting is refused.
  async function end(why) {
    for (const [id, { reject, timer }] of mine) {
      clearTimeout(timer);
      mine.delete(id);
      reject(new Error(why));
    }
    if (slot) await cut(slot, why);
  }

  return { client, server, end, live: () => Boolean(slot?.hand) };
}
