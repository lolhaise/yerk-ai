// The ladder. Runs in code on every web_fetch call (tools.mjs):
//   F1  plain fetch from this machine, free                (block or JS shell -> F2)
//   F2  local headless browser on this machine, free       (a challenge -> F3, else -> L1)
//   F3  trawl's Camoufox on this machine, free, solves captchas locally (when its service runs)
//   L1  Browserbase Fetch, no proxies           (block signature -> L2)
//   L2  Browserbase Fetch, proxies on           (still walled    -> L3)
//   L3n Browserbase browser session WITHOUT proxies, pictures on (unproxied bytes are not billed)
//   L3  Browserbase browser session: proxies, captcha solving, persistent context, pictures off
//       (retried once with pictures on when it reads as a captcha, a challenge or thin)
// Site memory (local.js) picks where a remembered host's climb starts; the checks are unchanged.
// A House of Commons written question's page: F1 also makes the request for the answer the page loads after it opens
// (commons.js), and site memory never skips F1 there.
// Success returns the page with extractor "fetch-plus:<rung>"; failure names the wall and every
// rung tried. Both carry `paid`, the Browserbase calls the read paid for (tools.mjs books them).
import { plainly } from "../common.mjs";
import { BrowserbaseError, bbFetch } from "./browserbase.js";
import { writtenQuestion } from "./commons.js";
import { registrableDomain, siteGroupFor } from "./contexts.js";
import { judgePage } from "./detect.js";
import { documentKind } from "./document.js";
import { collapse, extractHtml, extractMarkdown, markdownToText, titlesOf } from "./extract.js";
import { runSessionRung, wallFromNavError } from "./l3.js";
import { closeLocalBrowser, localBrowserPresent, localBrowserRung, localBrowserState, localCooldownFor, localFetchRung, localTrawlRung, markLocalBlocked, rememberRead, siteMemoryPlan, takeLocalSlot } from "./local.js";
import { appendCallLog, hostOf, isPrivateHost, ownBrowserHost, recordUsage, resolveSettings, syncProjectUsage } from "./util.js";
import { restsFor, tellKeeper } from "../sites.mjs";

const WALL_TEXT = {
  no_key: ["No Browserbase API key is configured, so no rung could run.", "no", "Put a Browserbase key in the private folder's secrets/browserbase.key, or turn the free rungs on (localEnabled)."],
  bb_auth: ["Browserbase rejected the API key.", "no", "Check secrets/browserbase.key and that the Browserbase account is active."],
  bb_quota: ["Browserbase says the plan quota is used up.", "no", "Check the Browserbase billing page; overage may be switched off."],
  bb_unreachable: ["Browserbase's API could not be reached from this machine.", "yes", "Retry in a minute; if it persists this machine's network or Browserbase is down."],
  bb_unavailable: ["Browserbase's service answered 503 (temporarily unavailable).", "yes", "Retry shortly."],
  bb_concurrency: ["Browserbase's concurrent browser or fetch limit was hit.", "yes", "Retry shortly; another job is using the browsers."],
  bb_timeout: ["Browserbase did not answer in time.", "yes", "Retry."],
  login_required: ["The site wants a login before it shows this page.", "after login", "In an owner room, open the page in the owner's own browser with the hands plug-in; in any other room, say that the site wants a login."],
  captcha_unsolved: ["A captcha or bot challenge was still up after the browser and captcha solver ran.", "later", "Retry later, or open the page in the owner's own browser."],
  geo_blocked: ["The site says this content is not available in the proxy's region.", "maybe", "Retry with a geolocated proxy, or read it from the owner's own browser."],
  proxy_restricted: ["Browserbase's residential proxy provider refuses this site category, and the no-proxy browser also failed.", "no", "Open it in the owner's own browser."],
  timeout: ["The page did not finish loading inside the time cap.", "yes", "Retry; the site may be slow right now."],
  tls_error: ["The site's TLS certificate failed verification.", "no", "Only if the site is trusted: set allowInsecureSsl true in web.json's fetch settings."],
  dns_error: ["The hostname does not resolve.", "no", "Check the URL spelling."],
  connection_failed: ["The site refused or dropped the connection.", "yes", "Retry; the site may be down."],
  too_large: ["The page is over Browserbase Fetch's 5 MB limit and the browser rung could not read it either.", "no", "Fetch a smaller page or a specific section."],
  binary_content: ["The URL returns a binary file, not a web page.", "no", "An image: use web_image(url), then Read the file it saves; web_fetch reads a PDF or a Word file itself, and these tools read no other binary file."],
  invalid_url: ["The URL is not a public http(s) address.", "no", "Use a public http or https URL."],
  guest_choice: ["This Bookings page stayed on Microsoft's \"Sign in or continue as guest\" screen: its meeting types and open times show only after a click on Continue as guest, which only the machine's own browser (F2) makes, and no rung got past it.", "maybe", "Retry in a minute (the machine's browser may have been busy); if it stays, ask the page's owner for the open times in words."],
  empty: ["Every rung loaded the page but found no readable text.", "maybe", "The content may be inside an image, a canvas or an app that needs interaction."],
  offsite_redirect: ["A browser rung was sent off to another site by the page's scripts or its ads, and what loaded there is not this page.", "maybe", "Retry (an ad redirect is random); if the site it landed on is the page you actually want, fetch that URL directly; else open the page in the owner's own browser."],
  own_browser_only: ["This site is on the install's own-browser list (ownBrowserHosts): no rung of this tool reads it, on this machine or at Browserbase.", "no", "In an owner room, open the page in the owner's own browser with the hands plug-in; in any other room, say that this site is not read from here. Do not call web_fetch, web_image or web_browser on this site again."],
  local_skipped: ["No rung on this machine could run for this address just now.", "later", "Retry in a few minutes, or read another source."],
};

// Why no rung on this machine ran, in a room on free reads only (local_skipped, runFetchPlus `free`), by the ladder's own guard
// that skipped them; `until` the end of a rest. The same words in every room: none of them names a price.
const SKIPPED = {
  off: () => ["This machine's own rungs are off on this install (localEnabled), so no rung could run.", "no", "Read another source."],
  l3first: () => ["The install reads this site only in a Browserbase browser (l3FirstHosts), so no rung on this machine ran.", "no", "Read another source."],
  rest: (until) => [`This site refused this machine's reads, so they rest from it${Number.isFinite(new Date(until ?? NaN).getTime()) ? ` until ${new Date(until).toISOString().slice(0, 16).replace("T", " ")} UTC` : " for now"}.`, "later", "Retry after that, or read another source."],
  kept: () => ["No plain read of this site leaves this machine: one that meets the site's robot check stops every room's work there for days.", "no", "Open the page in this room's own browser, if it has one, or read another source."],
  cap: () => ["This machine's reads are at their per-minute cap, shared by every room.", "yes", "Retry in a minute."],
};
export const SKIPPED_WHY = Object.keys(SKIPPED);
export const skippedWall = (why, until) => SKIPPED[why]?.(until) ?? WALL_TEXT.local_skipped;

