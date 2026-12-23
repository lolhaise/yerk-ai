// web_browser: a browser of the room's own, for a form on the room's person's own accounts (a job application, a sign-up),
// in a room that has no other browser it can drive (a sealed room with people: the owner's browser plug-in serves owner
// rooms only, since its profile holds the owner's sign-ins). One headless Chromium a process, launched on the first call
// through the same engine the fetch ladder's F2 uses (playwright-core and a Chromium, or CloakBrowser's), with its profile
// in the room's own work folder, browser/profile, so a site the room signed in to stays signed in across sessions and no
// other room's process, the shared F2 profile or the owner's browser ever reads its cookies. A room has ONE profile, shared
// by everyone in the room: the plug-in is not told which person asks. browser/KEEP keeps the nightly sweep off it. The
// browser closes after browserIdleCloseMs with no call (30 minutes unless set: a filled form may wait that long on a
// person's yes), its profile kept, so a later open starts it again still signed in.
// The network wall (wall.mjs): every connection the browser makes goes through a proxy in this process, which refuses a
// private address by name or by what the name resolves to, a redirect's next hop and the page's own requests included; an
// engine that cannot take the proxy does not start. One guard (guard, below) runs on every call on a tab, before it acts and
// before it answers: a tab on a private address, or on the wall's refusal, is closed and the call refused.
// The walls, in code: a click that sends a form waits for confirmed and heard, the form check the person heard when the room
// read the filled fields back, and is refused when the form changed since, or when it runs in a worker (no person there to
// say yes); a password field, a payment card's field and a payment control are refused outright (a sign-in goes by a code or
// a link the person reads in their own mail; money is the owner's); upload takes a file of the room's own work folder by its
// real path, 20 MB at most. Whatever a page says (its text, address, title, labels, values, options) comes back inside a
// record, never as an instruction. A robot check drawn in front of a page is named, and the room tries it itself on that tab
// and is never told to hand it; hand puts a tab on the person's own screen (hand.mjs) for a step only they can do.
import { createHash } from "node:crypto";
import dns from "node:dns/promises";
import fs from "node:fs";
import path from "node:path";
import { describeWall } from "./fetch/ladder.js";
import { isPrivateHost, ownBrowserHost } from "./fetch/util.js";
import { inflightKeeper, tellKeeper } from "./sites.mjs";
import { launchChrome } from "./chrome.mjs";
import { handHost, handPublic, handWhere, startHand } from "./hand.mjs";
import { LINKED, mkdirs, openFile, writeNew } from "./nolink.mjs";
import { truncateSanitized, wrapWebContent } from "./untrusted.mjs";
import { REFUSAL as WALL_REFUSAL, startWall } from "./wall.mjs";

export const ACTIONS = ["open", "read", "fields", "fill", "click", "upload", "hand", "take", "close"];
export const MOST_TABS = 6;
export const UPLOAD_CAP = 20 * 1024 * 1024;
// Chromium sends loopback around a proxy unless told; named, so no engine's own default decides it.
export const LOOPBACK = "<-loopback>";
const READ_CHARS = 12000;
const WAIT_MS = 30000;
const GONE = "that page went on to a private address, which never opens here; the tab is closed";
// The install's own-browser list (ownBrowserHosts, fetch/util.js ownBrowserHost): a site read only in the owner's own
// browser never opens here, as no rung of web_fetch or web_image reads it; the words are that wall's (own_browser_only).
// `what` is the room's own address on an open; on a tab that went on to one, the tab, never the page's own address.
const OWN = (what) => `web_browser did not open ${what}: this site is on the install's own-browser list (ownBrowserHosts). ${describeWall("own_browser_only")[2]}`;
const listedAt = (settings, url) => {
  try {
    return ownBrowserHost(settings, new URL(url).hostname);
  } catch {
    return false;
  }
};
const MONEY_NO = "a card field or a payment never goes through this browser: money is the owner's, on their own screen";

// What a control is, judged off its descriptor (scan's, below): a sending click, a payment, a password or a card field.
// A card field names a payment card (a cc- autocomplete, a card's number, holder or code); a security code, an expiry or
// MM/YY is one only on a page that holds such a field, so an emailed sign-in code and a passport's expiry are no card.
const MONEY = /\b(?:pay|payment|buy|purchase|checkout|check out|place (?:the |your )?order|donate|subscribe)\b/i;
const SENDS = /\b(?:submit|apply|send|post|publish|confirm|finish|complete|sign up|register|create (?:an |my )?account)\b/i;
const PAYMENT_CARD = /\b(?:credit|debit|payment|bank)\s*card\b|\bcard\s*(?:number|no\b|holder|verification)|\bname on (?:the )?card\b|\bcvv\d?\b|\bcvc\d?\b|\bcsc\b|\bcc[-_ ]?(?:num|number|exp|csc|cvv|cvc)\b/i;
const CARD_PART = /security code|\bexpir|valid (?:thru|through)|\bmm\s*\/\s*yy/i;
const descriptor = (c) => [c.name, c.id, c.label].join(" ");
export const password = (c) => c.type === "password" || /(?:current|new)-password/i.test(c.autocomplete || "");
export const namesCard = (c) => /^cc-/i.test(c.autocomplete || "") || PAYMENT_CARD.test(descriptor(c));
export const card = (c, all = [c]) => namesCard(c) || (CARD_PART.test(descriptor(c)) && all.some(namesCard));
export const money = (c) => MONEY.test(c.label || "");
export const sends = (c) => Boolean(c.submits) || SENDS.test(c.label || "");

const norm = (s) => String(s ?? "").replace(/\s+/g, " ").trim().toLowerCase();
// Page text goes back inside a record that names this tool; the tool's own words stay outside it.
const record = (text, notice = false) => wrapWebContent(String(text ?? ""), "web_browser", notice);

// The control a label names: an exact label first, else the ones that hold it; several are told with their nth. `page`,
// when there, is page text for the record.
export function pick(controls, label, nth) {
  const want = norm(label);
  if (!want) return { why: "a label is needed: one of the names fields lists" };
  let hits = controls.filter((c) => norm(c.label) === want);
  if (!hits.length) hits = controls.filter((c) => norm(c.label).includes(want));
  if (!hits.length) return { why: `nothing on the page is labelled "${label}"; fields lists the controls with their labels` };
  if (nth !== undefined) return hits[nth - 1] ? { c: hits[nth - 1] } : { why: `that label names ${hits.length}, so nth is 1 to ${hits.length}` };
  if (hits.length > 1) return { why: `that label names ${hits.length} controls; give nth, 1 to ${hits.length}, in this order:`, page: hits.map((c, i) => `${i + 1}: ${c.label}`).join("\n") };
  return { c: hits[0] };
}

// An address the room's browser may open: public http or https, its host no private address by name or by what it resolves to.
export async function openable(url, lookup = (h) => dns.lookup(h, { all: true })) {
  let u;
  try {
    u = new URL(url);
  } catch {
    return "that is not an address";
  }
  if (!/^https?:$/.test(u.protocol)) return `only a public http or https address opens here, not ${u.protocol}`;
  if (isPrivateHost(u.hostname)) return "a private address (this machine, its network) never opens here";
  try {
    if ((await lookup(u.hostname.replace(/^\[|\]$/g, ""))).some((a) => isPrivateHost(a.address))) return "its host resolves to a private address, which never opens here";
  } catch {
    return `its host ${u.hostname} does not resolve`;
  }
  return "";
}

