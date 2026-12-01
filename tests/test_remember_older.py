"""A filed fact comes back with the summary lines on the same thing (memory.older): the bullets of a fact file no room filed, which
say how things are with no day of their own and so go stale unseen. The code finds them and never writes for it; only the room
retires one, by calling again in the same turn with `replaces`, and that second call is the same filing (one line, its cite the
first's). Every fixture is written out by hand with made-up words; only the time test generates its tree."""
import asyncio
import logging
import time
from pathlib import Path

from yerk_ai import memory, words
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.room import Inbound
from fake_channel import ConsoleChannel

ROOM, FAMILY = "example-room", "family-room"


def daemon(tmp_path: Path, *rooms: str) -> Yerkd:
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for name in rooms or (ROOM,):
        if name not in y.room_confs:           # a room that is not an owner room, next to the owner's
            y.room_confs[name] = {**y.room_confs[ROOM], "privacy": "family", "id": f"{name}-id"}
            y.daily.rooms[name] = (f"{name}-id", "room")
        y.add_room(name, ConsoleChannel()).inflight = [Inbound("m-1", "owner", "a placeholder message")]
    return y


def remember(y: Yerkd, text: str, about: str = "", replaces: tuple[str, ...] = (), room: str = ROOM, said: str = "",
             source: str = "") -> dict:
    return asyncio.run(y.tool_remember(room, text, about, list(replaces), said, source))


def card(y: Yerkd, name: str, *lines: str, front: str = "") -> Path:
    """A fact file written by hand: its title on line 1 (after any front matter), a blank, then `lines` from line 3."""
    f = y.memory.root / "facts" / f"{name}.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(front + "\n".join([f"# {name.replace('-', ' ')}", "", *lines]) + "\n")
    return f


def files(y: Yerkd) -> dict[str, bytes]:
    return {str(p.relative_to(y.memory.root)): p.read_bytes() for p in sorted(y.memory.root.rglob("*")) if p.is_file()}


LODGE_LOCKED = "- Example lodge: the boiler room door stays locked to guests (src: daily/2026-01-01.md:4)"
GROUNDS = ("- Example lodge: guests never pass the boiler door",
           "- Boiler room: shut, the example lodge keeps its key (src: daily/2026-01-02.md:9)",
           "- Kettle shed: its boiler room door is open to guests")      # shares the words, names no lodge
OPEN = "Example lodge: the boiler room door is open to guests now."


def the_case(y: Yerkd) -> None:
    card(y, "example-lodge", LODGE_LOCKED, "- Example lodge: the sauna faces the lake")
    card(y, "example-grounds", *GROUNDS)


def test_a_filed_fact_comes_back_with_the_summary_lines_on_the_same_thing_best_first(tmp_path):
    """The case's shape: a state that flipped, filed into one card; one summary line there and two in another card, under the
    subject's own key and under another key naming the subject, go on saying the old one. All three come back, nothing else."""
    y = daemon(tmp_path)
    the_case(y)
    r = remember(y, OPEN, "example lodge")
    assert r["cite"] == "tree/facts/example-lodge.md:5"
    assert r["older"] == [
        {"cite": "tree/facts/example-lodge.md:3", "text": LODGE_LOCKED[2:]},
        {"cite": "tree/facts/example-grounds.md:3", "text": GROUNDS[0][2:]},
        {"cite": "tree/facts/example-grounds.md:4", "text": GROUNDS[1][2:]}]
    assert r["older_next"] == words.FILED_OLDER and list(r)[-3:] == ["older", "older_next", "next"]
    assert (y.memory.root / "facts" / "example-grounds.md").read_text() == "# example grounds\n\n" + "\n".join(GROUNDS) + "\n"


def test_a_line_a_room_filed_never_comes_back_however_close_its_words(tmp_path):
    y = daemon(tmp_path)
    card(y, "example-lodge", LODGE_LOCKED)
    card(y, "example-grounds", "- Example lodge: the boiler room door stays locked to guests "
                               "(example-room#discord:CHANNEL_ID, 2026-01-01 10:00:00+00:00) [m:m-0]")
    r = remember(y, OPEN, "example lodge")
    assert [x["cite"] for x in r["older"]] == ["tree/facts/example-lodge.md:3"]


