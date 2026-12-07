// web_browser: a browser of the room's own, for a form on the room's person's own accounts (a job application, a sign-up),
// in a room that has no other browser it can drive (a sealed room with people: the owner's browser plug-in serves owner
// rooms only, since its profile holds the owner's sign-ins). One headless Chromium a process, launched on the first call
// through the same engine the fetch ladder's F2 uses (playwright-core and a Chromium, or CloakBrowser's), with its profile
// in the room's own work folder, browser/profile, so a site the room signed in to stays signed in across sessions and no
// other room's process, the shared F2 profile or the owner's browser ever reads its cookies. browser/KEEP keeps the nightly
// sweep off it. Every request to a private address is refused (the F2 route), and an open whose host resolves to one too.
// The walls, in code: a click that sends a form waits for confirmed, which the room gives only after the person read the
// filled fields back and said yes; a password field, a card field and a payment control are refused outright (a sign-in
// goes by a code or a link the person reads in their own mail; money is the owner's); upload takes a file of the room's own
// work folder by its real path, 20 MB at most. A page's text is wrapped as a record, never an instruction.
import dns from "node:dns/promises";
import fs from "node:fs";
import path from "node:path";
import { isPrivateHost } from "./fetch/util.js";
import { truncateSanitized, wrapWebContent } from "./untrusted.mjs";

export const ACTIONS = ["open", "read", "fields", "fill", "click", "upload", "close"];
export const MOST_TABS = 6;
export const UPLOAD_CAP = 20 * 1024 * 1024;
const READ_CHARS = 12000;
const WAIT_MS = 30000;

// What a control is, judged off its descriptor (scan's, below): a sending click, a payment, a password or a card field.
const MONEY = /\b(?:pay|payment|buy|purchase|checkout|check out|place (?:the |your )?order|donate|subscribe)\b/i;
const SENDS = /\b(?:submit|apply|send|post|publish|confirm|finish|complete|sign up|register|create (?:an |my )?account)\b/i;
const CARD = /(?:card.?(?:number|no\b)|cc.?num|\bcvv|\bcvc|\bcsc\b|security code|expir)/i;
export const password = (c) => c.type === "password" || /(?:current|new)-password/i.test(c.autocomplete || "");
export const card = (c) => /^cc-/i.test(c.autocomplete || "") || CARD.test([c.name, c.id, c.label].join(" "));
export const money = (c) => MONEY.test(c.label || "");
export const sends = (c) => Boolean(c.submits) || SENDS.test(c.label || "");

const norm = (s) => String(s ?? "").replace(/\s+/g, " ").trim().toLowerCase();

// The control a label names: an exact label first, else the ones that hold it; several are told with their nth.
export function pick(controls, label, nth) {
  const want = norm(label);
  if (!want) return { why: "a label is needed: one of the names fields lists" };
  let hits = controls.filter((c) => norm(c.label) === want);
  if (!hits.length) hits = controls.filter((c) => norm(c.label).includes(want));
  if (!hits.length) return { why: `nothing on the page is labelled "${label}"; fields lists the controls with their labels` };
  if (nth !== undefined) return hits[nth - 1] ? { c: hits[nth - 1] } : { why: `"${label}" has ${hits.length}, so nth is 1 to ${hits.length}` };
  if (hits.length > 1) return { why: `"${label}" names ${hits.length} controls (${hits.map((c, i) => `${i + 1}: ${c.label}`).join("; ")}); give nth` };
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

// A file the room may put on a form: in its own work folder by its real path (a link out of it refused), a file, at most the cap.
export function uploadable(file, work) {
  if (typeof file !== "string" || !path.isAbsolute(file)) return { why: "path must be a whole path to a file in this room's work folder" };
  let real, root;
  try {
    real = fs.realpathSync(file);
    root = fs.realpathSync(work);
  } catch {
    return { why: `there is no file at ${file}` };
  }
  if (real !== root && !real.startsWith(root + path.sep)) return { why: "only a file in this room's own work folder goes on a form" };
  const st = fs.statSync(real);
  if (!st.isFile()) return { why: `${path.basename(file)} is not a file` };
  if (st.size > UPLOAD_CAP) return { why: `${path.basename(file)} is ${(st.size / 1048576).toFixed(1)} MB, and a form takes 20 MB at most here` };
  return { real };
}

// Runs in the page: every visible control, numbered by a data-yerk mark later calls find it by, with what a person reads as
// its label. A password's value is never read.
export function scan() {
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
    const value = type === "password" ? "" : type === "checkbox" || type === "radio" ? (el.checked ? "yes" : "no") : tag === "select" ? text(el.selectedOptions?.[0]) : kind === "field" ? String(el.value ?? "").slice(0, 200) : "";
    const options = tag === "select" ? [...el.options].map((o) => text(o)).slice(0, 30) : undefined;
    out.push({ i, kind, tag, type, label: labelOf(el), name: el.name || "", id: el.id || "", autocomplete: el.getAttribute("autocomplete") || "", required: Boolean(el.required), value, options, submits });
  }
  return out;
}