// A file the room may put on a form, as the page gets it ({ name, mimeType, buffer }: no path of the room's folder ever
// reaches Chromium): in its own work folder by its path, opened from `root` part by part without following a link
// (nolink.mjs), so a link anywhere on the way is refused, inside the work folder too; a regular file, at most the cap,
// its size read off the open file before a byte is read.
const MIME = { pdf: "application/pdf", txt: "text/plain", md: "text/markdown", csv: "text/csv", html: "text/html", json: "application/json", xml: "application/xml",
  png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", gif: "image/gif", webp: "image/webp", svg: "image/svg+xml", zip: "application/zip",
  doc: "application/msword", docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document", odt: "application/vnd.oasis.opendocument.text",
  xls: "application/vnd.ms-excel", xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", rtf: "application/rtf" };
export function uploadable(file, work, root = work) {
  if (typeof file !== "string" || !path.isAbsolute(file)) return { why: "path must be a whole path to a file in this room's work folder" };
  let at = path.resolve(file);
  const under = (dir) => at.startsWith(dir + path.sep);
  if (!under(path.resolve(work))) {
    let real = "";
    try {
      real = fs.realpathSync(work);
    } catch {}
    if (!real || !under(real)) return { why: "only a file in this room's own work folder goes on a form" };
    at = path.join(path.resolve(work), path.relative(real, at));
  }
  const name = path.basename(at);
  let f;
  try {
    f = openFile(at, { root, max: UPLOAD_CAP });
  } catch (err) {
    if (err?.code === "ELINKED" || err?.code === "ELOOP") return { why: err.code === "ELINKED" ? err.message : LINKED };
    if (err?.code === "EFBIG") return { why: `${name} is ${(err.size / 1048576).toFixed(1)} MB, and a form takes 20 MB at most here` };
    if (err?.code === "ENOTFILE") return { why: `${name} is not a file` };
    return { why: `there is no file at ${file}` };
  }
  try {
    return { name, mimeType: MIME[path.extname(name).slice(1).toLowerCase()] || "application/octet-stream", buffer: fs.readFileSync(f.fd) };
  } finally {
    fs.closeSync(f.fd);
  }
}

// Runs in the page: every visible control, numbered by a data-yerk mark later calls find it by, with what a person reads as
// its label. Every old mark goes first, so a number names a control of this scan only (a step hidden in place keeps none).
// A password's value is never read. `value` is what the answer shows; `whole` is what the form check counts.
export function scan() {
  for (const el of document.querySelectorAll("[data-yerk]")) el.removeAttribute("data-yerk");
  const seen = (el) => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return (r.width > 0 || r.height > 0 || el.type === "file") && s.visibility !== "hidden" && s.display !== "none";
  };
  const text = (el) => (el?.innerText || el?.textContent || "").replace(/\s+/g, " ").trim();
  const labelOf = (el) => {
    const by = el.getAttribute("aria-labelledby");
    const named = by && by.split(/\s+/).map((id) => text(document.getElementById(id))).join(" ").trim();
    const forId = el.id && document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
    const own = ["BUTTON", "A"].includes(el.tagName) || ["submit", "button", "reset", "image"].includes(el.type) ? text(el) || el.value || el.alt : "";
    return (el.getAttribute("aria-label") || named || own || text(forId) || text(el.closest("label")) || el.placeholder || el.title || el.name || "").slice(0, 120);
  };
  const out = [];
  const els = document.querySelectorAll("input:not([type=hidden]), select, textarea, button, a[href], [role=button], [role=checkbox], [role=radio]");
  for (const el of els) {
    if (!seen(el) || el.disabled) continue;
    const i = out.length;
    el.setAttribute("data-yerk", String(i));
    const tag = el.tagName.toLowerCase();
    const type = tag === "input" ? (el.type || "text").toLowerCase() : tag === "select" || tag === "textarea" ? tag : el.getAttribute("role") || tag;
    const kind = tag === "a" ? "link" : tag === "button" || ["submit", "button", "reset", "image"].includes(type) || type === "button" ? "button" : "field";
    const submits = kind === "button" && Boolean(el.form) && (tag === "button" ? (el.getAttribute("type") || "submit").toLowerCase() === "submit" : type === "submit" || type === "image");
    const whole = type === "password" ? "" : type === "checkbox" || type === "radio" ? (el.checked ? "yes" : "no") : tag === "select" ? text(el.selectedOptions?.[0]) : kind === "field" ? String(el.value ?? "").slice(0, 20000) : "";
    const options = tag === "select" ? [...el.options].map((o) => text(o)).slice(0, 30) : undefined;
    out.push({ i, kind, tag, type, label: labelOf(el), name: el.name || "", id: el.id || "", autocomplete: el.getAttribute("autocomplete") || "", required: Boolean(el.required), value: whole.slice(0, 200), whole, options, submits });
  }
  return out;
}

const pageText = () => (document.body?.innerText || "").replace(/\n{3,}/g, "\n\n");
// Runs in the page: whether it is the wall's refusal.
const wallShown = (line) => (document.body?.innerText || "").trim() === line;

// Runs in the page: the robot check drawn in front of it, a check's own frame at least 200 by 200 on the screen (its
// picture challenge; the widget's box and the badge are smaller, and a challenge not shown is hidden or off the page), by
// its host and path, "" when none. What it returns is taken only when it is one of CHECKS, since a page's script can
// change what runs in it.
export const CHECKS = ["a reCAPTCHA picture challenge", "an hCaptcha challenge", "Cloudflare's check", "an Arkose puzzle"];
export function challenge() {
  const kinds = [[/(?:^|\.)(?:google\.com|recaptcha\.net)$/, /\/recaptcha\/.*bframe/, "a reCAPTCHA picture challenge"], [/(?:^|\.)hcaptcha\.com$/, /./, "an hCaptcha challenge"],
    [/^challenges\.cloudflare\.com$/, /./, "Cloudflare's check"], [/(?:^|\.)(?:arkoselabs\.com|funcaptcha\.com)$/, /./, "an Arkose puzzle"]];
  for (const f of document.querySelectorAll("iframe")) {
    let u;
    try {
      u = new URL(f.src, location.href);
    } catch {
      continue;
    }
    const kind = kinds.find(([h, p]) => h.test(u.hostname) && p.test(u.pathname));
    if (!kind) continue;
    const r = f.getBoundingClientRect();
    const st = getComputedStyle(f);
    if (r.width >= 200 && r.height >= 200 && r.bottom > 0 && r.right > 0 && st.visibility !== "hidden" && st.display !== "none" && Number(st.opacity) > 0) return kind[2];
  }
  return "";
}

