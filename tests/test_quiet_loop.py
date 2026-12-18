"""A room whose people change while its turn runs: the message runs once more, for who the room answers now, and then it ends.
Nothing of the earlier session reaches the new people, and nothing they are owed is lost. The case behind it: a person was let
into a room mid-turn, the turn ended in exactly NO_REPLY, and the room ran the same message again and again, each time a whole
model turn (200 in 12 s on the stand-in), since the card still held who its first session was made for and no later run could
ever match that. Whole turns on test_card_quiet's house, each run held in a tool call until the test lets it go on; what a
first run says and a later one does not is a stand-in fixture. Every room, id and sentence is made up."""
import json
import logging
import time

import pytest

from yerk_ai import words
from yerk_ai.channels.discord import nonce_for
from yerk_ai.config import audience
from yerk_ai.room import AUDIENCE_RECAP, OtherAudience

from test_audience import joined, until
from test_card_quiet import ANSWER, HELD, QUIET, SPOKE, house, noted  # noqa: F401  (house: a fixture)
from test_discord import ROOM_CH, card_hows

HERS, CANARY = "her-room", "quillfeather"        # a room with people; the word only a first run's session ever says
QUIET_FIRST, WORDS_FIRST = "FIXTURE:quiet-first", "FIXTURE:words-first"     # the first run as that fixture says, each later one as the text does
ENOUGH = 50                                      # more calls let through than any of these messages may make
SAYS, SAYS_NOTHING = "GROW:1000\na made-up question", HELD


@pytest.fixture
def her(house, tmp_path, monkeypatch):  # noqa: F811
    """The house with her-room open; `runs()`, what was written to its sessions, a line a run; `handed`, each text the room gave
    its channel (a card's, a reply's, a notice's) with how many of its ends were refused by then, and `begin`, a message
    asked whose turn is then under way."""
    h = house
    monkeypatch.setenv("FAKE_CLAUDE_STDIN", str(said := tmp_path / "said.jsonl"))
    monkeypatch.setenv("FAKE_CLAUDE_MARK", str(tmp_path / "mark"))
    h.handed, h.refused = [], 0
    for name in ("open_card", "progress", "reply", "notice", "silent"):
        def spy(*a, _real=getattr(h.d, name), **kw):
            h.handed += [(h.refused, x) for x in (*a[1:], *kw.values()) if isinstance(x, str)]
            try:
                return _real(*a, **kw)
            except OtherAudience:
                h.refused += 1
                raise
        monkeypatch.setattr(h.d, name, spy)
    h.r = h.room(HERS, ROOM_CH)
    h.runs = lambda: [json.loads(x) for x in said.read_text().splitlines()] if said.exists() else []

    def begin(text, mid="701"):
        h.ask(HERS, mid, text)
        h.held(HERS)
    h.begin = begin
    return h


def next_run(h, n):
    """Let the held run go on to its end, and wait until run `n` of the message is under way, held in its own call."""
    h.on()
    until(lambda: len(h.runs()) == n and h.r.reading)


def over(h, timeout=20):
    """The turn may go on as far as it likes: it ends, and the room is idle."""
    h.on(ENOUGH)
    until(lambda: not (h.r.busy or h.r.queue), timeout)


def turns(h, mid="701"):
    return [r for r in h.ledger._select("SELECT * FROM turns WHERE room = ? ORDER BY id", (HERS,)) if mid in str(r["inbound"]).split(",")]


def standing(h):
    return [m for m in h.sent(HERS) if not m.deleted]


def now(h):
    return audience(HERS, h.y.room_confs[HERS])