// The same walls as a room that is not told what a call cost reads them (tools.mjs `told`), where WALL_TEXT names a price or a bill.
const WALL_UNTOLD = {
  no_key: ["No Browserbase API key is configured, so no rung could run.", "no", "Put a Browserbase key in the private folder's secrets/browserbase.key, or turn this machine's own rungs on (localEnabled)."],
  bb_quota: ["Browserbase says its limit for this account is used up.", "no", "Read another source, or tell the owner, who can see to it at Browserbase."],
};
export const WALLS = Object.keys(WALL_TEXT);

// A Microsoft Bookings page is read as a guest (need 21, 2026-10-24): every share link Microsoft makes for a Bookings
// with me page carries `anonymous` (.../bookwithme/user/<id>@<domain>?anonymous&ep=pcard), and the same page without it
// sends a reader to Microsoft's sign-in, so every rung met login_required on a page anyone may book. The flag goes
// first when it is missing, as Microsoft writes it; the page's owner still decides, and a guest view that asks for a
// sign-in is named as such. Hosts: Outlook's (office.com, office365.com and the government cloud's) and cloud.microsoft.
// Read live on 2026-11-02, the flagged page opens on "Sign in or continue as guest", and its meeting types and open
// times show only after a click on "Continue as guest": F2 makes it (local.js continueAsGuest), and a read that is
// still that screen is no answer at any rung (guest_choice; L3's short-page rule took it for one).
const BOOKINGS_HOSTS = ["office.com", "office365.com", "office365.us", "cloud.microsoft"];

// The guest view went on to a sign-in: no saved login is the way to a page Microsoft shows a guest that way.
const BOOKINGS_SIGNIN = ["This Bookings page went to Microsoft's sign-in even in its guest view (anonymous).", "no", "Ask the page's owner for the share link of a public meeting type, or for the open times in words."];

export function isBookingsPage(url) {
  try {
    const u = new URL(url);
    const h = u.hostname.toLowerCase();
    return BOOKINGS_HOSTS.some((d) => h === d || h.endsWith(`.${d}`)) && /^\/bookwithme\//i.test(u.pathname);
  } catch {
    return false;
  }
}

// The guest choice screen's own words; the guest view past it has no such line.
export function onGuestChoice(text) {
  return /\bcontinue as guest\b/i.test(String(text ?? ""));
}

export function bookingsGuestUrl(url) {
  if (!isBookingsPage(url)) return url;
  const u = new URL(url);
  const q = u.search.slice(1);
  if (q.split("&").some((kv) => kv.split("=")[0].toLowerCase() === "anonymous")) return url;
  u.search = `?anonymous${q ? `&${q}` : ""}`;
  return u.toString();
}

export function wallFromBbError(err) {
  if (!(err instanceof BrowserbaseError)) return "bb_unreachable";
  switch (err.kind) {
    case "auth": return "bb_auth";
    case "quota": return "bb_quota";
    case "concurrency": return "bb_concurrency";
    case "unavailable": return "bb_unavailable";
    case "timeout": return "bb_timeout";
    case "unreachable": return "bb_unreachable";
    case "too_large": return "too_large";
    case "tls": return "tls_error";
    case "target_timeout": return "timeout";
    default: return `bb_${err.kind}${err.httpStatus ? `_${err.httpStatus}` : ""}`;
  }
}

function wallFromVerdict(verdict, why, status) {
  switch (verdict) {
    case "challenge": return "captcha_unsolved";
    case "login": return "login_required";
    case "geo": return "geo_blocked";
    case "not_found": return `http_${status || 404}`;
    case "blocked": return typeof status === "number" && status >= 400 ? `http_${status}` : "blocked";
    case "http_error": return `http_${status}`;
    case "thin": return why === "empty" ? "empty" : "thin";
    default: return verdict;
  }
}

export function describeWall(wall, told = false) {
  if (WALL_TEXT[wall]) return (!told && WALL_UNTOLD[wall]) || WALL_TEXT[wall];
  const http = /^http_(\d{3})$/.exec(wall);
  if (http) {
    const code = Number(http[1]);
    if (code === 404 || code === 410) return [`The site answered HTTP ${code}: the page does not exist.`, "no", "Check the URL."];
    return [`The site answered HTTP ${code} on every rung.`, code === 429 || code >= 500 ? "later" : "maybe", "Retry later, or open it in the owner's own browser."];
  }
  return [`The ladder ended on "${wall}".`, "maybe", "Retry, or open it in the owner's own browser."];
}

// The clock on reading a page a Browserbase rung brought (extractHtml's `clockMs`): what the climb has left, so a slow page's
// answer still comes inside the room's limit, which stands 10 s past the climb (tools.mjs `capMs`): 5 s at the least, and the
// plain-text read's 3 s after them. The free rungs keep 15 s of the climb and more for what follows, and need none.
const readMs = (left) => Math.max(5000, left());