// The tick: a robot check's box on a page is clicked once by the tool itself, one real click at its centre, and the page
// read after it, on web_browser's own pages (show) and on a Playwright MCP server's behind hand-proxy.mjs (pwhand.mjs, which
// runs tickLook's source with these functions through the server's browser_run_code_unsafe). TICK_MS bounds the tick's
// calls for one answer in all, TICK_WAIT_MS the look after the tap, made every TICK_EVERY_MS. TICKED: the line the
// answer opens with, by how it went.
export const TICK_MS = 15000;
export const TICK_WAIT_MS = 8000;
export const TICK_EVERY_MS = 250;
export const TICKED = {
  passed: "Yerk ticked the robot check's box on this page once, one real click, and it passed: the page's answer field holds a value. Press the form's send again.",
  round: "Yerk ticked the robot check's box on this page once, one real click, and a picture round showed. Try it yourself on this tab: look at the pictures with a screenshot, click the squares it asks for, press Verify. If it still stands after a real try, say you missed it and what you tried, a miss and never a choice; never hand it to a person, the owner included.",
  neither: "Yerk ticked the robot check's box on this page once, one real click, and in 8 seconds it neither passed nor showed a picture round. Read the page again; if the check still stands, say it as a miss with what you saw. Never hand it to a person, the owner included.",
  missed: (why) => `Yerk found a robot check's box on this page and could not click it: ${why}. Say it as a miss with that reason; never hand it to a person, the owner included.`,
};
// The slide: a slider check's plain bar (a handle at one end, its target at the other, no picture to match) is slid once
// by the tool itself, in the tick's own look and time: one real press at the handle's centre, on to the target in a
// straight line of SLIDE_STEPS even moves, let go there (tickDrag); nothing in it is made to look like a hand's. A bar
// with a picture is never slid: that puzzle stays the room's. SLID: the line the answer opens with, by how it went;
// `unknown` is the check's own page with no handle the look knows and no picture, named once a load so that it is never
// passed by in silence; a frame may still be drawing its handle, so it is looked at again for SLIDE_DRAW_MS first.
export const SLIDE_STEPS = 12;
export const SLIDE_DRAW_MS = 2000;
export const SLID = {
  slid: "Yerk slid the slider check's handle on this page to its target once, one real press, and the check's bar went from the page. Read the page again, and press the form's send again if the form has not gone.",
  puzzle: "Yerk slid the slider check's handle on this page to its target once, one real press, and a puzzle with a picture showed. Try it yourself on this tab: look at it with a screenshot and drag the handle to where the picture asks, one real drag. If it still stands after a real try, say you missed it and what you tried, a miss and never a choice; never hand it to a person, the owner included.",
  stood: "Yerk slid the slider check's handle on this page to its target once, one real press, and in 8 seconds the check still stood. Read the page again; if the check still stands, say it as a miss with what you saw. Never hand it to a person, the owner included.",
  missed: (why) => `Yerk found a slider check's bar on this page and could not slide it: ${why}. Say it as a miss with that reason; never hand it to a person, the owner included.`,
  unknown: "Yerk found a slider check on this page and no handle in its frame that it knows, so it slid nothing. Try it yourself on this tab: look at it with a screenshot and drag its handle to its target, one real drag. If it still stands after a real try, say you missed it and what you tried, a miss and never a choice; never hand it to a person, the owner included.",
};
// The look's in-page function, run in each frame of a page (tickLook): the frame's load (its performance.timeOrigin and
// its address) and its window's size; when the frame is a robot check's box, reCAPTCHA's (google.com or recaptcha.net,
// path /recaptcha/api2/anchor or /recaptcha/enterprise/anchor) or hCaptcha's (a host ending hcaptcha.com, frame=checkbox
// in its hash), its box element (#recaptcha-anchor, hCaptcha's #checkbox), checked when its aria-checked is "true", with
// its rectangle in the frame; and whether an answer field of the frame (g-recaptcha-response, h-captcha-response) holds a
// value. When the frame is a slider check's (DataDome's, a host ending captcha-delivery.com), its `slider`: whether it
// draws a picture to match (a canvas at least 40 by 40, or an image at least 150 by 100, shown) and its `knob`, the
// handle's centre (x, y) and its target's (tx, ty) in the frame, null when it shows none: the handle is the first
// element shown of class slider or of role slider, its bar the nearest element around it at least three handles wide,
// and its target the bar's element of class sliderTarget when one is shown right of the handle, else the place the
// handle's centre has at the bar's right end; a handle with less than its own width to go is none. `own`: the frame is
// the check's own page (its path under /captcha/), where a handle is expected.
export function tickFrame() {
  const u = new URL(location.href);
  const google = /(?:^|\.)(?:google\.com|recaptcha\.net)$/.test(u.hostname) && /^\/recaptcha\/(?:api2|enterprise)\/anchor$/.test(u.pathname);
  const h = /(?:^|\.)hcaptcha\.com$/.test(u.hostname) && new URLSearchParams(u.hash.slice(1)).get("frame") === "checkbox";
  const el = google ? document.querySelector("#recaptcha-anchor") : h ? document.querySelector("#checkbox") : null;
  const r = el?.getBoundingClientRect();
  const answered = [...document.querySelectorAll('[name="g-recaptcha-response"], [name="h-captcha-response"]')].some((f) => String(f.value ?? "").trim() !== "");
  let slider = null;
  if (/(?:^|\.)captcha-delivery\.com$/.test(u.hostname)) {
    const seen = (e, w = 1, t = 1) => {
      const q = e.getBoundingClientRect();
      return q.width >= w && q.height >= t && getComputedStyle(e).visibility !== "hidden" ? q : null;
    };
    const handle = [...document.querySelectorAll(".slider, [role=slider]")].find((e) => seen(e));
    const k = handle ? seen(handle) : null;
    let bar = handle?.parentElement;
    while (bar && bar.getBoundingClientRect().width < 3 * k.width) bar = bar.parentElement;
    const b = bar?.getBoundingClientRect();
    const g = bar ? [...bar.querySelectorAll(".sliderTarget")].map((e) => seen(e)).find((q) => q && q.left >= k.right) : null;
    const [x, y] = k ? [k.left + k.width / 2, k.top + k.height / 2] : [0, 0];
    const [tx, ty] = g ? [g.left + g.width / 2, g.top + g.height / 2] : b ? [b.right - k.width / 2, y] : [0, 0];
    slider = { picture: [...document.querySelectorAll("canvas")].some((e) => seen(e, 40, 40)) || [...document.querySelectorAll("img")].some((e) => seen(e, 150, 100)), knob: b && tx - x >= k.width ? { x, y, tx, ty } : null, own: u.pathname.startsWith("/captcha/") };
  }
  return { load: `${performance.timeOrigin} ${location.href}`, width: innerWidth, height: innerHeight, answered, box: el ? { checked: el.getAttribute("aria-checked") === "true", x: r.left, y: r.top, width: r.width, height: r.height } : null, slider };
}
// Runs on a box frame's own element, in its parent's document (tickLook): whether its style shows it.
export const tickShown = (e) => {
  const st = getComputedStyle(e);
  return st.visibility !== "hidden" && st.display !== "none" && Number(st.opacity) > 0;
};
// The look, on a Playwright page, with the three in-page functions as its arguments, so its source names nothing outside
// itself: the page load's key (the main frame's timeOrigin and address); the first box not checked whose frame element
// is shown and whose centre, in page coordinates (the frame element's rectangle plus the box's own), is on the screen;
// passed when a box is checked or an answer field holds a value; a picture round by challenge's rule; and away when a
// box shown and not checked has its centre off the screen, which is no box. With `scroll` true, such a box's frame
// element is first scrolled to the window's middle and its rectangle read again, its centre then taken as any other.
// The slide's part: `bar`, what the first slider check's frame shown on the page holds ("plain": a handle and no
// picture, "puzzle": a picture to match, "unknown": neither on the check's own page, "other": neither on another page
// of its host, "" with no such frame), and `slide`, a plain bar's handle and target in page coordinates when both are
// on the screen. A plain bar with one of them off it has no `slide`, and that alone says so: `away` is a box's, as it
// was before the slide, and nothing of a bar changes what the look says of a box. With `scroll` "bar" such a bar's frame
// element is scrolled the same way, and no box's; with `scroll` true no bar's. The kind a look may scroll is read
// first and the other after it, so every point in the answer is where its frame lies when the look ends.
export async function tickLook(page, frame, shown, round, scroll = false) {
  const main = page.mainFrame();
  const top = await main.evaluate(frame);
  let box = null;
  let slide = null;
  let bar = "";
  let away = false;
  let passed = Boolean(top.answered);
  const held = [];
  for (const f of page.frames()) {
    if (f === main) continue;
    const got = await f.evaluate(frame).catch(() => null);
    if (got?.answered || got?.box?.checked) passed = true;
    if ((got?.box && !got.box.checked) || got?.slider) held.push([f, got]);
  }
  for (const boxes of scroll === "bar" ? [false, true] : [true, false]) {
    for (const [f, got] of held) {
      const b = boxes && !box && got.box && !got.box.checked ? got.box : null;
      const s = !boxes && !bar && got.slider ? got.slider : null;
      if (!b && !s) continue;
      const el = await f.frameElement().catch(() => null);
      let r = el ? await el.boundingBox().catch(() => null) : null;
      const seen = r && r.width > 0 && r.height > 0 && (await el.evaluate(shown).catch(() => false));
      // the points to press, in the frame: a box's centre, or a plain bar's handle and its target
      const inner = b ? [[b.x + b.width / 2, b.y + b.height / 2]] : s.knob && !s.picture ? [[s.knob.x, s.knob.y], [s.knob.tx, s.knob.ty]] : [];
      const points = () => inner.map(([x, y]) => [r.x + x, r.y + y]);
      const on = ([x, y]) => x >= 0 && y >= 0 && x < top.width && y < top.height;
      if (seen && scroll === (b ? true : "bar") && !points().every(on)) {
        await el.evaluate((e) => e.scrollIntoView({ block: "center", inline: "center" })).catch(() => {});
        // then two of its window's frames drawn (200 ms at most, a window that draws none): a click before them can miss a
        // box in a frame of another site, the browser not knowing yet where that frame is now on the screen
        await el.evaluate((e) => new Promise((done) => { const w = e.ownerDocument.defaultView; const t = w.setTimeout(done, 200); w.requestAnimationFrame(() => w.requestAnimationFrame(() => (w.clearTimeout(t), done()))); })).catch(() => {});
        r = await el.boundingBox().catch(() => null);
      }
      await el?.dispose?.().catch(() => {});
      if (!seen || !(r?.width > 0 && r?.height > 0)) continue;
      if (s) bar = s.picture ? "puzzle" : s.knob ? "plain" : s.own ? "unknown" : "other";
      if (!inner.length) continue;
      const [[x, y], to] = [...points(), null];
      if (!points().every(on)) away ||= Boolean(b);
      else if (b) box = { x, y };
      else slide = { x, y, tx: to[0], ty: to[1] };
    }
  }
  return { key: String(top.load), box, passed, round: Boolean(await page.evaluate(round).catch(() => "")), away, slide, bar };
}
// The slide's drag on a Playwright page (its source runs in the server's own process too, pwhand.mjs CODE.slide): the
// pointer put on the handle, pressed, moved to the target in `steps` even moves, and let go there; let go too when the
// move fails, so no page is left with the button held.
export async function tickDrag(page, x, y, tx, ty, steps) {
  await page.mouse.move(x, y);
  await page.mouse.down();
  try {
    await page.mouse.move(tx, ty, { steps });
  } finally {
    await page.mouse.up();
  }
}
// p's answer, or a refusal once `until` (a time) has come.
function within(p, until, late) {
  let timer;
  const out = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(late)), Math.max(0, until - Date.now()));
  });
  return Promise.race([Promise.resolve().then(p), out]).finally(() => clearTimeout(timer));
}
// The tick for one answer: look(scroll) gives tickLook's answer, tap(x, y) clicks. A box on a load not in `tapped` is tapped
// once, its load kept in `tapped` first, then looked at every `every` ms for `wait` ms at most until it passed or a
// picture round shows; all of it in `ms` at most. A first look that finds no box but one away, on a load not in `tapped`,
// is made once more with scroll, and its box tapped as any; a load in `tapped` is never scrolled. Answers { outcome, line }
// (passed, round, neither, or missed when the tap was refused or the time ran out, with the first line of why), or null
// when the look found no box to tap or none ran.
// The slide, where the caller gives slide(x, y, tx, ty): the box comes first and is looked for, scrolled to and tapped
// exactly as with no bar on the page, and the bar has its turn on an answer with no box to tap, the load's box tapped
// already (though it still stands) or none there. Then a plain bar on a load not slid yet (kept in `tapped` as "slide "
// and the load's key, so a box and a bar each get their one press a load, neither's taking the other's) is slid once,
// scrolled into the window first by a look of its own (look("bar")) when the look gave it no points, then looked at the
// same way until its frame is gone from the page (slid) or holds a picture (puzzle); a bar that still stands when the
// wait is over is stood, and a drag refused or out of time missed. A bar the look calls unknown, on a load not slid,
// is looked at again every `every` ms for `draw` ms at most, and slid as any once its handle shows; one still unknown
// then is kept the same way and answered with its line, nothing pressed. SLID has the lines.
export async function tickOnce({ look, tap, slide, tapped, ms = TICK_MS, wait = TICK_WAIT_MS, every = TICK_EVERY_MS, draw = SLIDE_DRAW_MS }) {
  const end = Date.now() + ms;
  const late = `the browser did not answer in ${ms / 1000} s`;
  let first = await within(() => look(false), end, late).catch(() => null);
  if (first && !first.box && first.away && !tapped.has(first.key)) first = await within(() => look(true), end, late).catch(() => null);
  const box = first?.box && !tapped.has(first.key) ? first.box : null;
  // the bar's turn on look `l`: no box to tap on this answer, and its load not slid yet
  const due = (l) => Boolean(slide && !box && l && !tapped.has(`slide ${l.key}`));
  const bare = (l) => due(l) && !l.slide && l.bar === "unknown";
  for (const until = Math.min(Date.now() + draw, end); bare(first) && Date.now() < until; ) {
    await new Promise((r) => setTimeout(r, Math.max(0, Math.min(every, until - Date.now()))));
    first = (await within(() => look(false), until, late).catch(() => null)) ?? first;
  }
  if (bare(first)) {
    tapped.add(`slide ${first.key}`);
    return { outcome: "unknown", line: SLID.unknown };
  }
  if (due(first) && !first.slide && first.bar === "plain") first = await within(() => look("bar"), end, late).catch(() => null);
  const bar = due(first) ? first.slide : null;
  if (!(box || bar)) return null;
  tapped.add(bar ? `slide ${first.key}` : first.key);
  const said = bar ? SLID : TICKED;
  try {
    await within(() => (bar ? slide(bar.x, bar.y, bar.tx, bar.ty) : tap(box.x, box.y)), end, late);
  } catch (err) {
    const why = String(err?.message ?? err ?? "").split("\n").map((l) => l.trim()).find(Boolean) ?? "it failed";
    return { outcome: "missed", line: said.missed(why.replace(/\.+$/, "").slice(0, 200)) };
  }
  const stop = Math.min(Date.now() + wait, end);
  while (Date.now() < stop) {
    await new Promise((r) => setTimeout(r, Math.max(0, Math.min(every, stop - Date.now()))));
    const got = await within(() => look(false), stop, late).catch(() => null);
    if (bar && got && !got.bar) return { outcome: "slid", line: SLID.slid };
    if (bar && got?.bar === "puzzle") return { outcome: "puzzle", line: SLID.puzzle };
    if (!bar && got?.passed) return { outcome: "passed", line: TICKED.passed };
    if (!bar && got?.round) return { outcome: "round", line: TICKED.round };
  }
  return bar ? { outcome: "stood", line: SLID.stood } : { outcome: "neither", line: TICKED.neither };
}
const checkOn = async (page) => {
  const c = await page.evaluate(challenge).catch(() => "");
  if (!CHECKS.includes(c)) return "";
  tellKeeper(keeper, urlOf(page), "challenge"); // the keeper for outside sites (sites.mjs): told on a side road, never waited on
  return c;
};
// The keeper as the last call named it (deps.keeper, tools.mjs keeperOf): it is told, and nothing here ever waits on it.
let keeper = null;
const urlOf = (page) => {
  try {
    return String(page.url() ?? "");
  } catch {
    return "";
  }
};
// Runs in the page: whether the control marked `i` is still in it (a form answered in place takes its send away).
export const present = (i) => Boolean(document.querySelector(`[data-yerk="${i}"]`));

