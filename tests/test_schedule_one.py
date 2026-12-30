"""Checks that an add or a remove, by the schedule tool or `yerk schedule`, is about its own job: systemd is asked about that one's calendar line, its units
are written, and systemd's manager reads its files again once. It was asked about every job on file, one process each, and read them twice. Another job's timer
that is missing, stray or not as its job reads now is not touched and never passed over in silence: the answer names it, and `yerk jobs sync` goes over all of
them as before. jobs.Systemd itself runs here, on a folder of the test's own, with systemctl and systemd-analyze played."""
import json
import subprocess

import pytest

from yerk_ai import cli, jobs
from yerk_ai.config import EXAMPLE_PRIVATE

from test_jobs import ENV, write_jobs
from test_timer_spread import table

NAMES = [f"job-{i:02d}" for i in range(12)]


@pytest.fixture
def played(tmp_path, monkeypatch):
    """12 jobs with their timers up. `ask(...)`: what an add or a remove answers, and every line it asked of systemctl and systemd-analyze."""
    p, lines, up = type("Played", (), {})(), [], set()

    def run(cmd, **k):
        lines.append(" ".join(x for x in cmd if x != "--user"))
        if cmd[0] == "systemctl" and cmd[2] in ("enable", "disable"):
            (up.add if cmd[2] == "enable" else up.discard)(cmd[-1])
        return subprocess.CompletedProcess(cmd, 0, json.dumps([{"unit": u, "next": 2 * 10**15, "last": 0} for u in sorted(up)]) if "list-timers" in cmd else "", "")
    monkeypatch.setattr(jobs.subprocess, "run", run)
    p.sd, p.up = jobs.Systemd(folder=tmp_path / "units", stamps=tmp_path / "stamps"), up
    p.path = write_jobs(tmp_path / "private" / "jobs.toml", "\n".join(table(n, when="*:0/5") for n in NAMES))
    jobs.sync(p.path, p.sd, ENV)
    assert lines.count("systemctl daemon-reload") == 1 and sum(x.startswith("systemd-analyze calendar") for x in lines) == 12

    def ask(how, *a):
        lines.clear()
        out = (jobs.schedule_add if how == "add" else jobs.schedule_remove)(p.path, p.sd, ENV, *a)
        return out, [x for x in lines if "list-timers" not in x and "is-active" not in x]
    p.ask, p.lines = ask, lines
    return p


def test_an_add_and_a_remove_ask_systemd_about_their_own_job_and_reload_it_once(played):
    out, asked = played.ask("add", "looks", "script", "*:0/2", "true", "r", "UTC")
    assert out["ok"] and out["diff"] == ["+ looks (new): calendar `*:0/2` UTC", f"= 12 unchanged: {', '.join(NAMES)}"]
    assert asked == ["systemd-analyze calendar *:0/2 UTC", "systemctl daemon-reload", "systemctl enable --now --no-reload yerk-job-looks.timer"]
    out, asked = played.ask("remove", "looks")
    assert out["ok"] and out["diff"] == ["- looks (removed: not in the jobs file)", f"= 12 unchanged: {', '.join(NAMES)}"]
    assert asked == ["systemctl disable --now --no-reload yerk-job-looks.timer", "systemctl daemon-reload"]
    assert not list(played.sd.folder.glob("*looks*")) and played.up == {f"yerk-job-{n}.timer" for n in NAMES}
    out, asked = played.ask("remove", "looks")                                      # of no job
    assert out == {"ok": False, "error": f"no job 'looks' in the jobs file; jobs: {', '.join(NAMES)}"} and asked == []


def test_a_line_systemd_does_not_take_is_refused_as_before(played, monkeypatch):
    monkeypatch.setattr(played.sd, "check", lambda spec: f"systemd does not take {spec!r}" if "Mars" in spec else "")
    out, asked = played.ask("add", "looks", "script", "Mars 10:00", "true", "r", "UTC")
    assert out == {"ok": False, "error": "not scheduled: systemd does not take 'Mars 10:00 UTC'; the job was taken out of the file again"} and asked == []
    assert "looks" not in played.path.read_text() and not list(played.sd.folder.glob("*looks*"))


GONE, OTHER, STRAY = "job-03", "job-05", "job-08"
LEFT = [f"+ {GONE} (new): calendar `*:0/5` UTC; left to the next `yerk jobs sync`", f"~ {OTHER} (changed): calendar `*:0/7` UTC; left to the next `yerk jobs sync`",
        f"- {STRAY} (removed: not in the jobs file); left to the next `yerk jobs sync`"]


@pytest.mark.parametrize("how", ["add", "remove"])
def test_another_jobs_timer_that_is_missing_stray_or_different_is_left_as_it_is_and_named(played, how):
    p = played
    for x in ("timer", "service"):                                                  # gone from the disk, whoever took it
        p.sd.path(f"yerk-job-{GONE}.{x}").unlink()
    text = p.path.read_text().replace(table(OTHER, when="*:0/5"), table(OTHER, when="*:0/7"))      # edited by hand
    p.path.write_text(text.replace(table(STRAY, when="*:0/5"), ""))                     # taken out by hand
    disk = lambda: {f.name: f.read_text() for f in p.sd.folder.iterdir()}  # noqa: E731
    was = disk()
    out, asked = p.ask("add", "looks", "script", "*:0/2", "true", "r", "UTC") if how == "add" else p.ask("remove", "job-00")
    mine, name = ("+ looks (new): calendar `*:0/2` UTC", "looks") if how == "add" else ("- job-00 (removed: not in the jobs file)", "job-00")
    assert out["ok"] and out["diff"][:4] == [mine, *LEFT] and not [x for x in asked for n in (GONE, OTHER, STRAY) if n in x]
    of = lambda files: {n: x for n, x in files.items() if name not in n}  # noqa: E731
    assert of(disk()) == of(was) and asked.count("systemctl daemon-reload") == 1
    p.lines.clear()
    got, back = jobs.sync(p.path, p.sd, ENV)                                          # and `yerk jobs sync` does all of it, every line asked about
    assert (got.added, got.changed, got.removed, got.left) == ([GONE], [OTHER], [STRAY], [])
    assert sum(x.startswith("systemd-analyze calendar") for x in p.lines) == len(got.jobs) == (12 if how == "add" else 10) and all(r["scheduled"] for r in back.values())


def test_yerk_schedule_goes_the_same_way_and_yerk_jobs_sync_over_all_of_them(played, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(jobs, "Systemd", lambda: played.sd)
    private = played.path.parent
    room = next(iter(cli.rooms(EXAMPLE_PRIVATE)))
    (private / "rooms.toml").write_text((EXAMPLE_PRIVATE / "rooms.toml").read_text())
    of = ["--private", str(private), "--state", str(tmp_path / "state")]
    jobs.sync(played.path, played.sd, jobs.env_for(private, tmp_path / "state"))      # their units as this command writes them
    analyzed = lambda: [x for x in played.lines if x.startswith("systemd-analyze")]  # noqa: E731
    for argv, asked in ((["schedule", "add", "looks", "--kind", "script", "--when", "*:0/2", "--tz", "UTC", "--what", "true", "--room", room], 1),
                        (["schedule", "remove", "looks"], 0), (["jobs", "sync"], 12)):
        played.lines.clear()
        assert cli.main([*argv, *of]) == 0, capsys.readouterr()
        assert len(analyzed()) == asked and played.lines.count("systemctl daemon-reload") == (argv != ["jobs", "sync"])