const pageText = () => (document.body?.innerText || "").replace(/\n{3,}/g, "\n\n");

// The room's tabs and its one browser, this process's.
const state = { context: null, launching: null, tabs: new Map(), next: 1 };

export async function launch(settings, profile) {
  const opts = { headless: true, viewport: { width: 1366, height: 900 }, acceptDownloads: false, locale: settings.localLocale };
  if (settings.localBrowserEngine === "cloak" && settings.localCloakModulePath) {
    process.env.CLOAKBROWSER_AUTO_UPDATE ??= "false";
    const cloak = await import(settings.localCloakModulePath);
    return cloak.launchPersistentContext({ userDataDir: profile, headless: true, locale: settings.localLocale, timezone: settings.localTimezone });
  }
  const pw = await import(settings.playwrightCorePath || "playwright-core");
  return pw.chromium.launchPersistentContext(profile, { ...opts, executablePath: settings.localChromiumPath || undefined, timezoneId: settings.localTimezone });
}

// The profile folder, made 0700 with its KEEP beside it, and the browser on it, launched once a process.
async function contextOf(work, settings, deps) {
  if (state.context) return state.context;
  const home = path.join(work, "browser");
  const profile = path.join(home, "profile");
  fs.mkdirSync(profile, { recursive: true, mode: 0o700 });
  if (!fs.existsSync(path.join(home, "KEEP"))) fs.writeFileSync(path.join(home, "KEEP"), "this room's own browser profile: its sign-ins\n", { mode: 0o600 });
  state.launching ??= (deps.launch || launch)(settings, profile).then(async (ctx) => {
    await ctx.route("**/*", (route) => {
      let h = "";
      try {
        h = new URL(route.request().url()).hostname;
      } catch {}
      return h && isPrivateHost(h) ? route.abort("blockedbyclient") : route.continue();
    });
    ctx.on?.("page", (p) => (tabOf(p) ? null : keep(p)));
    ctx.on?.("close", () => {
      state.context = null;
      state.tabs.clear();
    });
    state.context = ctx;
    return ctx;
  }).finally(() => (state.launching = null));
  return state.launching;
}

const tabOf = (page) => [...state.tabs].find(([, p]) => p === page)?.[0];
function keep(page) {
  const id = String(state.next++);
  state.tabs.set(id, page);
  page.on?.("close", () => state.tabs.delete(id));
  return id;
}

export async function closeBrowser() {
  const ctx = state.context;
  state.context = null;
  state.tabs.clear();
  if (ctx) await ctx.close().catch(() => {});
}

// What a call answers with: the tab, its address and title, then its text as a record.
async function show(id, page, head, maxChars = READ_CHARS) {
  const body = await page.evaluate(pageText).catch(() => "");
  const title = await page.title().catch(() => "");
  const { text, truncated } = truncateSanitized(String(body ?? ""), maxChars);
  const more = truncated ? ` (the first ${maxChars} characters; read with a larger max_chars for more)` : "";
  return [head, `tab ${id}: ${page.url()}${title ? ` (${title})` : ""}${more}`, wrapWebContent(text, "web_fetch")].join("\n");
}

const listed = (cs) => cs.map((c) => `${c.kind === "field" ? c.type : c.kind} "${c.label}"${c.required ? " required" : ""}${c.value ? `: ${c.value}` : ""}${c.options ? ` (options: ${c.options.join(" | ")})` : ""}${c.submits || (c.kind !== "field" && sends(c)) ? " [sends the form]" : ""}`).join("\n");

