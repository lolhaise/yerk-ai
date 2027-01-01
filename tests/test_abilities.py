"""Checks abilities.toml, the manifest of every ability Yerk AI has and every one it knows how to build but does not ship. The cases: every
entry says built or described, every described one carries what, how, tier, needs, price, free path and why it is not built, none holds the
shape of a piece of anyone's life (patterns, never names), `yerk abilities` stays one phone-width line per ability, `yerk explain` answers
every described one from its entry, and a room that names one, or asks "what can you do", gets the manifest's answer whole within the
recall cap, the size limit on the notes a message arrives with. The described entries are decision 26, the patterns rule decision 22.
A built ability whose `programs` names one the running daemon would not find on its PATH says which is not on this machine, beside the
key it lacks, in every line that carries its state, and every program the code looks up by name is some ability's or listed with why."""
import ast
import json
import os
import re
import shutil
import tomllib
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

from starlette.testclient import TestClient

from yerk_ai import abilities, addons, cli, config, context, hooks, mcp_server, words
from yerk_ai.config import EXAMPLE_PRIVATE, REPO, table
from yerk_ai.daemon import Yerkd
from fake_channel import ConsoleChannel
from yerk_ai.engine import SessionTable

DOTS = (words.DONE, words.WORKING, words.NOT_DONE, words.NOTHING)

TAB = abilities.manifest()
DESCRIBED = {k: v for k, v in TAB.items() if v.get("state") == "described"}
DEV = ("/home/", "exited", "Result=", "SERVICE_RESULT", "systemd", "Traceback", "Errno", "<t:", "—")
ROLE = (r"CEO|CIO|CTO|CFO|VP|boss|manager|director|recruiter|lawyer|doctor|mom|dad|mother|father"
        r"|brother|sister|wife|husband|girlfriend|boyfriend|cousin|aunt|uncle|grandma|grandpa|coworker|colleague|friend")
LIFE = {
    "a name and a role": re.compile(rf"\b[A-Z][a-z]+ [A-Z][a-z]+,? (?:(?:the|our|my|his|her|their) )?(?:{ROLE})\b"),
    "a #room": re.compile(r"(?<![\w&])#[A-Za-z][\w-]+"),
    "an @handle": re.compile(r"(?<![\w.])@[A-Za-z0-9_]{2,}"),
    "a dollar amount": re.compile(r"\$\s?\d"),
    "a street address": re.compile(r"\b\d{1,5} [A-Z][a-z]+(?: [A-Z][a-z]+)? (?:St|Street|Ave|Avenue|Rd|Road|Blvd"
                                   r"|Boulevard|Dr|Drive|Ln|Lane|Way|Cres|Crescent|Ct|Court|Pl|Place)\b"),
    "a date": re.compile(r"\b(?:19|20)\d\d-\d\d-\d\d\b|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? "
                         r"\d{1,2}\b"),
}
# everyday messages that ask about no ability: none of them may pull an ability's answer into the room
ORDINARY = ["what is on the list today?", "can you back up a second", "are you down to play later",
            "I lost my glasses again", "it's on my mac somewhere", "I have to fill out a form for work",
            "I watched a youtube video about it", "thanks, that works", "what time is it", "ok send it"]


def life(text: str) -> list[str]:
    return [f"{kind}: {m.group()}" for kind, rx in LIFE.items() for m in rx.finditer(text)]


def text_of(ab: dict) -> str:
    return json.dumps(ab, ensure_ascii=False)


def test_the_manifest_is_parsed_once_and_read_again_when_a_file_changes_or_an_add_on_comes_or_goes(tmp_path, monkeypatch):
    """Every message looks its abilities up (asked, through the daemon's recall_for); the parsed manifest is kept while
    abilities.toml and each add-on's entry keep their size and modification time and the add-ons installed stay the same,
    and it is always what a fresh read gives: after a file changes, an add-on comes and one goes (cleanup F8-09)."""
    core, state = tmp_path / "abilities.toml", tmp_path / "state"
    shutil.copy(table("abilities.toml"), core)
    monkeypatch.setattr(abilities, "table", lambda name: core)
    reads: list[str] = []
    for mod in (abilities, addons):
        monkeypatch.setattr(mod, "load_toml", lambda p, real=mod.load_toml: reads.append(Path(p).name) or real(p))

    def addon(name: str, what: str) -> None:
        (folder := state / addons.DIR / name).mkdir(parents=True, exist_ok=True)
        (folder / addons.MANIFEST).write_text(f'[abilities.{name}]\nstate = "described"\nwhat = "{what}"\n')

    def fresh() -> dict:                                       # read from disk, nothing kept
        return dict(tomllib.loads(core.read_text())["abilities"]) | {
            f.parent.name: next(iter(tomllib.loads(f.read_text())["abilities"].values()))
            for f in sorted((state / addons.DIR).glob(f"*/{addons.MANIFEST}"))}
    addon("hello", "says hello")
    first = abilities.manifest(state)
    assert first == fresh() and first["hello"]["what"] == "says hello" and reads == ["abilities.toml", "addon.toml"]
    reads.clear()
    assert abilities.manifest(state) == first and abilities.asked("zzqx", SimpleNamespace(state=state)) == [] and reads == []
    core.write_text(core.read_text() + '\n[abilities.extra]\nstate = "described"\nwhat = "one more"\n')
    addon("hello", "says hello twice")
    assert abilities.manifest(state) == fresh() and abilities.manifest(state)["extra"]["what"] == "one more"
    addon("bye", "says bye")
    assert abilities.manifest(state) == fresh() and abilities.manifest(state)["bye"]["what"] == "says bye"
    shutil.rmtree(state / addons.DIR / "hello")
    assert abilities.manifest(state) == fresh() and "hello" not in abilities.manifest(state)


def test_every_entry_says_built_or_described():
    assert TAB and all(ab.get("state") in ("built", "described") for ab in TAB.values()), \
        {k: v.get("state") for k, v in TAB.items()}
    assert len(DESCRIBED) > 40 and "voice" in DESCRIBED


def test_every_described_entry_has_what_how_tier_needs_cost_free_path_and_why():
    for name, ab in DESCRIBED.items():
        for field in ("what", "needs", "price", "free_path", "why_not"):
            assert isinstance(ab.get(field), str) and ab[field].strip(), (name, field)
        assert ab["how"] and all(isinstance(x, str) and x.strip() for x in ab["how"]), name
        assert ab["tier"] in ("free", "key", "paid"), name
        assert ab["tier"] == "free" or ab.get("provider"), (name, "a key or paid ability names its provider kind")
        assert ab["asked_as"] and all(p == p.lower() for p in ab["asked_as"]), name
        assert ab["what"].endswith(".") and not re.search(r"\.\s+[A-Z]", ab["what"]), (name, "one sentence")
        if "upgrade" in ab:
            assert TAB.get(ab["upgrade"], {}).get("state") == "built", (name, "upgrade names a built ability")
        if "layer" in ab:
            assert isinstance(ab["layer"], int) and 1 <= ab["layer"] <= 10, name


def test_no_described_entry_holds_a_piece_of_anyones_life_or_a_word_a_room_must_not_see():
    hits = {name: life(text_of(ab)) + [w for w in DEV if w in text_of(ab)] for name, ab in DESCRIBED.items()}
    assert not {k: v for k, v in hits.items() if v}, hits


def test_the_life_patterns_catch_what_they_are_for():
    planted = {"a name and a role": "ask Jane Doe, the manager", "a #room": "post it in #general",
               "an @handle": "ping @someone", "a dollar amount": "it costs $20 a month",
               "a street address": "drive to 12 Main Street", "a date": "due 2030-01-02, or on March 3"}
    for kind, text in planted.items():
        assert any(h.startswith(kind) for h in life(text)), (kind, text)
    assert not life("Reads a spreadsheet and keeps a net worth number a day, paid to the provider.")


def test_yerk_abilities_is_one_phone_width_line_per_ability_built_first(tmp_path, capsys):
    assert cli.main(["abilities", "--private", str(EXAMPLE_PRIVATE), "--state", str(tmp_path)]) == 0
    lines = capsys.readouterr().out.splitlines()
    shown, tail = lines[:-1], lines[-1]
    assert tail.startswith("yerk explain") and len(shown) == len(TAB)
    assert tail.endswith(f" ({len(TAB)} abilities: {len(TAB) - len(DESCRIBED)} built, {len(DESCRIBED)} known, not built)")      # GUIDE sends a reader here
    assert all(x[:1] in "".join(DOTS) and words.width(x) <= words.PHONE for x in shown), shown
    names = [x.split(" ", 1)[1].split(":", 1)[0] for x in shown]
    assert sorted(names) == sorted(TAB)
    states = [TAB[n]["state"] for n in names]
    assert states == sorted(states, key=lambda st: st == "described")          # built ones, then described
    assert sum(x.endswith(": " + words.ability("described")[1]) for x in shown) == len(DESCRIBED)


def test_yerk_explain_answers_every_described_ability_from_its_entry(tmp_path, capsys):
    for name, ab in DESCRIBED.items():
        assert cli.main(["explain", name, "--private", str(EXAMPLE_PRIVATE), "--state", str(tmp_path)]) == 0
        lines = capsys.readouterr().out.splitlines()
        assert lines[0] == f"{words.NOTHING} {name}: {words.ability('described')[1]}" and lines[1] == ab["what"]
        at = lines.index("How it would be built:")
        assert lines[at + 1:at + 1 + len(ab["how"])] == [f"- {x}" for x in ab["how"]], name
        for want in (f"Needs: {ab['needs']}", f"Cost: {ab['price']}", f"Free path: {ab['free_path']}",
                     f"Why it is not built: {ab['why_not']}"):
            assert want in lines, (name, want)
        if "upgrade" in ab:
            assert f"Built part: {ab['upgrade']} (yerk explain {ab['upgrade']})" in lines, name
        assert not [w for w in DEV if w in "\n".join(lines)], name


def test_each_ability_is_found_by_its_own_phrases_and_its_answer_fits_whole(tmp_path):
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    cap = int(y.budgets["per_message"]["on_hit"]["recall"])
    seen: dict[str, str] = {}
    for name, ab in TAB.items():
        for phrase in ab.get("asked_as", []):
            assert phrase not in seen, (phrase, seen.get(phrase), name)
            seen[phrase] = name
            found = abilities.asked(f"hey, {phrase}?", y.memory, TAB)
            assert name in [e["key"] for e in found], (name, phrase)
            mine = [e for e in found if e["key"] == name]
            assert hooks.render_recall(mine, [], cap), (name, "its answer must fit the recall cap whole")


def test_a_room_asked_to_open_a_page_in_the_browser_on_the_pc_hears_the_plug_in_way(tmp_path):
    """need-2026-10-26-21: a room asked to open a tracker in the browser on the PC met that browser down (it had
    quit with its last tab, and its port reset every call) behind an error that was a stack trace's first line, and read
    the page in the Mac's browser instead, another profile, which met a sign-in. The plug-in that drives the browser lives
    outside this repo and starts it again before each call; asked that way, a room gets the browser entry whole: a room
    holding such a tool opens the page with it on the computer named, a relaunch before each call, a browser still down
    told to the owner, and no read moved to another computer unasked."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("open the team's tracker in my browser on my pc and see whether the hours can be logged there",
                            y.memory, TAB)
    assert [e["key"] for e in found] == ["browser"]
    text = found[0]["text"]
    assert text.startswith(f"browser, a Yerk AI ability ({words.ability('described')[1]}): Drives a real browser")
    for want in ("A relaunch before each call", "The computer the owner names", "Why it is not built: Not in this repo",
                 "a room that holds such a tool opens the page with it, on the computer the owner names",
                 "when the tool says that browser is down the room tells the owner, never reading on another computer unasked"):
        assert want in text, want
    assert text in hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = abilities.explain("browser", TAB["browser"], TAB, y.memory)
    assert next(x for x in told if x.startswith("- A relaunch before each call:")).endswith(
        "is said to be down in one line with its reason, never a stack trace's first line.")
    assert next(x for x in told if x.startswith("- The computer the owner names:")).endswith(
        "only when the owner names it, or when the tool's own reply says to call the other one (its video action's reply for a "
        "browser not signed in to Instagram).")
    assert not abilities.asked("the tracker is open on my pc already, I logged the hours myself", y.memory, TAB)


def test_a_room_asked_for_the_page_on_the_owner_s_middle_monitor_hears_the_named_screen_way(tmp_path):
    """need-2026-11-10-82: a room told to open the live page on the owner's middle monitor had it put on the left one by the
    browser, unpainted on a screen asleep, and was told it opened. Asked that way, it gets page-mac whole under the recall
    cap: the tool's `screen` opens it maximized there with the screen woken and no click, and says when it painted."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("open the coding page on my middle monitor, the wrong monitor got it last time", y.memory, TAB)
    assert "page-mac" in [e["key"] for e in found]
    text = next(e["text"] for e in found if e["key"] == "page-mac")
    for want in ("`screen` (else [page] screen) names the owner's monitor", "the screen woken with no click",
                 "the room is told it painted only once the tab says so"):
        assert want in text, want
    assert text in hooks.render_recall([e for e in found if e["key"] == "page-mac"], [], int(y.budgets["per_message"]["on_hit"]["recall"]))


def test_a_room_asked_to_book_a_free_table_hears_the_page_decides_way(tmp_path):
    """need-2026-10-26-23: a room asked to book a free table filled none of the Confirm page's fields (a name, a phone
    number, an email, no card, no deposit): the page sat on a checkout address, and the browser refused every field and
    click on it as a payment page, the owner's own order included. Asked that way, a room gets free-bookings whole: the
    page decides, not its address; on a look-alike each set and click goes on the owner's word; a page that shows a card
    field, a payment frame or money is still never touched."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("ok book a table for two at the place on the corner, thursday at seven, in my name", y.memory, TAB)
    assert [e["key"] for e in found] == ["free-bookings"]
    text = found[0]["text"]
    assert text.startswith(f"free-bookings, a Yerk AI ability ({words.ability('described')[1]}): Fills and confirms a free "
                           "booking form")
    for want in ("The page decides, not its address", "Money read from the page's whole text",
                 "each field set and each click only on the owner's word", "On a payment page, nothing set or clicked",
                 "Why it is not built: It rides on the browser ability",
                 "tells a checkout look-alike from a payment page has it there"):
        assert want in text, want
    assert text in hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert not abilities.asked("the table is booked, they texted me the confirmation", y.memory, TAB)


def test_a_room_whose_reserve_button_sits_in_the_booking_sites_own_frame_hears_the_booking_box_way(tmp_path):
    """need-2026-12-14-198: a room booking a table on the owner's word reached the booking site's last step, a reservation
    box drawn as a frame of a subdomain of that site, and the browser refused its Log in and its Reserve button as a
    payment frame, confirmed or not, since the frame's address carried the slot's cancellation terms under a payment key;
    no login was saved and the site signs in by a code it texts. Asked that way, a room gets booking-box whole: a frame on
    the tab's own site is weighed by its host and title alone, the code comes by texts or from the owner, each click and
    typing there goes on the owner's word, and a card or a deposit stays the owner's own; a plain free booking still
    gets free-bookings."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("the reserve button sits inside a frame the browser calls a payment frame",
                "its log in button sits inside a frame from the site, and it wants me to sign in by phone code"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["booking-box"], ask
    text = found[0]["text"]
    assert text.startswith(f"booking-box, a Yerk AI ability ({words.ability('on')[1]}): Books a table in a booking "
                           "site's own reservation box, a frame of a subdomain of that site")
    for want in ("by its host and title alone, never by its address's path, query or fragment",
                 "a frame of any other site by its whole address, as before",
                 "read with the text ability's texts where the owner's Messages are in reach, else asked of the owner",
                 "each go on the owner's word (confirmed)", "the owner's own through tab-hold"):
        assert want in text, want
    assert text in hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert "booking-box" in tomllib.loads((REPO / "abilities.toml").read_text())["menu"]["desktop-browser"]["abilities"]
    assert [e["key"] for e in abilities.asked("ok book a table for two at the place on the corner, thursday at seven",
                                              y.memory, TAB)] == ["free-bookings"]
    assert not abilities.asked("the frame on the wall in the hall is crooked", y.memory, TAB)


