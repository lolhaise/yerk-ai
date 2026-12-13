"""Recall that finds what was meant: a short follow-up searched with the reply it answers, topic lines ranked by the words that
matter, a decision marked, a card's newest line beside it, one card a file and none for a common word, a name's lines on the
message's topic, and a fact line keyed past its label. Each case has the shape of a real miss; every text here is made up."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from yerk_ai import hooks, memindex, memory, mentions
from yerk_ai.config import budgets, room_id
from test_remember import daemon, remember

ROOM = "example-room"


def sync(y) -> mentions.Index:
    s = y.memory
    memindex.Index(s.index_db, s.scope).sync()
    mentions.Builder(s.mentions, s.roots_for_mentions, s.curated, s.mentions_exclude).refresh(s.scope.files())
    return mentions.Index(s.mentions).load()


def card(y, name: str, text: str) -> None:
    (facts := y.memory.root / "facts").mkdir(parents=True, exist_ok=True)
    (facts / name).write_text(text)


def said(y, mid: str, role: str, text: str, when: datetime, room: str = ROOM) -> None:
    assert y.daily.capture(room, mid, role, text, when=when)


def local(y, day: str, hour: int = 10) -> datetime:
    return datetime.fromisoformat(f"{day}T{hour:02d}:00:00").replace(tzinfo=y.memory.tz)


def cites(entries: list[dict]) -> list[str]:
    return [e["cite"] for e in entries]


# T1 (D1): a follow-up that shares no word with the fact it needs is searched with the reply it answers; a long message is not
def test_a_short_follow_up_is_searched_with_the_reply_it_answers_and_a_long_message_on_another_subject_is_not(tmp_path):
    y = daemon(tmp_path)                                   # its turn answers m-1
    card(y, "quillon-loom.md", "# Quillon loom\n\n- Quillon loom: the warp was rethreaded with linen on the 4th.\n")
    now = datetime.now(timezone.utc)
    said(y, "m-0", "owner", "how is the weaving going", now - timedelta(minutes=3))
    said(y, "r-1", "yerk", "The Quillon loom is ready again and its warp is on.", now - timedelta(minutes=2))      # the room's post
    said(y, "m-1", "owner", "you know this already", now - timedelta(minutes=1))
    said(y, "m-x", "owner", "the quillon loom warp tension was set to four", now - timedelta(days=3))
    sync(y)
    names, topics, _, _ = y.recall_for(ROOM, "you know this already")
    assert "facts/quillon-loom.md:3" in cites(names)
    back = memory.local_day(y.memory, now - timedelta(days=3)).isoformat()
    assert [h["cite"] for h in topics] == [f"daily/{back}.md:3"]            # the reply's own line never comes back as a topic line
    long = "can you look at the garden hose and tell me which nozzle fits the spigot by the back door"
    names, topics, _, _ = y.recall_for(ROOM, long)
    assert not [c for c in cites(names) if "quillon" in c] and topics == []
    assert not memory.follows(long) and memory.follows("you know this already") and memory.follows("[attachment] a.png\nhttps://x.example/a")
    assert memory.REPLY == "yerk"


# T2 (D2): rare stems rank a line, the room's long note lines come in only on a rare stem, a day word is its date
def test_a_short_line_on_a_rare_stem_beats_six_long_note_lines_and_a_day_word_is_its_date_never_its_word(tmp_path):
    y = daemon(tmp_path)
    today = memory.local_day(y.memory)
    sat = today - timedelta(days=(today.weekday() - 5) % 7)            # the Saturday on or before today
    before, other = (sat - timedelta(days=1)).isoformat(), (sat - timedelta(days=2)).isoformat()
    for i in range(6):                                     # six long notes, each 110 stems of its own and three all six share
        words = [f"v{'abcdef'[i]}{chr(97 + j // 26)}{chr(97 + j % 26)}" for j in range(110)]
        said(y, f"n-{i}.n0000000{i}", memory.NOTE, " ".join(words) + " harbor lantern meadow", local(y, before, 9) + timedelta(minutes=i))
    said(y, "m-s", "owner", "the brindlewick key is under the mat", local(y, before, 11))
    said(y, "m-k", "owner", "the kiln was fired at noon", local(y, sat.isoformat(), 12))
    said(y, "m-o", "owner", "we talked about Saturday and the kiln glaze", local(y, other, 12))
    rid = room_id(ROOM, y.room_confs[ROOM])

    def hits(text: str) -> list[str]:
        return [h["text"] for h in memory.topic_hits(y.memory, ROOM, text, set(), rid=rid)]
    got = hits("where is the brindlewick by the harbor lantern")
    assert got == ["the brindlewick key is under the mat"]                 # first, and no long line beside it
    assert hits("the harbor lantern by the meadow") == []                  # common stems alone: none of the six
    on = memory.topic_hits(y.memory, ROOM, "what did we do on Saturday", set(), rid=rid)
    assert [h["cite"] for h in on] == [f"daily/{sat.isoformat()}.md:3"] and on[0]["text"] == "the kiln was fired at noon"
    assert memory.days_said("what did we do on Saturday", today) == ({sat.isoformat()}, {"satur"})
    assert len(memory.line_stems(" ".join(f"va{chr(97 + j // 26)}{chr(97 + j % 26)}" for j in range(110)))) > 100


# T3 (D3): a decision in the topic part carries its mark, at the line's widest; another line does not
def test_a_topic_line_that_reads_as_a_decision_carries_the_mark_and_another_line_does_not():
    long = "we decided on the green tent for the lake trip " + "and the spare poles go in the red bag " * 8
    topics = [{"day": "2026-12-01", "time": "10:00", "role": "owner", "text": long, "cite": "daily/2026-12-01.md:3"},
              {"day": "2026-12-01", "time": "10:05", "role": "owner", "text": "the tent poles are in the shed", "cite": "daily/2026-12-01.md:4"}]
    lines = hooks.render_recall([], topics, 4000).splitlines()
    assert lines[0] == hooks.HEADS[2] and len(long) > 280
    assert lines[1] == f"- 12-01 10:00 owner: [decided] {long[:280]} (daily/2026-12-01.md:3)"
    assert lines[2] == "- 12-01 10:05 owner: the tent poles are in the shed (daily/2026-12-01.md:4)"
    assert hooks.DECIDED_MARK == "[decided]"


# T4 (D4): a card and the newer line remember appended that changes it, in that order, inside the name's share
def test_a_card_brings_the_newest_line_remember_appended_to_its_file_in_that_order_inside_its_share(tmp_path):
    y = daemon(tmp_path)
    card(y, "example-tent.md", "# Example tent\n\n- Example tent: green canvas, four poles, kept in the shed.\n- The pegs sit in a red bag.\n"
         "- One pole was bent in May.\n- The fly sheet dries on the line.\n- It sleeps three at most.\n- The repair kit is in the lid.\n")
    card(y, "example-kettle.md", "# Example kettle\n\n- Example kettle: the teal one, on the back ring.\n")
    r = remember(y, ROOM, "Lent to the neighbour until the 20th, so the shed has room for the bikes.", "example tent")
    assert r["ok"] and r["cite"].endswith("facts/example-tent.md:9"), r
    sync(y)
    names = y.recall_for(ROOM, "where are the example tent and the example kettle?")[0]
    tent = [e for e in names if e.get("named") == "example tent"]
    assert cites(tent)[:2] == ["facts/example-tent.md:3", "facts/example-tent.md:9"]
    assert "Lent to the neighbour until the 20th" in tent[1]["text"] and "Lent to" not in tent[0]["text"]
    cap = int(budgets()["per_message"]["on_hit"]["recall"])
    out = hooks.render_recall(names, [], cap).splitlines()
    at = [i for i, x in enumerate(out) if x.endswith("(facts/example-tent.md:3)")]
    assert at and out[at[0] + 1].endswith("(facts/example-tent.md:9)")
    assert any(x.endswith("(facts/example-kettle.md:3)") for x in out)       # the other name kept its share


# T5 (D5): one card a fact file however many of its keys a message names; none for a key that is a common word in the room
def test_one_file_under_four_keys_is_one_card_and_a_key_the_room_says_all_the_time_names_none(tmp_path):
    y = daemon(tmp_path)
    card(y, "orrin-vale.md", "# Orrin Vale\n\n- Orrin Vale: runs the example ferry from the north quay.\n- Skipper Orrin: the name the crew uses.\n"
         "- Ferry Captain: his post since spring.\n## Vale Quay\n- the quay office keeps his logbook.\n")
    card(y, "lantern.md", "# Lantern\n\n- Lantern: the brass one on the porch hook.\n")
    now = datetime.now(timezone.utc)
    for i in range(30):                                    # a room that says lantern on two lines in three, each line twenty words of its own
        own = " ".join(f"w{chr(97 + i % 26)}{chr(97 + i // 26)}{chr(97 + j)}" for j in range(20))
        said(y, f"m-l{i}", "owner", own + (" lantern" if i % 3 else ""), now - timedelta(hours=40 - i))
    idx = sync(y)
    assert len({e["cite"] for e in idx.match("Orrin Vale, Skipper Orrin, the Ferry Captain and Vale Quay")}) == 4   # four keys, one file
    names = y.recall_for(ROOM, "did Orrin Vale, Skipper Orrin, the Ferry Captain and Vale Quay all sign?")[0]
    assert [c for c in cites(names) if c.startswith("facts/orrin-vale.md")] == ["facts/orrin-vale.md:3"]
    assert idx.match("turn the lantern off") and not [c for c in cites(y.recall_for(ROOM, "turn the lantern off")[0]) if "lantern" in c]


# T6 (D6): a name brings its line on what the message asks about, though it is one of ten
def test_a_name_with_ten_lines_brings_the_one_on_the_messages_other_term(tmp_path):
    y = daemon(tmp_path)
    rows = [f"- Example dory: note {n} on the hull, the paint and the trailer." for n in range(1, 11)]
    rows[7] = "- Example dory: the oarlocks were greased with tallow before the race."
    card(y, "example-dory.md", "# Example dory\n\n" + "\n".join(rows) + "\n")
    sync(y)
    names = y.recall_for(ROOM, "is there tallow on the example dory?")[0]
    dory = cites(e for e in names if e.get("named") == "example dory")
    assert [c for c in dory if c.endswith("facts/example-dory.md:10")], dory          # among its lines (:12, the newest, beside its card)


# T7 (D8): a label is no key: the line keys as the topic after it, and its class stays its file's
def test_a_fact_line_opening_with_a_label_keys_as_its_topic_and_keeps_its_files_class(tmp_path):
    y = daemon(tmp_path, ROOM, "family-room")
    wall = "PRIVACY WALL, owner rooms only. Velmora reef: the dive permit renews in March."
    fix = "Correction: Velmora reef: the permit office moved to the pier."
    assert mentions.key_of(wall) == mentions.key_of(fix) == "Velmora reef" and mentions.key_of("Correction:") is None
    card(y, "notes.md", f"# Notes\n\n- {wall}\n- {fix}\n")
    idx = sync(y)
    got = idx.match("when does the Velmora reef permit renew?")
    assert cites(got)[:2] == ["facts/notes.md:3", "facts/notes.md:4"] and {e["class"] for e in got} == {"private"}
    owner = y.recall_for(ROOM, "when does the Velmora reef permit renew?")[0]
    assert "facts/notes.md:3" in cites(owner) and wall in [e["text"] for e in owner]
    assert not [c for c in cites(y.recall_for("family-room", "when does the Velmora reef permit renew?")[0]) if "notes.md" in c]