def test_t1_a_quiet_turn_whose_room_gained_a_person_runs_once_more_for_them_and_leaves_one_card_of_its_own(her):
    h = her
    h.begin(f"{SAYS_NOTHING} {QUIET_FIRST}")
    key, first = h.r.turn_key, h.r.rp.session_id
    joined(h.y, 41)
    next_run(h, 2)
    shown = h.r.card.render()
    over(h)
    assert [AUDIENCE_RECAP in t for t in h.runs()] == [False, True] and h.r.rp.session_id != first == turns(h)[0]["session_id"]
    assert [r["turn_key"] for r in turns(h)] == [key, key] and h.r.card_made == {now(h)}      # one turn, its card now theirs alone
    old, card = h.sent(HERS)                                       # the first card, taken down as its end was refused, and the note
    assert old.deleted and card_hows(h.d)[str(old.id)] == words.POST_OTHERS and standing(h) == [card] and h.ledger.cards_open(HERS) == []
    assert card.edits[-1].split("\n")[0] == QUIET and h.answered("701") == ("answered", str(card.id))
    assert [(r["key"], r["kind"], r["state"]) for r in h.ledger.deliveries(HERS)] == [(f"{key}:0", "silent", "sent")]
    theirs = [shown, card.content, *card.edits, *(x for n, x in h.handed if n)]     # the second run's card as it worked, its note, and all
    assert CANARY in "".join(x for n, x in h.handed if not n) and not [x for x in theirs if CANARY in x.lower()], theirs   # handed since


def test_t2_the_same_turn_whose_second_run_says_something_posts_it_once_for_the_new_people(her):
    h = her
    h.begin(f"{SAYS} {QUIET_FIRST}")
    key = h.r.turn_key
    joined(h.y, 41)
    next_run(h, 2)
    shown, made = h.r.card.render(), set(h.r.card_made)
    over(h)
    old, card, reply = h.sent(HERS)                                # posted once, and no second card beside it: theirs is gone
    assert old.deleted and card.deleted and reply.content.startswith("echo: ") and AUDIENCE_RECAP in reply.content and len(h.runs()) == 2
    assert h.answered("701") == ("answered", str(reply.id))
    assert [(r["key"], r["kind"], r["state"], r["audience"]) for r in h.ledger.deliveries(HERS)] == [(f"{key}:0", "reply", "sent", now(h))]
    assert CANARY not in shown and made <= {now(h)}, (shown, made)     # and the run's own card was nobody else's while it worked


@pytest.mark.parametrize("then", [(41, 42), ()], ids=["one-more-joins", "they-leave-again"])
def test_t3_people_who_change_twice_across_the_runs_end_it_after_the_run_for_who_the_room_answers_last(her, then):
    h = her
    h.begin(SAYS_NOTHING)
    at_first = now(h)
    joined(h.y, 41)
    next_run(h, 2)
    joined(h.y, *then)
    over(h)
    assert len(h.runs()) == 3 and (now(h) == at_first) is (then == ()) and h.r.rp.spec.audience == now(h)
    [card] = standing(h)
    assert card.edits[-1].split("\n")[0] == QUIET and h.answered("701") == ("answered", str(card.id))
    assert len({r["session_id"] for r in turns(h)}) == 3 and len({r["turn_key"] for r in turns(h)}) == 1


def test_people_who_change_while_a_failed_run_waits_to_go_again_end_it_too(her):
    """The run that comes after the failure is theirs already, but on the failed one's card: refused once, it starts its own."""
    h = her
    h.begin(f"{SAYS_NOTHING} FIXTURE:overloaded")
    h.y.rooms[HERS].failures.rerun_wait = lambda n: 0.0
    joined(h.y, 41)
    over(h)
    [card] = standing(h)
    assert card.edits[-1].split("\n")[0] == QUIET and h.answered("701") == ("answered", str(card.id)) and len(h.runs()) == 3


def test_t4_the_probe_runs_the_message_twice_at_most_and_the_room_is_idle_within_its_twelve_seconds(her, caplog):
    caplog.set_level(logging.INFO)
    h = her
    h.begin(SAYS_NOTHING)
    joined(h.y, 41)
    h.on(200)
    end = time.time() + 12
    while (h.r.busy or h.r.queue) and time.time() < end and len(h.runs()) < 20:
        time.sleep(0.02)
    refused = [r for r in caplog.messages if "not posted, who the room answers changed" in r]
    assert (len(h.runs()), len(refused), h.r.busy) == (2, 1, False)