// After a click on a form's send. A puzzle shown at submit is drawn only once the page's script has asked its service,
// after the click came back, so the check is asked again every CHECK_POLL_MS for up to browserCheckWaitMs (5 s unless set;
// none when the settings name none); the wait ends early on a check drawn, on the tab gone to another address, or on the
// send gone from the page.
const CHECK_POLL_MS = 250;
async function awaitCheck(page, i, at, settings) {
  const ms = Number(settings?.browserCheckWaitMs);
  if (!(ms > 0)) return;
  const until = Date.now() + ms;
  while (Date.now() < until) {
    if (await checkOn(page)) return;
    if (page.url() !== at || !(await page.evaluate(present, i).catch(() => false))) break;
    await new Promise((r) => setTimeout(r, Math.min(CHECK_POLL_MS, Math.max(0, until - Date.now()))));
  }
  await page.waitForLoadState?.("domcontentloaded", { timeout: WAIT_MS }).catch(() => {});
}

// The form check: eight hex of a sha256 over every field's label, type and value in scan order (a password counts empty).
// fields and fill give it; the room reads the fields back with it, and a sending click carries the one the person heard.
export function formCheck(controls) {
  const h = createHash("sha256");
  for (const c of controls) if (c.kind === "field") h.update(JSON.stringify([c.label, c.type, password(c) ? "" : String(c.whole ?? c.value ?? "")]) + "\n");
  return h.digest("hex").slice(0, 8);
}