def test_a_summary_line_that_shares_the_words_and_does_not_name_the_subject_never_comes_back(tmp_path):
    y = daemon(tmp_path)
    card(y, "kettle-shed", "- Kettle shed: its boiler room door is open to guests", "- Kettle shed: the lodge boiler room door")
    card(y, "example-lodge", "- Example lodge: boiler room door locked")                  # the one that names it
    assert [x["cite"] for x in remember(y, OPEN, "example lodge")["older"]] == ["tree/facts/example-lodge.md:3"]


def test_two_shared_rarer_words_link_a_line_one_does_not_and_the_subjects_own_never_count(tmp_path):
    y = daemon(tmp_path)
    card(y, "example-lodge", "- Example lodge: the boiler is old",              # boiler and the subject: one rarer word
         "- Example lodge: boiler and chimney work")                             # boiler and chimney: two
    r = remember(y, "Example lodge: the boiler and the chimney were cleaned.", "example lodge")
    assert [x["cite"] for x in r["older"]] == ["tree/facts/example-lodge.md:4"]


def test_a_word_more_lines_say_than_the_cut_is_no_rarer_word(tmp_path):
    """Seven bullets, so the cut is the floor, five: `boiler` in six lines (the new one too) is no rarer word, and the line that
    shares it and `chimney` shares one; with one line fewer saying it, five, it is rarer and the line comes back."""
    assert memory.OLDER_FLOOR == 5
    (tmp_path / "many").mkdir(), (tmp_path / "fewer").mkdir()
    many, fewer = daemon(tmp_path / "many"), daemon(tmp_path / "fewer")
    others = ("- Kettle shed: boiler one", "- Garden hut: boiler two", "- Boat house: boiler three", "- Wood store: boiler four")
    for y, extra in ((many, others), (fewer, others[:3])):
        card(y, "example-lodge", "- Example lodge: boiler and chimney checked")
        card(y, "outbuildings", *extra)
    text = "Example lodge: boiler and chimney cleaned."
    assert "older" not in remember(many, text, "example lodge")
    assert [x["cite"] for x in remember(fewer, text, "example lodge")["older"]] == ["tree/facts/example-lodge.md:3"]


def test_a_src_trailer_links_nothing(tmp_path):
    """The replaced line and another share only the file names of their trailers: no link. A copy that shares two of its words
    comes back."""
    y = daemon(tmp_path)
    card(y, "example-lodge", "- Example lodge: sauna heated by wood (src: daily/2026-01-05.md:3, lodge-notes.md:4)",
         "- Example lodge: lake path closed in winter (src: daily/2026-01-05.md:8, lodge-notes.md:2)")
    card(y, "example-grounds", "- Example lodge: sauna wood stacked by the shed")
    r = remember(y, "Example lodge: sauna heated by the new stove.", "example lodge",
                 ("tree/facts/example-lodge.md:3 | sauna heated by wood",))
    assert r["superseded"] == ["tree/facts/example-lodge.md:3"] and [x["cite"] for x in r["older"]] == ["tree/facts/example-grounds.md:3"]


def test_six_linked_lines_come_back_as_five_the_weakest_left_out_a_tie_by_cite(tmp_path):
    y = daemon(tmp_path)
    card(y, "example-lodge", "- Example lodge: boiler, chimney and roof fine",              # 3: three words
         "- Example lodge: gutter and porch fine", "", "## more", "", "", "", "",         # 4: two (a tie)
         "- Example lodge: stove fine, all checked",                                       # 11: checked, the rarest, and stove
         "- Example lodge: boiler and gutter fine")                                        # 12: two (a tie)
    card(y, "example-annex", "- Example lodge: chimney and porch fine",                     # 3: two (a tie), the first file
         "- Example lodge: roof and stove fine")                                            # 4: roof and stove, more lines say
    card(y, "kettle-shed", "- Kettle shed: roof and stove")                                 # them: the weakest
    r = remember(y, "Example lodge: boiler, chimney, roof, gutter, porch and stove all checked.", "example lodge")
    assert [x["cite"] for x in r["older"]] == ["tree/facts/example-lodge.md:3", "tree/facts/example-lodge.md:11",
                                               "tree/facts/example-annex.md:3", "tree/facts/example-lodge.md:4",
                                               "tree/facts/example-lodge.md:12"]


