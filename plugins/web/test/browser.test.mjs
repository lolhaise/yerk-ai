// web_browser, the room's own browser (lib/browser.mjs), on a stand-in browser: no Chromium, no network.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { browse, card, closeBrowser, money, openable, password, pick, scan, sends, uploadable } from "../lib/browser.mjs";
import { callTool, TOOLS } from "../lib/tools.mjs";

const PUBLIC = async () => [{ address: "203.0.113.7", family: 4 }];

// A stand-in page: scan answers with `controls`, the page text with `text`; each locator call is written down.
function fakeBrowser(controls, text = "Apply for the role") {
  const calls = [];
  const launched = [];
  const page = {
    at: "",
    async goto(url) { this.at = url; },
    url() { return this.at; },
    async title() { return "A job form"; },
    async evaluate(fn) { return fn === scan ? structuredClone(controls) : text; },
    locator(sel) {
      const i = Number(/data-yerk="(\d+)"/.exec(sel)[1]);
      const rec = (what) => async (...a) => {
        calls.push([what, i, ...a.slice(0, 1)]);
        if (what === "fill") controls[i].value = a[0];
      };
      return { fill: rec("fill"), click: rec("click"), setChecked: rec("setChecked"), selectOption: rec("selectOption"), setInputFiles: rec("setInputFiles") };
    },
    on() {},
    async close() {},
  };
  const ctx = { async route() {}, on() {}, async newPage() { return page; }, async close() {} };
  const launch = async (settings, profile) => {
    launched.push(profile);
    return ctx;
  };
  return { calls, launched, deps: { launch, lookup: PUBLIC } };
}

const FORM = [
  { i: 0, kind: "field", tag: "input", type: "text", label: "Full name", name: "name", id: "name", autocomplete: "name", required: true, value: "" },
  { i: 1, kind: "field", tag: "input", type: "email", label: "Email", name: "email", id: "email", autocomplete: "email", required: true, value: "" },
  { i: 2, kind: "field", tag: "input", type: "file", label: "Resume", name: "resume", id: "resume", autocomplete: "", required: true, value: "" },
  { i: 3, kind: "field", tag: "select", type: "select", label: "Start", name: "start", id: "start", autocomplete: "", required: false, value: "", options: ["Right away", "In a month"] },
  { i: 4, kind: "field", tag: "input", type: "password", label: "Password", name: "pw", id: "pw", autocomplete: "current-password", required: false, value: "" },
  { i: 5, kind: "button", tag: "button", type: "button", label: "Submit application", name: "", id: "", autocomplete: "", required: false, value: "", submits: true },
  { i: 6, kind: "link", tag: "a", type: "a", label: "Privacy", name: "", id: "", autocomplete: "", required: false, value: "" },
];

async function opened(work, controls = structuredClone(FORM)) {
  await closeBrowser();
  const b = fakeBrowser(controls);
  const out = await browse({ action: "open", url: "https://jobs.example.org/apply" }, { work, settings: {}, deps: b.deps });
  const tab = /tab (\d+):/.exec(out)[1];
  return { ...b, tab, out, call: (args) => browse({ tab, ...args }, { work, settings: {}, deps: b.deps }) };
}

const room = () => fs.mkdtempSync(path.join(os.tmpdir(), "room-work-"));

test("the wall: a room with no owner's browser gets one of its own, its profile in its own work folder with KEEP", async () => {
  const work = room();
  const { launched, out } = await opened(work);
  assert.deepEqual(launched, [path.join(work, "browser", "profile")]);
  assert.ok(fs.existsSync(path.join(work, "browser", "KEEP")));
  assert.equal(fs.statSync(path.join(work, "browser", "profile")).mode & 0o777, 0o700);
  assert.match(out, /web_browser opened https:\/\/jobs\.example\.org\/apply/);
  assert.match(out, /Apply for the role/);
  assert.ok(TOOLS.some((t) => t.name === "web_browser"));
});

test("fill types a field by its label, picks an option by its words, and upload puts a file of the room's own on the form", async () => {
  const work = room();
  const { call, calls } = await opened(work);
  assert.match(await call({ action: "fill", label: "full name", value: "Sam Placeholder" }), /filled "Full name".*reads: Sam Placeholder/);
  assert.match(await call({ action: "fill", label: "Start", value: "in a month" }), /filled "Start"/);
  fs.writeFileSync(path.join(work, "resume.pdf"), "%PDF-1.4 a resume");
  assert.match(await call({ action: "upload", label: "Resume", path: path.join(work, "resume.pdf") }), /put resume\.pdf on "Resume"/);
  assert.deepEqual(calls.map((c) => c.slice(0, 2)), [["fill", 0], ["selectOption", 3], ["setInputFiles", 2]]);
  const fields = await call({ action: "fields" });
  assert.match(fields, /text "Full name" required: Sam Placeholder/);
  assert.match(fields, /button "Submit application" \[sends the form\]/);
});