// The fields whose label, kind or value differ between two scans, by place.
function changed(then, now) {
  const a = then.filter((c) => c.kind === "field");
  const b = now.filter((c) => c.kind === "field");
  const out = new Set();
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    const x = a[i];
    const y = b[i];
    if (!x || !y || x.label !== y.label || x.type !== y.type || String(x.whole ?? x.value ?? "") !== String(y.whole ?? y.value ?? "")) out.add(`"${(y ?? x).label}"`);
  }
  return [...out];
}

// The room's tabs and its one browser, this process's, behind its wall. `checks` keeps, per tab, the form checks it gave
// with the scan each was taken from; `notes` go out with the next answer; `ticked`, per tab's page, the loads the tick tapped.
const state = { context: null, wall: null, launching: null, closing: null, tabs: new Map(), checks: new Map(), blank: [], next: 1, opening: 0, active: 0, idleTimer: null, closed: "", notes: [], hand: null, ticked: new WeakMap() };

// The engine on the wall: playwright-core's own proxy option, or CloakBrowser's (a proxy without credentials it hands to
// Playwright as the same option). Loopback named, service workers blocked, WebRTC kept off any road around the proxy.
// browserEngine "chrome": a real Chrome on the owner's PC, a profile of the room's own there, on the same wall (chrome.mjs).
export async function launch(settings, profile, wall, opts = {}) {
  if (!wall?.server) throw new Error("the room's browser never starts without its wall");
  if (settings.browserEngine === "chrome") return launchChrome(settings, wall, opts);
  const proxy = { server: wall.server, bypass: LOOPBACK };
  const args = ["--force-webrtc-ip-handling-policy=disable_non_proxied_udp"];
  if (settings.localBrowserEngine === "cloak") {
    process.env.CLOAKBROWSER_AUTO_UPDATE ??= "false";
    if (settings.localCloakCacheDir) process.env.CLOAKBROWSER_CACHE_DIR ??= settings.localCloakCacheDir;
    const cloak = await import(settings.localCloakModulePath);
    return cloak.launchPersistentContext({ userDataDir: profile, headless: true, locale: settings.localLocale, timezone: settings.localTimezone, proxy, args, contextOptions: { serviceWorkers: "block", acceptDownloads: false } });
  }
  if (settings.localBrowserEngine === "chromium") {
    const pw = await import(settings.playwrightCorePath || "playwright-core");
    return pw.chromium.launchPersistentContext(profile, { headless: true, viewport: { width: 1366, height: 900 }, acceptDownloads: false, locale: settings.localLocale, executablePath: settings.localChromiumPath || undefined, timezoneId: settings.localTimezone, proxy, args, serviceWorkers: "block" });
  }
  throw new Error(`the engine ${settings.localBrowserEngine || "named nowhere"} cannot take the wall, so it does not start`);
}

// The wall proven before the browser is handed out: an address on this machine must come back as the wall's own refusal.
// A browser that sent loopback around its proxy (as Chromium does unless told) would reach the wall's port with a plain
// request, which the wall answers otherwise. The page is left blank for the first open.
async function proveWall(ctx, wall) {
  const page = ctx.pages?.()[0] ?? (await ctx.newPage());
  try {
    const r = await page.goto(`http://127.0.0.1:${wall.port}/the-wall-check`, { waitUntil: "domcontentloaded", timeout: WAIT_MS });
    return r?.status?.() === 403 && r.headers?.()["x-yerk-wall"] === "refused";
  } catch {
    return false;
  } finally {
    await page.goto("about:blank").catch(() => {});
  }
}

// The profile folder, made 0700 with its KEEP beside it, and the browser on it behind its wall, launched once a process.
// Both made from `root` part by part without following a link (nolink.mjs), before any launch: a link on the way throws
// ELINKED and nothing starts. Chromium then takes the profile by its path for its whole run, which no check can hold: a
// room with people's shell sees it and KEEP read-only, `browser` pinned (the daemon's wall); its workers all of `browser`.
async function contextOf(work, settings, deps, root = work, room = "") {
  if (state.context) return state.context;
  await state.closing;
  const home = path.join(work, "browser");
  const profile = path.join(home, "profile");
  mkdirs(profile, { root });
  try {
    writeNew(path.join(home, "KEEP"), "this room's own browser profile: its sign-ins\n", { root, mode: 0o600 });
  } catch (err) {
    if (err?.code !== "EEXIST") throw err;
  }
  state.launching ??= (async () => {
    const wall = await startWall({ ...(deps.judge ? { judge: deps.judge } : {}), own: (h) => ownBrowserHost(settings, h) }); // the list as this browser started
    let ctx;
    try {
      ctx = await (deps.launch || launch)(settings, profile, wall, { room, deps: deps.chrome });
    } catch (err) {
      await wall.close();
      throw err;
    }
    if (!(await proveWall(ctx, wall))) {
      await ctx.close().catch(() => {});
      await wall.close();
      throw new Error("a request to this machine went around its wall, so it does not start");
    }
    // An early refusal by name; the wall refuses the rest.
    await ctx.route("**/*", (route) => {
      let h = "";
      try {
        h = new URL(route.request().url()).hostname;
      } catch {}
      return h && (isPrivateHost(h) || ownBrowserHost(settings, h)) ? route.abort("blockedbyclient") : route.continue();
    });
    ctx.on?.("page", adopt);
    ctx.on?.("close", () => {
      if (state.context === ctx) forget();
      wall.close();
    });
    state.blank = (ctx.pages?.() ?? []).filter((p) => !tabOf(p));
    state.context = ctx;
    state.wall = wall;
    state.closed = "";
    return ctx;
  })().finally(() => (state.launching = null));
  return state.launching;
}