def test_a_superseded_an_ended_a_named_read_only_line_and_a_moved_cards_pointer_never_come_back(tmp_path):
    y = daemon(tmp_path)
    card(y, "example-lodge", "- Example lodge: boiler and chimney swept",
         "- Example lodge: boiler and chimney fine [superseded by tree/facts/example-annex.md:3]",
         "- Example lodge: boiler and chimney fine until spring [until 2026-01-01]",
         "- Example lodge: boiler and chimney fine in the cold")
    card(y, "example-cabin", "# moved to: example lodge")
    (y.memory.root / memory.LATER).write_text("tree/facts/example-lodge.md:6\ttree/daily/2026-01-01.md:3\n")
    r = remember(y, "Example lodge: boiler and chimney cleaned.", "example lodge")
    assert [x["cite"] for x in r["older"]] == ["tree/facts/example-lodge.md:3"]


def test_a_room_that_does_not_rank_a_card_is_shown_none_of_its_lines(tmp_path):
    y = daemon(tmp_path, ROOM, FAMILY)
    card(y, "example-lodge", "- Example lodge: boiler and chimney swept")                  # the owner's, private
    card(y, "example-annex", "- Example lodge: boiler and chimney checked", front="---\nclass: shared\n---\n")
    r = remember(y, "Example lodge: boiler and chimney cleaned.", "example lodge", room=FAMILY)
    assert r["cite"].startswith("tree/daily/") and [x["cite"] for x in r["older"]] == ["tree/facts/example-annex.md:6"]


def test_a_filing_with_no_subject_is_not_searched_and_answers_as_today(tmp_path):
    y = daemon(tmp_path)
    card(y, "example-lodge", "- Example lodge: boiler and chimney swept")
    for about in ("", "about them"):                     # no about; stop words alone, a card of its own
        r = remember(y, f"Example lodge: boiler and chimney cleaned {about or 'today'}.", about)
        assert list(r) == ["ok", "cite", "superseded", "refused", "not_edited", "next"], r
    assert (y.memory.root / "facts" / "about-them.md").is_file()
    r = remember(y, "Example lodge: boiler and chimney cleaned at noon.", "example lodge")       # the same words with a subject
    assert [x["cite"] for x in r["older"]] == ["tree/facts/example-lodge.md:3"]


def test_a_replaced_line_brings_back_its_copy_and_never_itself(tmp_path):
    """The copy shares three rarer words with the line the call corrects and one with the new words."""
    y = daemon(tmp_path)
    card(y, "example-lodge", "- Example lodge: the cellar walls are painted green (src: daily/2026-01-03.md:2)")
    card(y, "example-grounds", "- Example lodge: cellar walls green since the build")
    r = remember(y, "Example lodge: the cellar is painted white now.", "example lodge",
                 ("tree/facts/example-lodge.md:3 | cellar walls are painted green",))
    assert r["superseded"] == ["tree/facts/example-lodge.md:3"]
    assert r["older"] == [{"cite": "tree/facts/example-grounds.md:3", "text": "Example lodge: cellar walls green since the build"}]