// One call: { action, url, tab, label, nth, value, path, confirmed, max_chars }. Returns the answer's text, or { refused }.
export async function browse(args, { work, settings, deps = {} }) {
  const a = args.action;
  if (!ACTIONS.includes(a)) return { refused: `action is one of ${ACTIONS.join(", ")}` };
  if (a === "open") {
    const why = await openable(String(args.url ?? "").trim(), deps.lookup);
    if (why) return { refused: `web_browser did not open ${args.url}: ${why}.` };
    if (state.tabs.size >= MOST_TABS) return { refused: `this room has ${MOST_TABS} tabs open; close one first` };
    let ctx;
    try {
      ctx = await contextOf(work, settings, deps);
    } catch (err) {
      return { refused: `the room's browser did not start: ${String(err?.message || err).split("\n")[0].slice(0, 160)} (a second process of this room may hold its profile)` };
    }
    const page = await ctx.newPage();
    const id = tabOf(page) ?? keep(page);
    try {
      await page.goto(args.url, { waitUntil: "domcontentloaded", timeout: WAIT_MS });
    } catch (err) {
      return `tab ${id} did not load ${args.url}: ${String(err?.message || err).split("\n")[0].slice(0, 160)}`;
    }
    if (isPrivateHost(new URL(page.url()).hostname)) {
      await page.close().catch(() => {});
      return { refused: "that page went on to a private address, which never opens here; the tab is closed" };
    }
    return show(id, page, `web_browser opened ${args.url}`, args.max_chars);
  }
  const id = String(args.tab ?? "");
  const page = state.tabs.get(id);
  if (!page) return { refused: `there is no tab ${id || "named"} in this room's browser${state.tabs.size ? `; its tabs: ${[...state.tabs.keys()].join(", ")}` : "; open one first"}` };
  if (a === "close") {
    await page.close().catch(() => {});
    state.tabs.delete(id);
    return `tab ${id} closed`;
  }
  if (a === "read") return show(id, page, "web_browser read", args.max_chars);
  const controls = await page.evaluate(scan);
  if (a === "fields") return [`tab ${id}: ${page.url()}, ${controls.length} controls`, wrapWebContent(listed(controls), "web_fetch")].join("\n");
  const { c, why } = pick(controls.filter((x) => (a === "click" ? x.kind !== "field" || ["checkbox", "radio"].includes(x.type) : x.kind === "field")), args.label, args.nth);
  if (!c) return { refused: `web_browser ${a}: ${why}` };
  if (card(c) || controls.some(card) && a === "click" && (sends(c) || money(c))) return { refused: "a card field or a payment never goes through this browser: money is the owner's, on their own screen" };
  if (password(c)) return { refused: "a password is never typed here: a sign-in goes by a code or a link the person reads in their own mail, or the person signs in with the site's own app" };
  const el = page.locator(`[data-yerk="${c.i}"]`);
  if (a === "upload") {
    if (c.type !== "file") return { refused: `"${c.label}" takes no file; fields marks a file input as file` };
    const f = uploadable(args.path, work);
    if (!f.real) return { refused: `web_browser upload: ${f.why}` };
    await el.setInputFiles(f.real, { timeout: WAIT_MS });
    return `put ${path.basename(f.real)} on "${c.label}" in tab ${id}`;
  }
  if (a === "fill") {
    const v = String(args.value ?? "");
    if (c.type === "file") return { refused: `"${c.label}" takes a file: use upload` };
    if (c.type === "checkbox" || c.type === "radio") await el.setChecked(/^(?:yes|true|on|1|checked)$/i.test(v), { timeout: WAIT_MS });
    else if (c.tag === "select") {
      const want = norm(v);
      const opt = c.options.find((o) => norm(o) === want) ?? c.options.find((o) => norm(o).includes(want));
      if (!want || !opt) return { refused: `"${c.label}" has no option "${v}"; its options: ${c.options.join(" | ")}` };
      await el.selectOption({ label: opt }, { timeout: WAIT_MS });
    } else await el.fill(v, { timeout: WAIT_MS });
    const after = (await page.evaluate(scan)).find((x) => x.i === c.i);
    return `filled "${c.label}" in tab ${id}; it reads: ${after?.value ?? v}`;
  }
  // click
  if (money(c)) return { refused: "a payment never goes through this browser: money is the owner's, on their own screen" };
  if (sends(c) && args.confirmed !== true) return { refused: `"${c.label}" sends the form. Read its fields back to the person you act for, and call again with confirmed: true only once they said yes in this room.` };
  await el.click({ timeout: WAIT_MS });
  await page.waitForLoadState?.("domcontentloaded", { timeout: WAIT_MS }).catch(() => {});
  return show(id, page, `clicked "${c.label}"${sends(c) ? ", which sends the form" : ""}`, args.max_chars);
}