def test_a_room_whose_intake_form_reads_as_a_payment_page_or_hides_its_answers_in_rich_text_boxes_hears_the_intake_forms_way(tmp_path):
    """need-2026-12-16-203: a room asked to fill in and send a clinic's online intake form found the browser reading it as a
    payment page, since one field asked for a health card number, and its long answers were rich-text boxes type could not
    find by label. Asked either way, a room gets intake-forms whole: a health plan's or an insurer's card is no payment
    card, a card's own field beside it still makes a payment page, and a rich-text box is typed into by its label, an
    answer of more than one line in one call, line for line."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("the browser calls the clinic's intake form a payment page because it has a health card number field",
                "type can't reach the rich text editor boxes on the form, they are quill editors",
                "the answers are role=textbox divs and type says NOT FOUND",
                "it thinks the health card field is a credit card"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["intake-forms"], (ask, [e["key"] for e in found])
    text = found[0]["text"]
    assert text.startswith(f"intake-forms, a Yerk AI ability ({words.ability('on')[1]}): Fills in and sends a clinic's "
                           "online intake form")
    for want in ("a field that asks for a health card number is no payment card's, so the form is no payment page",
                 "A health card is no payment card", "Payment still read as before", "A rich-text box is a field",
                 "A line break in a rich-text box is text, as in a textarea, so a room types an answer of more than one line into "
                 "either in one call, short or long, and each line lands as a line of its own and reads back as typed; in a one-line "
                 "field it is still an Enter, which waits for the owner's word, and Continue and Submit are clicked on the owner's "
                 "word as on any form."):
        assert want in text, want
    assert text in hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = "\n".join(abilities.explain("intake-forms", TAB["intake-forms"], TAB, y.memory))
    for want in ("(health, health care, health insurance, medical, Medicare, Medicaid, OHIP or insurance before card)",
                 "a field that says card number, credit card, cvc or security code beside it",
                 "its aria-labelledby, its aria-label, a label for its id", "fields lists each by its label"):
        assert want in told, want
    assert "intake-forms" in tomllib.loads((REPO / "abilities.toml").read_text())["menu"]["desktop-browser"]["abilities"]
    assert not abilities.asked("my card for the gym expires next month", y.memory, TAB)


def test_a_room_asked_to_put_a_photo_on_a_web_form_hears_the_upload_way(tmp_path):
    """need-2026-11-01-31: a room filled a listing form whose site wants a photo, and the browser's `set` on the file input
    met an InvalidStateError (a file input takes no typed value), so the form never sent. Asked that way, a room gets
    form-files whole: the browser plug-in's upload, the file copied to the browser's computer first, the owner's word."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("the site says to fix the errors: can you add photos to the listing from the ones I sent?", y.memory, TAB)
    assert [e["key"] for e in found] == ["form-files"]
    text = found[0]["text"]
    assert text.startswith(f"form-files, a Yerk AI ability ({words.ability('described')[1]}): Puts a file from the room's work folder")
    for want in ("One browser action, upload", "Copied first to the computer the browser runs on", "Set over the browser's "
                 "developer protocol", "The owner's word before each upload", "whose browser plug-in carries the upload action"):
        assert want in text, want
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert not abilities.asked("the photos are on the listing already, I added them myself", y.memory, TAB)


def test_a_room_whose_page_gives_a_file_through_a_button_with_no_link_hears_the_download_way(tmp_path):
    """need-2026-12-08-161: a signed-in page handed out its file through a Download button with no link behind it (a script
    button), and the room had no way to save it in its work folder: a click landed, and whatever the browser saved stayed on
    the browser's own computer. Asked that way, a room gets page-downloads whole: the browser plug-in's download, the file
    caught and read in the page, saved in the room's work folder, and what it cannot take said in words."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("the download button has no link, so how do we keep the file it gives?", y.memory, TAB)
    assert [e["key"] for e in found] == ["page-downloads"]
    text = found[0]["text"]
    assert text.startswith(f"page-downloads, a Yerk AI ability ({words.ability('described')[1]}): Saves the file a control on a signed-in page makes")
    for want in ("One browser action, download", "Caught in the page for that call only", "Read in the signed-in page",
                 "Saved in the room's own work folder", "Misses in words, nothing saved", "whose browser plug-in carries the download action",
                 "never reading the browser computer's own Downloads folder"):
        assert want in text, want
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert not abilities.asked("the file came through already, it is in the folder", y.memory, TAB)


def test_a_room_whose_download_is_gigabytes_hears_it_is_saved_over_calls(tmp_path):
    """need-2026-12-10-171: a signed-in page's Download button gave a file of well over a gigabyte, and the browser plug-in's
    download refused it at its 100 MB cap, nothing saved. Asked that way, a room gets page-downloads whole: a file up to
    4 GB taken a slice at a time, one longer than a call kept part way and gone on with by download on the tab alone, and
    the disk's room said before anything is written."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("the file is too big to download, a couple of gigabytes", "it said download takes 100 MB at most",
                "the archive is a file of gigabytes"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["page-downloads"], ask
        text = found[0]["text"]
        for want in ("such as a Download button with no link behind it, up to 4 GB, in the room's work folder",
                     "A file of gigabytes; Misses in words, nothing saved."):
            assert want in text, want
        assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    how = " ".join(TAB["page-downloads"]["how"])
    for want in ("a slice at a time, each written to a part file as it comes", "about 75 seconds on it (its last slice up to 20 more)",
                 "call download with that tab and no label, which goes on from there, nothing clicked, from an empty part too",
                 "closing that tab removes its part", "a file over 4 GB",
                 "512 MB left after it", "a page that let a file part way go (its part removed)"):
        assert want in how, want
    assert "over 100 MB" not in how
    assert not abilities.asked("the file is small and it came through already", y.memory, TAB)


def test_a_room_asked_to_keep_a_key_a_page_shows_hears_the_keep_way_never_the_read(tmp_path):
    """need-2026-11-09-76: a room asked to keep a bot's API key, shown on a signed-in settings page, in a locked file found
    the page's Copy button copied onto the browser computer's clipboard, a room cannot write the secrets folder, and
    reading the page put the key in its log. Asked that way, a room gets page-keys whole: the browser plug-in's keep, the
    value read in the page and written by the plug-in as a new file in the secrets folder, never shown, never over one."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("make the example bot and keep the api key it shows in a locked file", y.memory, TAB)
    assert [e["key"] for e in found] == ["page-keys"]
    text = found[0]["text"]
    assert text.startswith(f"page-keys, a Yerk AI ability ({words.ability('described')[1]}): Saves a key or token a web page shows")
    for want in ("One browser action, keep", "the page's own Copy button, clicked with the copy caught inside the page",
                 "Written by the plug-in itself", "Never over a file already there", "only on the owner's word",
                 "whose browser plug-in carries the keep action", "never by reading the page",
                 # the cold read (2026-11-09): by the page's url, the page never opened or read first, every key scrubbed after
                 "with the page's url", "the room never opening or reading that page first", "scrubs every NAME.key's value",
                 "a later read of that page shows <key>", "given the page's url, never by reading the page"):
        assert want in text, want
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert not abilities.asked("the key works now, thanks", y.memory, TAB)


def test_a_room_handed_a_login_hears_the_login_way_never_to_type_it_or_file_it(tmp_path):
    """need-2026-11-20-127: the owner sent a room a new site's login in pictures and said it needs to know their login; it
    could file no secret, and a password typed through a tool call lands in its transcript. Asked that way, a room gets
    logins whole: the owner's own /login, the daemon's file no room reads, and the browser typing it by name, unseen."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("these pictures are the example site's account, you need to know my login", y.memory, TAB)
    assert [e["key"] for e in found] == ["logins"]
    text = found[0]["text"]
    assert text.startswith(f"logins, a Yerk AI ability ({words.ability('on')[1]}): Saves a login the owner hands over")
    for want in ("with /login in any room", "never a room's session as a message would", "NAME.login in the private folder's secrets",
                 "type takes login and part, user or password", "in no tool call's arguments and no reply",
                 "Only on the login's own site over https", "never typed out, filed in memory or copied by the room"):
        assert want in text, want
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert "logins" not in [e["key"] for e in abilities.asked("the login code came, thanks", y.memory, TAB)]


def test_a_room_whose_form_never_takes_a_set_value_hears_the_typing_way(tmp_path):
    """need-2026-11-09-75: a room drove a quote form to its last text field, and the browser's `set` put the value there
    (the field showed it) while the page's React form never had it, so its Next stayed disabled. Asked that way, a room
    gets the browser entry whole, with its typing line: the plug-in's type, the browser's own text input, the field left so
    its checks run (a key of its own would push the abilities answer, 1,998 at main, past the 2,000 recall cap)."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("the form shows the number but the next button stays disabled, can you get past it?", y.memory, TAB)
    assert [e["key"] for e in found] == ["browser"]
    text = found[0]["text"]
    assert text.startswith(f"browser, a Yerk AI ability ({words.ability('described')[1]}): Drives a real browser")
    for want in ("A field typed as keys type it, by the browser action type in place of set, for a React or Angular form "
                 "that never sees a value a script sets and keeps its Next button disabled.", "Drives a real browser"):
        assert want in text, want
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert not abilities.asked("the form went through and the quote came back", y.memory, TAB)


def test_a_room_asked_for_a_picture_of_its_tab_hears_the_shot_way_never_the_desktops(tmp_path):
    """need-2026-10-28-28: a room asked for a picture of the page it was filling in found no screenshot among the browser's
    actions, and the desktop's screenshot shoots the owner's screen, where that browser shows no window. Asked that way, a
    room gets tab-shots whole, never pc-control's screenshot: the browser plug-in's shot, drawn by the browser itself,
    saved in the room's work folder to Read and send; asked for the screen, it still gets the desktop's entry."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("ok, can you send me a pic of the page you're filling in?", y.memory, TAB)
    assert [e["key"] for e in found] == ["tab-shots"]
    text = found[0]["text"]
    assert text.startswith(f"tab-shots, a Yerk AI ability ({words.ability('described')[1]}): Saves a picture of what one of the room's tabs")
    for want in ("One browser action, shot", "Drawn by the browser itself, so a tab with no window on the owner's screen is shot",
                 "Saved in the room's own work folder, to open with Read and send with send", "the owner's screen is never shot",
                 "Back in under a second from any of the room's tabs", "the window is never shown for it",
                 "A picture's numbers are the click's", "whose browser plug-in carries the shot action"):
        assert want in text, want
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert [e["key"] for e in abilities.asked("take a screenshot of my whole screen", y.memory, TAB)] == ["pc-control"]
    assert not abilities.asked("the page looks right now, no need for a screenshot", y.memory, TAB)