def test_the_skip_is_never_returned_and_remember_skips_the_new_line_and_every_line_it_names(tmp_path, monkeypatch):
    y = daemon(tmp_path)
    card(y, "example-lodge", "- Example lodge: boiler and chimney swept", "- Example lodge: boiler and chimney checked")
    s, texts = y.memory, ["Example lodge: boiler and chimney cleaned."]
    assert [x["cite"] for x in memory.older(s, None, "example lodge", texts)] == ["tree/facts/example-lodge.md:3",
                                                                                 "tree/facts/example-lodge.md:4"]
    assert [x["cite"] for x in memory.older(s, None, "example lodge", texts, {"tree/facts/example-lodge.md:3"})] == [
        "tree/facts/example-lodge.md:4"]
    asked = []
    monkeypatch.setattr(memory, "older", lambda *a: asked.append(a) or [])
    r = remember(y, "Example lodge: boiler and chimney cleaned.", "example lodge", ("tree/facts/example-lodge.md:4 | checked",))
    (_, _, about, said, skip, _), = asked
    assert about == "example lodge" and said == ["Example lodge: boiler and chimney cleaned.", "Example lodge: boiler and chimney checked"]
    assert {r["cite"], "tree/facts/example-lodge.md:4"} <= skip


def test_a_second_call_of_the_same_turn_is_the_same_filing_whatever_it_replaces(tmp_path, caplog):
    y = daemon(tmp_path)
    the_case(y)
    lodge, grounds = y.memory.root / "facts" / "example-lodge.md", y.memory.root / "facts" / "example-grounds.md"
    first = remember(y, OPEN, "example lodge")
    with caplog.at_level(logging.INFO, logger="yerk.daemon"):
        again = remember(y, OPEN, "example lodge", (f"tree/facts/example-grounds.md:3 | {GROUNDS[0][2:]}",))
    assert again["cite"] == first["cite"] == "tree/facts/example-lodge.md:5" and again["superseded"] == ["tree/facts/example-grounds.md:3"]
    assert lodge.read_text().count(OPEN) == 1 and lodge.read_text().splitlines()[4].startswith(f"- {OPEN} (example-room#")
    assert grounds.read_text().splitlines()[2] == f"{GROUNDS[0]} [superseded by {first['cite']}]"
    assert [x["cite"] for x in again["older"]] == ["tree/facts/example-lodge.md:3", "tree/facts/example-grounds.md:4"]
    said = [r.getMessage() for r in caplog.records if r.name == "yerk.daemon"]
    assert said == ["remember: a filing in example-room came back with 2 older summary line(s)",
                    "remember: a filing made again in example-room marked 1 line(s) superseded"]
    before = files(y)
    third = remember(y, OPEN, "example lodge", (f"tree/facts/example-grounds.md:3 | {GROUNDS[0][2:]}",))
    assert files(y) == before and third["cite"] == first["cite"] and third["superseded"] == ["tree/facts/example-grounds.md:3"]
    assert third["not_edited"] == [] and third["refused"] == []                        # marked by its own cite: no refusal
    y.rooms[ROOM].inflight = [Inbound("m-2", "owner", "another placeholder message")]  # another turn: another filing
    other = remember(y, OPEN, "example lodge", ("tree/facts/example-grounds.md:4 | shut",))
    assert other["cite"] == "tree/facts/example-lodge.md:6" and lodge.read_text().count(OPEN) == 2
    assert grounds.read_text().splitlines()[3].endswith(f"[superseded by {other['cite']}]")


def test_a_filing_made_again_names_a_read_only_line_once(tmp_path):
    """A line this room may only read (the example layer's own folder, an `also` root) is named in superseded.tsv by the first
    call's cite, one row, however many times the filing is made again."""
    y = daemon(tmp_path)
    first = remember(y, OPEN, "example lodge")
    again = remember(y, OPEN, "example lodge", ("memory/pinned.md:5 | water every 5 days",))
    rows = (y.memory.root / memory.LATER).read_text().splitlines()
    assert again["cite"] == first["cite"] and [x.partition("\t")[2] for x in rows] == [first["cite"]]
    before = files(y)
    remember(y, OPEN, "example lodge", ("memory/pinned.md:5 | water every 5 days",))
    assert files(y) == before


