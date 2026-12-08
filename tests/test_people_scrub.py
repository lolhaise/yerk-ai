"""A room with people starts its Claude Code with CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1: Claude Code then strips the credentials
the process holds (the account's token, a key or an agent socket the daemon started with) from its Bash, hook and stdio
server environments, the process itself keeping them, and runs Bash in a PID namespace of its own, so a shell where someone
besides the owner types reads none of the owner's. A room of the owner's alone starts as it did."""
import json

from yerk_ai import engine
from yerk_ai.accounts import Account
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import RoomProcess

from test_engine import FAKE
from test_trusted_room import MOM, layout

SCRUB = "CLAUDE_CODE_SUBPROCESS_ENV_SCRUB"


def launched(tmp_path, monkeypatch, y: Yerkd, room: str) -> tuple[engine.RoomSpec, dict[str, str], list[str]]:
    """The spec the daemon builds for `room`, the env its process is started with (a stand-in Popen around the real one) and
    the names the fake claude of the engine's tests saw in its own environment."""
    spec, record = y.spec_for(room), tmp_path / "argv.jsonl"
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(record))
    real, envs = engine.subprocess.Popen, []

    def popen(argv, *a, **k):
        envs.append(dict(k["env"]))
        return real(argv, *a, **k)
    monkeypatch.setattr(engine.subprocess, "Popen", popen)
    with RoomProcess(spec, Account("one", tmp_path / "cfg"), y.state) as rp:
        rp.start()
    monkeypatch.setattr(engine.subprocess, "Popen", real)
    assert len(envs) == 1
    return spec, envs[0], json.loads(record.read_text().splitlines()[-1])["env_keys"]


def test_a_room_with_people_starts_its_claude_code_with_the_subprocess_scrub(tmp_path, monkeypatch):
    _, private, state = layout(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    assert y.room_confs["family-room"]["privacy"] == "family" and y.listed["family-room"] == frozenset({MOM})
    spec, env, seen = launched(tmp_path, monkeypatch, y, "family-room")
    assert spec.scrub is True
    assert env[SCRUB] == "1" and SCRUB in seen                  # the child got it, the value whole
    _, owner, _ = launched(tmp_path, monkeypatch, y, "work-room")
    assert {k: v for k, v in env.items() if k != SCRUB} == owner   # nothing else in its environment changes


def test_a_person_the_people_tool_joined_brings_the_scrub_at_the_rooms_next_start(tmp_path, monkeypatch):
    _, private, state = layout(tmp_path, monkeypatch)
    toml = private / "rooms.toml"
    toml.write_text(toml.read_text().replace(f"people = [{MOM}]\n", ""))
    (state / "rooms" / "family-room").mkdir(parents=True)
    (state / "rooms" / "family-room" / "override.json").write_text(json.dumps({"people": [{"id": "22", "name": "a-friend"}]}))
    y = Yerkd(private, state)
    assert y.listed["family-room"] == frozenset() and y.room_confs["family-room"]["people"] == [22]
    spec, env, _ = launched(tmp_path, monkeypatch, y, "family-room")
    assert spec.scrub is True and env[SCRUB] == "1"


def test_a_room_of_the_owners_alone_starts_as_it_did(tmp_path, monkeypatch):
    _, private, state = layout(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    for room in ("work-room", "example-room"):
        assert y.room_confs[room]["privacy"] == "owner" and not y.room_confs[room].get("people")
        spec, env, seen = launched(tmp_path, monkeypatch, y, room)
        assert spec.scrub is False
        assert SCRUB not in env and SCRUB not in seen and env["CLAUDE_CODE_MCP_ALLOWLIST_ENV"] == "1"