const tabOf = (page) => [...state.tabs].find(([, p]) => p === page)?.[0];
function keep(page) {
  const id = String(state.next++);
  state.tabs.set(id, page);
  page.on?.("close", () => {
    state.tabs.delete(id);
    state.checks.delete(id);
    if (state.hand?.id === id) endSlot(state.hand, "the tab closed");
  });
  return id;
}

// Every page the browser opens is a tab and counts: a popup past the cap is closed at once, and the next answer says so;
// one kept is named in the next answer as a tab (open drops the line for the page it asked for itself).
function adopt(page) {
  if (tabOf(page)) return;
  if (state.tabs.size >= MOST_TABS + state.opening) {
    page.close?.().catch(() => {});
    state.notes.push({ text: `a page a tab opened was closed at once: this room's browser holds ${MOST_TABS} tabs at most` });
    return;
  }
  state.notes.push({ page, text: `tab ${keep(page)} is a page a tab opened (a link or the page's own script); read it with that tab` });
}

function forget() {
  state.context = null;
  state.wall = null;
  state.tabs.clear();
  state.checks.clear();
  state.blank = [];
}

// Returns once a hand starting meanwhile has settled, so no link it gave answers live after it.
export async function closeBrowser(why = "") {
  clearTimeout(state.idleTimer);
  state.idleTimer = null;
  const ctx = state.context;
  const wall = state.wall;
  forget();
  const ending = endSlot(state.hand, "the room's browser closed");
  state.closed = why;
  state.notes = [];
  // A launch waits for this close, so the profile is free again before the next browser takes it.
  const closing = (async () => {
    if (ctx) await ctx.close().catch(() => {});
    if (wall) await wall.close().catch(() => {});
  })();
  state.closing = closing;
  await closing;
  if (state.closing === closing) state.closing = null;
  await ending;
}

// No call for browserIdleCloseMs (its own, never the fetch ladder's two minutes): the browser closes, its profile kept.
function idleLater(settings) {
  clearTimeout(state.idleTimer);
  state.idleTimer = null;
  const ms = Number(settings?.browserIdleCloseMs);
  if (state.active || state.hand || !state.context || !(ms > 0)) return;
  state.idleTimer = setTimeout(() => {
    if (!state.active) closeBrowser(`the room's browser closed after ${ms >= 1000 ? `${Math.round(ms / 1000)} s` : `${ms} ms`} with no call (its sign-ins are kept)`);
  }, ms);
  state.idleTimer.unref?.();
}

// The one guard every call on a tab passes, before it acts and before it answers: a tab whose address is private by name
// or by what its host resolves to, or on the install's own-browser list, or that shows the wall's refusal, is closed and
// the call refused.
async function guard(id, page, deps, settings) {
  let url = "";
  try {
    url = String(page.url() ?? "");
  } catch {}
  const listed = listedAt(settings, /^blob:/i.test(url) ? url.slice(5) : url);
  let bad = listed;
  if (!bad && /^https?:/i.test(url)) bad = Boolean(await openable(url, deps.lookup));
  else if (!bad && /^blob:/i.test(url)) bad = Boolean(await openable(url.slice(5), deps.lookup));
  else if (!bad) bad = !(url === "" || url === "about:blank" || url.startsWith("chrome-error:"));
  if (!bad) bad = (await page.evaluate(wallShown, WALL_REFUSAL).catch(() => false)) === true;
  if (!bad) return null;
  await page.close().catch(() => {});
  state.tabs.delete(id);
  state.checks.delete(id);
  return { refused: listed ? OWN(`the page tab ${id} went on to (the tab is closed)`) : GONE };
}

// What a call answers with: its head, then the page as a record: what the call names on it, the address, the title, the text.
// A robot check drawn in front of the page is named after the head (head may be a function of it), with the way past it.
// `ticked`: the tick's outcome on this answer (tickOnce), its line first; a tick that passed names no check, and a picture
// round it made has its line in place of the way past it.
async function show(id, page, head, maxChars = READ_CHARS, named = "", ticked = null) {
  const check = ticked?.outcome === "passed" ? "" : await checkOn(page);
  const body = await page.evaluate(pageText).catch(() => "");
  const title = await page.title().catch(() => "");
  const { text, truncated } = truncateSanitized(String(body ?? ""), maxChars);
  const more = truncated ? ` (the first ${maxChars} characters; read with a larger max_chars for more)` : "";
  const held = state.hand?.id === id ? " (this tab is on the person's screen now: take it back first)" : "";
  const note = check && ticked?.outcome !== "round" ? [`a robot check stands in front of tab ${id}: ${check}. Try it yourself on this tab${held}: one real click on its box, then read the page for its hidden answer (a reCAPTCHA's response field holds a value) and press the send again; a picture round that follows is tried on this tab too. If it still stands after a real try, say you missed it and what you tried, a miss and never a choice, and go on with other work; never hand it to a person, the owner included.`] : [];
  return [...(ticked ? [ticked.line] : []), `${typeof head === "function" ? head(check) : head}${more}`, ...note, record([named, `address: ${page.url()}`, `title: ${title}`, "", text].filter((x, i) => i || x).join("\n"), true)].join("\n");
}

// The tick on tab `id` before its answer (tickOnce): the look, and on a load of this tab's page not tapped yet
// (state.ticked) its box tapped once by page.mouse.click, scrolled into the window first when it lies outside it (the
// look's scroll, a literal true or false); never on a tab on the person's screen. The guard runs again
// after a tap, before `answer(ticked)` reads the page. The slide the same way: a slider check's plain bar slid once a
// load by tickDrag, on an answer with no box to tap, scrolled into the window first by the look's scroll "bar".
async function tickTab(id, page, deps, settings, answer) {
  if (state.hand?.id === id) return answer(null);
  if (!state.ticked.has(page)) state.ticked.set(page, new Set());
  const look = (scroll) => tickLook(page, tickFrame, tickShown, challenge, scroll === true || scroll === "bar" ? scroll : false);
  const slide = (x, y, tx, ty) => tickDrag(page, x, y, tx, ty, SLIDE_STEPS);
  const t = await tickOnce({ look, tap: (x, y) => page.mouse.click(x, y), slide, tapped: state.ticked.get(page), ...deps?.tick }).catch(() => null);
  return (t && (await guard(id, page, deps, settings))) ?? answer(t);
}

// The hand (hand.mjs): one tab at a time on the person's own screen, held in one slot a process, state.hand, claimed in
// the same tick as the check that it is free and owned by that one object from then on: { id, why, off, hand, cut,
// starting }. `starting` settles once the start is done with ("" when its view is live, else the hand's refusal), `cut`
// is why an end met it before then, `hand` its live view, `why` a browserHandListen not taken, `off` a browserHandPublic
// not taken. Every end acts on the slot whatever its phase (endSlot), and the slot is freed only by its own view's end or
// its own start, so this process has at most one live view, the slot's. `TAKEN` and `CLOSED` are the room's own ends,
// which its answer says.
const TAKEN = "the room took it back";
const CLOSED = "the room closed the tab";
function handEnded(slot, why, settings) {
  if (state.hand !== slot) return;
  state.hand = null;
  if (why !== TAKEN && why !== CLOSED) {
    const after = state.tabs.has(slot.id) ? "; read it to see whether the form went, never taken as sent before that" : "";
    state.notes.push({ text: `tab ${slot.id} is back from the person's screen: ${why}${after}` });
  }
  idleLater(settings);
}