def test_a_second_call_of_the_same_turn_writes_no_second_day_log_line(tmp_path):
    """The same in a day log: a person's words filed with `said` go there, never to a card."""
    y = daemon(tmp_path)
    the_case(y)
    first = remember(y, OPEN, "example lodge", said="Robin", source="m-1")
    day = y.memory.root / first["cite"].removeprefix("tree/").rpartition(":")[0]
    assert first["cite"].startswith("tree/daily/") and len(first["older"]) == 3
    again = remember(y, OPEN, "example lodge", (f"tree/facts/example-lodge.md:3 | {LODGE_LOCKED[2:]}",), said="Robin", source="m-1")
    assert again["cite"] == first["cite"] and day.read_text().count(OPEN) == 1
    assert (y.memory.root / "facts" / "example-lodge.md").read_text().splitlines()[2].endswith(f"[superseded by {first['cite']}]")
    assert [x["cite"] for x in again["older"]] == ["tree/facts/example-grounds.md:3", "tree/facts/example-grounds.md:4"]
    other = remember(y, OPEN, "example lodge", said="Robin", source="m-9")          # another source: another filing
    assert other["cite"] != first["cite"] and day.read_text().count(OPEN) == 2


def test_a_filing_with_nothing_on_the_same_thing_answers_as_today(tmp_path):
    y = daemon(tmp_path)
    card(y, "example-lodge", "- Example lodge: the sauna faces the lake")
    r = remember(y, OPEN, "example lodge")
    assert list(r) == ["ok", "cite", "superseded", "refused", "not_edited", "next"]
    r = remember(y, "Example lodge: the sauna faces the lake shore.", "example lodge")       # one on the same thing: it comes back
    assert [x["cite"] for x in r["older"]] == ["tree/facts/example-lodge.md:3"]


def test_a_long_line_comes_back_cut_at_the_item_length(tmp_path):
    y = daemon(tmp_path)
    long = "- Example lodge: " + "the wide hall and stair, " * 20 + "the boiler room door stays locked to guests"
    card(y, "example-lodge", long)
    r = remember(y, OPEN, "example lodge")
    (got,) = r["older"]
    assert len(long) > memory.ITEM_CHARS >= len(got["text"]) and got["text"].startswith("…") and "boiler room door" in got["text"]
    assert list(r)[-1] == "next"


def test_a_search_that_fails_is_logged_and_turns_the_filing_back_never(tmp_path, monkeypatch, caplog):
    y = daemon(tmp_path)
    the_case(y)

    def broken(*a):
        raise RuntimeError("the boiler room door")
    monkeypatch.setattr(memory, "older", broken)
    with caplog.at_level(logging.INFO):
        r = remember(y, OPEN, "example lodge")
    assert list(r) == ["ok", "cite", "superseded", "refused", "not_edited", "next"] and r["cite"] == "tree/facts/example-lodge.md:5"
    said = [(x.levelname, x.getMessage()) for x in caplog.records if "older" in x.getMessage()]
    assert said == [("WARNING", "remember: the search for older lines in example-room failed: RuntimeError")]
    assert not any(w in x.getMessage() for x in caplog.records for w in ("boiler", "door", "guest", "lodge", "tree/facts"))


def test_one_filings_search_over_five_thousand_bullets_takes_under_two_seconds(tmp_path):
    """The one generated tree: 250 fact files of 20 bullets from a fixed list of made-up words; its content is compared with
    nothing. Half the files name the subject; in ten of them one line shares two of the filing's words."""
    y = daemon(tmp_path)
    stock = [f"{a}{b}" for a in ("bram", "cobb", "dell", "fenn", "gorr", "hask", "jule", "kemp", "lorn", "mabb")
             for b in ("ick", "ott", "ain", "erd", "usk", "ope", "ilt", "ade", "orn", "eam")]
    for n in range(250):
        rows = [f"- {'Example lodge' if n % 2 else f'Sample hut {n}'}: " + " ".join(stock[(n * 7 + i * 13 + j * 31) % 100] for j in range(9))
                for i in range(19)]
        card(y, f"sample-card-{n:03d}", *rows, f"- Example lodge: {'boiler and chimney' if n % 25 == 1 else stock[n % 100]} noted")
    t = time.perf_counter()
    found = memory.older(y.memory, y.reader(ROOM), "example lodge", ["Example lodge: boiler and chimney cleaned."])
    took = time.perf_counter() - t
    print(f"older over 5,000 bullets in 250 files: {took:.3f} s")
    assert len(found) == memory.OLDER_MOST and took < 2.0


