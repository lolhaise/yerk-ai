"""T0: a job set from the command line (`yerk schedule add`, no daemon asked) or by a room's `schedule` tool is stamped for who its
room answers as the daemon answers it: rooms.toml's people joined to those the owner had it answer by asking (the people tool, its
override), one rule for both (config.joined), so its fire runs and is never held for an audience the room does not answer. The
controls: a room with no one added stamps as before, a person dropped again is followed by the next stamp, and a room that can answer
no one but the owner is stamped as the daemon answers it. Every room, person, account and job here is made up."""
import asyncio

from test_jobs import FakeSystemd
from test_people_workers import go, machine, people

from yerk_ai import cli, config, jobs, words
from yerk_ai.engine import answers

ADDED = 47        # a person the owner had a room answer by asking; a stand-in, never a real id


def install(tmp_path, monkeypatch, *ids):
    """The people layout (family-room: one person in rooms.toml, a layer and walls of its own), the machine room, the turns its
    notes ask recorded, fake timers shared by the daemon's Jobs and `yerk schedule`, and `ids` added to family-room by the people tool
    (its override as Yerkd.joined writes it)."""
    p = people(tmp_path, monkeypatch)
    ops, _ = machine(p)
    p.y.jobs.units = sd = FakeSystemd(tmp_path / "units")
    monkeypatch.setattr(jobs, "Systemd", lambda: sd)
    monkeypatch.setattr(p.y.workers, "ask", lambda room, msg: p.asked.append((room, msg)), raising=False)
    p.asked = []
    add(p, "family-room", *ids)
    return p, ops


def add(p, room, *ids):
    p.y.joined(room, [{"id": str(i), "name": f"p{i}", "day": "Jan 1", "by": "m:1"} for i in ids])


def listed(p, room="family-room"):
    """Who `room` answers by rooms.toml alone."""
    return config.audience(room, config.rooms(p.private)[room])


def by_cli(p, name, kind="agent", room="family-room", what="Sort the recipes."):
    """`yerk schedule add` on the install: the job's stamp after."""
    assert cli.main(["schedule", "add", name, "--kind", kind, "--when", "*:00", "--what", what, "--room", room, "--tz", "UTC",
                     "--private", str(p.private), "--state", str(p.state)]) == 0
    return jobs.stamped(p.state, name, room)


def fired(p, name):
    """The timer's step for `name` handed to the daemon's own Jobs: its exit and the run's row after."""
    j = p.y.jobs
    rc = jobs.run(name, p.private, p.state, units=j.units, handoff=lambda payload: asyncio.run(j.handle("", payload["job"])))
    return rc, max((r for r in p.y.ledger.job_runs() if r["job"] == name), key=lambda r: int(r["id"]))


def runs(p, ops, agent, note, now):
    """The agent job `agent` fired reaches its worker and the note `note` fired is told in family-room's session, made for `now`;
    neither held, and the machine room told of no hold."""
    rc, run = fired(p, agent)
    row = p.y.ledger.worker_get(str(run["worker"] or "")) or {}
    assert rc == 0 and (row.get("job"), row.get("room")) == (agent, "family-room") and run["delivery"] != words.JOB_HELD, run
    rc, run = fired(p, note)
    (room, msg), = p.asked
    assert rc == 0 and room == "family-room" and "Tea at five." in msg.text and answers(msg.made, now), (run, msg.text, msg.made)
    assert run["delivery"] not in (words.JOB_HELD, words.JOB_HELD_UNKNOWN), run
    assert not any(words.JOB_HELD_LINE.format(name=n, room="family-room") == t for _, t in ops.notified for n in (agent, note)), ops.notified


def test_t0_a_job_and_a_note_set_from_the_command_line_in_a_room_with_a_person_added_are_stamped_for_who_it_answers_and_run(
        tmp_path, monkeypatch):
    p, ops = install(tmp_path, monkeypatch, ADDED)
    now = p.y.workers.answering("family-room")
    assert now != listed(p), "no person was added: the road was not driven"
    assert by_cli(p, "recipes") == now and by_cli(p, "tea", kind="note", what="Tea at five.") == now
    runs(p, ops, "recipes", "tea", now)


def test_t0_a_note_by_the_rooms_own_schedule_tool_and_an_agent_job_an_owner_room_books_there_are_stamped_for_who_it_answers(
        tmp_path, monkeypatch):
    p, ops = install(tmp_path, monkeypatch, ADDED)
    now = p.y.workers.answering("family-room")
    out, = go(p.y.tool_schedule("family-room", {"action": "add", "kind": "note", "name": "tea", "when": "*:00", "what": "Tea at five.",
                                                "tz": "UTC"}))
    assert out["ok"], out
    out, = go(p.y.tool_schedule("work-room", {"action": "add", "room": "family-room", "kind": "agent", "name": "recipes", "when": "*:00",
                                              "what": "Sort the recipes.", "tz": "UTC"}))
    assert out["ok"], out
    assert now != listed(p) and jobs.stamped(p.state, "tea", "family-room") == now == jobs.stamped(p.state, "recipes", "family-room")
    runs(p, ops, "recipes", "tea", now)


def test_t0_each_stamp_from_the_command_line_follows_a_person_added_and_dropped_again(tmp_path, monkeypatch):
    p, _ = install(tmp_path, monkeypatch)
    add(p, "family-room", ADDED)
    assert by_cli(p, "one") == p.y.workers.answering("family-room") != listed(p)
    add(p, "family-room")                                       # dropped again: the override emptied
    assert by_cli(p, "two") == p.y.workers.answering("family-room") == listed(p)


def test_t0_control_a_room_with_no_one_added_and_one_dropped_again_stamp_as_before(tmp_path, monkeypatch):
    p, _ = install(tmp_path, monkeypatch)
    assert by_cli(p, "one") == listed(p) == p.y.workers.answering("family-room")
    add(p, "family-room", ADDED)
    add(p, "family-room")
    assert by_cli(p, "two") == listed(p) == p.y.workers.answering("family-room")


def test_t0_control_a_room_that_can_answer_no_one_but_the_owner_is_stamped_as_the_daemon_answers_it(tmp_path, monkeypatch):
    p, _ = install(tmp_path, monkeypatch)
    add(p, "work-room", ADDED)                                  # an owner room: the daemon answers none of those added (unpeopled)
    assert config.added(p.state, "work-room") and by_cli(p, "notes", room="work-room") == p.y.workers.answering("work-room") \
        == config.OWNER_AUDIENCE