// ---- one Fetch rung (L1 or L2) ----------------------------------------------
async function fetchRung({ rung, url, proxies, timeoutMs, settings, apiKey, extractMode, signal, fetchImpl, left }) {
  const t0 = Date.now();
  let format = settings.fetchFormat;
  let res;
  let tries = 0;
  for (;;) {
    tries++;
    try {
      recordUsage(settings, { fetchCalls: 1, ...(proxies ? { fetchProxiedCalls: 1 } : {}) });
      res = await bbFetch({ base: settings.apiBaseUrl, apiKey, url, proxies, format, allowInsecureSsl: settings.allowInsecureSsl, timeoutMs, signal, fetchImpl });
      break;
    } catch (err) {
      if (signal?.aborted) throw err;
      if (err?.kind === "format" && format === "markdown") {
        format = "raw"; // markdown not enabled for this project, or not convertible: fall back to raw
        continue;
      }
      if (err?.kind === "concurrency" && tries < 2) {
        await new Promise((r) => setTimeout(r, 1200));
        continue;
      }
      const wall = wallFromBbError(err);
      const fatal = ["bb_auth", "bb_quota", "bb_unreachable"].includes(wall);
      const toL3 = ["too_large", "timeout", "bb_timeout", "bb_unavailable", "bb_concurrency"].includes(wall);
      return { rung, ok: false, wall, outcome: wall, ms: Date.now() - t0, fatal, next: fatal ? "stop" : toL3 ? "L3" : wall === "tls_error" ? "stop" : "L3" };
    }
  }
  if (proxies) recordUsage(settings, { proxyBytesEst: res.responseBytes + 1024 });
  const paid = { billed: true, bytes: res.responseBytes + 1024 }; // a Fetch call Browserbase answered, for the spend row
  const status = res.statusCode;
  const ctype = String(res.contentType || res.headers?.["content-type"] || res.headers?.["Content-Type"] || "").toLowerCase();
  // The Fetch API does not report the post-redirect URL, so finalUrl stays the requested one.
  const finalUrl = url;
  if (res.encoding === "base64") {
    const bytes = Buffer.from(String(res.content ?? ""), "base64");
    const kind = status >= 200 && status < 400 ? documentKind(bytes) : ""; // a PDF or a Word file (need 87), as F1 keeps one
    if (kind) return { rung, ok: true, status, finalUrl, ctype, ex: { content: "" }, document: { kind, buf: bytes }, ms: Date.now() - t0, outcome: "ok", ...paid };
    return { rung, ok: false, wall: "binary_content", outcome: `binary:${ctype.split(";")[0] || "unknown"}`, status, ms: Date.now() - t0, next: "stop", ...paid };
  }
  const content = typeof res.content === "string" ? res.content : JSON.stringify(res.content ?? "", null, 2);
  const isHtml = /html|xml/.test(ctype) || (!ctype && /^\s*</.test(content));
  let ex;
  if (format === "markdown" && !/^\s*</.test(content)) ex = extractMarkdown(content, { extractMode });
  else if (isHtml) ex = await extractHtml(content, { url: finalUrl, extractMode, clockMs: readMs(left) });
  else {
    // JSON, plain text, markdown served by the site: pass through as-is.
    const text = collapse(content);
    ex = { title: undefined, content: /json/.test(ctype) ? content : text, visibleText: text, articleChars: text.length, extractor: /json/.test(ctype) ? "json" : "raw", htmlLength: content.length, scriptCount: 0, hasPasswordInput: false, noscriptText: "" };
  }
  const judged = judgePage({ status, html: isHtml ? content : "", finalUrl, ex, minVisibleChars: isHtml || format === "markdown" ? settings.minVisibleChars : 0, hardFloor: isHtml ? settings.minVisibleCharsHard : 0 });
  const ms = Date.now() - t0;
  if (judged.verdict === "ok") return { rung, ok: true, status, finalUrl, ctype, ex, ms, outcome: "ok", ...paid };
  const wall = wallFromVerdict(judged.verdict, judged.why, status);
  let next;
  if (judged.verdict === "not_found") next = "stop";
  else if (judged.verdict === "blocked" || judged.verdict === "challenge" || judged.verdict === "geo") next = rung === "L1" ? "L2" : "L3";
  else if (judged.verdict === "thin") next = rung === "L1" && !(settings.skipL2ForJsShell && judged.why === "js_shell") ? "L2" : "L3";
  else next = "L3"; // login, http_error
  const partial = ex?.content && String(ex.content).trim() && judged.verdict === "thin" ? { status, finalUrl, ctype, ex } : undefined;
  return { rung, ok: false, wall, outcome: `${judged.verdict}${judged.why ? `:${judged.why}` : ""}`, status, ms, next, partial, ...paid };
}

// ---- L3 ---------------------------------------------------------------------
async function sessionRung({ url, hostname, settings, apiKey, projectId, extractMode, budgetMs, signal, fetchImpl, blockPictures = false, proxies, left }) {
  const t0 = Date.now();
  const run = await runSessionRung({ base: settings.apiBaseUrl, apiKey, projectId, url, hostname, settings, budgetMs, signal, fetchImpl, blockPictures, proxiesOverride: proxies });
  const ms = Date.now() - t0;
  const extra = { ctxNote: run.ctxNote, proxies: run.proxies, proxyRetry: run.proxyRetry, driver: run.page?.driver, pictures: blockPictures ? "off" : "on", settled: run.settled, captchaSeen: Boolean(run.page?.captcha?.started), billed: Boolean(run.sessionId), seconds: run.sessionSeconds || 0, bytes: run.proxyBytesEst || 0, ...(run.first ? { first: { seconds: run.first.sessionSeconds || 0, bytes: run.first.proxyBytesEst || 0 } } : {}) };
  if (run.error) {
    const wall = run.error instanceof BrowserbaseError ? wallFromBbError(run.error) : "nav_error";
    return { rung: "L3", ok: false, wall, outcome: `session:${wall}`, ms, ...extra };
  }
  if (!run.page) return { rung: "L3", ok: false, wall: "nav_error", outcome: `driver:${(run.driveError || "failed").slice(0, 80)}`, ms, ...extra };
  const p = run.page;
  if (p.navError && !p.html) {
    const wall = wallFromNavError(p.navError);
    return { rung: "L3", ok: false, wall, outcome: `nav:${wall}`, status: p.status, ms, ...extra };
  }
  let ex = await extractHtml(p.html || "", { url: p.finalUrl || url, extractMode, clockMs: readMs(left) });
  // Rendered innerText beats a weak Readability pass on app-like pages.
  const inner = collapse(p.innerText || "");
  if (inner.length > (ex.articleChars || 0) * 1.5 && inner.length > 200) {
    ex = { ...ex, content: extractMode === "text" ? inner : inner.split("\n").filter(Boolean).join("\n\n"), articleChars: inner.length, extractor: "innertext" };
  }
  const judged = judgePage({ status: p.status, html: p.html || "", finalUrl: p.finalUrl || url, ex, minVisibleChars: settings.minVisibleChars, hardFloor: settings.minVisibleCharsHard });
  let verdict = judged.verdict;
  // render_empty (2026-09-28): a client-side app that rendered WITHOUT its data leaves a title such as
  // "undefined | <shop name>" and only footer/legal boilerplate as text (a retailer's product pages, 70 KB,
  // zero product words). Boilerplate clears every char floor, so the title is the tell; not a read.
  // v2 (2026-09-28 19:5x): test EVERY title candidate, not the first truthy one. On that retailer the live
  // document.title is "General PDP Template | <shop>" while the extracted <title>/og:title reads
  // "undefined | <shop>"; `p.title || ex.title` picked the former and the 04:12 proof stayed red.
  const titleCandidates = [p.title, ex.title, ...titlesOf(p.html)];
  if (titleCandidates.some((t) => /^\s*(undefined|null|\[object Object\])\b/i.test(String(t || "")) || /^\s*General PDP Template\b/i.test(String(t || "")))) {
    return { rung: "L3", ok: false, wall: "empty", outcome: "thin:render_empty", status: p.status, ms, ...extra };
  }
  if (p.captcha?.started && !p.captcha?.finished) verdict = "challenge";
  if (p.challengeWait?.timedOut && verdict !== "ok") verdict = verdict === "thin" ? "challenge" : verdict;
  // Last rung: a short but real page is still an answer.
  if (verdict === "ok" || (verdict === "thin" && ex.content && String(ex.content).trim())) {
    return { rung: "L3", ok: true, status: p.status, finalUrl: p.finalUrl || url, ctype: "text/html", ex, ms, outcome: verdict === "ok" ? "ok" : "ok:short", short: verdict !== "ok", ...extra };
  }
  const wall = wallFromVerdict(verdict, judged.why, p.status);
  return { rung: "L3", ok: false, wall: wall === "thin" ? "empty" : wall, outcome: `${verdict}${judged.why ? `:${judged.why}` : ""}`, status: p.status, ms, ...extra };
}