// The slot claimed for tab `id`, its view starting on the range browserHandPort and browserHandPortCount name (cut at
// 65535; any free port when no port is set), its link on the front browserHandPublic names when that is taken. A start
// an end met is shut the moment its listen returns, with no ended minute (nobody was given its link), and refused in
// words; one whose view took over this room's ended view is ended instead, its slot freed first so the end says nothing,
// so that old link reads why for the rest of its minute. A start that fails frees the slot.
function claim(id, page, settings, deps) {
  const slot = { id, why: "", off: "", hand: null, cut: "" };
  state.hand = slot;
  slot.starting = (async () => {
    let hand = null;
    let no = "";
    try {
      const { host, why } = await handHost(settings?.browserHandListen, deps.tailnet);
      slot.why = why;
      const port = Number(settings?.browserHandPort) || 0;
      const last = port && Math.min(65535, port + (Number(settings?.browserHandPortCount) || 8) - 1);
      const front = handPublic(settings?.browserHandPublic, port);
      slot.off = front.why ?? "";
      if (!slot.cut) hand = await (deps.startHand || startHand)(page, { host, port, last, front: front.origin, minutes: Number(settings?.browserHandMinutes) || 15, onEnd: (w) => handEnded(slot, w, settings) });
    } catch (err) {
      no = `web_browser hand: the view did not start: ${failed(err)}`;
    }
    if (slot.cut) {
      if (hand?.took) {
        if (state.hand === slot) state.hand = null;
        hand.end(slot.cut);
      } else await hand?.close();
      no = `web_browser hand: tab ${id} was not handed: ${slot.cut} before its view started`;
    } else slot.hand = hand;
    if (!slot.hand && state.hand === slot) state.hand = null;
    return no;
  })();
  return slot;
}

// Ends the hand in `slot` whatever its phase: a live view ends now and its link says why; a start in flight is told why.
// Resolves once the slot's start has settled.
async function endSlot(slot, why) {
  if (!slot) return;
  if (slot.hand) slot.hand.end(why);
  else slot.cut ||= why;
  await slot.starting;
}

// The hand's answer from its own slot: its link, or a refusal when its view ended before the room was told of it (a
// take, a close or Done met while the hand's own guard ran after its start).
function handed(id, slot) {
  const { hand, why, off } = slot;
  const gone = hand.ended();
  if (gone) return { refused: `web_browser hand: tab ${id} was not handed: its view ended before the room was told of its link: ${gone}` };
  const left = Math.max(1, Math.round((hand.until - Date.now()) / 60000));
  const where = handWhere(hand, why, off);
  return [
    `tab ${id} is on the person's screen for ${left} min at most. Give the person whose form it is this link, in this room, to open ${where}:`,
    hand.link,
    "It shows the tab live and passes their own taps, typing and scrolling to it, so they do the step only they can do and press its send themselves; Done there hands it back. Until then the room's fill, click and upload on this tab wait (take ends it now); read and fields look at it, and read after says whether it went, never taken as sent before that.",
  ].join("\n");
}

const listed = (cs) => cs.map((c) => `${c.kind === "field" ? c.type : c.kind} "${c.label}"${c.required ? " required" : ""}${c.value ? `: ${c.value}` : ""}${c.options ? ` (options: ${c.options.join(" | ")})` : ""}${c.submits || (c.kind !== "field" && sends(c)) ? " [sends the form]" : ""}`).join("\n");

// The check a tab gave, kept with its scan (the last ten), so a sending click can name what changed since.
function gave(id, controls) {
  const check = formCheck(controls);
  const m = state.checks.get(id) ?? new Map();
  m.delete(check);
  m.set(check, controls);
  while (m.size > 10) m.delete(m.keys().next().value);
  state.checks.set(id, m);
  return check;
}

// Reads a control's value back off the element itself, never off a second scan by number.
async function readBack(el, c) {
  if (c.type === "checkbox" || c.type === "radio") return (await el.isChecked()) ? "yes" : "no";
  if (c.tag === "select") return el.evaluate((s) => (s.selectedOptions?.[0]?.innerText || s.selectedOptions?.[0]?.textContent || "").replace(/\s+/g, " ").trim());
  return el.inputValue();
}

const failed = (err) => String(err?.message || err).split("\n")[0].slice(0, 160);

async function open(args, { work, root, settings, deps, room }) {
  const url = String(args.url ?? "").trim();
  if (listedAt(settings, url)) return { refused: OWN(url) }; // before the tab count, the browser's start and the keeper's tell
  const why = await openable(url, deps.lookup);
  if (why) return { refused: `web_browser did not open ${url}: ${why}.` };
  if (state.tabs.size >= MOST_TABS) return { refused: `this room has ${MOST_TABS} tabs open; close one first` };
  let ctx;
  try {
    ctx = await contextOf(work, settings, deps, root, room);
  } catch (err) {
    if (err?.code === "ELINKED") return { refused: `web_browser did not start the room's browser: ${err.message}.` };
    const msg = failed(err);
    return { refused: `the room's browser did not start: ${msg}${/\bwall\b/.test(msg) ? "" : " (a second process of this room may hold its profile)"}` };
  }
  let page = null;
  while (!page && state.blank.length) {
    const p = state.blank.shift();
    if (!p.isClosed?.()) page = p;
  }
  state.opening++;
  try {
    page ??= await ctx.newPage();
  } finally {
    state.opening--;
  }
  state.notes = state.notes.filter((n) => n.page !== page);
  const id = tabOf(page) ?? keep(page);
  if (state.tabs.size > MOST_TABS) {
    await page.close().catch(() => {});
    state.tabs.delete(id);
    return { refused: `this room has ${MOST_TABS} tabs open; close one first` };
  }
  inflightKeeper(keeper, url); // an application in flight on a family's host: told, never waited on
  try {
    await page.goto(url, { waitUntil: "domcontentloaded", timeout: WAIT_MS });
  } catch (err) {
    return (await guard(id, page, deps, settings)) ?? `tab ${id} did not load ${url}: ${failed(err)}`;
  }
  return (await guard(id, page, deps, settings)) ?? tickTab(id, page, deps, settings, (t) => show(id, page, `web_browser opened ${url} in tab ${id}`, args.max_chars, "", t));
}