def test_t5_the_control_a_turn_whose_people_never_changed_ends_as_before_its_steps_on_its_note(her):
    h = her
    h.begin(f"{SAYS_NOTHING} {QUIET_FIRST}")
    key, first = h.r.turn_key, h.r.rp.session_id
    over(h)
    assert len(h.runs()) == 1 and h.r.rp.session_id == first and h.r.card_made == {now(h)} and h.r.turn_key == key
    card = noted(h, HERS, "701")
    assert CANARY in card.edits[-1] and h.sent(HERS) == [card]     # the step its own session took, said to its own people


def test_t6_a_turn_that_posted_its_answer_before_the_people_changed_is_not_run_again(her):
    h = her
    h.begin(SAYS_NOTHING)
    [mid] = h.send(HERS, ANSWER)
    joined(h.y, 41)
    over(h)
    card, answer = h.sent(HERS)
    assert card.deleted and standing(h) == [answer] and len(h.runs()) == 1
    assert card_hows(h.d) == {str(card.id): SPOKE} and h.answered("701") == ("answered", mid)


# the first run's end was words: refused as the room answers others now, and its parts' rows no part of the next run's end
def test_words_refused_leave_the_second_runs_words_theirs_to_post(her):
    """Both runs keep the turn's key, and a part is planned once under it: the second answer found the refused one's row there,
    failed, and was never posted, its message read answered by nothing."""
    h = her
    h.begin(f"{SAYS} {WORDS_FIRST}")
    key = h.r.turn_key
    joined(h.y, 41)
    over(h)
    old, card, reply = h.sent(HERS)                                # the card of their run went as their answer came
    assert old.deleted and card.deleted and reply.content.startswith("echo: ") and CANARY not in reply.content.lower() and len(h.runs()) == 2
    assert h.answered("701") == ("answered", str(reply.id)) and [r["turn_key"] for r in turns(h)] == [key, key]
    assert [(r["state"], r["message_id"]) for r in h.ledger.deliveries_of(HERS, key)] == [("sent", str(reply.id))]
    [refused] = [r for r in h.ledger.deliveries(HERS) if r["state"] == "failed"]       # still on record, as what it was
    assert refused["error"] == words.POST_OTHERS and CANARY in refused["body"].lower() and refused["message_id"] is None
    assert h.ledger.said(HERS, h.r.rp.session_id, time.time()) == h.ledger.last_reply(HERS)["text"] == reply.content


def test_words_refused_then_a_quiet_second_run_leaves_its_note_and_the_refused_words_on_no_row_that_went_out(her):
    """The note's row is the turn's, as any quiet end's is: were it the refused words' own, they would read as said in the new
    people's session, where the next turn's checks read back what it has said."""
    h = her
    h.begin(f"{SAYS_NOTHING} {WORDS_FIRST}")
    key = h.r.turn_key
    joined(h.y, 41)
    over(h)
    [card] = standing(h)
    assert card.edits[-1].split("\n")[0] == QUIET and h.answered("701") == ("answered", str(card.id)) and len(h.runs()) == 2
    [row] = h.ledger.deliveries_of(HERS, key)
    assert (row["kind"], row["state"], row["message_id"]) == ("silent", "sent", str(card.id))
    assert h.ledger.said(HERS, h.r.rp.session_id, time.time()) == "" and h.ledger.last_reply(HERS) is None
    assert not [r for r in h.ledger.deliveries(HERS, "sent") if CANARY in str(r["body"]).lower()]


def test_words_refused_then_a_second_run_that_is_stopped_says_so_in_the_room(her):
    h = her
    h.begin(f"{SAYS} {WORDS_FIRST}")
    joined(h.y, 41)
    next_run(h, 2)
    assert h.r.stop()
    over(h)
    state, ids = h.answered("701")
    assert state == "stopped" and len(h.runs()) == 2
    said = [m.edits[-1] if m.edits else m.content for m in standing(h)]
    assert [x for x in said if words.NOT_ANSWERED in x and words.STOPPED in x] and CANARY not in "".join(said).lower(), (ids, said)


# a long answer cut between two parts as who the room answers changed: the next answer's parts go out under nonces of their own
LONG = " ".join(["made-up"] * 400)               # an echo past one post's 2,000 characters: two parts