// ---- result shapes ------------------------------------------------------------
function trail(attempts) {
  return attempts.map((a) => `${a.rung}:${a.outcome}`).join(",");
}

function rungLabel(a, told) {
  const note = plainly(a.ctxNote ?? "", { told }); // Browserbase's refusal of a saved browser context, by its kind
  if (a.rung === "F1") return "F1 local fetch from this machine";
  if (a.rung === "F2") return "F2 local browser on this machine";
  if (a.rung === "F3") return "F3 trawl (Camoufox) on this machine";
  if (a.rung === "L1") return "L1 Browserbase Fetch";
  if (a.rung === "L2") return "L2 Browserbase Fetch + proxies";
  if (a.rung === "L3n") return `L3n browser session without proxies + captcha solver, pictures on${note ? ` (${note})` : ""}`;
  return `L3 browser session${a.proxies ? " + proxies" : ""} + captcha solver${a.pictures === "off" ? ", pictures off" : ""}${note ? ` (${note})` : ""}${a.proxyRetry ? ", retried without proxies" : ""}`;
}

// The Browserbase calls a read paid for, one per billed rung: tools.mjs books each as a spend row. A session retried
// without proxies carries the refused proxied one as `first` (l3.js runSessionRung), booked as its own row before it.
function paidRungs(attempts) {
  return attempts.flatMap((a) => [
    ...(a.first ? [{ rung: a.rung, proxies: true, seconds: a.first.seconds, bytes: a.first.bytes }] : []),
    ...(a.billed ? [{ rung: a.rung, proxies: a.rung === "L2" || (/^L3/.test(a.rung) && a.proxies === true), seconds: a.seconds || 0, bytes: a.bytes || 0 }] : []),
  ]);
}

function successPayload({ url, win, attempts, extractMode, startedAt }) {
  const text = String(win.ex.content ?? "");
  const climbed = attempts.length > 1;
  const warnings = [];
  if (climbed) warnings.push(`fetch-plus read this at ${win.rung} after ${trail(attempts.slice(0, -1))}`);
  if (win.outcome === "ok:not_there") warnings.push("fetch-plus: the site answered that this page does not exist, in its own words below"); // local.js judgeRendered
  else if (win.short) warnings.push("fetch-plus: the rendered page is short; it may be partial");
  if (isBookingsPage(url)) warnings.push(`fetch-plus read this Bookings page as a guest, in the anonymous view its share links open, with no sign-in${win.guest === "clicked" ? ", past its Continue as guest button" : ""}`); // the gate in runFetchPlus keeps its choice screen out of here
  // A written question (need 37): F1 asks for the answer the page loads after it opens (commons.js); no other rung can.
  if (win.answers) warnings.push(win.answers.note);
  else if (writtenQuestion(win.finalUrl || url)) warnings.push(`this is a House of Commons written question: its answer loads after the page opens and only the plain read from this machine (F1) asks for it, so this read at ${win.rung} may hold the question alone`);
  return {
    url,
    finalUrl: win.finalUrl || url,
    status: typeof win.status === "number" ? win.status : 200,
    ...(win.ctype ? { contentType: win.ctype.split(";")[0].trim() } : {}),
    ...(win.ex.title ? { title: win.ex.title } : {}),
    extractor: `fetch-plus:${win.rung}`,
    extractMode,
    text,
    rawLength: text.length,
    tookMs: Date.now() - startedAt,
    fetchedAt: new Date().toISOString(),
    ...(warnings.length ? { warning: warnings.join("; ") } : {}),
    ...(win.document ? { document: win.document } : {}), // a PDF or a Word file's kind and bytes, which tools.mjs reads
    paid: paidRungs(attempts),
  };
}