# ---- the judging's own cases: each a thing the code does that no case above held it to ----------------------------------------------

def test_a_dated_filing_a_longer_word_and_a_file_linked_into_the_folder_are_none_of_them_a_summary_line_on_the_subject(tmp_path):
    y = daemon(tmp_path)
    dated = ("- Example lodge: the boiler and the chimney are swept on the 9th "
             "(example-room#discord:CHANNEL_ID, 2026-01-05 10:00:00-05:00) [due 2099-01-09] [m:m-0]")
    card(y, "example-lodge", dated,                                          # a room filed it, with a day to come: its stamp says when
         "- Example lodge: boiler and chimney work")                         # the one summary line
    card(y, "example-lodgers", "- Example lodgers: boiler and chimney talk")       # a longer word that only holds the subject's
    outside = tmp_path / "outside.md"
    outside.write_text("# outside\n\n- Example lodge: boiler and chimney notes\n")
    (y.memory.root / "facts" / "linked.md").symlink_to(outside)              # a file linked into the folder is not the tree's
    r = remember(y, "Example lodge: the boiler and the chimney were cleaned.", "example lodge")
    assert [x["cite"] for x in r["older"]] == ["tree/facts/example-lodge.md:4"]


def test_a_stop_word_in_the_about_is_no_word_of_the_subject(tmp_path):
    y = daemon(tmp_path)
    card(y, "example-grounds", "- Example lodge: boiler and chimney work")   # a line that never says "the"
    r = remember(y, "The example lodge: the boiler and the chimney were cleaned.", "the example lodge")
    assert [x["cite"] for x in r["older"]] == ["tree/facts/example-grounds.md:3"]


def test_a_two_letter_word_and_a_number_are_no_rarer_words(tmp_path):
    y = daemon(tmp_path)
    card(y, "example-lodge", "- Example lodge: boiler 1947 ok",              # one rarer word, then a number and a two-letter word
         "- Example lodge: boiler and chimney work")
    r = remember(y, "Example lodge: boiler 1947 and chimney ok, with a leak.", "example lodge")
    assert [x["cite"] for x in r["older"]] == ["tree/facts/example-lodge.md:4"]


def test_another_until_and_another_about_in_the_same_turn_are_each_another_filing(tmp_path):
    y = daemon(tmp_path, ROOM, FAMILY)
    text = "Example boiler: the stove room is shut."
    first = asyncio.run(y.tool_remember(ROOM, text, "example boiler", [], "", "", "", "", "2099-12-10"))
    other = asyncio.run(y.tool_remember(ROOM, text, "example boiler", [], "", "", "", "", "2099-12-20"))
    assert first["ok"] and other["ok"] and first["cite"] != other["cite"]    # the same words until another day: another line
    lines = (y.memory.root / "facts" / "example-boiler.md").read_text().splitlines()
    assert sum("[until 2099-12-10]" in x for x in lines) == 1 and sum("[until 2099-12-20]" in x for x in lines) == 1
    one = remember(y, text, "example boiler", room=FAMILY)                   # a day-log filing whose words open with its about
    two = remember(y, text, "example", room=FAMILY)                          # and with this shorter about too: another filing
    assert one["cite"].startswith("tree/daily/") and two["cite"].startswith("tree/daily/") and one["cite"] != two["cite"]
    assert remember(y, text, "example boiler", room=FAMILY)["cite"] == one["cite"]      # each made again is itself
    assert remember(y, text, "example", room=FAMILY)["cite"] == two["cite"]