def remembers(h, monkeypatch, then=lambda m: None):
    """The room's channel as Discord answers a nonce: one it took a few minutes ago gives back the message it made then, and
    nothing is posted. `then(m)` after each new post; `h.lose`, a nonce whose first post is taken and whose answer is lost on
    the connection (the post is in the room, the room never hears so)."""
    ch, took, real, h.lose = h.client.chans[ROOM_CH], {}, h.client.chans[ROOM_CH].send, ""

    async def send(content=None, file=None, nonce=None):
        if nonce is not None and nonce in took:
            ch.nonces.append(nonce)
            return took[nonce]
        m = await real(content, file, nonce)
        took[nonce] = m if nonce is not None else None
        then(m)
        if nonce == h.lose:
            h.lose = ""
            raise ConnectionResetError("a made-up drop on the way back")
        return m
    monkeypatch.setattr(ch, "send", send)
    return ch


def test_a_long_answer_cut_as_a_person_is_let_in_is_answered_again_in_posts_of_its_own(her, monkeypatch):
    """The first answer's first part stands as the person is let in; the rest is refused and the message runs again for them
    under the same turn key. Its parts went out under that key's nonces before, which Discord had just taken: the second
    answer's first part was never posted, and the message read as answered by the earlier session's post."""
    h = her

    def then(m, let=[]):
        if m.content.startswith("echo: ") and not let:
            let.append(joined(h.y, 41))                            # let in as the first part stands: the second is not theirs
    ch = remembers(h, monkeypatch, then)
    h.begin(f"{SAYS} {LONG}")
    key = h.r.turn_key
    h.lose = nonce_for(f"{key}:0+1")                               # the second answer's first post: lost once on the way back
    over(h)
    firsts = [m for m in h.sent(HERS) if m.content.startswith("echo: ")]
    assert len(firsts) == 2 and not [m for m in firsts if m.deleted] and len(h.runs()) == 2, [m.content[:40] for m in h.sent(HERS)]
    mine, theirs = firsts
    state, ids = h.answered("701")
    assert state == "answered" and str(theirs.id) in ids.split(",") and str(mine.id) not in ids.split(",")
    assert AUDIENCE_RECAP in theirs.content and AUDIENCE_RECAP not in mine.content
    said = [n for n in ch.nonces if n]
    assert said == [nonce_for(f"{key}:0"), nonce_for(f"{key}:0+1"), nonce_for(f"{key}:0+1"), nonce_for(f"{key}:1+1")], said
    assert h.ledger.gave_up(HERS, key) == 1 and [r["state"] for r in h.ledger.deliveries_of(HERS, key)] == ["sent", "sent"]


def test_a_reply_after_a_send_of_its_own_turn_goes_out_under_its_key_alone(her, monkeypatch):
    """A send of the turn is keyed TURN-sN: no answer of the turn was refused, so the reply's nonce is its key's, as always."""
    h = her
    ch = remembers(h, monkeypatch)
    h.begin(SAYS)
    key = h.r.turn_key
    h.send(HERS, ANSWER)
    over(h)
    assert nonce_for(f"{key}:0") in ch.nonces
    assert not [n for n in ch.nonces if n and "+" in n] and h.sent(HERS)[-1].content.startswith("echo: ")


def test_while_the_second_run_works_one_card_of_theirs_stands_and_stopped_then_one_post_says_so(her):
    h = her
    h.begin(f"{SAYS} {WORDS_FIRST}")
    joined(h.y, 41)
    next_run(h, 2)
    [card] = standing(h)                                           # up while their run works, nothing of the earlier session on it
    assert CANARY not in "".join([card.content, *card.edits]).lower() and h.d.cards.get(HERS) is card
    assert h.r.stop()
    over(h)
    [left] = standing(h)
    said = left.edits[-1] if left.edits else left.content
    assert words.NOT_ANSWERED in said and words.STOPPED in said and CANARY not in said.lower() and h.answered("701")[0] == "stopped"


def test_a_quiet_second_run_leaves_its_one_note_on_the_card_opened_for_it(her):
    h = her
    h.begin(f"{SAYS_NOTHING} {WORDS_FIRST}")
    joined(h.y, 41)
    next_run(h, 2)
    [card] = standing(h)
    over(h)
    assert standing(h) == [card] and card.edits[-1].split("\n")[0] == QUIET and h.answered("701") == ("answered", str(card.id))