// `free`: the climb of a room on free reads only stopped where the rungs that book a spend row start (runFetchPlus); its
// payload says so (`free`, tools.mjs adds the room's one line), and no Ceiling line speaks of rungs it never had.
function failurePayload({ url, wall, attempts, extractMode, startedAt, host, partial, hopeless, told, free }) {
  const [what, retry, next] = /^login(_required)?$/.test(wall) && isBookingsPage(url) ? BOOKINGS_SIGNIN : wall === "local_skipped" && free ? skippedWall(free.why, free.until) : describeWall(wall, told); // a free rung names it login
  const lastStatus = [...attempts].reverse().find((a) => typeof a.status === "number")?.status;
  const off = attempts.filter((a) => a.offsite);
  const lines = [
    `fetch-plus could not read this page. wall=${wall} host=${host} rungs=${trail(attempts) || "none"} retry=${retry}${off.length ? ` offsite=${[...new Set(off.map((a) => a.offsite))].join(",")}` : ""}`,
    "",
    `What stopped it: ${what}`,
    `Rungs tried: ${attempts.length ? attempts.map((a) => `${rungLabel(a, told)} -> ${a.outcome}${typeof a.status === "number" ? ` (HTTP ${a.status})` : ""}, ${a.ms} ms`).join("; ") : "none"}.`,
    `Next move: ${next}`,
  ];
  if (off.length) lines.push(`Off-site landing: ${off.map((a) => `${a.rung} was sent to ${a.landed}`).join("; ")}. Refused: an ad or script redirect, not this page; none of its text is in this answer.`);
  if (hopeless && !free) lines.push(`Ceiling: two ${told ? "free rungs" : "rungs"} met the same ${hopeless.kind} wall, so the fetch rungs L1 and L2 were skipped and the call was capped at ${hopeless.seconds} s (hopelessMaxSeconds).`);
  if (partial?.ex?.content) {
    lines.push("", "Partial text from the best rung (short, may be a stub):", "", String(partial.ex.content).slice(0, 4000));
  }
  const text = lines.join("\n");
  return {
    url,
    finalUrl: partial?.finalUrl || url,
    status: typeof lastStatus === "number" ? lastStatus : 0,
    contentType: "text/plain",
    title: `fetch-plus: ${wall}`,
    extractor: `fetch-plus:failed:${wall}`,
    extractMode,
    text: extractMode === "text" ? markdownToText(text) : text,
    rawLength: text.length,
    tookMs: Date.now() - startedAt,
    fetchedAt: new Date().toISOString(),
    warning: `fetch-plus wall=${wall} rungs=${trail(attempts) || "none"}`,
    paid: paidRungs(attempts),
    ...(free ? { free: true } : {}),
  };
}

function pickWall(attempts) {
  if (attempts.some((a) => a.wall === "own_browser_only")) return "own_browser_only"; // a hop or a landing on the install's list ended it
  const last = attempts[attempts.length - 1];
  const l3 = attempts.find((a) => a.rung === "L3") || attempts.find((a) => a.rung === "L3n");
  // The ladder stopped because Browserbase refused (auth, quota, unreachable): name that,
  // not the site's wall from an earlier rung, so a billing or key problem is never hidden.
  if (last?.fatal && /^bb_/.test(last.wall)) return last.wall;
  // L3 reached the site: its finding is the most informed one.
  if (l3 && !/^bb_|^nav_error$/.test(l3.wall)) return l3.wall;
  // L3 never started because Browserbase itself failed or refused (outage, concurrency,
  // quota, auth): that is what stopped the ladder. Naming the earlier rung's captcha here
  // would say a solver ran when none did, and would hide a quota or billing problem.
  if (l3 && /^bb_/.test(l3.wall)) return l3.wall;
  const order = ["guest_choice", "login_required", "captcha_unsolved", "geo_blocked", "offsite_redirect", "proxy_restricted", "tls_error", "dns_error", "too_large", "binary_content"];
  for (const w of order) if (attempts.some((a) => a.wall === w)) return w;
  const http = [...attempts].reverse().find((a) => /^http_\d{3}$/.test(a.wall));
  if (http) return http.wall;
  const blocked = [...attempts].reverse().find((a) => a.wall === "blocked");
  if (blocked) return typeof blocked.status === "number" ? `http_${blocked.status}` : "blocked";
  return last?.wall === "thin" ? "empty" : last?.wall || "empty";
}

// A local rung was refused (not merely given a JS shell): this host should rest the home line.
function isLocalBlock(a) {
  return a?.verdict === "challenge" || a?.verdict === "blocked" || a?.status === 429 || a?.status === 403;
}

// Off-site landing (OpenClaw's fetch-plus, 2026-11-08): the HTTP redirect chain is the only redirect authority. F1
// follows a site's HTTP redirects by hand (local.js fetchPublicOnly), so where it lands is the site's own answer, as is
// the URL asked for; a browser rung (F2, F3, L3n, L3) that ends on any other registrable domain was moved by the page's
// scripts or its ads, and what it read there is not this page. The case: a near-empty classifieds search page read thin
// at F1, F2 rendered it, an ad sent the tab to another domain, and a scareware page came back as the page asked for
// (status 200, extractor F2, nothing flagged the domain), then site memory remembered F2 for that site. Hosts of one site
// group (contexts.js: x.com, twitter.com, t.co) are one site. The refused rung keeps none of the landing's text, and
// keeps its spend fields: Browserbase bills a session wherever it landed, and paidRungs books it.
function siteOf(hostname, settings) {
  const h = String(hostname || "").toLowerCase();
  const domain = registrableDomain(h);
  const group = siteGroupFor(h, settings);
  return { domain, group: group && group !== h && group !== domain ? group : null };
}

function offsiteLanding({ url, finalUrl, allowed, settings }) {
  const to = hostOf(finalUrl || "");
  if (!to) return null;
  const land = siteOf(to, settings);
  if (allowed.has(land.domain)) return null;
  const from = siteOf(hostOf(url), settings);
  if (land.group && land.group === from.group) return null;
  return land.domain;
}

function refuseOffsite(r, to) {
  let landed = String(r.finalUrl || "");
  try {
    const u = new URL(landed);
    landed = `${u.origin}${u.pathname}`; // no query string: an ad landing's tracking is not worth repeating
  } catch {}
  return { rung: r.rung, ok: false, wall: "offsite_redirect", verdict: "offsite", outcome: `offsite:${to}`, offsite: to, landed: landed.slice(0, 120), status: r.status, ms: r.ms, phases: r.phases, ctxNote: r.ctxNote, proxies: r.proxies, proxyRetry: r.proxyRetry, pictures: r.pictures, driver: r.driver, ...(r.billed ? { billed: true, seconds: r.seconds, bytes: r.bytes } : {}), ...(r.first ? { first: r.first } : {}) };
}

// A browser rung (F2, F3, L3n, L3) that landed on a host of the install's own-browser list (util.js ownBrowserHost): that
// one request was made, and nothing after it is. Its text is dropped and the climb ends own_browser_only; a session's
// spend fields are kept, as refuseOffsite keeps them. L1 and L2 cannot report where they landed (fetchRung), so a URL
// off the list that redirects to a listed host is followed unseen there.
function refuseOwn(r) {
  return { rung: r.rung, ok: false, wall: "own_browser_only", verdict: "own_browser", outcome: "landed:own_browser_only", next: "stop", status: r.status, ms: r.ms, phases: r.phases, ctxNote: r.ctxNote, proxies: r.proxies, proxyRetry: r.proxyRetry, pictures: r.pictures, driver: r.driver, ...(r.billed ? { billed: true, seconds: r.seconds, bytes: r.bytes } : {}), ...(r.first ? { first: r.first } : {}) };
}