def test_a_room_asked_to_use_a_link_in_an_email_hears_the_links_way_never_the_mailbox_page(tmp_path):
    """need-2026-11-01-33: a room asked to cancel a booking by the Cancel link in its confirmation mail read the mail and
    had "Modify Cancel" as words, no address (the mail tool's text strips the tags), and the mail would not open by its
    row on the mailbox's web page. Asked that way, a room gets mail-links whole: the mail read lists each link's words
    beside its address, the room opens the one it was asked for in the browser by that address, and opening one is
    clicking it in the mail, so only for what the owner asked; a mail ask with no link in it still gets the email entry."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("can you cancel the table for me with the cancel link in the confirmation email?", y.memory, TAB)
    assert [e["key"] for e in found] == ["mail-links"]
    text = found[0]["text"]
    assert text.startswith(f"mail-links, a Yerk AI ability ({words.ability('described')[1]}): Gives a room each link in one of the "
                           "owner's emails, numbered, its words beside its address")
    for want in ("One mail read, with its links", "Each address whole or not at all",
                 "Opened in the browser by its address, never found on the mailbox's web page", "Only for what the owner asked",
                 "a room asked to use a link in an email reads the mail, then opens that link's address with the browser"):
        assert want in text, want
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = abilities.explain("mail-links", TAB["mail-links"], TAB, y.memory)
    assert next(x for x in told if x.startswith("- Only for what the owner asked:")).endswith("(cancel, confirm, unsubscribe).")
    assert [e["key"] for e in abilities.asked("search my email for the receipt", y.memory, TAB)] == ["email"]
    assert not abilities.asked("the table is cancelled, they sent me a cancellation email", y.memory, TAB)


def test_a_room_asked_for_a_link_or_a_button_in_an_email_hears_the_numbered_way_and_the_owners_word(tmp_path):
    """need-2026-11-07-74: a room asked whether a guest booking was still live read the booking's mails and got their words
    with every link stripped (the plug-in's main had never taken need 33's list), and the booking site kept no account page
    for a guest, so it filed a link from an email opened in the browser, or a button in it clicked. Asked that way, a room
    gets mail-links whole: each link numbered and opened by the mail and that number, so a long tracking address is never
    copied out, and one whose words say it acts (a Cancel, an answer such as I'll be there, or no words at all) held for the
    owner's word; a mail ask with neither a link nor a button in it still gets the email entry."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("can you open the link from an email the restaurant sent and check the booking is still on tonight?",
                "just click the button in that email, the one that says view reservation"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["mail-links"], ask
    text = found[0]["text"]
    assert text.startswith(f"mail-links, a Yerk AI ability ({words.ability('described')[1]}): Gives a room each link in one of the "
                           "owner's emails, numbered, its words beside its address")
    for want in ("Opened by the mail and the link's number, never copied out", "Held for the owner's word when its words say it acts",
                 "by the mail and the link's number where its browser takes them"):
        assert want in text, want
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = abilities.explain("mail-links", TAB["mail-links"], TAB, y.memory)
    assert [x.split(":")[0] for x in told if x.startswith(("- Opened", "- Only", "- Held"))] == [
        "- Opened in the browser by its address, never found on the mailbox's web page", "- Opened by the mail and the link's number, never copied out",
        "- Only for what the owner asked", "- Held for the owner's word when its words say it acts, as a click's label is"]
    assert next(x for x in told if x.startswith("- Opened by")).endswith("so a long tracking address reaches the page whole, and the reply names the link it opened.")
    assert next(x for x in told if x.startswith("- Held")).endswith("an answer such as I'll be there, Yes or No, and a link that shows no words.")
    assert [e["key"] for e in abilities.asked("search my email for the receipt", y.memory, TAB)] == ["email"]
    assert not abilities.asked("the button on the booking form is greyed out", y.memory, TAB)


def test_a_room_asked_to_read_a_file_an_email_carries_hears_the_attachment_way_never_to_ask_for_the_file(tmp_path):
    """need-2026-11-11-85: a room asked to read a quote an email carried as a PDF, to confirm what it said, had the file's
    name from the mail tool's read and no way to the file (the mail tool neither saved nor opened one, the attachments tool
    takes a Discord message's files only, and its shell has no network), so it asked the owner to send the file into the
    room. Asked that way, a room gets mail-files whole: the read numbers the mail's files, the plug-in's attachment action
    saves one by that number in the room's work folder, and the room opens the path with Read, never asking for the file;
    a mail ask with no file in it still gets the email entry, and a file posted again from a Discord message the
    attachments entry."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("can you read the quote the insurer sent? it's a pdf attached to the email, I need the deductible",
                "check the attachment in my gmail from the bank and tell me the total"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["mail-files"], ask
    text = found[0]["text"]
    assert text.startswith(f"mail-files, a Yerk AI ability ({words.ability('described')[1]}): Gives a room a file one of the "
                           "owner's emails carries")
    for want in ("One mail read, with its files; Saved by its number, or every one; Under the file's own name made safe; "
                 "Never out of the room's folder; Read as the mail is read; Refused in one line with its reason",
                 "saves the file by its number with that action, then opens the path it names with Read, never asking the owner "
                 "to send the file into the room"):
        assert want in text, want
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = abilities.explain("mail-files", TAB["mail-files"], TAB, y.memory)
    assert next(x for x in told if x.startswith("- Saved by its number")).endswith("and returns its path to open with Read.")
    assert next(x for x in told if x.startswith("- Never out of")).startswith(
        "- Never out of the room's folder: the reader walks to that folder a part at a time without following a link")
    assert [e["key"] for e in abilities.asked("search my email for the receipt", y.memory, TAB)] == ["email"]
    assert [e["key"] for e in abilities.asked("send the file again", y.memory, TAB)] == ["attachments"]
    assert not abilities.asked("I attached the file to my reply", y.memory, TAB)


def test_a_room_whose_clicks_in_the_owners_mail_app_were_refused_as_a_payment_page_hears_the_upsell_way(tmp_path):
    """need-2026-11-11-86: a room asked why it could not see a file a mail carried opened the owner's mail app in the
    browser, signed in, the mail on screen, and its click by position on the mail's file chip was refused: the browser read
    the whole mailbox as a payment page, since the app's blue Upgrade in its own top bar matched the pay words, so every
    click in it was refused, and the room asked the owner to send the file instead. Asked that way, a room gets
    upsell-pages whole: a plan offered in an app's own frame makes no payment page, that button is never clicked, the rest
    of the page takes clicks as any page does, and a mail's file comes by the attachment action; a booking ask still gets
    free-bookings, and a mail's file asked for the mail-files entry."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("why can't you click inside my gmail? the file is right there on the screen",
                "the browser says the tab is read as a payment page because of the upgrade button"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["upsell-pages"], ask
    text = found[0]["text"]
    assert text.startswith(f"upsell-pages, a Yerk AI ability ({words.ability('described')[1]}): Clicks and fills inside a "
                           "web app whose own frame offers a paid plan, such as a mail app's Upgrade button in its top bar")
    for want in ("The button decides by where it sits; Payment still read as before; Through web components too; The button "
                 "itself never clicked; The rest of the page as on any page", "that button is never clicked, and a page that "
                 "takes money is still never touched", "clicks a row or a file chip by position from a picture of the tab, "
                 "never asking the owner to send what the screen shows", "by the mail tool's attachment action"):
        assert want in text, want
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = abilities.explain("upsell-pages", TAB["upsell-pages"], TAB, y.memory)
    assert next(x for x in told if x.startswith("- The button decides")).endswith(
        "only inside a form, a dialog or a box of the page's own site, where it is a plan's last step and an Enter in the form "
        "can press it; one in the app's own frame, a top bar, a side bar or a banner, makes none.")
    assert next(x for x in told if x.startswith("- Payment still")).endswith(
        "makes a payment page wherever it shows, as a card field, a payment frame, a saved card and a payment service's address do.")
    assert next(x for x in told if x.startswith("- The button itself")).startswith(
        "- The button itself never clicked: by its words or by position, the owner's word or not")
    assert [e["key"] for e in abilities.asked("ok book a table for two at the place on the corner, thursday at seven",
                                              y.memory, TAB)] == ["free-bookings"]
    assert [e["key"] for e in abilities.asked("check the attachment in my gmail from the bank", y.memory, TAB)] == ["mail-files"]
    assert not abilities.asked("I upgraded my phone plan last week", y.memory, TAB)


def test_a_room_whose_click_on_a_job_card_was_refused_as_a_payment_page_hears_the_pay_filters_way(tmp_path):
    """need-2026-12-05-150: a room asked to read a job board's search results, opening every posting, had its click on a job
    card refused: the browser read the whole results page as a payment page, since the board's Pay filter, a button whose
    whole words are Pay and whose press opens its list of pay ranges, matched the pay words, and it opened each posting by a
    search address made narrow for it instead. Asked that way, a room gets pay-filters whole under the recall cap (it rides
    on the hands browser plug-in, whose test/run.mjs has the probe's rule and runs it in a headless browser): a button that
    opens a menu, a list or a panel and sends no form makes no payment page, a pay button that sends a form or says nothing
    of opening still does, the filter itself is never clicked, and a job card takes a click as on any page. An Upgrade ask
    still gets upsell-pages alone, a line on Yerk's own job cards gets no browser ability, and an everyday line about pay
    gets none."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("why won't the browser click a job card on the board? it says the results page is a payment page",
                "the pay filter is on, so every click on the listings gets refused"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["pay-filters"], ask
    text = found[0]["text"]
    assert text.startswith(f"pay-filters, a Yerk AI ability ({words.ability('described')[1]}): Clicks a job card on a job "
                           "board's search results page in the browser ability's browser, as on any page")
    for want in ("The button decides by what it says it does; Payment still read as before; The button itself never "
                 "clicked; The rest of the page as on any page", "that button itself is never clicked, and a page that "
                 "takes money is still never touched", "clicks each job card to read its posting, never opening each one by "
                 "a search address made narrow for it"):
        assert want in text, want
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = abilities.explain("pay-filters", TAB["pay-filters"], TAB, y.memory)
    decides = next(x for x in told if x.startswith("- The button decides"))
    assert all(w in decides for w in ("a menu, a list, a dialog or a panel (aria-haspopup, or aria-expanded either way) and it "
                                      "sends no form", "pays nothing")), decides
    held = next(x for x in told if x.startswith("- Payment still read as before:"))
    assert all(w in held for w in ("such a button that sends a form", "or that says nothing of opening",
                                   "a card field, a payment frame, a saved card or a payment service's address beside it "
                                   "still does")), held
    assert next(x for x in told if x.startswith("- The button itself")).startswith(
        "- The button itself never clicked: a Pay filter is still a pay button to a click, by its words or by position, the "
        "owner's word or not")
    card = next(x for x in told if x.startswith("- The rest of the page"))
    assert "a job card's title takes a click by label or by position" in card and "still waits for the owner's word" in card
    assert [e["key"] for e in abilities.asked("the browser says the tab is read as a payment page because of the upgrade button",
                                              y.memory, TAB)] == ["upsell-pages"]
    assert "pay-filters" not in [e["key"] for e in abilities.asked("the job cards in this room all read alike", y.memory, TAB)]
    assert not abilities.asked("my pay went up this year", y.memory, TAB)


def test_a_room_whose_form_send_met_a_robot_check_hears_the_form_checks_way(tmp_path):
    """need-2026-12-07-159: a room filling job applications on its person's word met a reCAPTCHA picture challenge on one
    site's send and a "verification failed" line on another's, both on a full page, which the browser's bot-check rule never
    named; it left both checks alone. Asked that way, a room gets form-checks whole under the recall cap (it rides on the
    hands browser plug-in, whose test/run.mjs has the rule and a click meeting each case): the check named on a full page,
    the room trying it itself on the same tab (the owner's standing order since), a check still there after a real try
    said as a miss, never handed, and a read for the confirmation after. A store's bot-check ask still gets store-stock alone, an ask to do the check oneself still gets
    tab-hold, a mail flagged as possible spam gets the email entry alone (the spam words reach form-checks only on a form's
    send), and an everyday line about robots gets none."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("the application says reCAPTCHA verification failed when you hit submit, can you get it through?",
                "it showed a picture challenge on submit, the i'm not a robot thing",
                "the application was flagged as possible spam when i hit submit"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["form-checks"], ask
    text = found[0]["text"]
    assert text.startswith(f"form-checks, a Yerk AI ability ({words.ability('described')[1]}): Sends a filled form, such as a "
                           "job application, when the site puts a robot check (a reCAPTCHA) in front of its send")
    for want in ("The check named on a full page too; The note after the click; A check still there after a real try; Never "
                 "handed", "and the room tries it itself on the same tab, the form as filled",
                 "names it and tries it itself on that tab, a real click on its box, saying a miss as a miss and never handing "
                 "the check to a person"):
        assert want in text, want
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = abilities.explain("form-checks", TAB["form-checks"], TAB, y.memory)
    named = next(x for x in told if x.startswith("- The check named on a full page too"))
    assert all(w in named for w in ("drawn at least 200 by 200 in front of the page", "reCAPTCHA verification failed",
                                    "after a click on a form's send only, when the click brought them",
                                    "the widget's own box, its badge and the words that a page is protected by reCAPTCHA "
                                    "name nothing", "nor do a check's words that stood on the page before the click")), named
    step = next(x for x in told if x.startswith("- A check still there after a real try"))
    assert all(w in step for w in ("the room says it missed it and what it tried, a miss and never a choice",
                                   "never taken as sent before that")), step
    assert next(x for x in told if x.startswith("- The note after the click")).endswith(
        "a picture round that follows is tried in the same tab.")
    assert [e["key"] for e in abilities.asked("is it in stock? there's a captcha on the store site", y.memory, TAB)] == ["store-stock"]
    assert [e["key"] for e in abilities.asked("my email got flagged as possible spam", y.memory, TAB)] == ["email"]
    assert [e["key"] for e in abilities.asked("let me do the captcha myself", y.memory, TAB)] == ["tab-hold"]
    assert not abilities.asked("the robot vacuum is stuck under the couch again", y.memory, TAB)


def test_a_room_asked_for_a_worker_a_script_starts_that_ends_silently_hears_the_no_reply_way(tmp_path):
    """need-2026-11-09-77: a timer script started a worker with `yerk worker start` each time something might need a look,
    and each run that answered NO_REPLY still asked its room for a relay turn. Asked that way, a room gets the workers entry
    whole, with its silent end: none when the last message is exactly NO_REPLY, the tool's or a script's alike (a key of its
    own would push the abilities answer, 1,998 at main, past the 2,000 recall cap)."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("can I start a worker from a script that ends silently on NO_REPLY?", y.memory, TAB)
    assert [e["key"] for e in found] == ["workers"]
    text = found[0]["text"]
    assert text.startswith(f"workers, a Yerk AI ability ({words.ability('on')[1]}): Heavy work leaves the room")
    assert ("none when its last message ends on a line of exactly NO_REPLY, however it was started (the tool, or `yerk worker start` in a "
            "timer's script, at any --effort): its card settles quiet and the ledger says why.") in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert not abilities.asked("the worker finished and the report is saved", y.memory, TAB)


def test_a_room_asked_about_a_run_that_wrote_a_sentence_before_no_reply_hears_the_last_line_way(tmp_path):
    """need-2027-01-01-235: small workers told to end on the one word NO_REPLY closed now and then on a sentence, a blank line
    and the token, and each such end was told to its room, the whole last message being compared with the token. Asked that
    way, a room gets the entry of its own whole: the last line decides, for a worker's end and a job's run alike. It is
    built, in the core menu entry, and the workers entry says the same of its silent end; an everyday line gets none."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("why did a worker that wrote a sentence before NO_REPLY still get a turn here?", y.memory, TAB)
    assert [e["key"] for e in found] == ["quiet-last-line"]
    text = found[0]["text"]
    assert text.startswith(f"quiet-last-line, a Yerk AI ability ({words.ability('on')[1]}): A worker or a scheduled job's run ends quiet when "
                           "the last line of its last message is exactly NO_REPLY, whatever it wrote above that line")
    assert "How it works: The last line alone; One reader; Nothing lost; The one word is still what a brief asks for." in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert "quiet-last-line" in tomllib.loads(table("abilities.toml").read_text())["menu"]["core"]["abilities"]
    assert not abilities.asked("the last line of the poem was the one she liked best", y.memory, TAB)


def test_a_room_asked_for_a_new_channel_to_try_a_room_in_hears_the_new_room_way(tmp_path):
    """need-2026-12-09-170: asked for a new channel to try a person's room out in, an owner room found its Discord tool only
    reads and posts and `yerk room add` writes rooms.toml, which no room writes. Asked that way, a room gets the new-room
    entry: its `new_room` tool, on the owner's own words, makes the channel and the room behind it."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("could you set up a new channel to try a room out in?", y.memory, TAB)
    assert "new-room" in [e["key"] for e in found]
    text = next(e["text"] for e in found if e["key"] == "new-room")
    assert "the room's `new_room` tool makes a private Discord channel NAME-on-yerk with the person let in" in text
    assert hooks.render_recall([e for e in found if e["key"] == "new-room"], [], int(y.budgets["per_message"]["on_hit"]["recall"]))


def test_a_room_asked_for_a_new_room_with_the_tools_of_the_room_it_is_made_like_hears_the_like_tools_way(tmp_path):
    """need-2026-12-23-214: rooms made like a room whose shell is trusted came out with Read, Grep and Glob and no sandbox table,
    and the lines written into rooms.toml after the make waited for yerkd's next start. Asked that way, a room gets the like-tools
    entry: the new block holds that room's tools and its own sandbox table, and the room is served with them at once."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("can the spare ones come with the tools of the room it is made like?", y.memory, TAB)
    assert "like-tools" in [e["key"] for e in found]
    text = next(e["text"] for e in found if e["key"] == "like-tools")
    assert "starts with that room's tools and its own sandbox table" in text and "no restart to read one" in text
    assert "A room made like one with no trusted shell gets Read, Grep and Glob and no table as before" in text
    assert hooks.render_recall([e for e in found if e["key"] == "like-tools"], [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert "like-tools" in tomllib.loads(table("abilities.toml").read_text())["menu"]["core"]["abilities"]


def test_a_room_asked_to_keep_files_in_its_own_folder_hears_the_person_writes_way(tmp_path):
    """need-2026-12-12-187: a person's room, made with Read, Grep and Glob alone, was asked to keep a few files in a folder of
    its work folder and found no tool that writes one. Asked that way, a room gets the person-writes entry: Write and Edit
    after its own tools, landing in its work folder alone, with no shell."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("could you keep files in this room's folder for the reading list?", y.memory, TAB)
    assert "person-writes" in [e["key"] for e in found]
    text = next(e["text"] for e in found if e["key"] == "person-writes")
    assert "starts with Claude Code's Write and Edit after its own tools" in text and "no shell comes with them" in text
    assert hooks.render_recall([e for e in found if e["key"] == "person-writes"], [], int(y.budgets["per_message"]["on_hit"]["recall"]))


def test_a_room_asked_to_have_a_person_s_room_take_a_website_s_messages_hears_the_room_sites_way(tmp_path):
    """need-2026-12-12-186: asked to have a person's room take that person's chat from a website, whose words come into the
    room's channel through a webhook, an owner room found Yerk answering a webhook only on yerkd.toml's test senders, read at
    the start. Asked that way, a room gets the room-sites entry: the people tool's `site`, from the owner's room by `room`."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("can her room take the messages from the website she signs in to?", y.memory, TAB)
    assert "room-sites" in [e["key"] for e in found]
    text = next(e["text"] for e in found if e["key"] == "room-sites")
    assert "the `people` tool's `site` names the webhook by a message it sent there" in text and "never as the owner" in text
    assert hooks.render_recall([e for e in found if e["key"] == "room-sites"], [], int(y.budgets["per_message"]["on_hit"]["recall"]))


def test_a_room_asked_to_change_a_sealed_rooms_voice_file_hears_it_reaches_that_rooms_next_message(tmp_path):
    """need-2026-12-12-189: asked to change a sealed room's voice file and have that room work by it from its next message,
    a room wrote the file and the sealed room was told nothing. Asked that way, a room gets the rules-changed entry: a sealed
    room is told what changed in its own files on its next message, never a shared rule."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("please update the voice file of the quiet room so it greets people by name", y.memory, TAB)
    assert "rules-changed" in [e["key"] for e in found]
    text = next(e["text"] for e in found if e["key"] == "rules-changed")
    assert "A sealed room is told the same of the mechanics and its own persona, rulebook and voice file, never a shared rule" in text
    assert hooks.render_recall([e for e in found if e["key"] == "rules-changed"], [], int(y.budgets["per_message"]["on_hit"]["recall"]))


def test_a_room_asked_whether_its_alike_job_cards_are_one_worker_hears_the_job_cards_way(tmp_path):
    """need-2026-11-16-100: asked whether six alike quiet cards were the same worker doing the same thing, a room read each
    id out of the ledger's workers table, since the cards named no job and hid each report's line. Asked that way, a room
    gets job-cards whole: each card names its job, and a quiet run shows its one-line result under "finished clean"."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("are these all the same worker doing the same thing? the cards all look the same", y.memory, TAB)
    assert [e["key"] for e in found] == ["job-cards"]
    text = found[0]["text"]
    assert text.startswith(f"job-cards, a Yerk AI ability ({words.ability('on')[1]}): A scheduled job's worker card names its job")
    assert "shows its REPORT.md's first line under \"finished clean\", whole over two phone lines" in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert [e["key"] for e in abilities.asked("which job was this card for?", y.memory, TAB)] == ["job-cards"]
    assert not abilities.asked("the job ran and its card settled quiet", y.memory, TAB)
    assert not abilities.asked("the cards are on the table, same as last week", y.memory, TAB)


def test_a_room_asked_for_a_scheduled_jobs_own_thinking_level_hears_the_schedule_way(tmp_path):
    """need-2026-11-09-79: a room on max started a bot's research runs as standing agent jobs, and each job's worker took the
    room's level, since neither the schedule tool nor `yerk schedule add` had a thinking level or a model. Asked that way, a
    room gets the schedule entry whole, with the job's own level and model (a key of its own would push the abilities
    answer, 1,993 at main, past the 2,000 recall cap)."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("can each job's effort be high on a cheaper model while this room stays on max?", y.memory, TAB)
    assert [e["key"] for e in found] == ["schedule"]
    text = found[0]["text"]
    assert text.startswith(f"schedule, a Yerk AI ability ({words.ability('on')[1]}): The schedule tool in every room")
    assert ("An agent job sets its own worker's thinking level and model (the tool's `effort` and `model`, `yerk schedule add "
            "--effort --model`, or the keys in jobs.toml; a model an alias or a full id on the install's list)") in text
    assert "one that sets neither runs on the room's live level and model" in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert [e["key"] for e in abilities.asked("what is the job's model now?", y.memory, TAB)] == ["schedule"]
    assert not abilities.asked("the job ran and its card settled quiet", y.memory, TAB)


def test_a_room_asked_which_of_its_jobs_are_stale_hears_the_job_look_way(tmp_path):
    """Asked whether it could suggest improvements to the owner's automations, a room had nothing to say but that it was coming."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for said in ("can you look over my jobs and drop the stale ones?", "which reminders I no longer need are still on?"):
        found = abilities.asked(said, y.memory, TAB)
        assert [e["key"] for e in found] == ["job-look"], said
    text = hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert "a script job with deliver \"tell\" whose line is `yerk jobs look`, once a week" in text and "nothing is removed or changed without that yes" in text
    assert '--room ROOM --kind script --deliver tell --when "Mon 10:00" --what "yerk jobs look"' in TAB["job-look"]["how"][0]


def test_a_room_asked_how_to_settle_a_lesson_out_of_the_shape_hears_the_keep_way_never_a_rewrite_of_his_words(tmp_path, capsys):
    """need-2026-11-23-137: the doctor found lessons written by hand out of the lesson shape every day and filed the need, and
    no proposal could settle one. Asked, a room gets lesson-keeps whole: a keep applied on the owner's word, none of their words
    changed, and `yerk explain curate` names it beside the other abilities its command serves."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("the doctor says a lesson out of the shape again; how do we settle it?", y.memory, TAB)
    assert [e["key"] for e in found] == ["lesson-keeps"]
    text = found[0]["text"]
    assert text.startswith(f"lesson-keeps, a Yerk AI ability ({words.ability('on')[1]}): Keeps the rule store in the Claude docs' lesson shape")
    assert "changes none of them" in text and "a keep proposed before the change is refused" in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert cli.main(["explain", "curate", "--private", str(EXAMPLE_PRIVATE), "--state", str(tmp_path)]) == 0
    assert TAB["lesson-keeps"]["what"] in capsys.readouterr().out.splitlines()


def test_a_room_whose_job_fired_as_the_jobs_file_was_rewritten_hears_the_job_fires_way(tmp_path):
    """need-2026-11-16-101: a job a script started answered "no job" from the daemon's fire in the second a one-shot took
    itself out of the jobs file, and the room had its script try the start again. Asked that way, a room gets job-fires
    whole: each change Yerk makes to the jobs file is swapped in whole, so a job fired in that instant starts, no retry."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("the daemon said no job while the jobs file was being rewritten; should the script retry?", y.memory, TAB)
    assert [e["key"] for e in found] == ["job-fires"]
    text = found[0]["text"]
    assert text.startswith(f"job-fires, a Yerk AI ability ({words.ability('on')[1]}): A job fired while the jobs file is being "
                           "rewritten still starts")
    assert "written beside it and swapped in with one rename" in text and "so neither needs a retry for it" in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert [e["key"] for e in abilities.asked("why was it fired but did not start?", y.memory, TAB)] == ["job-fires"]
    assert not abilities.asked("the job fired at nine and its card settled quiet", y.memory, TAB)


def test_a_room_asked_why_its_emails_land_in_spam_hears_the_email_name_way_and_whether_the_name_is_set_here(tmp_path, capsys):
    """need-2026-11-16-102: a room asked why the emails it sent in the owner's name landed in people's spam found them all
    under the bare address, since [gmail] name was not set, and could not check it: yerkd.toml is out of a room's reach.
    Asked that way, a room gets email-name whole, with a Here line saying whether the name is set on this install, read
    from yerkd.toml as the doctor reads it, never the name or the address, since any room may ask."""
    y, owner = Yerkd(EXAMPLE_PRIVATE, tmp_path), "@".join(["owner", "example.test"])
    (priv := tmp_path / "private").mkdir()
    s, gmail = replace(y.memory, private=priv), f'[gmail]\nuser = "{owner}"\npassword_file = "secrets/gmail.password"\n'
    (priv / "yerkd.toml").write_text(gmail)
    found = abilities.asked("why do the emails you send in my name land in people's spam?", s, TAB)
    assert [e["key"] for e in found] == ["email-name"] and hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert found[0]["text"].startswith(f"email-name, a Yerk AI ability ({words.ability('on')[1]}): An email in the owner's name goes "
                                       "out under the owner's name beside the address")
    assert found[0]["text"].endswith(f"Here: {words.EMAIL_NAMELESS_HERE}.") and owner not in found[0]["text"]
    (priv / "yerkd.toml").write_text(gmail + 'name = "Example Owner"\n')
    [e] = abilities.asked("would one I sent myself go to spam too?", s, TAB)
    assert e["text"].endswith(f"Here: {words.EMAIL_NAMED_HERE}.") and "Example Owner" not in e["text"] and owner not in e["text"]
    assert cli.main(["explain", "email-name", "--private", str(priv), "--state", str(tmp_path)]) == 0
    assert f"Here: {words.EMAIL_NAMED_HERE}" in capsys.readouterr().out.splitlines()
    for none in ("", "[gmail\n"):                         # no Gmail to send from, or a yerkd.toml that does not read: no Here
        (priv / "yerkd.toml").write_text(none)
        assert "Here:" not in abilities.asked("is my name on the emails you send?", s, TAB)[0]["text"]
    assert [e["key"] for e in abilities.asked("send an email for me", s, TAB)] == ["email"]


def test_a_room_asked_why_a_worker_waits_while_an_account_has_its_usage_back_hears_the_usage_back_way(tmp_path):
    """need-2026-11-17-104: a room asked why its worker waited for an account while two had usage left found the rest
    list holding one of them on a rate limit until the reset the limit named, days off, though its usage had come back,
    and started its worker there by name to skip the list. Asked that way, a room gets usage-back whole: such a rest ends
    on a reading of the usage back, taken about every 15 minutes and by /status, so no worker goes there by name for it."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("why is my worker waiting for an account when the other one's usage came back?", y.memory, TAB)
    assert [e["key"] for e in found] == ["usage-back"] and hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    text = found[0]["text"]
    assert text.startswith(f"usage-back, a Yerk AI ability ({words.ability('on')[1]}): An account's rest ends when its usage "
                           "comes back early")
    assert "the account is open again within about 15 minutes" in text and "so Fable's week never holds Opus" in text
    assert [e["key"] for e in abilities.asked("the card says it is still resting, until Sun 3a", y.memory, TAB)] == ["usage-back"]
    assert not abilities.asked("the dog is resting on the couch until dinner", y.memory, TAB)


def test_a_room_asked_for_no_chat_box_on_its_page_hears_the_page_tool_s_switch(tmp_path):
    """need-2026-11-09-81: asked on the live page a second time for no chat box, a room found no switch for the chat in its
    page tool, only the close button in the owner's browser. Asked that way, or about the chat on the right, or to bring
    it back, a room gets page-talk whole, with the page tool's switch (a key of its own would push the abilities answer,
    1,993 at main, past the 2,000 recall cap)."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("I do not want a chat box on the page", "why is the chat on the right still there?", "bring the chat back"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["page-talk"], ask
        assert "the chat closes to nothing (its button, or the room's `page` tool on the owner's ask, which opens it again too)" in found[0]["text"]
        assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    how = TAB["page-talk"]["how"][0]
    assert "`page` tool's `chat` closes it (closed) or opens it (open) on every open tab at once" in how


def test_a_room_asked_why_its_discord_replies_land_in_the_code_hears_the_page_talk_way(tmp_path):
    """need-2026-11-09-80: with a live page's chat closed, every line a room said from any thread went into the program, so a
    Discord answer and a job's nightly post landed in the owner's code. Asked that way, a room gets the page-talk entry
    whole, only its answers to the page in the program and every other line on the chat (a key of its own would push the
    abilities answer, 1,993 at main, past the 2,000 recall cap)."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("why are your discord replies in my code on the page?", y.memory, TAB)
    assert [e["key"] for e in found] == ["page-talk"]
    text = found[0]["text"]
    assert text.startswith(f"page-talk, a Yerk AI ability ({words.ability('on')[1]}): A room's live page holds code, talk")
    assert "what it says anywhere else (a Discord answer, a job's post) stays on the chat" in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert [e["key"] for e in abilities.asked("the patch notes in my code again", y.memory, TAB)] == ["page-talk"]
    assert not abilities.asked("the patch notes went out on discord", y.memory, TAB)


def test_a_room_asked_for_the_words_of_a_text_the_owner_sent_hears_the_blank_text_way(tmp_path):
    """need-2026-11-09-83: a room asked to confirm the words of a text the owner had just sent got an empty text field, as
    on every text they sent that evening. Asked that way, a room gets the text entry whole, with the words read from the rich
    copy and a blank said with its reason (a key of its own would push the abilities answer past the 2,000 recall cap)."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("what did i text her just now? confirm the exact words", y.memory, TAB)
    assert [e["key"] for e in found] == ["text"]
    text = found[0]["text"]
    assert "the owner's own sent ones too, whose words Messages often keeps only in its rich copy" in text
    assert "A blank text's words" in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert not abilities.asked("she sent the photo again", y.memory, TAB)


def test_a_room_asked_for_a_handed_tab_a_person_opens_from_home_hears_the_front_way(tmp_path):
    """need-2026-12-13-191: a room was to hand a tab to a person who reaches it from a website, on a device of their own at
    home, and the hand's link was the view's own address, the box's tailnet or its network, which that device is on
    neither of; a tunnel alone did not mend it, since the link named the view's own address and a port that moves inside
    its range. Asked that way, a room gets hand-anywhere whole: the link on the owner's own front with the view's port in
    its path, browserHandPort needed, a setting not taken named; and form-hand's and browser-hand's needs name the front
    where they named the tailnet alone."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("the person is on a laptop of their own, can they open the live view from home?", y.memory, TAB)
    assert [e["key"] for e in found] == ["hand-anywhere"]
    text = found[0]["text"]
    assert "browserHandPublic" in text and "The link on the owner's front, its port in its path;" in text
    assert "Needs: form-hand or browser-hand in the room, browserHandPort set, and the owner's own front" in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    for name in ("form-hand", "browser-hand"):
        assert "or on any network through the owner's own front (hand-anywhere)" in TAB[name]["needs"], name
    assert "hand-anywhere" in tomllib.loads(table("abilities.toml").read_text())["menu"]["browser"]["abilities"]
    assert not abilities.asked("we watched the game from home on the laptop", y.memory, TAB)


def test_a_room_asked_to_text_a_group_chat_hears_the_group_way(tmp_path):
    """need-2026-12-02-145: a room asked to post the owner's words into a group chat they already have had a text tool that
    took one number or address. Asked that way, a room gets the text entry whole, with the group chat named by its people
    and never a new group (a key of its own would add a name to the census under the recall cap)."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("can you tell the group chat the picnic moved indoors?", y.memory, TAB)
    assert [e["key"] for e in found] == ["text"]
    text = found[0]["text"]
    assert "or into a group chat the owner already has, named by everyone in it but the owner" in text and "Into a group chat" in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert not abilities.asked("the group photo came out well", y.memory, TAB)


def test_a_room_asked_whether_one_person_answered_a_text_hears_the_one_person_way(tmp_path):
    """need-2026-12-22-211: a room asked whether one person had answered a text had the newest texts of everyone together,
    which a busier thread had filled, and no way to name the person or a time to read from. Asked that way, a room gets the
    text entry whole, with the read narrowed to one person's thread and to a time (a key of its own would add a name to
    the census under the recall cap)."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("has the plumber answered my text from this morning?", y.memory, TAB)
    assert [e["key"] for e in found] == ["text"]
    text = found[0]["text"]
    assert "or one person's thread alone by their phone number or email address, from a time on or up to one" in text
    assert "One person, or a time" in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert not abilities.asked("she answered the door", y.memory, TAB)


def test_a_room_asked_to_type_into_a_field_it_focused_hears_the_type_way_and_the_web_component_form(tmp_path):
    """need-2026-11-09-74: a room asked to run a quote on a form drawn inside a web component saw the form only in a shot:
    the browser's read and its list of fields stopped at the page's footer, and a click by position focused the form's
    first field with no action to type into it. Asked that way, a room gets form-typing whole: the browser plug-in's type,
    into the field that has focus, typed by the browser itself; a select takes the option its words name; the web
    component's form is read, listed, filled and clicked by label; an Enter waits for the owner's word, and nothing is typed
    into a card field; a message about typing up a form gets no ability."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("the quote page draws its form but nothing lists it, can you type into the field you clicked?",
                "its fields are not listed, the form sits in a shadow root"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["form-typing"], ask
    text = found[0]["text"]
    assert text.startswith(f"form-typing, a Yerk AI ability ({words.ability('described')[1]}): Types into whatever field has focus "
                           "in one of the room's tabs")
    for want in ("One browser action, type; The field found first, as the browser will type into it; A select takes the option its "
                 "words name; A web component's form read too; The owner's word before an Enter",
                 "whose browser plug-in carries the type action", "clicks its field by position and types into it"):
        assert want in text, want
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = abilities.explain("form-typing", TAB["form-typing"], TAB, y.memory)
    assert next(x for x in told if x.startswith("- One browser action, type:")).startswith(
        "- One browser action, type: text into the field that has focus, typed by the browser itself over its developer protocol")
    assert next(x for x in told if x.startswith("- A web component's form read too:")).endswith(
        "one whose inside is closed to the page is reached by type alone.")
    held = next(x for x in told if x.startswith("- The owner's word before an Enter"))
    assert "nothing typed into a card field, the owner's word or not" in held and held.endswith("as one on the page does.")
    assert not abilities.asked("I have to type up the form for work tonight", y.memory, TAB)


def test_a_room_whose_click_took_the_first_of_several_alike_buttons_hears_the_nth_and_scroll_way(tmp_path):
    """need-2026-11-21-133: a room asked to read a seat map met three buttons of one label on a showtimes page, one for each
    group, and the browser's click by that label always took the first; the group it wanted sat below what the tab showed,
    and nothing moved the page. Asked that way, a room gets pick-and-scroll whole: the plug-in's click lists the controls
    by nth and never binds the first, takes one by nth, and its scroll moves the tab; a message about a scroll of paper gets
    no ability."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("three Preview seats buttons share the same label and the click always takes the first",
                "the group is below the visible part of the page, can you scroll down the page?"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["pick-and-scroll"], ask
    text = found[0]["text"]
    assert text.startswith(f"pick-and-scroll, a Yerk AI ability ({words.ability('described')[1]}): Clicks the second or third of "
                           "several controls that share one label")
    for want in ("Never the first by itself; Taken by nth; One browser action, scroll; A read, as a shot is",
                 "carries click's nth and the scroll action", "never clicking a filter or another control to move the page"):
        assert want in text, want
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = abilities.explain("pick-and-scroll", TAB["pick-and-scroll"], TAB, y.memory)
    assert next(x for x in told if x.startswith("- Never the first by itself:")).endswith("inside the page's untrusted wrap.")
    assert "is the one it clicks" in next(x for x in told if x.startswith("- Taken by nth:"))
    assert not abilities.asked("the scroll from the museum is on the shelf", y.memory, TAB)


def test_a_room_asked_whether_a_workers_tests_hold_on_the_box_hears_the_red_checks_way(tmp_path):
    """need-2026-11-21-135: a room asked whether a worker's tests held on the box read its pull request with github_state
    and got only that a check was red, no test named; the box CI's record sat where no room reads, and the room had no
    shell. Asked that way, a room gets red-checks whole: github_state gives each red check its words and reads the box
    CI's record of the head, the failing tests it names and their lines, from the folder [needs] ci_log names; it is on with the
    GitHub token as github-state is, and a message about tests at a school gets no ability."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("relay the worker and say whether its tests hold on the box", "why is the check red on that pull request?"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["red-checks"], ask
    text = found[0]["text"]
    assert text.startswith("red-checks, a Yerk AI ability (") and "Says why a check on a pull request of Yerk's own repository is red" in text
    assert "names the failing tests the record names and the lines that say what failed" in text and "[needs] ci_log in yerkd.toml" in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = abilities.explain("red-checks", TAB["red-checks"], TAB, y.memory)
    assert next(x for x in told if x.startswith("- What:")).endswith("a status cut mid-name adds none.")
    assert abilities.state("red-checks", TAB["red-checks"], TAB, y.memory) == abilities.state("github-state", TAB["github-state"], TAB, y.memory)
    assert not abilities.asked("which tests failed at school this week?", y.memory, TAB)


def test_a_room_asked_why_a_branch_has_not_reached_github_hears_the_held_branch_way(tmp_path):
    """need-2026-12-04-146: asked why a worker's branch had more commits than GitHub held, a room saw it ahead in github_state
    and could not tell whether the box's GitHub sync held it back or had not run since; the sync's log sat where a room's
    Glob was refused, and the room had no shell. Asked that way, a room gets held-branch whole: github_state reads the
    sync's own log, the file [needs] sync_log names, and says held back and why, not run since the head, failed or left
    for a person; it is on with the GitHub token as github-state is, and a message about a phone's sync or a tree's
    branch gets no ability."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("did the github sync hold it, or has it not run?", "why is that branch not on github when the worker committed it?"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["held-branch"], ask
    text = found[0]["text"]
    assert text.startswith("held-branch, a Yerk AI ability (") and "Says why a branch of Yerk's own repository has not reached GitHub" in text
    assert "never the words it found" in text and "[needs] sync_log in yerkd.toml" in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = abilities.explain("held-branch", TAB["held-branch"], TAB, y.memory)
    assert next(x for x in told if x.startswith("- Missing:")).endswith("a branch GitHub holds whole, or only behind it, reads no log.")
    assert abilities.state("held-branch", TAB["held-branch"], TAB, y.memory) == abilities.state("github-state", TAB["github-state"], TAB, y.memory)
    assert not abilities.asked("my phone's calendar sync stopped and a branch fell on the shed", y.memory, TAB)


def test_ordinary_messages_pull_no_ability_into_the_room(tmp_path):
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    assert {m: [e["key"] for e in abilities.asked(m, y.memory, TAB)] for m in ORDINARY} == {m: [] for m in ORDINARY}


def test_a_room_asking_what_can_you_do_gets_every_ability_by_state(tmp_path, capsys):
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    y.add_room("example-room", ConsoleChannel())
    SessionTable(tmp_path / "sessions.json").bind("example-room", "sid-w", "one")
    app = mcp_server.build(y, y.port, y.hook).streamable_http_app()
    with TestClient(app) as c:
        out = c.post("/hook", json={"hook_event_name": "UserPromptSubmit", "session_id": "sid-w",
                                    "prompt": "so what can you do?"}).json()
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert "- abilities, a Yerk AI ability (on): Says what Yerk AI can do" in ctx and "(yerk explain abilities)" in ctx
    assert f"{words.ability('described')[1]} ({len(DESCRIBED)}):" in ctx
    assert all(re.search(rf"[ (:]{re.escape(n)}[,.]", ctx) for n in TAB), [n for n in TAB if n not in ctx]
    assert cli.main(["explain", "abilities", "--private", str(EXAMPLE_PRIVATE), "--state", str(tmp_path)]) == 0
    said = capsys.readouterr().out
    assert said.startswith(f"{words.DONE} abilities: on") and all(n in said for n in TAB)


def test_a_room_asked_to_talk_in_the_code_with_bubbles_hears_the_page_talk_way(tmp_path):
    """need-2026-11-09-82: asked to talk to the owner inside the code, a room had its replies written into the program as plain
    #> lines in a one-colour editor, nothing on screen while it thought. Asked that way, a room gets the page-talk entry
    whole: bubbles under the line asked from, never in solution.py, the typing mark, Ctrl+Enter on a line and Python colours
    (a key of its own would push the abilities answer, 1,993 at main, past the 2,000 recall cap)."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("can you talk to me in the code with bubbles, not a chat box?", y.memory, TAB)
    assert [e["key"] for e in found] == ["page-talk"]
    text = found[0]["text"]
    assert ("its answers coming back as bubbles between the rows under the line asked from, never written into solution.py, "
            "with a typing mark there while it thinks; Ctrl+Enter or a line's number asks about that line") in text
    assert "the editors colour Python, the owner's own # lines in a colour of their own" in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert [e["key"] for e in abilities.asked("please upgrade the page", y.memory, TAB)] == ["page-talk"]
    assert not abilities.asked("the bubbles in the bath", y.memory, TAB)


SHIPPED_IN_PART = ("taste", "status-card", "safe-restarts", "dead-turns", "watchdog", "shell-guards", "import", "read-documents")


def test_an_ability_that_ships_says_built_and_one_that_ships_in_part_names_what_is_missing(tmp_path, capsys):
    """F9-07: a room asked whether it can do what the install ships never hears that it cannot. prompt-diff ships with the
    morning diff, measured (decision 26) by tests/test_observe.py's planted payload change that shows the next morning in the
    machine room only and tests/test_sheet_hard.py's part over its line said there once a day, so it says built; the eight
    that ship in part each say what is still missing, never only a layer that has shipped."""
    assert TAB["prompt-diff"]["state"] == "built" and "why_not" not in TAB["prompt-diff"], TAB["prompt-diff"].get("why_not")
    stale = {n: TAB[n]["why_not"] for n in SHIPPED_IN_PART if TAB[n]["state"] != "described" or "still missing: " not in TAB[n]["why_not"]}
    assert not stale, stale
    assert cli.main(["explain", "prompt-diff", "--private", str(EXAMPLE_PRIVATE), "--state", str(tmp_path)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f"{words.DONE} prompt-diff: {words.ability('on')[1]}" and abilities.HOW["built"] in lines
    assert not [x for x in lines if x.startswith("Why it is not built")], lines


ASK_NOUNS = ("RONA", "cactus", "Scarborough", "Midland", "IKEA", "Home Depot")


OLD_CHECK_WORDS = ("never solves", "neither solves", "nor spoofs", "passes itself off", "stops sending")


def test_an_owner_room_and_a_room_with_people_are_told_to_try_a_robot_check_themselves_and_never_to_hand_it(tmp_path):
    """The owner's standing order: a robot check in front of a form a room was asked to send is tried by the room itself,
    in every room, a miss said as a miss and the check never handed to a person, the owner included. Two rooms left one
    untried on main's words ("the owner passes it on the same tab ... since the browser never solves a check or passes
    itself off as a person"). The start an owner room and a room with people are sent (context.session_start, the file
    `yerk map` measures) holds none of the old phrases, and the form-checks line each is given when a message names a
    check (the per-message recall part, with the cost an owner room is told and without it) is the order, whole."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    conf = config.rooms(EXAMPLE_PRIVATE)["example-room"]
    b = context.room_budgets(EXAMPLE_PRIVATE, tmp_path)
    for room in (conf, {**conf, "people": [4242], "sealed": True, "privacy": "family"}):
        start = context.appended_file(context.session_start(EXAMPLE_PRIVATE, room, b, room_name="example-room"))
        assert start.strip() and not [w for w in OLD_CHECK_WORDS if w in start]
    what = ("Sends a filled form, such as a job application, when the site puts a robot check (a reCAPTCHA) in front of its "
            "send: the browser names the check after the click that met it, and the room tries it itself on the same tab, the "
            "form as filled: one real click on its box, then a read of the page for its hidden answer (a reCAPTCHA's response "
            "field holds a value) and the send pressed, a picture round that follows tried in the same tab; a check still "
            "there after a real try is said as a miss, with what was tried, never a choice, and is never handed to a person, "
            "the owner included.")
    assert TAB["form-checks"]["what"] == what
    head = (f"form-checks, a Yerk AI ability ({words.ability('described')[1]}): {what} {abilities.HOW['described']} The check "
            "named on a full page too; The note after the click; A check still there after a real try; Never handed. Needs: "
            "the browser ability's plug-in at a version that names a check in front of a form.")
    tail = (" Cost: none. Free path: this is the free path. Why it is not built: It rides on the browser ability, plug-in "
            "actions an install attaches, not code in this repo; an install whose browser plug-in names a check in front of a "
            "form has the way, and a room whose form send meets a robot check names it and tries it itself on that tab, a real "
            "click on its box, saying a miss as a miss and never handing the check to a person.")
    for told_cost, whole in ((True, head + tail), (False, head)):
        found = abilities.asked("it showed a picture challenge on submit, the i'm not a robot thing", y.memory, TAB, told_cost)
        assert [(e["key"], e["text"]) for e in found] == [("form-checks", whole)]
    told = abilities.explain("form-checks", TAB["form-checks"], TAB, y.memory)
    assert "- The note after the click: what the check guards has not gone through, and the room tries the check itself on " \
           "that tab: one real click on its box, then a read of the page for its hidden answer (a reCAPTCHA's response field " \
           "holds a value) and the send pressed again; a picture round that follows is tried in the same tab." in told
    assert "- Never handed: a robot check is never put on a person's screen or given to them by a link, the owner included, " \
           "in any room; form-hand and hold stay for a step only a person can do, such as a code sent to their phone or a " \
           "payment they confirm." in told
    for name in ("form-checks", "store-stock", "form-hand", "browser-hand", "hand-anywhere", "room-chrome"):
        said = " ".join(abilities.explain(name, TAB[name], TAB, y.memory))
        assert not [w for w in OLD_CHECK_WORDS if w in said], name
        assert not re.search(r"robot check[^.;]*hand(ed|s)? (it )?to the person|so they pass (the|its) (robot )?check", said), name


def test_store_stock_names_the_bot_check_and_web_fetch_for_what_it_is_and_prices_it_as_the_web_ability_does(tmp_path, capsys):
    """Need 97 (2026-11-14): a room asked to check a store's live stock met a retailer's product page empty behind a captcha
    frame in the automated browser and, handed an opaque empty page, improvised off a photo of the stock box. The ability
    (it rides on the hands browser plug-in, whose test/run.mjs has the note) names the bot-check and the ways that still
    read the count, web_fetch or the owner's own screen. PR 81's cold read: the first cut called the check a wall never
    worked around while it sent the room to web_fetch, whose ladder is a stealth browser and captcha solvers, and put
    web_fetch's paid rungs under the daily cap only web_research has. The owner's standing order since: a bot-check is
    the room's to try itself on that tab, never handed to a person; web_fetch's ladder is named for what it is, and its cloud-browser rungs are priced as the web ability's
    own price line prices them; a message that asks whether a store has an item in stock surfaces it, and an everyday one
    (a store's parking too) does not."""
    ab = TAB["store-stock"]
    assert ab["state"] == "described" and ab["tier"] == "free" and "key" not in ab
    text = " ".join([ab["what"], *ab["how"], ab["why_not"], ab["free_path"]])
    assert all(w in text for w in ("bot-check", "the room tries it itself on that tab, one real click on its box, never handing "
                                   "it to a person", "web_fetch", "stealth browser",
                                   "captcha solver", "names the wall", "their own screen", "live read"))
    held = [w for w in ("never worked around", "left alone", "rather than defeating", "honest way") if w in text]
    assert not held, ("the check is not called left alone while the room is sent to a ladder that solves one", held)
    assert "daily cap" not in ab["price"] and all(w in ab["price"] for w in ("included calls and hours", "spend row"))
    assert re.search(r"cloud-browser read inside its plan's included calls and hours", TAB["web"]["price"])
    assert re.search(r"research run [^;]*daily cap", TAB["web"]["price"]), "the web ability's one daily cap is research's"
    assert not any(n in json.dumps(ab, ensure_ascii=False) for n in ASK_NOUNS), "no person or place from the ask is named"
    for ask in ("can you make sure the store has one in stock before I go?", "does the store have any left?"):
        assert "store-stock" in [e["key"] for e in abilities.asked(ask, None, TAB)], ask
    for ask in ("I have to fill out a form for work", "does the store have parking?", "check my stocks", "out of stock on milk"):
        assert not any(e["key"] == "store-stock" for e in abilities.asked(ask, None, TAB)), ask
    assert cli.main(["explain", "store-stock", "--private", str(EXAMPLE_PRIVATE), "--state", str(tmp_path)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[:2] == [f"{words.NOTHING} store-stock: {words.ability('described')[1]}", ab["what"]]
    assert abilities.HOW["described"] in lines


def test_a_room_whose_reel_instagram_shuts_to_a_logged_out_reader_hears_the_signed_in_browsers_way(tmp_path, capsys):
    """need-2026-11-18-111: a room sent an Instagram reel to watch met watch's "Instagram sent an empty media response"
    twice (the account limits who sees it, and watch reads logged out), and the signed-in browser's background tab painted
    a black frame with no sound. Asked that way, a room gets locked-reels whole under the recall cap: the browser plug-in's
    video action reads the post signed in and saves its video in the room's work folder, then watch on that path; the
    session never leaves the browser; and its built part is watch, whose entry names it."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("it says people under 18 can't see this, can you still watch the reel?", y.memory, TAB)
    assert "locked-reels" in [e["key"] for e in found]
    text = next(e["text"] for e in found if e["key"] == "locked-reels")
    assert text.startswith(f"locked-reels, a Yerk AI ability ({words.ability('described')[1]}): Watches an Instagram reel or post")
    for want in ("The wall named with its way", "One browser action, video", "Read as the post's own player reads it",
                 "Saved in the room's own work folder", "Then watch on that path", "whose browser plug-in carries the video action",
                 "never answering off the caption or a black frame of the playing tab"):
        assert want in text, want
    assert hooks.render_recall([e for e in found if e["key"] == "locked-reels"], [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = "\n".join(abilities.explain("locked-reels", TAB["locked-reels"], TAB, y.memory))
    for want in ("never yt-dlp's advice on cookies", "no cookie is read or copied", "never shown to the room",
                 "the room calls the video action again there; the owner signs one in only when neither is",
                 "never through a link the room's shell left there"):
        assert want in told, want
    assert "(yerk explain locked-reels)" in " ".join(TAB["watch"]["how"])
    assert cli.main(["explain", "locked-reels", "--private", str(EXAMPLE_PRIVATE), "--state", str(tmp_path)]) == 0
    assert "Built part: watch (yerk explain watch)" in capsys.readouterr().out.splitlines()
    assert not abilities.asked("I watched the reel on my phone, it was good", y.memory, TAB)


def test_a_room_whose_youtube_video_came_back_with_its_captions_and_no_frames_hears_the_tried_again_way(tmp_path, capsys):
    """need-2026-12-28-223: a room's watch on a YouTube link came back twice with the video's captions and no video ("unable
    to download video data: HTTP Error 403: Forbidden"), so no frames. Asked that way, a room gets youtube-video under the
    recall cap, and its whole way from yerk explain: every yt-dlp run told it may use Node, a YouTube link's refused run
    tried again, a refusal that stands said in yt-dlp's words; and watch's own entry names it."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("watch said unable to download video data, can you still get the frames?", y.memory, TAB)
    assert "youtube-video" in [e["key"] for e in found]
    text = next(e["text"] for e in found if e["key"] == "youtube-video")
    assert ": A YouTube video's picture pulled though YouTube refuses a logged-out reader by chance" in text
    assert "How it works: The runtime; Tried again; Why again; A refusal that stands; Other sites; An older yt-dlp." in text
    assert hooks.render_recall([e for e in found if e["key"] == "youtube-video"], [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = " ".join("\n".join(abilities.explain("youtube-video", TAB["youtube-video"], TAB, y.memory)).split())
    for want in ("carries `--js-runtimes node` after the program's name", "is run again after 5 s and once more after 10 s",
                 "both refusals come and go for a logged-out reader", "the note in yt-dlp's words", "and no login is used",
                 "a link that is not YouTube's is run once", "its run is made again without those words"):
        assert want in told, want
    assert "(yerk explain youtube-video)" in " ".join(TAB["watch"]["how"])
    assert cli.main(["explain", "youtube-video", "--private", str(EXAMPLE_PRIVATE), "--state", str(tmp_path)]) == 0
    assert "never yt-dlp's advice on cookies" in " ".join(capsys.readouterr().out.split())
    assert not abilities.asked("I watched a video about bread on my phone, it was good", y.memory, TAB)
    # any page a script asks for can answer in those words: a 403 alone is no YouTube video
    assert "youtube-video" not in [e["key"] for e in abilities.asked("the script stopped with HTTP Error 403: Forbidden on the price page", y.memory, TAB)]


def test_a_room_whose_order_form_was_refused_as_a_payment_page_hears_the_order_form_way(tmp_path, capsys):
    """need-2026-11-19-125: a room asked to order a toll road's transponder on the owner's word filled the order form to its
    review step, whose payment method was "Bill me" and which asked for no card or bank details, and the browser refused
    its terms box and its Submit Order as on a payment page, the owner's own order included, since Submit Order is a pay
    button's words; the order then went in through the desktop tool, which reads nothing of a page. Asked that way, a
    room gets order-forms whole under the recall cap (it rides on the hands browser plug-in, whose test/run.mjs has the
    order form): built again after PR 109's three cold reads, and fixed where a sentence or a choice's caption still let a
    page through, the page earns the order form by a payment method whose value is an invoice in force, or it is a payment
    page as it always was; a sentence counts for nothing, a choice holds its own words and those drawn on its row, and one
    the browser cannot tie to any words puts nothing in force; the owner's word sends the order, a
    page that takes card or bank details is still never touched, and the page's words stay a record. free-bookings no longer
    says an amount marks a payment page, which the browser never read. upsell-pages no longer names Place order among
    the buttons that mark a payment page wherever they show; a booking ask still gets free-bookings; no person or place
    from the ask is named; an everyday message about an order gets no ability."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("the browser would not let you submit the order? it's billed on the next invoice",
                "the payment method says bill me, so place the order"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["order-forms"], ask
    text = found[0]["text"]
    assert text.startswith(f"order-forms, a Yerk AI ability ({words.ability('described')[1]}): Sends an order form the owner "
                           "ordered in the browser ability's browser when the page gives an invoice as its payment method")
    for want in ("The page earns it or it is a payment page; The owner's word for the order; Payment still read as before; "
                 "The page's words stay a record", "a page that takes money is still never touched",
                 "any other page with an order button is a payment page, as it always was",
                 "reads an order form by the page's own payment method has it there",
                 "nor a page that says invoice only in a sentence"):
        assert want in text, want
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = abilities.explain("order-forms", TAB["order-forms"], TAB, y.memory)
    # built again (PR 109's three cold reads each found a way of paying a list of payments missed), and fixed where a
    # sentence or a choice's caption still let a page through: the page earns the order form by its payment method's
    # invoice value in force alone, no other payment method, no choice not chosen holding that value on its row, no choice
    # it cannot tie to any words, nothing drawn it cannot read; a miss refuses, and so does what it did not read
    decides = next(x for x in told if x.startswith("- The page earns it or it is a payment page:"))
    assert all(w in decides for w in ("makes a payment page unless a payment method on the page has an invoice as its value, "
                                      "in force", "Bill me", "a sentence such as billed on your next invoice counts for nothing",
                                      "counts only when the page marks it chosen",
                                      "a radio, a checkbox or a switch, the page's own or drawn by role, holds its own words "
                                      "and those drawn on its row",
                                      "so one not chosen on the invoice's row takes it out of force, labelled or not",
                                      "one the browser cannot tie to any words puts nothing in force",
                                      "Payment method: X refuses for every X that is no invoice", "a made-up name alike",
                                      "a frame of another site or an embedded object at any size",
                                      "a bot check's own frame aside", "so a miss is a refusal",
                                      "what the browser did not read refuses too")), decides
    assert "with no not before it" not in decides and "the page itself says" not in decides, decides
    assert "by its label, its parent or its own row" not in decides, decides
    assert decides.endswith("and the refusal names the rule that stopped it.")
    word = next(x for x in told if x.startswith("- The owner's word for the order:"))
    assert "the order button's own click included" in word and "how it is billed" in word
    assert "the invoice payment method it matched and what was checked and found absent, never that the page takes no card as fact" in word, word
    held = next(x for x in told if x.startswith("- Payment still read as before:"))
    assert "nothing on the page is set or clicked, the owner's word or not, the invoice words or not" in held, held
    assert all(w in held for w in ("a card field", "bank details", "a masked number", "another pay button", "a hidden one included"))
    fb = " ".join(TAB["free-bookings"]["how"])
    assert "never an amount alone" in fb and "no amount" not in fb and "the money in its words" not in fb, fb
    up = next(x for x in abilities.explain("upsell-pages", TAB["upsell-pages"], TAB, y.memory) if x.startswith("- Payment still"))
    assert "Place order" not in up and "(Pay, Buy now, Checkout)" in up, up
    assert not any(n in text_of(TAB["order-forms"]) for n in ("407", "ETR", "grandmother")), "no person or place from the ask"
    assert [e["key"] for e in abilities.asked("ok book a table for two at the place on the corner, thursday at seven",
                                              y.memory, TAB)] == ["free-bookings"]
    assert not abilities.asked("the order came yesterday, thanks", y.memory, TAB)
    assert cli.main(["explain", "order-forms", "--private", str(EXAMPLE_PRIVATE), "--state", str(tmp_path)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[:2] == [f"{words.NOTHING} order-forms: {words.ability('described')[1]}", TAB["order-forms"]["what"]]
    assert abilities.HOW["described"] in lines


def test_a_room_whose_checkout_shows_the_card_the_store_keeps_hears_the_another_card_way(tmp_path):
    """need-2026-12-12-181: a room asked to pay with another of the owner's cards reached a checkout that showed the card the
    store keeps on file, its form for another card behind the store's own button, and the browser refused that button on the
    payment page, where a click took a box or a choice alone. Asked that way, a room gets another-card whole under the recall
    cap (it rides on the hands browser plug-in, whose test/run.mjs has the rule and the wall's case): the store's own control
    by its whole words, pressed by its label on the owner's word, never one that sends the checkout's form, then a new
    picture and pay as buy does. It is built, beside buy in the desktop browser's menu entry; an ask to buy still gets buy
    alone, and an everyday line about a card gets none."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("the checkout only shows the saved card, can you use a different card?",
                "pay with another card, not the card on file", "it should use a different payment method than that one"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["another-card"], (ask, [e["key"] for e in found])
    ab = TAB["another-card"]
    assert ab["state"] == "built" and "why_not" not in ab and ab["tier"] == "free"
    text = found[0]["text"]
    assert text.startswith(f"another-card, a Yerk AI ability ({abilities.state('another-card', ab, TAB, y.memory)[1]}): Pays a "
                           "store's checkout with another card the owner saved with /card when the store shows a card it keeps")
    assert ("The store's own control, by its whole words; Pressed on the owner's word, by its label only; Never one that sends "
            "the checkout's form; Then a new picture; No card of the owner's on file yet") in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = abilities.explain("another-card", ab, TAB, y.memory)
    pressed = next(x for x in told if x.startswith("- Pressed on the owner's word"))
    assert all(w in pressed for w in ("judges the control and presses it in one page call", "a button that sends no form or a link",
                                      "asked by position it is refused")), pressed
    sends = next(x for x in told if x.startswith("- Never one that sends the checkout's form"))
    assert all(w in sends for w in ("can pay with the card the store keeps", "the owner's word or not", "by the tab hold",
                                    "a radio or a checkbox with those words stays a choice")), sends
    assert "a new shot" in next(x for x in told if x.startswith("- Then a new picture"))
    assert not life(text_of(ab)) and not [w for w in DEV if w in text_of(ab)]
    menu = tomllib.loads(table("abilities.toml").read_text())["menu"]
    assert [n for n, e in menu.items() if "another-card" in e["abilities"]] == ["desktop-browser"]
    assert [e["key"] for e in abilities.asked("buy it for me with the card i saved", y.memory, TAB)] == ["buy"]
    assert not abilities.asked("my library card expired last week", y.memory, TAB)


def test_a_room_whose_order_page_says_nothing_of_paying_hears_the_order_on_word_way(tmp_path):
    """order-on-word-2026-12-31: a room asked to send an order in a shop's own dialog met a page that said nothing of paying, and
    the browser refused every click on it as on a payment page, the owner's word or not. Asked that way, a room gets
    order-on-word whole under the recall cap (it rides on the hands browser plug-in, whose test/run.mjs has the press and what
    stops it, in a real engine too): asked and never guessed, the card with its last line, the page read again at the press,
    never where a card is taken, one yes for one press. It is built, in the desktop browser's menu entry; order-forms says
    where it ends; an invoiced order still gets order-forms alone, a purchase buy, and an everyday line about an order none."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("the shop's page says nothing about paying, can you still send it?", "the browser won't press the order button on the seed shop",
                "that page doesn't say how it's paid, put it through for me"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["order-on-word"], (ask, [e["key"] for e in found])
    ab = TAB["order-on-word"]
    assert ab["state"] == "built" and "why_not" not in ab and ab["tier"] == "free"
    text = found[0]["text"]
    assert text.startswith(f"order-on-word, a Yerk AI ability ({abilities.state('order-on-word', ab, TAB, y.memory)[1]}): Places an order whose "
                           "page does not say how it is paid, in the browser ability's browser, on the owner's yes to a card")
    assert "Asked, never guessed; The card; Read again at the press; Never where a card is taken; One yes, one press" in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = abilities.explain("order-on-word", ab, TAB, y.memory)
    card = next(x for x in told if x.startswith("- The card:"))
    assert all(w in card for w in ("last, always, that a card kept with that shop could still be charged", "confirmed flag never stands for the owner's yes",
                                   "a worker never places one")), card
    again = next(x for x in told if x.startswith("- Read again at the press:"))
    assert all(w in again for w in ("in one page call", "a line of the card the page holds no more", "a second button of the same words", "press nothing")), again
    assert "a saved card" in next(x for x in told if x.startswith("- Never where a card is taken"))
    assert not life(text_of(ab)) and not [w for w in DEV if w in text_of(ab)]
    menu = tomllib.loads(table("abilities.toml").read_text())["menu"]
    assert [n for n, e in menu.items() if "order-on-word" in e["abilities"]] == ["desktop-browser"]
    assert "(order-on-word)" in TAB["order-forms"]["what"] and "(order-on-word)" in " ".join(TAB["order-forms"]["how"])      # where it ends
    assert [e["key"] for e in abilities.asked("the payment method says bill me, so place the order", y.memory, TAB)] == ["order-forms"]
    assert [e["key"] for e in abilities.asked("buy it for me with the card i saved", y.memory, TAB)] == ["buy"]
    assert not abilities.asked("the order came yesterday, thanks", y.memory, TAB)


def test_a_room_asked_to_read_a_bill_behind_a_payment_pages_own_button_hears_the_bill_view_way(tmp_path):
    """need-2026-12-29-226: a room asked to check a bill before it was paid opened the pay page the bill came on and read its
    total; the bill itself sat behind the page's own button, and the browser pressed nothing on a payment page without the
    owner's word, and on it only a box, a choice or the control for another card. Asked that way, a room gets bill-view whole
    under the recall cap (it rides on the hands browser plug-in, whose test/run.mjs has the rule and the wall's case, one in
    a real engine): the page's own control by its whole words, pressed with no word by its label only, never one that sends
    the checkout's form, then the bill read, and everything else there waiting as before. It is built, beside another-card
    in the desktop browser's menu entry; an ask to pay with another card still gets another-card alone, and an everyday
    line about a bill gets none."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("the pay page only shows a total, can you open the invoice behind its button?",
                "could you look at the bill before anything is paid on that link",
                "press view invoice and tell me the lines on it", "can you check the invoice before it goes through?"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["bill-view"], (ask, [e["key"] for e in found])
    ab = TAB["bill-view"]
    assert ab["state"] == "built" and "why_not" not in ab and ab["tier"] == "free"
    text = found[0]["text"]
    assert text.startswith(f"bill-view, a Yerk AI ability ({abilities.state('bill-view', ab, TAB, y.memory)[1]}): Reads the "
                           "bill behind a payment page's own button before anything is paid")
    assert ("The page's own control, by its whole words; Pressed with no word, by its label only; Never one that sends the "
            "checkout's form; Then the bill is read; Everything else there waits as before") in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = abilities.explain("bill-view", ab, TAB, y.memory)
    pressed = next(x for x in told if x.startswith("- Pressed with no word"))
    assert all(w in pressed for w in ("only when the label is such words whole", "judges the control the label finds by its own words",
                                      "presses it in one page call", "a button that sends no form or a link",
                                      "asked by position it is refused")), pressed
    sends = next(x for x in told if x.startswith("- Never one that sends the checkout's form"))
    assert all(w in sends for w in ("can pay with a card the page keeps", "the owner's word or not", "by the tab hold")), sends
    read = next(x for x in told if x.startswith("- Then the bill is read"))
    assert all(w in read for w in ("named in the reply", "a new picture of the tab", "download with the same label")), read
    assert "the card and the pay button by pay alone" in next(x for x in told if x.startswith("- Everything else there waits"))
    assert not life(text_of(ab)) and not [w for w in DEV if w in text_of(ab)]
    menu = tomllib.loads(table("abilities.toml").read_text())["menu"]
    assert [n for n, e in menu.items() if "bill-view" in e["abilities"]] == ["desktop-browser"]
    assert [e["key"] for e in abilities.asked("pay with another card, not the card on file", y.memory, TAB)] == ["another-card"]
    assert not abilities.asked("the power bill came in the post this morning", y.memory, TAB)


def test_a_room_whose_sites_json_page_met_page_not_found_hears_the_site_data_way(tmp_path):
    """need-2026-12-13-193: a room asked for a signed-in site's own data, a list its page shows a screen at a time, opened the
    site's JSON API address in the browser, and the site answered Page Not Found, since a page load sends no header and that
    API answers only a request carrying the header the site's own pages send. Asked that way, a room gets site-data whole
    under the recall cap (it rides on the hands browser plug-in, whose test/run.mjs has the rule and the wall's case in a real
    engine): the browser's fetch on one of the room's tabs, the page's own request with its session and no cookie given or
    read, the tab's own site only, what is refused by name and on sight, the answer saved whole in the room's work folder and
    the misses in words. It is built, beside another-card in the desktop browser's menu entry; an everyday line gets none."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("the json page says page not found on the api, can you get it another way?",
                "it needs a request header, so opening the address won't do",
                "can you run a fetch from inside the page instead of scrolling?"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["site-data"], (ask, [e["key"] for e in found])
    ab = TAB["site-data"]
    assert ab["state"] == "built" and "why_not" not in ab and ab["tier"] == "free"
    text = found[0]["text"]
    assert text.startswith(f"site-data, a Yerk AI ability ({abilities.state('site-data', ab, TAB, y.memory)[1]}): Reads a "
                           "signed-in site's own data pages, such as its JSON API, through the browser ability's browser")
    assert ("One browser action, fetch, on one of the room's tabs; The page's own request; The tab's own site only; Refused "
            "before anything is asked; Saved whole in the room's work folder; Misses in words, nothing saved") in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = abilities.explain("site-data", ab, TAB, y.memory)
    own = next(x for x in told if x.startswith("- The tab's own site only"))
    assert all(w in own for w in ("as the browser itself lists it", "refused before the page is asked", "same-origin mode")), own
    shut = next(x for x in told if x.startswith("- Refused before anything is asked"))
    assert all(w in shut for w in ("a Cookie header", "a method override", "Discord's own app", "a payment service's host",
                                   "one the owner holds")), shut
    assert "none is given, read or returned; GET only" in next(x for x in told if x.startswith("- The page's own request"))
    assert "scrubbed of every secret the plug-in keeps" in next(x for x in told if x.startswith("- Saved whole"))
    assert not life(text_of(ab)) and not [w for w in DEV if w in text_of(ab)]
    menu = tomllib.loads(table("abilities.toml").read_text())["menu"]
    assert [n for n, e in menu.items() if "site-data" in e["abilities"]] == ["desktop-browser"]
    assert not abilities.asked("the page took a while to load on my phone", y.memory, TAB)


def test_a_room_whose_click_on_a_link_was_refused_for_a_word_in_it_hears_the_page_links_way(tmp_path):
    """need-2026-12-31-231: a room asked to read a forum's threads could not reach one from the topic list, since a click on
    a thread's link waited for the owner's word for a word in the link's own words, and nothing gave the link's address to
    open instead. Asked that way, a room gets page-links whole under the recall cap (it rides on the hands browser plug-in,
    whose test/run.mjs has the list, the wall's case and the look in a real engine): the browser's links on one of the
    room's tabs, each link's words beside its address, followed by its address and never pressed, the click's gate as it
    was, what is not listed and the untrusted wrap. It is built, beside site-data in the desktop browser's menu entry; an
    everyday line gets none."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("the click on the link was refused, is there another way to the thread?",
                "can you get the link's address off the page?",
                "list the links on that page, i want to see where each goes"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["page-links"], (ask, [e["key"] for e in found])
    ab = TAB["page-links"]
    assert ab["state"] == "built" and "why_not" not in ab and ab["tier"] == "free"
    text = found[0]["text"]
    assert text.startswith(f"page-links, a Yerk AI ability ({abilities.state('page-links', ab, TAB, y.memory)[1]}): Lists the "
                           "links of a page open in the browser ability's browser, each with its words and its address")
    assert ("One browser action, links, on one of the room's tabs; Kept by words; Followed by its address, never pressed; "
            "A click keeps its gate; Only for what the owner asked where a link acts; Not listed; Inside the untrusted wrap") in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = abilities.explain("page-links", ab, TAB, y.memory)
    way = next(x for x in told if x.startswith("- Followed by its address, never pressed"))
    assert all(w in way for w in ("the browser's open", "in a tab of its own", "nothing on the listed page is clicked")), way
    gate = next(x for x in told if x.startswith("- A click keeps its gate"))
    assert all(w in gate for w in ("still waits for the owner's word", "a link included", "its refusal names this way")), gate
    out = next(x for x in told if x.startswith("- Not listed"))
    assert all(w in out for w in ("a jump inside the page", "no web address", "Discord's own app", "a tab the owner holds")), out
    assert "only on the owner's ask" in next(x for x in told if x.startswith("- Only for what the owner asked"))
    assert not life(text_of(ab)) and not [w for w in DEV if w in text_of(ab)]
    menu = tomllib.loads(table("abilities.toml").read_text())["menu"]
    assert [n for n, e in menu.items() if "page-links" in e["abilities"]] == ["desktop-browser"]
    assert not abilities.asked("the garden gate has a broken link in its chain", y.memory, TAB)


def test_a_room_whose_enter_in_a_chat_box_sent_nothing_hears_the_enter_sends_way(tmp_path):
    """need-2027-01-01-232: a room asked to send one line after another in a chat open in the browser typed each with an
    Enter into the chat's message box on a background tab; each reply said the Enter was pressed and the box held what was
    typed, nothing went, and a line was typed over the one before it. Asked that way, a room gets enter-sends whole under the recall cap
    (it rides on the hands browser plug-in, whose test/run.mjs has the wall's case, the draw and the NOT SENT line): the
    tab drawn first with no picture kept, NOT SENT in those words after the box is read again, what to do, one Enter a
    call, what is not judged and the wait the draw adds. It is built, beside page-links in the desktop browser's menu entry;
    an everyday line gets none."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("it said it pressed the key but the enter did not send anything",
                "the note is still in the message box, did it go?",
                "the second one typed over the first line, why?"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["enter-sends"], (ask, [e["key"] for e in found])
    ab = TAB["enter-sends"]
    assert ab["state"] == "built" and "why_not" not in ab and ab["tier"] == "free"
    text = found[0]["text"]
    assert text.startswith(f"enter-sends, a Yerk AI ability ({abilities.state('enter-sends', ab, TAB, y.memory)[1]}): Makes a key "
                           "typed in the browser ability's browser reach the page on a background tab")
    assert ("The tab is drawn first; No picture is kept; NOT SENT, in those words; Read again before it is said; "
            "What to do is in the reply; One Enter a call; Not judged; The wait it adds") in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    told = abilities.explain("enter-sends", ab, TAB, y.memory)
    drawn = next(x for x in told if x.startswith("- The tab is drawn first"))
    assert all(w in drawn for w in ("had never drawn did not reach the page", "before anything is typed", "the room takes no shot for it",
                                    "focused again after the draw", "read off what was seen, with no live browser in its tests")), drawn
    kept = next(x for x in told if x.startswith("- No picture is kept"))
    assert all(w in kept for w in ("removed before the call goes on", "swept by the next", "No tab a shot is refused on is drawn so", "a saved password",
                                   "shows as text a value the plug-in keeps secret", "its key is pressed all the same")), kept
    unsent = next(x for x in told if x.startswith("- NOT SENT, in those words"))
    assert all(w in unsent for w in ("a rich-text box or a textarea", "still holds what was typed, a long line too", "why the tab was not drawn")), unsent
    assert "read three times" in next(x for x in told if x.startswith("- Read again before it is said"))
    way = next(x for x in told if x.startswith("- What to do is in the reply"))
    assert all(w in way for w in ("read the tab for the line", "types over what the box holds", "an Enter alone",
                                  "would go undrawn again", "open the page in a new tab, which is drawn")), way
    once = next(x for x in told if x.startswith("- One Enter a call"))
    assert all(w in once for w in ("never presses a second Enter by itself", "would go twice", "the owner's word")), once
    assert "a one-line field" in next(x for x in told if x.startswith("- Not judged"))
    wait = next(x for x in told if x.startswith("- The wait it adds"))
    assert all(w in wait for w in ("a Tab between a form's fields too", "one capture of the tab first", "up to 30 seconds",
                                   "the key may not have reached the page")), wait
    assert not life(text_of(ab)) and not [w for w in DEV if w in text_of(ab)]
    menu = tomllib.loads(table("abilities.toml").read_text())["menu"]
    assert [n for n, e in menu.items() if "enter-sends" in e["abilities"]] == ["desktop-browser"]
    assert not abilities.asked("press enter to start a new line in the recipe", y.memory, TAB)


def test_a_room_asked_whether_the_own_browser_list_names_a_site_hears_the_own_browser_list_way(tmp_path):
    """need-2026-12-20-207: a room asked whether the web settings' own-browser list names the sites read only in the owner's own
    browser had its look for web.json refused, since the file sits in the private folder. Asked that way, a room gets
    own-browser-list whole under the recall cap: the setup tool's op own-browser, the names alone as the plug-in reads them,
    what no list and an unread file say, the owner's rooms only and the folder's read still shut. It is built, in the
    browser's menu entry; an everyday line gets none."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for ask in ("is listed.example on the own-browser list yet?", "which sites does ownBrowserHosts name in the settings?",
                "is listed.example kept off the paid browser now?"):
        found = abilities.asked(ask, y.memory, TAB)
        assert [e["key"] for e in found] == ["own-browser-list"], (ask, [e["key"] for e in found])
    ab = TAB["own-browser-list"]
    assert ab["state"] == "built" and "why_not" not in ab and ab["tier"] == "free"
    text = found[0]["text"]
    assert text.startswith(f"own-browser-list, a Yerk AI ability ({abilities.state('own-browser-list', ab, TAB, y.memory)[1]}): Says "
                           "which sites the web settings' own-browser list names, when an owner's room asks: the `setup` tool's op "
                           "own-browser")
    assert "Names alone; No site; Not known; The owner's rooms only" in text and "no read of the private folder" in text
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
    assert not life(text_of(ab)) and not [w for w in DEV if w in text_of(ab)]
    menu = tomllib.loads(table("abilities.toml").read_text())["menu"]
    assert [n for n, e in menu.items() if "own-browser-list" in e["abilities"]] == ["browser"]
    assert not abilities.asked("the browser on my phone is slow today", y.memory, TAB)


def test_the_guide_s_paragraph_on_the_manifest_holds_no_figure_and_names_abilities_that_are_described_still():
    """docs/GUIDE.md says abilities.toml holds every ability, and `yerk abilities` counts them: a figure there was written again by each change that added
    or built one, and met the next change on it. The four it names as described are held to the file."""
    core = tomllib.loads(table("abilities.toml").read_text())["abilities"]
    guide = (REPO / "docs" / "GUIDE.md").read_text()
    said = "`abilities.toml` holds every ability, built and described, known and not built; `yerk abilities` lists and counts them. The described ones"
    counted, = (x for x in guide.splitlines() if x.startswith(said))
    assert re.findall(r"\d", counted) == [] and not re.search(r"\d+ built and \d+ described", guide)
    named = ("bank-balances", "browser", "morning-brief", "page-watch")
    assert all(core[k]["state"] == "described" for k in named), "the guide names these four as described: name another when one is built"
    assert "a morning brief, watching a page, and others `yerk abilities` lists. " in counted and "its tier (free, a provider key or paid)" in counted
    assert {v["tier"] for v in core.values() if v["state"] == "described"} == {"free", "key", "paid"}


# an ability's `programs` (abilities.absent): each lookup goes through a folder the test makes, never the box's own PATH
REAL_PATH = abilities.daemon_path       # the conftest's stand-in folder replaces it in every test; the daemon's tests put it back


def standins(folder: Path, *names: str) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    for n in names:
        (folder / n).write_text("#!/bin/sh\nexit 0\n")
        (folder / n).chmod(0o755)
    return str(folder)


def made(tier: str = "free", **more) -> dict:
    return {"what": "Makes a made-up thing.", "tier": tier, "state": "built", "needs": "madeup-tool on the machine, and a made-up key",
            "free_path": "none", **more}


def said(ab: dict, s=None, name: str = "madeup-maker") -> tuple[str, str]:
    return abilities.state(name, ab, {name: ab}, s or SimpleNamespace(private=None, state=None))


def on_path(monkeypatch, folder: Path, *names: str) -> None:
    monkeypatch.setattr(abilities, "daemon_path", lambda state, d=standins(folder, *names): d)


def test_a_built_ability_names_the_program_not_on_this_machine_with_the_mark_a_missing_key_has(tmp_path, monkeypatch):
    on_path(monkeypatch, tmp_path / "none")
    mark, words_ = said(made(programs=["madeup-tool"]))
    assert (mark, words_) == (words.ability("needs", provider="x")[0], "madeup-tool not on this machine") and mark != words.DONE
    on_path(monkeypatch, tmp_path / "all", "madeup-tool")
    assert said(made(programs=["madeup-tool"])) == words.ability("on")
    on_path(monkeypatch, tmp_path / "one", "madeup-tool")
    assert said(made(programs=["madeup-tool", "madeup-other", "madeup-third"]))[1] == "madeup-other and madeup-third not on this machine"


def test_either_of_a_or_b_is_enough_and_neither_names_both_as_a_choice(tmp_path, monkeypatch):
    either = made(programs=["madeup-a|madeup-b"])
    for there in ("madeup-a", "madeup-b"):
        on_path(monkeypatch, tmp_path / there, there)
        assert said(either) == words.ability("on"), there
        assert said(made(programs=["madeup-a", "madeup-b"]))[1] == f"{({'madeup-a', 'madeup-b'} - {there}).pop()} not on this machine"
    on_path(monkeypatch, tmp_path / "none")
    assert said(either) == (words.WORKING, "madeup-a or madeup-b not on this machine")


def test_a_key_ability_names_the_key_first_then_the_program_and_each_alone(tmp_path, monkeypatch):
    s = SimpleNamespace(private=tmp_path / "private", state=None)
    ab = made("key", keys=["madeup"], provider="Madeup Co", programs=["madeup-tool"])
    on_path(monkeypatch, tmp_path / "none")
    assert said(ab, s) == (words.WORKING, "needs Madeup Co; madeup-tool not on this machine")
    on_path(monkeypatch, tmp_path / "all", "madeup-tool")
    assert said(ab, s) == words.ability("needs", provider="Madeup Co")
    (tmp_path / "private" / "secrets").mkdir(parents=True)
    (tmp_path / "private" / "secrets" / "madeup.key").write_text("x")
    assert said(ab, s) == words.ability("on")
    on_path(monkeypatch, tmp_path / "none")
    assert said(ab, s) == (words.WORKING, "madeup-tool not on this machine")
    assert said(dict(ab, tier="paid"), s) == (words.WORKING, "madeup-tool not on this machine")


def test_a_described_ability_an_add_on_and_one_with_no_programs_answer_as_before(tmp_path, monkeypatch):
    on_path(monkeypatch, tmp_path / "none")
    assert said(made(state="described", programs=["madeup-tool"])) == words.ability("described")
    assert said(made(repo="https://example.invalid/madeup.git", programs=["madeup-tool"])) == words.ability("available", name="madeup-maker")
    assert said(made()) == words.ability("on")
    assert said(made("key", keys=["madeup"], provider="Madeup Co")) == words.ability("needs", provider="Madeup Co")
    s = SimpleNamespace(private=None, state=None)
    none = {n: abilities.state(n, ab, TAB, s) for n, ab in TAB.items() if not ab.get("programs")}
    on_path(monkeypatch, tmp_path / "all", *{p for ab in TAB.values() for x in ab.get("programs", []) for p in str(x).split("|")})
    assert none == {n: abilities.state(n, ab, TAB, s) for n, ab in TAB.items() if not ab.get("programs")}


def test_yerk_explain_and_the_rooms_paragraph_name_the_missing_program_and_still_fit(tmp_path, monkeypatch, capsys):
    ab = made(programs=["madeup-tool"], asked_as=["madeup maker"])
    tab = TAB | {"madeup-maker": ab}
    monkeypatch.setattr(abilities, "manifest", lambda state=None: dict(tab))
    on_path(monkeypatch, tmp_path / "none")
    assert cli.main(["explain", "madeup-maker", "--private", str(EXAMPLE_PRIVATE), "--state", str(tmp_path)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f"{words.WORKING} madeup-maker: madeup-tool not on this machine" and f"Needs: {ab['needs']}" in lines
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    cap = int(y.budgets["per_message"]["on_hit"]["recall"])
    found = abilities.asked("can you be my madeup maker?", y.memory, tab)
    assert [e["key"] for e in found] == ["madeup-maker"] and "(madeup-tool not on this machine)" in found[0]["text"]
    assert hooks.render_recall(found, [], cap)
    for name, x in TAB.items():         # every real one with all its programs gone still fits whole
        if x.get("programs"):
            assert "not on this machine" in abilities.brief(name, x, TAB, y.memory), name
            assert hooks.render_recall([{"key": name, "text": abilities.brief(name, x, TAB, y.memory), "cite": "c"}], [], cap), name
    monkeypatch.setattr(abilities, "has", lambda k: True)       # with its keys there, "what can you do" fits whole as well
    found = [e for e in abilities.asked("so what can you do?", y.memory, TAB) if e["key"] == abilities.SELF]
    assert f"a program not on this machine ({sum(1 for x in TAB.values() if x.get('programs'))}): " in found[0]["text"]
    assert hooks.render_recall(found, [], cap)


def test_what_can_you_do_still_rides_whole_on_a_fresh_install_with_no_key_and_none_of_the_programs(tmp_path, monkeypatch):
    """With no key and no program the answer grew past the recall cap and was dropped whole, since a program's name in a
    group's words split one group into many. The census says once that a program is missing, for every ability that has its
    key or needs none; one lacking its key too stays under its key; each ability's own state and paragraph still name them."""
    on_path(monkeypatch, tmp_path / "none")
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = [e for e in abilities.asked("so what can you do?", y.memory, TAB) if e["key"] == abilities.SELF]
    text = found[0]["text"]
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"])), len(text)
    free = [n for n, x in TAB.items() if x.get("programs") and x["tier"] == "free"]
    assert f"a program not on this machine ({len(free)}): {', '.join(free)}." in text and text.count("not on this machine") == 1
    assert all(re.search(rf"[ (:]{re.escape(n)}[,.]", text) for n in TAB if n != abilities.SELF)
    keyed = [n for n, x in TAB.items() if x.get("programs") and x["tier"] != "free"]
    assert keyed and all(abilities.state(n, TAB[n], TAB, y.memory, named=False)[1].startswith("needs ") for n in keyed)
    assert "latexmk, pdflatex and bwrap not on this machine" in abilities.brief("latex", TAB["latex"], TAB, y.memory)
    assert abilities.state("watch", TAB["watch"], TAB, y.memory)[1].endswith("; yt-dlp, ffmpeg and ffprobe not on this machine")


def test_yerk_abilities_stays_one_phone_width_line_each_whatever_is_missing(tmp_path, monkeypatch, capsys):
    on_path(monkeypatch, tmp_path / "none")
    assert cli.main(["abilities", "--private", str(EXAMPLE_PRIVATE), "--state", str(tmp_path)]) == 0
    shown = capsys.readouterr().out.splitlines()[:-1]
    assert len(shown) == len(TAB) and all(words.width(x) <= words.PHONE for x in shown), shown
    assert any(x.startswith(f"{words.WORKING} live-page: bwrap not on") for x in shown)


def daemon(tmp_path: Path, name: str, pid: int, env: bytes | None, argv: bytes = b"python\0-m\0yerk_ai.daemon\0") -> SimpleNamespace:
    """A stand-in running yerkd: its yerkd.json under a state folder of its own, its command line and environment (None: refused)
    in a proc folder of its own."""
    (st := tmp_path / name / "state").mkdir(parents=True)
    (st / "yerkd.json").write_text(json.dumps({"pid": pid}))
    (p := tmp_path / name / "proc" / str(pid)).mkdir(parents=True)
    (p / "cmdline").write_bytes(argv)
    (p / "environ").mkdir() if env is None else (p / "environ").write_bytes(env)
    return SimpleNamespace(private=None, state=st, proc=tmp_path / name / "proc")


def test_the_lookup_is_on_the_running_daemons_path_never_the_callers_while_one_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(abilities, "daemon_path", REAL_PATH)
    has, lacks = standins(tmp_path / "has", "madeup-tool"), standins(tmp_path / "lacks")
    ab, gone = made(programs=["madeup-tool"]), (words.WORKING, "madeup-tool not on this machine")

    def at(s, caller):
        monkeypatch.setenv("PATH", caller)
        monkeypatch.setattr(abilities, "PROC", getattr(s, "proc", tmp_path / "no-proc"))
        return said(ab, s)
    assert at(daemon(tmp_path, "a", 424242, f"HOME=/x\0PATH={has}\0".encode()), lacks) == words.ability("on")
    assert at(daemon(tmp_path, "b", 424242, f"PATH={lacks}\0".encode()), has) == gone
    monkeypatch.setattr(os, "defpath", lacks)
    assert at(daemon(tmp_path, "c", 424242, b"HOME=/x\0"), has) == gone              # no PATH: its children's default
    alone = SimpleNamespace(private=None, state=tmp_path / "alone")
    alone.state.mkdir()
    assert at(alone, has) == words.ability("on") and at(alone, lacks) == gone        # no daemon: the caller's own
    shutil.rmtree((left := daemon(tmp_path, "i", 424242, f"PATH={lacks}\0".encode())).proc / "424242")
    assert at(left, has) == words.ability("on")                                       # its yerkd.json left by one gone
    assert at(daemon(tmp_path, "d", 424242, f"PATH={lacks}\0".encode(), b"bash\0"), has) == words.ability("on")    # a pid reused
    assert at(daemon(tmp_path, "e", os.getpid(), f"PATH={lacks}\0".encode()), has) == words.ability("on")         # the daemon itself
    monkeypatch.setattr(abilities, "unit_env", lambda state: ["HOME=/x", f"PATH={has}"])     # its environment refused: its unit's
    assert at(daemon(tmp_path, "f", 424242, None), lacks) == words.ability("on")
    monkeypatch.setattr(abilities, "unit_env", lambda state: [])                              # no unit either: the caller's own
    assert at(daemon(tmp_path, "g", 424242, None), lacks) == gone and at(daemon(tmp_path, "h", 424242, None), has) == words.ability("on")


def test_a_folder_or_a_file_that_cannot_be_run_is_not_the_program(tmp_path, monkeypatch):
    """A name on the daemon's PATH counts only when it can be run: a folder of that name, or a file with no run bit, is not
    the program, so the ability still says it is not on this machine."""
    (tmp_path / "folder" / "madeup-tool").mkdir(parents=True)
    (tmp_path / "plain").mkdir()
    (tmp_path / "plain" / "madeup-tool").write_text("#!/bin/sh\nexit 0\n")
    (tmp_path / "plain" / "madeup-tool").chmod(0o644)
    ab = made(programs=["madeup-tool"])
    for folder in ("folder", "plain"):
        monkeypatch.setattr(abilities, "daemon_path", lambda state, d=str(tmp_path / folder): d)
        assert said(ab, SimpleNamespace(private=None, state=tmp_path)) == (words.WORKING, "madeup-tool not on this machine"), folder


def test_a_units_last_path_is_the_one_its_children_get(tmp_path, monkeypatch):
    """A unit whose Environment= sets PATH twice runs with the last one (systemd's own rule), so that is the one looked on."""
    monkeypatch.setattr(abilities, "daemon_path", REAL_PATH)
    has, lacks = standins(tmp_path / "has", "madeup-tool"), standins(tmp_path / "lacks")
    s = daemon(tmp_path, "u", 424242, None)
    monkeypatch.setattr(abilities, "PROC", s.proc)
    monkeypatch.setenv("PATH", lacks)
    monkeypatch.setattr(abilities, "unit_env", lambda state: [f"PATH={lacks}", "HOME=/x", f"PATH={has}"])
    assert said(made(programs=["madeup-tool"]), s) == words.ability("on")


# D4: every program the package looks up by a literal name is some ability's, or on this list with why
NO_ABILITY = {
    "trash": "a worker's delete goes to trash-cli when it is there (gates.find_trash), else it is refused: the gates work without it",
    "gio": "gio's trash when trash-cli is not there, the same",
    "uv": "`yerk add` uses uv's pip when it is there, else this Python's own; a worker's sandbox binds it when it is there",
    "wslview": "the page opener (page-switch, show): a [page] open setting first, then the platform's own, more than a PATH lookup",
    "xdg-open": "the same opener on a Linux desktop",
    "ionice": "transcripts runs its pulls in the idle I/O class when ionice is there, else under nice alone: the run works without it",
}
VIA = {"pdflatex": "render.py"}     # looked up through a variable: render.engine's default program, which(prog)


@lru_cache(None)                    # the package is asked five times: parsed once
def which_of(text: str) -> frozenset[str]:
    return frozenset(c.args[0].value for c in ast.walk(ast.parse(text)) if isinstance(c, ast.Call)
                     and isinstance(c.func, ast.Attribute) and c.func.attr == "which" and isinstance(c.func.value, ast.Name)
                     and c.func.value.id == "shutil" and c.args and isinstance(c.args[0], ast.Constant) and isinstance(c.args[0].value, str))


def looked_up(sources: dict[str, str]) -> set[str]:
    """Each program name a source looks up as shutil.which("NAME")."""
    return {name for text in sources.values() for name in which_of(text)}


def drift(sources: dict[str, str], tab: dict) -> tuple[set[str], set[str]]:
    """(looked up and in no list, in some `programs` and looked up by no source)."""
    named = {p for ab in tab.values() for x in ab.get("programs", []) for p in str(x).split("|")}
    seen = looked_up(sources)
    via = {n for n, f in VIA.items() if f'"{n}"' in sources.get(f, "")}
    return seen - named - set(NO_ABILITY), named - seen - via


def test_every_program_the_code_looks_up_is_some_abilitys_or_listed_and_each_listed_one_is_looked_up():
    pkg = Path(abilities.__file__).parent
    sources = {str(f.relative_to(pkg)): f.read_text() for f in sorted(pkg.rglob("*.py"))}
    assert drift(sources, TAB) == (set(), set())
    assert set(NO_ABILITY) <= looked_up(sources), set(NO_ABILITY) - looked_up(sources)
    planted = sources | {"madeup.py": 'import shutil\nexe = shutil.which("madeup-prog") or shutil.which(name)\n'}
    assert drift(planted, TAB) == ({"madeup-prog"}, set())
    assert drift(sources, TAB | {"madeup-maker": made(programs=["madeup-other|soffice"])}) == (set(), {"madeup-other"})