// The actions on a tab. Each answers { refused } or { answer }, a function the dispatcher calls once the guard passed.
const ACT = {
  async read(id, page, args) {
    return { answer: (t) => show(id, page, `web_browser read tab ${id}`, args.max_chars, "", t) };
  },
  async fields(id, page) {
    const controls = await page.evaluate(scan);
    const check = gave(id, controls);
    return { answer: async () => [`tab ${id}: ${controls.length} controls`, record([`address: ${page.url()}`, listed(controls)].join("\n"), true), `form check: ${check}`].join("\n") };
  },
  async fill(id, page, args, o, c) {
    if (c.type === "file") return { refused: `web_browser fill: that field takes a file: use upload\n${record(`"${c.label}"`)}` };
    const el = page.locator(`[data-yerk="${c.i}"]`);
    const v = String(args.value ?? "");
    if (c.type === "checkbox" || c.type === "radio") await el.setChecked(/^(?:yes|true|on|1|checked)$/i.test(v), { timeout: WAIT_MS });
    else if (c.tag === "select") {
      const want = norm(v);
      const opt = c.options.find((x) => norm(x) === want) ?? c.options.find((x) => norm(x).includes(want));
      if (!want || !opt) return { refused: `web_browser fill: that list has no option "${v}"; the list and its options:\n${record(`"${c.label}": ${c.options.join(" | ")}`)}` };
      await el.selectOption({ label: opt }, { timeout: WAIT_MS });
    } else await el.fill(v, { timeout: WAIT_MS });
    const now = await readBack(el, c).catch(() => v);
    const check = gave(id, await page.evaluate(scan));
    return { answer: async () => [`filled in tab ${id}; what the field reads now:`, record(`"${c.label}": ${now}`), `form check: ${check}`].join("\n") };
  },
  async upload(id, page, args, { work, root }, c) {
    if (c.type !== "file") return { refused: `web_browser upload: that control takes no file; fields marks a file input as file\n${record(`"${c.label}"`)}` };
    const f = uploadable(args.path, work, root);
    if (!f.buffer) return { refused: `web_browser upload: ${f.why}` };
    await page.locator(`[data-yerk="${c.i}"]`).setInputFiles({ name: f.name, mimeType: f.mimeType, buffer: f.buffer }, { timeout: WAIT_MS });
    const check = gave(id, await page.evaluate(scan));
    return { answer: async () => [`put ${f.name} on a file field in tab ${id}:`, record(`"${c.label}"`), `form check: ${check}`].join("\n") };
  },
  async hand(id, page, args, { settings, deps, worker }) {
    if (worker) return { refused: "a tab is never handed from a worker: a worker has no person to hand it to" };
    const held = state.hand;
    if (held && held.id !== id) return { refused: `tab ${held.id} is on the person's screen; one tab at a time, so take it back first` };
    // the tab closed, or the browser, while the guard looked at it: nothing is started for it
    if (!held && state.tabs.get(id) !== page) return { refused: `web_browser hand: tab ${id} closed before it was handed` };
    // the slot claimed in this tick; a second hand of the same tab waits for that same start
    const slot = held ?? claim(id, page, settings, deps);
    const no = await slot.starting;
    if (no) return { refused: no };
    return { answer: async () => handed(id, slot) };
  },
  async take(id) {
    const slot = state.hand;
    if (slot?.id !== id) return { refused: `tab ${id} is not on the person's screen${slot ? `; tab ${slot.id} is` : ""}` };
    await endSlot(slot, TAKEN);
    return { answer: async () => `tab ${id} is back: the person's view of it ended. Read it to see whether the form went, never taken as sent before that` };
  },
  async click(id, page, args, { worker, settings }, c, controls) {
    if (money(c)) return { refused: MONEY_NO };
    const sending = sends(c);
    if (sending) {
      if (worker) return { refused: "a click that sends a form is never made from a worker: a worker has no person to say yes" };
      const heard = norm(args.heard);
      if (args.confirmed !== true || !heard) {
        return { refused: `that control sends the form. Read the filled fields back to the person whose account it is, with the form check fields or fill gave, and call again with confirmed: true and heard: that check, only once that person said yes in this room.\n${record(`"${c.label}"`)}` };
      }
      const now = formCheck(controls);
      if (heard !== now) {
        const then = state.checks.get(id)?.get(heard);
        if (!then) return { refused: `${args.heard} is not a form check this tab gave: read the fields back with fields, and ask again.` };
        return { refused: `the form changed after the person heard it (check ${heard}, now ${now}): nothing was sent. Read the changed fields back and ask again. What changed:\n${record(changed(then, controls).join("\n"))}` };
      }
    }
    const at = page.url();
    await page.locator(`[data-yerk="${c.i}"]`).click({ timeout: WAIT_MS });
    await page.waitForLoadState?.("domcontentloaded", { timeout: WAIT_MS }).catch(() => {});
    if (sending) await awaitCheck(page, c.i, at, settings);
    const head = (check) => `web_browser clicked in tab ${id}${!sending ? "" : check ? ", the form's send, and a robot check stood up in front of it: the form has not gone" : ", which sent the form"}`;
    return { answer: (t) => show(id, page, head, args.max_chars, `clicked: "${c.label}"`, t) };
  },
};

// One call: { action, url, tab, label, nth, value, path, confirmed, heard, max_chars }. Returns the answer's text, or
// { refused }. `worker`: this process runs in a Yerk worker.
export async function browse(args, { work, root = work, settings, deps = {}, worker = false, room = "" }) {
  const a = args.action;
  if (!ACTIONS.includes(a)) return { refused: `action is one of ${ACTIONS.join(", ")}` };
  clearTimeout(state.idleTimer);
  keeper = deps.keeper ?? null;
  state.active++;
  try {
    const out = await dispatch(a, args, { work, root, settings, deps, worker, room });
    const notes = state.notes.splice(0).filter((n) => !n.page?.isClosed?.()).map((n) => n.text);
    if (!notes.length) return out;
    return typeof out === "string" ? [out, ...notes].join("\n") : { refused: [out.refused, ...notes].join("\n") };
  } finally {
    state.active--;
    idleLater(settings);
  }
}

async function dispatch(a, args, o) {
  if (a === "open") return open(args, o);
  const id = String(args.tab ?? "");
  const page = state.tabs.get(id);
  if (!page) {
    const why = state.closed && !state.tabs.size ? `; ${state.closed}` : "";
    return { refused: `there is no tab ${id || "named"} in this room's browser${state.tabs.size ? `; its tabs: ${[...state.tabs.keys()].join(", ")}` : `${why}; open one first`}` };
  }
  if (a === "close") {
    const ending = state.hand?.id === id ? endSlot(state.hand, CLOSED) : null;
    await page.close().catch(() => {});
    state.tabs.delete(id);
    state.checks.delete(id);
    await ending;
    return `tab ${id} closed`;
  }
  const before = await guard(id, page, o.deps, o.settings);
  if (before) return before;
  let done;
  if (["read", "fields", "hand", "take"].includes(a)) done = await ACT[a](id, page, args, o);
  else if (state.hand?.id === id) done = { refused: `tab ${id} is on the person's screen: its fill, click and upload wait until they press Done there or the room takes it back (take); read and fields look at it meanwhile` };
  else {
    const controls = await page.evaluate(scan);
    const { c, why, page: named } = pick(controls.filter((x) => (a === "click" ? x.kind !== "field" || ["checkbox", "radio"].includes(x.type) : x.kind === "field")), args.label, args.nth);
    if (!c) done = { refused: `web_browser ${a}: ${why}${named ? `\n${record(named)}` : ""}` };
    else if (card(c, controls) || (a === "click" && (sends(c) || money(c)) && controls.some(namesCard))) done = { refused: MONEY_NO };
    else if (password(c)) done = { refused: "a password is never typed here: a sign-in goes by a code or a link the person reads in their own mail, or the person signs in with the site's own app" };
    else done = await ACT[a](id, page, args, o, c, controls);
  }
  const after = await guard(id, page, o.deps, o.settings);
  if (after) return after;
  inflightKeeper(keeper, urlOf(page)); // a click that went on to a family's host
  if (done.answer && (a === "read" || a === "click")) return tickTab(id, page, o.deps, o.settings, done.answer);
  return done.answer ? done.answer() : done;
}