// ---- entry -----------------------------------------------------------------------
// A challenge's kind, for the hopeless rule: Cloudflare's title, script and Turnstile markers are one wall.
const CHALLENGE_FAMILY = { challenge_title: "cloudflare", turnstile: "cloudflare" };

function challengeKind(a) {
  if (a?.verdict !== "challenge") return null;
  const why = String(a.outcome || "").split(":")[1] || "challenge";
  return CHALLENGE_FAMILY[why] || why;
}

export async function runFetchPlus(args, ctx, executionContext = {}, deps = {}) {
  const startedAt = Date.now();
  const signal = executionContext?.signal;
  signal?.throwIfAborted?.();
  const settings = resolveSettings(ctx?.config, deps.settingsOverrides);
  const clock = () => (typeof settings._now === "function" ? settings._now() : Date.now()); // test seam, as local.js nowOf: budgets and the ledger's ms follow it
  const startedTick = clock();
  const fetchImpl = deps.fetchImpl || fetch;
  const url = bookingsGuestUrl(typeof args?.url === "string" ? args.url.trim() : ""); // a Bookings page as a guest, every rung
  const extractMode = args?.extractMode === "text" ? "text" : "markdown";
  const host = hostOf(url) || "invalid";
  const attempts = [];
  let partial;
  // A Bookings page (need 21): F2 is told to take its guest step, and a rung's read that is still the guest choice
  // screen is no answer; once F2 has clicked, or met that screen, the climb stops: no paid rung clicks.
  const bookings = isBookingsPage(url);
  const guestGate = (r) => {
    if (!bookings || !r) return r;
    const text = r.ex?.content ?? r.partial?.ex?.content;
    if (r.guest === "stuck" || (r.guest !== "clicked" && onGuestChoice(text))) return { ...r, ok: false, wall: "guest_choice", outcome: "guest_choice", next: "stop", partial: r.partial || (String(text ?? "").trim() ? { status: r.status, finalUrl: r.finalUrl, ctype: r.ctype || "text/html", ex: r.ex } : undefined) };
    return r.rung === "F2" && r.guest && !r.ok ? { ...r, next: "stop" } : r;
  };

  let creds = {};
  let memPlan = null; // site memory's plan for this host: { start, bb, probe, remembered }
  let hopeless = null; // the challenge kind two free rungs met (2026-10-21): L1 and L2 skipped, the call capped at hopelessMaxSeconds
  const finish = (result, wall) => {
    appendCallLog(settings, {
      host,
      rung: result.ok ? result.rung : "none",
      outcome: result.ok ? "ok" : "fail",
      ...(wall ? { wall } : {}),
      status: typeof result.status === "number" ? result.status : null,
      ms: clock() - startedTick,
      rungs: trail(attempts),
      ...(memPlan ? { mem: `${memPlan.start}/${memPlan.bb}${memPlan.probe ? "/retry" : ""}` } : {}),
      ...(hopeless ? { hopeless, cap: settings.hopelessMaxSeconds } : {}),
      ...(result.answers ? { answers: result.answers.outcome } : {}), // a written question's answer (commons.js)
      // Off-site landings refused this call (2026-11-08): rung and the registrable domain it was sent to.
      ...(attempts.some((a) => a.offsite) ? { offsite: attempts.filter((a) => a.offsite).map((a) => `${a.rung}:${a.offsite}`).join(",") } : {}),
      // The F2 split in ms (local.js phases, 2026-10-21): numbers only, so the next measurement reads off this log.
      ...(attempts.find((a) => a.rung === "F2" && a.phases) ? { f2: attempts.find((a) => a.rung === "F2").phases } : {}),
    });
    rememberRead(settings, host, { win: result.ok ? result.rung : null, plan: memPlan, url });
    if (attempts.some((a) => /^L[12]$/.test(a.rung))) syncProjectUsage(settings, creds, fetchImpl);
  };
  // A room on free reads only (tools.mjs, common.mjs where's `free`): the climb runs as before up to the first rung that books
  // a spend row (L1, L2, L3n, L3, whichever the ladder, site memory, bbFetchAfterLocal or the hopeless rule picked) and ends
  // there with the wall the rungs on this machine met, `stop` on its payload; tools.mjs hands it no Browserbase key either.
  const free = executionContext?.free === true;
  const fail = (wall, stop) => {
    finish({ ok: false, status: attempts.at(-1)?.status }, wall);
    return failurePayload({ url, wall, attempts, extractMode, startedAt, host, partial, told: executionContext?.told === true, hopeless: hopeless ? { kind: hopeless, seconds: settings.hopelessMaxSeconds } : null, free: stop });
  };

  let parsed;
  try {
    parsed = new URL(url);
  } catch {
    return fail("invalid_url");
  }
  if (!/^https?:$/.test(parsed.protocol) || (settings.blockPrivateHosts && isPrivateHost(parsed.hostname))) return fail("invalid_url");
  // ownBrowserHosts (util.js ownBrowserHost): a site the install reads only in the owner's own browser gets no rung, free or
  // Browserbase, before the key's check, site memory, the keeper's pause, the cooldown and the rate slot: nothing is asked
  // of it, nothing of this machine's state changes, and the call log's row (an empty trail) is all it leaves.
  if (ownBrowserHost(settings, parsed.hostname)) return fail("own_browser_only");

  creds = deps.credentials || {}; // the keys, read by tools.mjs from the private folder's secrets
  // The free rungs need no key; a missing key stops the ladder only where Browserbase starts.
  if (!creds.apiKey && !settings.localEnabled) return free ? fail("local_skipped", { why: "off" }) : fail("no_key");

  // The caller's cap on the whole climb, when it is the tighter one (tools.mjs: 10 s inside the room's limit on this server).
  let total = Math.min(settings.totalMaxSeconds * 1000, executionContext?.capMs || Infinity);
  const left = () => total - (clock() - startedTick);
  const common = { url, settings, apiKey: creds.apiKey, extractMode, signal, fetchImpl, left };

  // l3FirstHosts (2026-09-27): sites that serve a JavaScript shell with enough boilerplate to pass every
  // text check (a retailer's product pages: a 70 KB "General PDP Template" whose only text is the
  // footer and the mega-menu) start at the real browser; L1 and L2 cannot render them.
  const hostLc = parsed.hostname.toLowerCase();
  // Off-site landing guard (2026-11-08, offsiteLanding above): the registrable domains a rung may land
  // on are the URL's own and wherever F1's HTTP redirect chain ended (admit); a browser rung that ends
  // anywhere else comes back refused (guard), its text dropped, and the ladder goes on without it.
  const allowed = new Set([registrableDomain(hostLc)]);
  const admit = (u) => {
    const d = registrableDomain(hostOf(u || ""));
    if (d) allowed.add(d);
  };
  // A landing on a host of the install's own-browser list ENDS the climb there (refuseOwn), whatever the rung read.
  const guard = (r) => {
    if (ownBrowserHost(settings, hostOf(r?.finalUrl || r?.partial?.finalUrl || ""))) return refuseOwn(r);
    const to = r?.ok ? offsiteLanding({ url, finalUrl: r.finalUrl, allowed, settings }) : null;
    return to ? refuseOffsite(r, to) : r;
  };
  const l3First = settings.l3FirstHosts.some((h) => hostLc === h || hostLc.endsWith("." + h));
  let next = "L3";

  // F1 and F2 (2026-10-19): free, from this machine on its own connection. Skipped for l3FirstHosts,
  // for a host that blocked them inside localCooldownHours, and past the rate cap; then the
  // Browserbase ladder runs as before. After a real local wall the paid ladder starts at L1 (the
  // default, bbFetchAfterLocal true: in October L1 read Etsy and LinkedIn pages the free rungs
  // missed in the replay, and Fetch calls stay inside the included 1,000) or straight at L3.
  // Site memory (phase 2, local.js): a remembered free step (F2, F3) skips the cheaper free steps,
  // and a remembered Browserbase step (L3n, L3) skips L1 and L2 once Browserbase is reached; L3
  // (proxies needed last time) also skips L3n. The home guards still apply on top.
  memPlan = siteMemoryPlan(settings, hostLc, url); // per host + path class since 2026-10-22 (local.js pathClass)
  const memBb = memPlan?.bb === "L3n" || memPlan?.bb === "L3" ? "L3" : "L1";
  const proxiesNeeded = memPlan?.bb === "L3";
  const memSkipF1 = (memPlan?.start === "F2" || memPlan?.start === "F3") && !writtenQuestion(url); // only F1 reads a written question's answer
  const memSkipF2 = memPlan?.start === "F3";
  let bbFrom = memBb;
  // Hopeless (2026-10-21): two free rungs of THIS call met the same challenge kind (F1 and F2, or F2 and F3).
  // L1 and L2 are fetches: they cannot run a challenge's JavaScript or solve a captcha, so they are skipped,
  // Browserbase starts at the solver rung, and the whole call is capped at hopelessMaxSeconds from its start.
  // The home guards (cooldown, rate cap) are untouched, and a call that starts inside a cooldown keeps the
  // 2026-10-19 ladder from L1 (October's L1 read Etsy and LinkedIn pages the free rungs had missed).
  const capHopeless = (kind) => {
    hopeless = kind;
    bbFrom = "L3";
    total = Math.min(total, settings.hopelessMaxSeconds * 1000);
  };
  // The keeper for outside sites (../sites.mjs, deps.keeper): a host whose family is paused or kept rests from this machine as a
  // host in local cooldown does, and a local rung's challenge or 429 on a family's host is told beside markLocalBlocked, never waited on.
  const rests = settings.localEnabled && !l3First ? restsFor(deps.keeper, hostLc, clock()) : null;
  const told = (a) => tellKeeper(deps.keeper, url, a?.verdict === "challenge" ? "challenge" : a?.status === 429 ? "429" : "", a?.rung || "", clock());
  const cool = rests ? { until: rests.pausedUntil, skip: "all", why: `keeper:${rests.family}`, kept: rests.kept } : settings.localEnabled && !l3First ? localCooldownFor(settings, hostLc) : null;
  if (cool?.skip === "all") bbFrom = settings.bbFetchAfterLocal ? memBb : "L3";
  const capped = settings.localEnabled && !l3First && cool?.skip !== "all" ? takeLocalSlot(settings, hostLc) : "off";
  if (!capped) {
    let f1;
    if (cool?.skip !== "F1" && cool?.skip !== "F12" && !memSkipF1) {
      f1 = guestGate(await localFetchRung({ url, settings, extractMode, signal, timeoutMs: Math.max(2000, Math.min(settings.localFetchTimeoutMs, left() - 20000)), fetchImpl: deps.localFetchImpl || fetch }));
      admit(f1.finalUrl || f1.partial?.finalUrl); // F1 followed the site's HTTP redirects by hand: its landing is the site's own
      attempts.push(f1);
      if (f1.ok) {
        finish(f1);
        return successPayload({ url, win: f1, attempts, extractMode, startedAt });
      }
      partial = f1.partial || partial;
      if (f1.next === "stop") return fail(pickWall(attempts));
    }
    let f2;
    // A login verdict (2026-12-02) tries the free browser first, as any other wall does. Until then it went straight
    // to L3, "the saved login lives in the site's Browserbase context": amazon.ca's product pages (15,000 chars of
    // page, a thin article, "Sign in to continue" in a widget) read as a wall at F1, and each was a paid read with
    // no login anywhere. A host whose context holds a login the owner made belongs in l3FirstHosts.
    if (settings.localBrowserEnabled && (deps.localBrowserRung || localBrowserPresent(settings)) && cool?.skip !== "F12" && !memSkipF2 && left() > 20000) {
      f2 = guard(guestGate(await (deps.localBrowserRung || localBrowserRung)({ url, settings, extractMode, signal, budgetMs: Math.min(settings.localBrowserMaxSeconds * 1000, left() - 15000), guest: bookings })));
      attempts.push(f2);
      if (f2.ok) {
        if (f1 && isLocalBlock(f1)) markLocalBlocked(settings, hostLc, f1.outcome, "F1"), told(f1);
        finish(f2);
        return successPayload({ url, win: f2, attempts, extractMode, startedAt });
      }
      partial = f2.partial || partial;
      if (f2.next === "stop") return fail(pickWall(attempts));
      if (!f2.skipped && f2.wall !== "local_launch") bbFrom = settings.bbFetchAfterLocal ? memBb : "L3";
      if (f1 && challengeKind(f1) && challengeKind(f1) === challengeKind(f2)) capHopeless(challengeKind(f2));
    }
    // F3: a challenge the stealth browser did not pass goes to trawl's Camoufox, which solves
    // captchas on this machine. The idle CloakBrowser closes first: one local browser at a time.
    const walled = (f2 && (f2.verdict === "challenge" || f2.verdict === "blocked")) || cool?.skip === "F12" || memSkipF2;
    if (settings.localTrawlEnabled && walled && left() > 25000) {
      if (localBrowserState().active === 0) await closeLocalBrowser();
      const f3 = guard(guestGate(await localTrawlRung({ url, settings, extractMode, signal, budgetMs: Math.min(settings.localTrawlMaxSeconds * 1000, left() - 20000), fetchImpl: deps.trawlFetchImpl || fetch })));
      if (!f3.skipped) attempts.push(f3);
      if (f3.next === "stop") return fail(pickWall(attempts));
      if (f3.ok) {
        if (f2 && isLocalBlock(f2)) markLocalBlocked(settings, hostLc, f2.outcome, "F12"), told(f2);
        finish(f3);
        return successPayload({ url, win: f3, attempts, extractMode, startedAt });
      }
      partial = f3.partial || partial;
      if (!hopeless && !f3.skipped && f2 && challengeKind(f2) && challengeKind(f2) === challengeKind(f3)) capHopeless(challengeKind(f3));
    }
    if (f2 && isLocalBlock(f2)) markLocalBlocked(settings, hostLc, f2.outcome, "all"), told(f2);
    // Past the free browser a page F1 read as a login wall starts Browserbase at its browser, as before: a fetch cannot sign in.
    if (f1?.verdict === "login") bbFrom = "L3";
  }

  // Free reads only: every rung below books a spend row, so the climb ends here, whatever bbFrom says. The wall is the one
  // this machine's rungs met, a local verdict by the name the ladder's table gives it (wallFromVerdict's).
  if (free) {
    const named = { challenge: "captcha_unsolved", login: "login_required", geo: "geo_blocked", thin: "empty" };
    if (attempts.length) return fail(named[pickWall(attempts)] ?? pickWall(attempts), { why: "" });
    return fail("local_skipped", { why: l3First ? "l3first" : cool?.kept ? "kept" : cool?.skip ? "rest" : capped && capped !== "off" ? "cap" : "", until: cool?.until });
  }
  if (!creds.apiKey) return fail("no_key");
  if (!l3First && bbFrom === "L1") {
  // L1
  const r1 = guestGate(await fetchRung({ ...common, rung: "L1", proxies: false, timeoutMs: Math.min(settings.l1TimeoutMs, left()) }));
  attempts.push(r1);
  if (r1.ok) {
    finish(r1);
    return successPayload({ url, win: r1, attempts, extractMode, startedAt });
  }
  partial = r1.partial || partial;
  if (r1.next === "stop") return fail(pickWall(attempts));
  next = r1.next;

  // L2
  if (next === "L2" && settings.l2Proxies && left() > 5000) {
    const r2 = guestGate(await fetchRung({ ...common, rung: "L2", proxies: true, timeoutMs: Math.min(settings.l2TimeoutMs, left() - 2000) }));
    attempts.push(r2);
    if (r2.ok) {
      finish(r2);
      return successPayload({ url, win: r2, attempts, extractMode, startedAt });
    }
    partial = r2.partial || partial;
    if (r2.next === "stop" || r2.fatal) return fail(pickWall(attempts));
    next = "L3";
  } else if (next === "L2") {
    next = "L3";
  }
  }

  // L3, pictures off first; once more with pictures on when that read as a captcha, a challenge or
  // thin (captchas are pictures, and the solver needs them).
  if (next === "L3" && settings.l3Enabled && left() > 8000) {
    // L3n (phase 2): the same browser WITHOUT proxies first, pictures on, since unproxied bytes are
    // not billed and captchas are pictures. M3 (2026-10-19, 10 hosts October sent to L3): 4 read
    // without proxies at 0 bytes; of the 5 misses retried with proxies, 3 read. Skipped when the
    // host's memory says proxies were needed (until its daily retry) or the proxied pass would lose its time.
    if (settings.l3NoProxyFirst && !proxiesNeeded && left() > settings.l3NoProxyReserveMs + 15000) {
      const budgetMs = Math.min(settings.l3NoProxyMaxSeconds * 1000, left() - settings.l3NoProxyReserveMs);
      const r3n = guard(guestGate(await sessionRung({ url, hostname: parsed.hostname, settings, apiKey: creds.apiKey, projectId: creds.projectId, extractMode, budgetMs, signal, fetchImpl, blockPictures: false, proxies: false, left })));
      r3n.rung = "L3n";
      attempts.push(r3n);
      syncProjectUsage(settings, creds, fetchImpl);
      if (r3n.ok) {
        finish(r3n);
        return successPayload({ url, win: r3n, attempts, extractMode, startedAt });
      }
      // Browserbase itself refused, or the site says the page does not exist: proxies change neither (nor a guest choice).
      if (/^bb_/.test(r3n.wall || "") || /^http_(404|410)$/.test(r3n.wall || "") || r3n.next === "stop" || signal?.aborted) return fail(pickWall(attempts));
    }
    let blockPictures = settings.l3BlockPictures;
    for (let pass = 0; pass < 2; pass++) {
      const budgetMs = Math.min(settings.l3MaxSeconds * 1000, left() - 1000);
      const r3 = guard(guestGate(await sessionRung({ url, hostname: parsed.hostname, settings, apiKey: creds.apiKey, projectId: creds.projectId, extractMode, budgetMs, signal, fetchImpl, blockPictures, left })));
      attempts.push(r3);
      r3.settled?.then(() => syncProjectUsage(settings, creds, fetchImpl)).catch(() => {});
      if (r3.ok) {
        finish(r3);
        return successPayload({ url, win: r3, attempts, extractMode, startedAt });
      }
      const picturesMayMatter = /^(challenge|thin|blocked)\b/.test(r3.outcome || "") || r3.captchaSeen;
      if (!blockPictures || !picturesMayMatter || r3.next === "stop" || left() <= 20000 || signal?.aborted) break;
      blockPictures = false;
    }
  }
  if (signal?.aborted) signal.throwIfAborted();
  const wall = attempts.length ? pickWall(attempts) : hopeless ? "captcha_unsolved" : "timeout";
  // Under the hopeless cap the site's own wall is the answer, never "timeout".
  if (!hopeless && left() <= 8000 && attempts.every((a) => a.rung !== "L3") && settings.l3Enabled && next === "L3") {
    return fail("timeout");
  }
  return fail(wall);
}