test("a click that sends the form waits for confirmed, and runs once the person said yes", async () => {
  const { call, calls } = await opened(room());
  const held = await call({ action: "click", label: "Submit application" });
  assert.equal(held.refused !== undefined, true);
  assert.match(held.refused, /sends the form.*confirmed: true/);
  assert.equal(calls.length, 0);
  assert.match(await call({ action: "click", label: "Submit application", confirmed: true }), /clicked "Submit application", which sends the form/);
  assert.deepEqual(calls.map((c) => c.slice(0, 2)), [["click", 5]]);
  assert.match(await call({ action: "click", label: "Privacy" }), /clicked "Privacy"/);
});

test("a password, a card field and a payment are refused, whatever the call says", async () => {
  const form = structuredClone(FORM);
  form.push({ i: 7, kind: "field", tag: "input", type: "text", label: "Card number", name: "cardnumber", id: "cc", autocomplete: "cc-number", required: true, value: "" });
  form.push({ i: 8, kind: "button", tag: "button", type: "button", label: "Pay now", name: "", id: "", autocomplete: "", required: false, value: "" });
  const { call, calls } = await opened(room(), form);
  assert.match((await call({ action: "fill", label: "Password", value: "x" })).refused, /password is never typed/);
  assert.match((await call({ action: "fill", label: "Card number", value: "4" })).refused, /money is the owner's/);
  assert.match((await call({ action: "click", label: "Pay now", confirmed: true })).refused, /money is the owner's/);
  assert.match((await call({ action: "click", label: "Submit application", confirmed: true })).refused, /card field or a payment/);
  assert.equal(calls.length, 0);
});

test("upload takes a file of the room's own work folder only, by its real path, 20 MB at most", async () => {
  const work = room();
  const other = room();
  fs.writeFileSync(path.join(other, "notes.txt"), "not this room's");
  fs.symlinkSync(path.join(other, "notes.txt"), path.join(work, "link.txt"));
  assert.match(uploadable(path.join(other, "notes.txt"), work).why, /own work folder/);
  assert.match(uploadable(path.join(work, "link.txt"), work).why, /own work folder/);
  assert.match(uploadable("resume.pdf", work).why, /whole path/);
  const big = path.join(work, "big.pdf");
  fs.writeFileSync(big, "");
  fs.truncateSync(big, 21 * 1024 * 1024);
  assert.match(uploadable(big, work).why, /20 MB at most/);
  const { call } = await opened(work);
  assert.match((await call({ action: "upload", label: "Email", path: big })).refused, /takes no file/);
});

test("open refuses a private address, a name that resolves to one and anything but http and https", async () => {
  assert.match(await openable("http://127.0.0.1:8734/"), /private address/);
  assert.match(await openable("http://192.168.1.20/"), /private address/);
  assert.match(await openable("file:///etc/passwd"), /not file:/);
  assert.match(await openable("https://inside.example.org/", async () => [{ address: "10.0.0.5" }]), /resolves to a private address/);
  assert.equal(await openable("https://jobs.example.org/", PUBLIC), "");
  const work = room();
  await closeBrowser();
  const r = await browse({ action: "open", url: "http://localhost:3000/" }, { work, settings: {}, deps: fakeBrowser(FORM).deps });
  assert.match(r.refused, /private address/);
  assert.equal(fs.existsSync(path.join(work, "browser")), false);
});

test("labels: exact first, then the ones that hold the words, several named with their nth", () => {
  const cs = [{ label: "Email" }, { label: "Email again" }, { label: "Phone" }];
  assert.equal(pick(cs, "email").c.label, "Email");
  assert.match(pick(cs, "mail").why, /names 2 controls.*give nth/);
  assert.equal(pick(cs, "mail", 2).c.label, "Email again");
  assert.match(pick(cs, "fax").why, /nothing on the page/);
  assert.ok(password({ type: "password" }) && card({ autocomplete: "cc-csc" }) && money({ label: "Place order" }) && sends({ label: "Apply now" }));
  assert.ok(!sends({ label: "Next" }) && !money({ label: "Apply" }));
});

test("the tool: a call with no tab names the way, an unknown argument is refused", async () => {
  await closeBrowser();
  const none = await callTool("web_browser", { action: "read", tab: "9" });
  assert.equal(none.isError, true);
  assert.match(none.content[0].text, /no tab 9.*open one first/);
  const bad = await callTool("web_browser", { action: "read", password: "x" });
  assert.match(bad.content[0].text, /unknown argument password/);
});
