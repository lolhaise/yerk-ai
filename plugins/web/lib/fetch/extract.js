// The ladder's extraction: raw HTML -> { title, markdown, text } with Readability,
// a DOM fallback with nav/header/footer/aside stripped, and a small HTML -> markdown
// walker. Both libraries are this package's dependencies; they load lazily and fail
// soft (a regex strip keeps the ladder working without them).
import { createRequire } from "node:module";
import { Worker } from "node:worker_threads";

const require = createRequire(import.meta.url);
let libs;

async function loadLibs() {
  if (libs) return libs;
  let parseHTML;
  let Readability;
  try {
    ({ parseHTML } = await import("linkedom"));
  } catch {
    parseHTML = undefined;
  }
  try {
    ({ Readability } = require("@mozilla/readability"));
  } catch {
    Readability = undefined;
  }
  libs = { parseHTML, Readability };
  return libs;
}

const DROP_TAGS = new Set(["script", "style", "noscript", "template", "svg", "canvas", "iframe", "object", "embed", "head", "link", "meta"]);
const CHROME_TAGS = new Set(["nav", "header", "footer", "aside", "form", "button", "dialog"]);

// The second pattern starts at the first blank of a run alone (?<!\s): started at each of them, a run of 40,000 em spaces with
// no line break in it took 3 s, on the server's own thread.
export function collapse(s) {
  return String(s ?? "").replace(/[ \t\f\v ]+/g, " ").replace(/(?<!\s)\s*\n\s*/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
}

// The page's own titles: the text of every <title>, then of every og:title. Read forward, once. As one pattern over the whole
// page each "<title" with no close after it read on to the page's end, and a script may hold thousands: 313 KB of them took 5 s,
// on the server's own thread. An og:title's tag is looked at for its first 1,000 characters.
export function titlesOf(html) {
  const s = String(html ?? "");
  const out = [];
  for (const open = /<title/gi, close = /<\/title>/gi; open.exec(s); ) {
    const from = s.indexOf(">", open.lastIndex) + 1;
    close.lastIndex = from;
    const end = from && close.exec(s);
    if (!end) break;
    out.push(s.slice(from, end.index));
    open.lastIndex = close.lastIndex;
  }
  for (const meta = /<meta/gi; meta.exec(s); ) {
    const at = meta.lastIndex - 5;
    const to = s.indexOf(">", at);
    const tag = /^<meta[^>]+(?:property|name)=["']og:title["'][^>]+content=["']/i.exec(s.slice(at, to < 0 ? at + 1000 : Math.min(to, at + 1000)));
    const value = tag ? s.slice(at + tag[0].length) : "";
    const end = value.search(/["']/);
    if (end >= 0) out.push(value.slice(0, end));
    if (to < 0) break;
    meta.lastIndex = to;
  }
  return out;
}

function absUrl(href, base) {
  if (!href) return "";
  try {
    const u = new URL(href, base || undefined);
    return u.protocol === "http:" || u.protocol === "https:" || u.protocol === "mailto:" ? u.href : "";
  } catch {
    return "";
  }
}

// ---- HTML -> markdown (block-aware DOM walk) --------------------------------
function mdInline(node, base) {
  let out = "";
  for (const child of node.childNodes || []) {
    if (child.nodeType === 3) {
      out += child.textContent.replace(/\s+/g, " ");
      continue;
    }
    if (child.nodeType !== 1) continue;
    const tag = child.tagName.toLowerCase();
    if (DROP_TAGS.has(tag)) continue;
    if (tag === "br") out += "\n";
    else if (tag === "a") {
      const text = mdInline(child, base).trim();
      const href = absUrl(child.getAttribute("href"), base);
      out += text ? (href ? `[${text}](${href})` : text) : "";
    } else if (tag === "strong" || tag === "b") {
      const t = mdInline(child, base).trim();
      out += t ? `**${t}**` : "";
    } else if (tag === "em" || tag === "i") {
      const t = mdInline(child, base).trim();
      out += t ? `_${t}_` : "";
    } else if (tag === "code") out += "`" + child.textContent.replace(/`/g, "'") + "`";
    else if (tag === "img") {
      const src = absUrl(child.getAttribute("src"), base);
      const alt = (child.getAttribute("alt") || "").trim();
      if (src && alt) out += `![${alt}](${src})`;
    } else out += mdInline(child, base);
  }
  return out;
}

function mdBlocks(node, base, depth = 0) {
  const blocks = [];
  let inlineBuf = "";
  const flush = () => {
    const t = inlineBuf.replace(/[ \t]+/g, " ").replace(/ *\n */g, "\n").trim();
    if (t) blocks.push(t);
    inlineBuf = "";
  };
  for (const child of node.childNodes || []) {
    if (child.nodeType === 3) {
      inlineBuf += child.textContent.replace(/\s+/g, " ");
      continue;
    }
    if (child.nodeType !== 1) continue;
    const tag = child.tagName.toLowerCase();
    if (DROP_TAGS.has(tag)) continue;
    const h = /^h([1-6])$/.exec(tag);
    if (h) {
      flush();
      const t = mdInline(child, base).trim();
      if (t) blocks.push(`${"#".repeat(Number(h[1]))} ${t}`);
    } else if (tag === "p") {
      flush();
      const t = mdInline(child, base).trim();
      if (t) blocks.push(t);
    } else if (tag === "pre") {
      flush();
      const t = child.textContent.replace(/\n+$/, "");
      if (t.trim()) blocks.push("```\n" + t + "\n```");
    } else if (tag === "ul" || tag === "ol") {
      flush();
      const items = [];
      let n = 1;
      for (const li of child.children || []) {
        if (li.tagName?.toLowerCase() !== "li") continue;
        const inner = mdBlocks(li, base, depth + 1).split("\n").filter(Boolean);
        if (!inner.length) continue;
        const bullet = tag === "ol" ? `${n++}.` : "-";
        items.push(`${"  ".repeat(depth)}${bullet} ${inner[0]}`);
        for (const rest of inner.slice(1)) items.push(`${"  ".repeat(depth + 1)}${rest}`);
      }
      if (items.length) blocks.push(items.join("\n"));
    } else if (tag === "blockquote") {
      flush();
      const t = mdBlocks(child, base, depth);
      if (t) blocks.push(t.split("\n").map((l) => `> ${l}`).join("\n"));
    } else if (tag === "hr") {
      flush();
      blocks.push("---");
    } else if (tag === "table") {
      flush();
      const rows = [];
      for (const tr of child.querySelectorAll("tr")) {
        const cells = [...tr.children].filter((c) => /^(td|th)$/i.test(c.tagName)).map((c) => mdInline(c, base).replace(/\|/g, "/").replace(/\s+/g, " ").trim());
        if (cells.some(Boolean)) rows.push(`| ${cells.join(" | ")} |`);
      }
      if (rows.length) {
        const cols = (rows[0].match(/\|/g) || []).length - 1;
        rows.splice(1, 0, `|${" --- |".repeat(Math.max(1, cols))}`);
        blocks.push(rows.join("\n"));
      }
    } else if (tag === "img") {
      flush();
      const t = mdInline({ childNodes: [child] }, base);
      if (t) blocks.push(t);
    } else if (/^(div|section|article|main|figure|figcaption|details|summary|dl|dd|dt|li|body|html|center|span|font|label|header|footer|nav|aside)$/.test(tag)) {
      // Containers: recurse as blocks when they hold blocks, else treat as inline.
      const hasBlock = child.querySelector?.("p,div,h1,h2,h3,h4,h5,h6,ul,ol,pre,table,blockquote,section,article,br");
      if (hasBlock) {
        flush();
        const t = mdBlocks(child, base, depth);
        if (t) blocks.push(t);
      } else if (/^(span|font|label|a|b|strong|em|i|code)$/.test(tag)) {
        inlineBuf += mdInline({ childNodes: [child] }, base);
      } else {
        flush();
        const t = mdInline(child, base).trim();
        if (t) blocks.push(t);
      }
    } else {
      inlineBuf += mdInline({ childNodes: [child] }, base);
    }
  }
  flush();
  return blocks.join("\n\n");
}

export function markdownToText(md) {
  return collapse(
    String(md ?? "")
      .replace(/```[a-z]*\n?/gi, "")
      .replace(/!\[([^\]]*)\]\([^)]*\)/g, "$1")
      .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
      .replace(/^#{1,6}\s+/gm, "")
      .replace(/^>\s?/gm, "")
      .replace(/^\s*[-*+]\s+/gm, "")
      .replace(/^\s*\d+\.\s+/gm, "")
      .replace(/^\|?\s*-{3,}.*$/gm, "")
      .replace(/\|/g, " ")
      .replace(/(\*\*|__)(.*?)\1/g, "$2")
      .replace(/(^|\W)[_*]([^_*\n]+)[_*](?=\W|$)/g, "$1$2")
      .replace(/`([^`]*)`/g, "$1"),
  );
}

export function titleFromMarkdown(md) {
  const m = /^#\s+(.+)$/m.exec(String(md ?? ""));
  return m ? m[1].trim().slice(0, 300) : undefined;
}

// Visible text of a whole document, used for block detection. Chrome stripped.
function bodyVisibleText(document) {
  const body = document.body || document.documentElement;
  if (!body) return "";
  const clone = body.cloneNode(true);
  for (const el of clone.querySelectorAll("script,style,noscript,template,svg")) el.remove();
  return collapse(clone.textContent || "");
}

function stripChrome(document) {
  const body = document.body || document.documentElement;
  if (!body) return null;
  const clone = body.cloneNode(true);
  for (const el of clone.querySelectorAll([...DROP_TAGS, ...CHROME_TAGS].join(","))) el.remove();
  for (const el of clone.querySelectorAll('[role="navigation"],[role="banner"],[role="contentinfo"],[aria-hidden="true"]')) el.remove();
  return clone;
}

// One page read in one thread (extract-thread.js), started for it and ended after it, whatever became of it. Gives
// the read; null when the clock ran out, the thread held too much or it died over the page; undefined when there was
// no thread to be had.
// The thread's heap is watched from here and never capped by V8 (resourceLimits.maxOldGenerationSizeMb): V8 ends a
// thread at that cap only when it gets the chance, and at 512 MB three of six 5 MB pages of small tags ended the whole
// process instead ("FATAL ERROR: CALL_AND_RETRY_LAST"). An ordinary 5 MB page peaks near 620 MB. A Node before 22.16
// cannot be asked what a thread holds, and has the clock alone.
// The stack is the one a page has in place: with a thread's own 4 MB a page nested 4,000 deep reads differently.
const THREAD = new URL("./extract-thread.js", import.meta.url);
const HEAP_MAX = 1024 * 1048576;

function inThread(job, ms) {
  return new Promise((resolve) => {
    let thread;
    let watch;
    let begun = false;
    const end = (read) => {
      clearTimeout(clock);
      clearInterval(watch);
      thread?.terminate();
      resolve(read);
    };
    const clock = setTimeout(end, ms, null);
    try {
      thread = new Worker(THREAD, { workerData: job, resourceLimits: { stackSizeMb: 1.17 } });
    } catch {
      end();
      return;
    }
    thread.on("message", (m) => (m.read ? end(m.read) : (begun = true)));
    // Which of the two a dead thread was is known at its exit alone: Node hands over all it said ahead of that, while its
    // error can come before the word that it had begun, and a page that ended its thread was then read here, in place.
    thread.on("error", () => {});
    thread.on("exit", () => end(begun ? null : undefined));
    watch = setInterval(() => thread.getHeapStatistics?.().then((h) => h.used_heap_size > HEAP_MAX && end(null), () => {}), 250);
  });
}

// Main entry. Returns everything the ladder needs to judge and to answer.
// Each page is read in a thread of its own, on a clock (2026-12-23): Readability counts a page's text again for every
// box around it, so 20 KB nested 800 deep held a room's whole web server for up to 20 s, 50 KB for over 100 s. When the
// clock runs out, or the thread dies over the page, the plain-text reader reads it, in a thread and on a clock too, for
// its patterns can be slow as well; when that one is not back either the answer is empty, its extractor "slow". Where
// no thread can be had the page is read here, as every page was before.
const READ_MS = 15000; // the full read; a caller with less time left hands in less (clockMs)
const PLAIN_MS = 3000; // the plain-text read after it
const EMPTY_EXTRACT = Object.freeze({ title: undefined, content: "", visibleText: "", articleChars: 0, extractor: "empty", htmlLength: 0, scriptCount: 0, hasPasswordInput: false, noscriptText: "" });

export async function extractHtml(html, { clockMs = READ_MS, ...opts } = {}) {
  const htmlStr = String(html ?? "");
  // An empty body gives linkedom a document with no documentElement, and its
  // body getter throws (found 2026-09-27 on a 0-byte crates.io answer).
  if (!htmlStr.trim()) return { ...EMPTY_EXTRACT };
  let read = await inThread({ html: htmlStr, opts }, Math.min(READ_MS, clockMs));
  if (read === undefined) return readPage(htmlStr, opts);
  read ??= await inThread({ html: htmlStr, opts, plain: true }, Math.min(PLAIN_MS, clockMs));
  return read ?? { ...EMPTY_EXTRACT, extractor: "slow" };
}

// The read itself, as the thread runs it.
export async function readPage(htmlStr, opts = {}) {
  try {
    return await extractHtmlDom(htmlStr, opts);
  } catch {
    return extractHtmlRegex(htmlStr, opts.extractMode);
  }
}

export function extractHtmlRegex(htmlStr, extractMode) {
  const titleM = /<title[^>]*>([\s\S]*?)<\/title>/i.exec(htmlStr);
  const text = collapse(htmlStr.replace(/<(script|style|noscript|template)[\s\S]*?<\/\1>/gi, " ").replace(/<[^>]+>/g, " ").replace(/&nbsp;/g, " ").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">"));
  return { title: titleM ? collapse(titleM[1]) : undefined, content: extractMode === "text" ? text : text, visibleText: text, articleChars: text.length, extractor: "regex", htmlLength: htmlStr.length, scriptCount: (htmlStr.match(/<script\b/gi) || []).length, hasPasswordInput: /<input[^>]+type=["']?password/i.test(htmlStr), noscriptText: "" };
}

// A modal over a page that has loaded (2026-10-22, Airbnb room pages): the site sets aria-hidden="true"
// on every sibling of the dialog's ancestors (the hide-others pattern, #react-application among them),
// and Readability and stripChrome both drop aria-hidden subtrees, so F2 and L3n read the dialog alone
// ("Translation on", 135 chars) off a page whose body held 11,832 chars at the readable-stop, no request
// pending, the same at 15 s. When the article comes out under LIFT_BELOW chars and those hidden siblings
// hold at least LIFT_MIN_HIDDEN chars, the extraction runs once more with them un-hidden and the dialog
// removed, and the longer read is kept. aria-hidden nodes inside the content (icons) stay dropped.
const LIFT_BELOW = 500; // the ladder's default minVisibleChars
const LIFT_MIN_HIDDEN = 1000;

function liftModal(document) {
  const modals = [...document.querySelectorAll('[aria-modal="true"],[role="dialog"],[role="alertdialog"],dialog[open]')];
  if (!modals.length || !document.body) return null;
  const hidden = new Set();
  for (const m of modals) {
    for (let a = m; a && a !== document.body && a.parentElement; a = a.parentElement) {
      for (const s of a.parentElement.children) if (s !== a && s.getAttribute("aria-hidden") === "true") hidden.add(s);
    }
  }
  let chars = 0;
  for (const s of hidden) chars += (s.textContent || "").length;
  if (chars < LIFT_MIN_HIDDEN) return null;
  for (const s of hidden) {
    s.removeAttribute("aria-hidden");
    s.removeAttribute("inert");
  }
  for (const m of modals) m.remove();
  return document.documentElement.outerHTML;
}

async function extractHtmlDom(rawHtml, { url, extractMode = "markdown", noLift = false } = {}) {
  const { parseHTML, Readability } = await loadLibs();
  // A bare fragment ("<p>hi</p>") has no <html>/<body>; wrap it so linkedom keeps the text.
  const htmlStr = /<(html|body)[\s>]/i.test(rawHtml) ? rawHtml : `<html><body>${rawHtml}</body></html>`;
  const scriptCount = (htmlStr.match(/<script\b/gi) || []).length;
  if (!parseHTML) {
    // Last-ditch: regex strip. Keeps the ladder working if linkedom vanished.
    const titleM = /<title[^>]*>([\s\S]*?)<\/title>/i.exec(htmlStr);
    const text = collapse(htmlStr.replace(/<(script|style|noscript|template)[\s\S]*?<\/\1>/gi, " ").replace(/<[^>]+>/g, " ").replace(/&nbsp;/g, " ").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">"));
    return { title: titleM ? collapse(titleM[1]) : undefined, content: text, visibleText: text, articleChars: text.length, extractor: "regex", htmlLength: htmlStr.length, scriptCount, hasPasswordInput: /<input[^>]+type=["']?password/i.test(htmlStr) };
  }
  const { document } = parseHTML(htmlStr);
  const docTitle = collapse(document.querySelector("title")?.textContent || "") || undefined;
  const visibleText = bodyVisibleText(document);
  const hasPasswordInput = Boolean(document.querySelector('input[type="password"]'));
  const noscriptText = collapse([...document.querySelectorAll("noscript")].map((n) => n.textContent || "").join(" ")).slice(0, 500);

  let article = null;
  if (Readability) {
    try {
      const { document: rdoc } = parseHTML(htmlStr);
      article = new Readability(rdoc, { charThreshold: 250, keepClasses: false }).parse();
    } catch {
      article = null;
    }
  }
  let markdown = "";
  let extractor = "readability";
  if (article?.content && collapse(article.textContent || "").length >= 200) {
    const { document: adoc } = parseHTML(`<html><body>${article.content}</body></html>`);
    markdown = mdBlocks(adoc.body, url);
  }
  if (!markdown) {
    const stripped = stripChrome(document);
    extractor = "dom";
    markdown = stripped ? mdBlocks(stripped, url) : "";
  }
  const title = collapse(article?.title || "") || docTitle;
  const content = extractMode === "text" ? markdownToText(markdown) : markdown;
  const chars = markdownToText(markdown).length;
  if (!noLift && chars < LIFT_BELOW) {
    const lifted = liftModal(parseHTML(htmlStr).document);
    if (lifted) {
      const l = await extractHtmlDom(lifted, { url, extractMode, noLift: true });
      if (l.articleChars > chars * 2 && l.articleChars >= LIFT_BELOW) return { ...l, title: l.title || title, visibleText, htmlLength: htmlStr.length, scriptCount, hasPasswordInput, noscriptText, extractor: `${l.extractor}+lift` };
    }
  }
  return {
    title,
    content,
    visibleText,
    articleChars: markdownToText(markdown).length,
    extractor,
    htmlLength: htmlStr.length,
    scriptCount,
    hasPasswordInput,
    noscriptText,
  };
}

// A part of a page its own script loads after it opens (commons.js, a written question's answer), whole: its DOM and
// its markdown, with no Readability pick and no chrome strip. domOf is null when linkedom is missing.
export async function domOf(html) {
  const { parseHTML } = await loadLibs();
  return parseHTML ? parseHTML(/<(html|body)[\s>]/i.test(html) ? html : `<html><body>${html}</body></html>`).document : null;
}

export function markdownOf(node, base) {
  return mdBlocks(node, base);
}

// For markdown handed back by Browserbase Fetch Extract.
export function extractMarkdown(md, { extractMode = "markdown" } = {}) {
  const text = markdownToText(md);
  return {
    title: titleFromMarkdown(md),
    content: extractMode === "text" ? text : String(md ?? "").trim(),
    visibleText: text,
    articleChars: text.length,
    extractor: "bb-markdown",
    htmlLength: String(md ?? "").length,
    scriptCount: 0,
    hasPasswordInput: false,
    noscriptText: "",
  };
}
