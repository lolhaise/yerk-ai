"""Scheduled jobs: what jobs.toml in the private folder lists, run at its times through systemd timers, from one file and one scheduler. `yerk jobs
sync` turns the file into one systemd user timer and service per job and reads each next fire back; KEYS describes every key.

- A script job runs its `command` inside the unit under an account-free environment, then hands the result to the daemon: exit 0 with output is
  posted, exit 0 with nothing posts nothing, a failure is one alert line in the machine room, else [jobs] ops_room, else the job's room.
- The first failure of a streak also asks the job's room, where that answers the owner alone, to see to it: one turn that says why (Jobs.broke).
- An agent job is a worker (workers.py), its `message` the brief. A note runs nothing: its room's own session is told its text when it is due.
- Every run is a row in the ledger's job_runs table; what it printed is in <state>/jobs/NAME/<when>/. `deliver = "silent"` keeps its output out of
  the room; a failure still alerts.
- A missing tz is the room's configured one, never UTC by accident. A room that is not the owner's keeps its own notes and nothing else (Jobs.notes),
  since every other kind runs as the owner."""
from __future__ import annotations

import os
import sys

if __name__ == "__main__":              # a unit's run: the light way first, before the imports below (jobrun)
    from yerk_ai import jobrun
    given = len(sys.argv)
    if jobrun.light(sys.argv):          # over, and nothing open: the interpreter's own end would be a tenth of such a run
        os._exit(0)
    if len(sys.argv) > given:           # its script has run, minutes maybe, and a release may have come meanwhile: the end is a fresh interpreter's,
        os.execv(sys.executable, [*sys.orig_argv[:-2], *sys.argv[1:]])    # which loads that whole, never parts of it under this file
import asyncio
import errno
import fcntl
import hashlib
import json
import logging
import re
import secrets
import shlex
import sqlite3
import subprocess
import time
import tomllib
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager, suppress
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Collection, Iterable, Iterator
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import cuts, jobrun, scope, usage, words
from .accounts import Account
from .config import ADDON_NAME, EFFORTS, OWNER_AUDIENCE, REPO, Unread, json_to_change, kept_json, load_toml, set_aside, toml_value, write_private
from .config import rooms as read_rooms
from .engine import answers
from .jobrun import cleared, run_script
from .ledger import Ledger, ids_of
from .meters import Meters
from .room import HARNESS, REPAIR, Fits, Inbound, OtherAudience, mends
from .words import DONE, NOT_DONE, NOTHING, PHONE
from .workers import TOGETHER_MOST, YOUNG, Workers, for_memory, last_message, oom_note, retold, room_addons, systemctl, took, unit_line, unsaid

log = logging.getLogger("yerk.jobs")
FILE = "jobs.toml"
UNIT = "yerk-job-"
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")
KINDS = ("script", "agent", "note")
DELIVER = ("announce", "silent", "tell")
NO_REPLY = "NO_REPLY"
WAITING = "undelivered: waiting for the room's turn"       # a told note's run until its turn ends (Jobs.tell)
OUTPUT_MAX = 4000                 # characters of a script's output posted; the rest stays in the run folder
WAKES, WAKES_MOST, HOUR = 6, 60, 3600.0   # a watch's turns in any hour: its default and most (`wakes`)
HELD, BATCHED = "held: past its wakes in the hour", "held: told with run "   # a watch's finding the bound kept (Jobs.release)
HELD_BACK = "told for the findings held back before it"                     # the note of the run that told them, the newest of its turn
REPAIRS, DAY = 3, 86400.0            # the turns failed runs of one job's name, and of those that count with it (counts_with), ask for in 24 hours at most
GONE = ("cut", "lost")               # the results of a run whose runner, or its worker, went with no end written
NOT_RETRIED = "not retried"          # the head of the note of an agent run no daemon took that no start fires again (Jobs.retry)
BOOKED = ".booked.json"              # a one-shot as it was booked, in its run's folder, for what its room is asked if that fails (Jobs.booked)
ALERT_MAX, STOP_WAIT = 300, 150      # STOP_WAIT: seconds `systemctl stop` may take (systemd's 90 s stop wait, then SIGKILL)
DEFAULT_CAP = {"script": 10.0, "agent": 15.0, "note": 0.0}     # a note runs nothing: no cap
FEW, PAGE = 4, 500                 # a job's runs read back at a time (paged), at first and at most: a streak and a failing job read past it
NOT_RUNNING = "the daemon is not running ({})"
NO_JOBS = "alert: no job runs"     # the delivery of the run whose line says so, until the file is put right and that is said (Jobs.no_jobs)
KEPT, UNHEARD, RETRY_WITHIN = "job.json", "undelivered: the daemon is not running", 86400.0   # an agent run no daemon took (Jobs.retry)
MADE = "audience.json"             # state/jobs/NAME/: who the job's room answered when it was set (stamp)
TAKEN = "generation.json"          # state/jobs/NAME/: the taking of the name the jobs file holds now (take)
LOOKED = "look.json"               # state/jobs/NAME/: when its room last looked the job over, and when it said to keep it, in that taking (joblook)
CONTENT = ("kind", "room", "payload", "deliver", "cap", "account", "model", "effort", "addons", "wakes", "week_under", "card", "now")   # a taking's
LATER = ("week_under", "card", "now")     # keys of CONTENT added since takings held a fingerprint: counted only when not the default (fingerprint)
WEEK_FRESH = 2 * usage.EVERY       # a reading of an account's week older than this (two keeper rounds) is none to a job's line
RETRY_EVERY, RETRY_SPARE = 3.0, 30.0     # an agent job's hand-off that finds no daemon listening yet (at boot the timers start before yerkd) is
                                         # tried every RETRY_EVERY s until its unit's limit less RETRY_SPARE s; a script or a note gives up at once
ROOM_NOTES, ROOM_NOTE_MINUTES, NOTE_CHARS = 20, 5, 600     # the [jobs] defaults (CONF)
KEPT_DAYS = 60           # days a job its owner said to keep is not looked over (joblook)
REASON_MOST = 200        # characters of a job's `why`, and of its `ends`
ROOM_NOTE_BURST = 3      # notes per room_note_minutes window: a reminder, its follow-up check and a watch in one turn
                         # (2026-10-21: one per window refused a person's second note twice, put off to the next turn)
HEADER = "# Generated by `yerk jobs sync` from the jobs file; edit that file, then run the sync. Job: "
# A script job that comes round through the day by the minute (`*:0/1`, `*:0/5`, `*:15`, `8..18:0/10`: a step, a range or a `*` in its hour or its minute)
# starts at a second of its own, not on the mark: with 35 of them on it each run waited for the ledger's one write lock behind the others, and so did the
# event loop. systemd gives each timer its own delay under SPREAD s, by its name, the same each time, so its starts stay as far apart as its marks: 60 s for
# one that runs 55 of them. SPREAD is 50 and not the whole minute since the next mark is counted from the last start: one near the minute's end and a moment
# late would pass a mark over. A line with seconds of its own (`*:*:0/10`) or of fixed times (`09:00`, `09,17:30`) keeps them.
SPREAD, ROUND = 50, re.compile(r"(?:^|\s)(?:minutely|hourly|(?=\S*(?:[*/]|\.\.))[^\s:]+:[^\s:]+(?::0+)?)$", re.I)

KEYS: dict[str, str] = {        # every key of a [jobs.NAME] table, in plain words (decision 16)
    "kind": 'what runs: "script" (a shell command, no model call, its output posted as is), "agent" (a worker: '
            'a headless Claude Code run with the message as its brief, its last message told by the room) or "note" '
            "(a reminder: when it is due the room's own session is told its message and says it in its voice; no "
            "worker, no shell, no account, no cap, so any room may set one for itself)",
    "schedule": 'a systemd calendar line (OnCalendar, `man systemd.time`: "Mon 10:00", "Mon..Fri *-*-* 07:30", "*:0/30" '
                'every half hour), read in `tz`; a missed run fires once on return. A script job that comes round by the minute ("*:0/30", '
                f'"*:15") starts at a second of its own under {SPREAD}, the same each time; any other keeps its second. One of schedule or at',
    "at": 'one date and time ("2026-03-09 09:00", or with an offset), read in `tz` when it has none: a one-shot, '
          'removed from this file after it fires; a time missed while the box was down fires once on return; an agent job '
          "no daemon took in time is kept in its run's folder (job.json) and fired once at the next start when under a day "
          "old and unchanged, else the machine room is told why not",
    "tz": "the IANA time zone the schedule or the time is read in (such as Europe/Paris); required with schedule, "
          "and with at when the time carries no offset",
    "room": "the room the output, the relay or the note lands in (a name from rooms.toml); an agent job's card is "
            "there too. A room that is not the owner's adds, lists and removes its own notes and no other job",
    "account": "agent jobs: the account (accounts.toml) the worker runs on; unset, "
               "the first one not resting",
    "week_under": "agent jobs: a whole number from 1 to 99; a run starts only while the weekly meter of the account it would "
                  "run on reads under this percent, as the status card reads it from a reading under 30 minutes old (unset "
                  "`account`: the first account not resting that does), and a run that waits for its account or the PC reads "
                  "the week again when it starts; the line a run fires under is kept with the run, so it does so even when its "
                  "job has left this file or changed since (the lower line wins). No such reading, or one at or past it: the "
                  "run is held, not started, and the machine room told once a streak, never a room with people; the next fire "
                  "tries again, and a one-shot is spent. Unset, every run starts whatever its account's week reads",
    "now": "agent jobs: true, and each run's worker starts the moment the job fires, as a worker given `now` does, for a run "
           "with a deadline: past the PC's hold ([workers] hold) and past its account's line, on another account with room or, "
           "with none, beside the workers running on the one with the fewest (with `week_under`, on the account its line read, "
           "and a week at or past that line still holds the run). Nothing more is posted for it: its card says where it "
           "started and why, and a room with people still runs one worker of its own at a time. false (default): a run "
           "waits its turn in line as any worker does. notes: true, and a note due while a turn runs in its room is written "
           "into that turn, as a message typed there is, the session told to turn to it before its next step; with no turn "
           "running, and by default, it is told in a turn of its own once the room is idle",
    "model": "agent jobs: the worker's model, an alias or a full id on the install's list (models.toml, or [models] in "
             "yerkd.toml); unset, [workers] model, else the room's live one",
    "effort": "agent jobs: the worker's thinking level, one of low, medium, high, xhigh, max; unset, [workers] effort, "
              "else the room's live level",
    "addons": "agent jobs: the room's own add-on tools the worker gets beside the ones the room gives every worker "
              "(rooms.toml worker_addons), each a tool as the room's allow names it or a server's name for all of its "
              "tools there, such as [\"mcp__web__web_fetch\"]; one the room has not refuses the job when it is booked",
    "cap": "minutes the run may take before it is stopped (default 10 for a script, 15 for an agent); "
           "a stopped run alerts",
    "deliver": '"announce" (default): the output or the relay goes to the room; "silent": the run and its ledger '
               'row happen, nothing is posted, a failure still alerts the ops room; "tell", script jobs only (a watch): '
               "output is told to the room's own session, which says it in its own voice as a due note is said, output "
               "cut at 4,000 characters with the path of the whole of it; no output tells nothing and costs no turn",
    "wakes": f"script jobs with deliver = \"tell\": the most turns the watch wakes its room in any hour, 1 to {WAKES_MOST} "
             f"(default {WAKES}); past it each finding waits in its run's folder, and once the hour allows they are told "
             "together in one turn, each in its own words, the oldest first, as many as one turn holds, the rest at the hour's "
             "next turn, so none is lost and none is told twice",
    "card": 'notes and script jobs with deliver = "tell": true, and the card of a turn the room is told in stays when it ends with '
            'nothing to say (exactly NO_REPLY), reading "read it, nothing to add"; false (default), that turn leaves nothing in the room, '
            "since nobody typed for it. A turn that says something, fails, or took in a message somebody typed as it ran ends as any "
            "turn does, and so does one told only that its job's words are held from the room; the run reads delivered either way",
    "repair": "true (default): the first of a streak of runs that fail, time out or are cut gives the job's room one turn that says why, so the room "
              f"mends the job, does its work or says what it needs from the owner, or stays silent; at most {REPAIRS} such turns in 24 hours for one job's "
              "name, a job the room books in such a turn counted with the one that turn was for. A room that does not answer the owner alone is never "
              "asked, nor the machine room about its own job, nor any for a run a person stopped or a cut run of a job that comes round again. false: "
              "the machine room's line alone",
    "why": f"why the job was made, one line of {REASON_MOST} characters at most; never needed, and nothing of when or how it runs hangs on it. Its room "
           "reads it when `yerk jobs look` lays its repeating jobs before it, and the jobs list shows it",
    "ends": "what ends the job, one line the same way: a date, or the thing it waits for",
    "command": "script jobs: the shell line to run (/bin/sh -c), with an account-free environment, TZ set to the "
               "job's zone, YERK_JOB and YERK_JOB_DIR set (a watch's YERK_WATCH_STATE too: a folder of the job's own, "
               "0700, the same every run, where its script keeps what it has seen; Yerk never reads it), YERK_PRIVATE and "
               "YERK_STATE as the unit has them and, on PATH, the rooms' data-science Python first, as a room's shell has it, "
               "so a `python3` line runs the python3 that shell runs, then this install's `yerk`, so a `yerk` line runs on this "
               "install's folders; exit 0 with output posts it (a watch: tells it), exit 0 with nothing posts nothing "
               "and leaves no folder of the run (YERK_JOB_DIR) where the script wrote no file there, anything else alerts",
    "message": "agent jobs: the brief the worker gets, written as the whole job; its last message is what the room "
               "hears, and exactly NO_REPLY means nothing is posted. Notes: the text the room is told when it is due",
}
CONF: dict[str, str] = {        # [jobs] in the private yerkd.toml, every key optional; read when yerkd starts
    "ops_room": "the room a job's failure alert goes to when rooms.toml has no machine room; unset, the job's own room",
    "room_notes": f"the most notes a room that is not the owner's keeps at once (default {ROOM_NOTES})",
    "room_note_minutes": f"such a room adds room_note_burst notes at most in this many minutes (default "
                         f"{ROOM_NOTE_MINUTES}); a refused add does not count",
    "room_note_burst": f"how many notes such a room adds in one room_note_minutes window (default {ROOM_NOTE_BURST}), so "
                       "a reminder and its follow-up check go in the same turn",
    "note_chars": f"the most characters a note's message may have, in any room and from `yerk schedule` (default "
                  f"{NOTE_CHARS}); a longer one is refused with the cap, never cut",
}


class Untaken(Exception):
    """A new taking that could not be kept (schedule_add): nothing was added."""


class JobError(ValueError):
    """Why a job cannot be scheduled, in one sentence."""


class Unfit(JobError):
    """A sync that touched no timer (unfit): `why`, what is wrong with the jobs file; its own words say what came of it too."""
    def __init__(self, why: str):
        super().__init__(words.JOBS_UNFIT.format(why=why))
        self.why = why


# the schedule: a calendar line, or one time
DAY_NAMES = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")
DURATION = re.compile(r"(\d+)\s*(d|days?|h|hours?|hrs?|m|min|mins|minutes?|s|secs?|seconds?)(?![a-z])", re.I)   # location.py's
UNITS_S = {"d": 86400, "h": 3600, "m": 60, "s": 1}


def cron_refusal(spec: str) -> str:
    """The one line that refuses a cron line (five fields, no colon) in `schedule`, with the calendar line that says the same when
    this can say it exactly (numbers, `*`, lists, ranges, a `*/n` step; one of the two day fields; no weekday range from Sunday,
    which ends systemd's week); "" for any other schedule. The loader raises it, `yerk doctor` prints it: the jobs file is the owner's, never rewritten."""
    if len(f := spec.split()) != 5 or ":" in spec:
        return ""
    head = f"`schedule` takes a systemd calendar line now, not cron: replace schedule = {toml_value(spec)} with "
    if "*" not in (f[2], f[4]) or not re.fullmatch(r"\*|([0-7]|[1-6]-[1-7])(,([0-7]|[1-6]-[1-7]))*", f[4]) or not all(
            re.fullmatch(r"\*(/\d+)?|\d+(-\d+)?(,\d+(-\d+)?)*", x) for x in f[:4]):
        return head + 'a calendar line (`man systemd.time`; "Mon 10:00" is Mondays at 10)'
    minute, hour, dom, month = (x.replace("-", "..").replace("*/", "0/" if i < 2 else "1/") for i, x in enumerate(f[:4]))
    days = "" if f[4] == "*" else ",".join("..".join(DAY_NAMES[int(d) % 7] for d in r.split("-")) for r in f[4].split(",")) + " "
    return head + f"schedule = {toml_value(f'{days}*-{month}-{dom} {hour}:{minute}:00')}"


def parse_at(value: Any, tz: ZoneInfo | None) -> float:
    """One time as an epoch: a TOML datetime or an ISO string; naive ones are read in `tz`."""
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value.strip().replace(" ", "T", 1) if "T" not in value else value.strip())
        except ValueError:
            raise JobError(f"{value!r} is not a date and time (write it like 2026-03-09 09:00)") from None
    else:
        raise JobError("`at` must be a date and time")
    if dt.tzinfo is None:
        if tz is None:
            raise JobError("`at` has no offset, so it needs `tz` (an IANA name such as Europe/Paris)")
        dt = dt.replace(tzinfo=tz)
    return dt.timestamp()


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        raise JobError(f"{name!r} is not a time zone name (an IANA name such as Europe/Paris or Asia/Tokyo)") from None


# the job
@dataclass(frozen=True)
class Job:
    name: str
    kind: str
    room: str
    when: str                     # "calendar" or "at"
    spec: str                     # the calendar line, or the time as written
    tz: str                       # IANA name
    cap: float                    # minutes
    deliver: str
    payload: str                  # the command or the message
    account: str = ""
    at_epoch: float = 0.0
    model: str = ""               # agent jobs: the worker's own model and thinking level; "" the room's
    effort: str = ""
    addons: tuple[str, ...] = ()  # agent jobs: the room's own add-on tools its worker gets too
    wakes: int = WAKES            # a watch (deliver = "tell"): the most turns it wakes its room in any hour
    week_under: int = 0           # agent jobs: a run starts only while its account's week reads under this percent; 0: unset
    card: bool = False            # a note or a watch: True, its told turn keeps its card when it ends with nothing to say
    now: bool = False             # agent jobs: True, each run's worker starts as one given `now` does, past the hold and the line
    repair: bool = True           # False: its room is not asked when it fails (Jobs.broke); no content of a taking, so its streak goes on
    why: str = field(default="", compare=False)    # why it was made and what ends it, for whoever looks it over: no content of a taking, and a job
    ends: str = field(default="", compare=False)   # that differs in these alone is the same one

    @property
    def unit(self) -> str:
        return f"{UNIT}{self.name}"

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.tz or "UTC")

    def runs_on(self) -> dict[str, str]:
        """The model, thinking level and add-ons an agent job sets for its worker; {} runs on the room's."""
        return {k: v for k, v in (("model", self.model), ("effort", self.effort), ("addons", " ".join(self.addons))) if v}

    def reasons(self) -> dict[str, str]:
        """Why the job was made and what ends it, what of the two is on file."""
        return {k: v for k, v in (("why", self.why), ("ends", self.ends)) if v}

    def describe(self) -> str:
        if self.when == "calendar":
            return f"calendar `{self.spec}` {self.tz}"
        return f"one-shot {when_text(self.at_epoch, self.tz)}"

    def planned(self, fired: float) -> float:
        """The time this run was meant for: the one-shot's time; a calendar run's own fire (systemd starts it on its
        second, or on the second SPREAD gives it), so a run caught up after the box was down is planned when it fired."""
        return self.at_epoch if self.when == "at" else fired

    def calendar(self) -> list[str]:
        """OnCalendar= lines: the one-shot's time, or the schedule as written, in the job's zone."""
        if self.when == "at":
            return [datetime.fromtimestamp(self.at_epoch, self.zone).strftime("%Y-%m-%d %H:%M:%S") + f" {self.tz}"]
        return [f"{self.spec} {self.tz}"]


def make_job(name: str, raw: dict[str, Any], now: float | None = None) -> Job:
    """One [jobs.NAME] table checked against KEYS; a JobError says what is wrong."""
    now = time.time() if now is None else now
    if not isinstance(name, str) or not NAME.match(name):
        raise JobError("the name must be lowercase letters, digits and hyphens, starting with a letter or digit, "
                       "at most 60 characters")
    if (bad := sorted(set(raw) - set(KEYS))):
        raise JobError(f"unknown key{'s' if len(bad) > 1 else ''} {', '.join(bad)}; the keys are {', '.join(KEYS)}")
    if (kind := str(raw.get("kind", ""))) not in KINDS:
        raise JobError('`kind` must be "script", "agent" or "note"' + (f", not {kind!r}" if kind else ""))
    if kind == "note" and (extra := [k for k in ("command", "account", "cap", "model", "effort", "addons", "week_under") if k in raw]):
        raise JobError(f"a note runs nothing, so it takes no `{extra[0]}`: its `message` is what its room is told")
    whens = [k for k in ("schedule", "at") if k in raw]
    if len(whens) != 1:
        raise JobError("give exactly one of `schedule` (a systemd calendar line) or `at` (one time)")
    when = {"schedule": "calendar", "at": "at"}[whens[0]]
    tz_name = str(raw.get("tz", "") or "")
    tz = zone(tz_name) if tz_name else None
    if when == "calendar" and tz is None:
        raise JobError("`schedule` needs `tz` (an IANA name such as Europe/Paris), so the hours mean what you mean")
    if not (room := str(raw.get("room", "") or "")):
        raise JobError("`room` is required: the room the output or the relay lands in")
    try:
        cap = float(raw.get("cap", DEFAULT_CAP[kind]))
    except (TypeError, ValueError):
        raise JobError("`cap` must be a number of minutes") from None
    if kind != "note" and not cap > 0:
        raise JobError("`cap` must be above 0 minutes")
    if (deliver := str(raw.get("deliver", "announce"))) not in DELIVER:
        raise JobError('`deliver` must be "announce", "silent" or "tell"')
    if deliver == "tell" and kind != "script":
        raise JobError('`deliver = "tell"` is for a script job (a watch): ' + ("a note is told to its room already" if kind == "note"
                       else "an agent job's last message is told by its room already"))
    if "wakes" in raw and deliver != "tell":
        raise JobError('`wakes` is for a script job with deliver = "tell": how often its findings may wake the room')
    if isinstance(wakes := raw.get("wakes", WAKES), str) and wakes.strip().isdigit():
        wakes = int(wakes)
    if isinstance(wakes, bool) or not isinstance(wakes, int) or not 1 <= wakes <= WAKES_MOST:
        raise JobError(f"`wakes` must be a whole number of turns in an hour, 1 to {WAKES_MOST}")
    if "card" in raw and kind != "note" and deliver != "tell":
        raise JobError('`card` is for a job its room is told of in a turn of its own, a note or a script job with deliver = "tell": '
                       "whether that turn leaves its card when it ends with nothing to say")
    if not isinstance(card := raw.get("card", False), bool):
        raise JobError("`card` must be true or false: true, and a told turn that ends with nothing to say keeps its card")
    account, model = str(raw.get("account", "") or ""), str(raw.get("model", "") or "").strip()
    if not isinstance(addons := raw.get("addons", []), list) or not all(isinstance(a, str) and ADDON_NAME.match(a) for a in addons):
        raise JobError('`addons` must be a list of the room\'s add-on tools or servers, like addons = ["mcp__web__web_fetch"]')
    if (effort := str(raw.get("effort", "") or "").strip().lower()) and effort not in EFFORTS:
        raise JobError(f"`effort` must be one of {', '.join(EFFORTS)}, or left out for the room's level")
    if isinstance(under := raw.get("week_under", 0), bool) or not isinstance(under, int) or "week_under" in raw and not 1 <= under <= 99:
        raise JobError("`week_under` must be a whole number from 1 to 99: the percent of its account's week a run starts under")
    if not isinstance(at_once := raw.get("now", False), bool):
        raise JobError("`now` must be true or false: true, and " + ("a note joins the turn running in its room as it is due" if kind == "note" else
                       "each run's worker starts at once, past the PC's hold and its account's line"))
    if not isinstance(repair := raw.get("repair", True), bool):
        raise JobError("`repair` must be true or false: false, and its room is not asked when it fails")
    said = [v.isoformat() if isinstance(v := raw.get(k, ""), date) else v.strip() if isinstance(v, str) else None for k in ("why", "ends")]
    if bad := [k for k, v in zip(("why", "ends"), said) if v is None or len(v) > REASON_MOST or len(v.splitlines()) > 1]:
        raise JobError(f"`{bad[0]}` must be one line of text, {REASON_MOST} characters at most")
    if kind == "script":
        if "message" in raw:
            raise JobError("a script job has `command`, not `message`")
        if account:
            raise JobError("a script job runs with no account; `account` is for agent jobs")
        if (extra := [k for k in ("model", "effort") if k in raw]):
            raise JobError(f"a script job runs no model; `{extra[0]}` is for agent jobs")
        if "addons" in raw:
            raise JobError("a script job runs no worker; `addons` is for agent jobs")
        if under:
            raise JobError("a script job runs with no account, so no week to read; `week_under` is for agent jobs")
        if "now" in raw:
            raise JobError("a script job runs no worker, so it waits in no line; `now` is for agent jobs")
        payload = str(raw.get("command", "") or "")
        if not payload.strip():
            raise JobError("a script job needs `command`, the shell line to run")
    else:
        if "command" in raw:
            raise JobError("an agent job has `message`, not `command`")
        payload = str(raw.get("message", "") or "")
        if not payload.strip():
            raise JobError("a note needs `message`, the text its room is told" if kind == "note" else
                           "an agent job needs `message`, the brief its worker gets")
    at_epoch, spec = 0.0, ""
    if when == "calendar":
        spec = str(raw["schedule"]).strip()
        if (why := cron_refusal(spec)):
            raise JobError(why)
    else:
        at_epoch = parse_at(raw["at"], tz)
        shown = datetime.fromtimestamp(at_epoch, tz or timezone.utc)
        spec = shown.isoformat(timespec="minutes")
        if tz is None:
            tz_name = "UTC"
        if at_epoch <= now:
            raise JobError(f"`at` {when_text(at_epoch, tz_name)} is in the past")
    return Job(name, kind, room, when, spec, tz_name, cap, deliver, payload, account, at_epoch, model, effort, tuple(addons), wakes, under, card, at_once, repair,
               *map(str, said))


def load(path: Path, now: float | None = None) -> tuple[dict[str, Job], dict[str, str]]:
    """Every job in the file, and for each one that cannot be scheduled, why."""
    if not path.is_file():
        return {}, {}
    try:
        data = load_toml(path)
    except Unread as e:
        return {}, {"(file)": str(e)}
    except OSError as e:
        return {}, {"(file)": words.FILE_SHUT.format(file=path.name, why=e.strerror or type(e).__name__)}
    jobs, errors = {}, {}
    table = data.get("jobs", {})
    if not isinstance(table, dict):
        return {}, {"(file)": f"{path.name}: [jobs] must be a table of tables"}
    for name, raw in table.items():
        try:
            if not isinstance(raw, dict):
                raise JobError("a job is a table: [jobs.NAME] with its keys below it")
            jobs[str(name)] = make_job(str(name), raw, now)
        except JobError as e:
            errors[str(name)] = str(e)
    return jobs, errors


def when_text(epoch: float | None, tz: str) -> str:
    if epoch is None:
        return "never"
    return datetime.fromtimestamp(epoch, ZoneInfo(tz or "UTC")).strftime("%a %Y-%m-%d %H:%M:%S %Z")


def in_text(epoch: float | None, now: float) -> str:
    if epoch is None:
        return ""
    d = epoch - now
    return f"in {took(d)}" if d >= 0 else f"{took(-d)} ago"


# the file: append a job, remove a job, under a lock, each new text swapped in whole
@contextmanager
def locked(path: Path) -> Iterator[None]:
    lock = path.with_name(f".{path.name}.lock")
    with open(lock, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def rewrite(path: Path, text: str) -> None:
    """The file's new text written beside it and swapped in with one rename (write_private, 0600). `load` takes no lock, so a
    read at any instant (the daemon's fire, a runner, a sync) finds the old file or the new one whole; written in place, it was
    empty or cut for an instant and every job looked gone. Through a symlink, the file it points at is swapped, the link kept."""
    write_private(path.resolve(), text)


def block(name: str, fields: dict[str, Any]) -> str:
    """A [jobs.NAME] table as text, keys in KEYS order."""
    lines = [f"[jobs.{name}]"]
    lines += [f"{k} = {toml_value(fields[k])}" for k in KEYS if k in fields and fields[k] not in ("", None)]
    return "\n".join(lines) + "\n"


# a line of a TOML file that heads a table; its strings and comments are matched whole, since one of several lines can hold such a line
HEADS = re.compile(r'''"""[^"\\]*(?:(?:\\.|"(?!""))[^"\\]*)*"""|\'\'\'.*?\'\'\'|"[^"\\\n]*(?:\\.[^"\\\n]*)*"|'[^'\n]*'|#[^\n]*|\n\[[^\n]*''', re.S)


def _span(text: str, name: str) -> tuple[int, int] | None:
    """Where [jobs.NAME] sits in the file: its header line through the blank lines before the next
    table; for the last table, the blank lines before it go too, so the file ends cleanly."""
    heads = ((x.start(), x[0]) for x in HEADS.finditer(f"\n{text}") if x[0][0] == "\n")     # the line break ahead of each: its own place in `text`
    start = next((at for at, line in heads if re.fullmatch(rf"\n\[jobs\.{re.escape(name)}\][ \t]*(#.*)?", line)), None)
    if start is None:
        return None
    if nxt := next(heads, None):
        return start, nxt[0]
    while start > 0 and text[start - 1] == "\n" and (start < 2 or text[start - 2] == "\n"):
        start -= 1
    return start, len(text)


def add(path: Path, name: str, fields: dict[str, Any], now: float | None = None, taking: Callable[[Job], Any] | None = None) -> Job:
    """Append one job to the file (made first, so a bad one never lands); the rest of the file is
    untouched, comments included. `taking`, run under the file's lock once the name is read absent there and before the job
    is written (schedule_add's new taking): two adds of one name never both pass the read and both take one."""
    job = make_job(name, fields, now)
    with locked(path):
        text = path.read_text() if path.is_file() else ""
        if _span(text, name):
            raise JobError(f"a job named {name!r} is already in the file; remove it first, or pick another name")
        if taking is not None:
            taking(job)
        if text and not text.endswith("\n"):
            text += "\n"
        rewrite(path, text + ("\n" if text.strip() else "") + block(name, fields))
    return job


def table_of(path: Path, name: str, text: str | None = None) -> str:
    """[jobs.NAME] as the file (or `text`) holds it, its lines as written, comments too, the blank lines around it left out;
    "" when it is not there or the file cannot be read."""
    try:
        text = path.read_text() if text is None else text
    except (OSError, ValueError):
        return ""
    return "" if (span := _span(text, name)) is None else text[span[0]:span[1]].strip()


def remove(path: Path, name: str, mine: Callable[[], bool] | None = None, after: Callable[[], Any] | None = None,
           table: str | None = None) -> bool:
    """Drop [jobs.NAME] from the file; False when it is not there, when `mine` (read under the file's lock) says the job there is
    not the caller's, or when `table` (a run's table as it fired) is not the file's now: edited by hand since, it stays. `after`,
    run under the same lock once it is out: no add of the name comes between the removal and the end."""
    with locked(path):
        try:
            text = path.read_text() if path.is_file() else ""
        except ValueError:                      # bytes that are no text: no table in it can be told
            return False
        if (span := _span(text, name)) is None or (mine is not None and not mine()) or (table is not None and table_of(path, name, text) != table):
            return False
        rewrite(path, text[:span[0]] + text[span[1]:])
        if after is not None:
            after()
    return True


def fields_for(kind: str, when: str, what: str, room: str, tz: str, deliver: str = "announce", cap: float = 0.0,
               account: str = "", model: str = "", effort: str = "", addons: Collection[str] = (), wakes: int = 0,
               week_under: int | None = None, card: bool = False, now: bool = False, why: str = "", ends: str = "") -> dict[str, Any]:
    """The table a `schedule add` writes: `when` is a time (a one-shot) or a systemd calendar line
    (recurring); `what` is the message (agent, note) or the command (script)."""
    w = when.strip()
    out: dict[str, Any] = {"kind": kind, "room": room}
    if re.match(r"^\d{4}-\d{2}-\d{2}", w):
        out["at"] = w
    else:
        out["schedule"] = w
    if tz:
        out["tz"] = tz
    if cap:
        out["cap"] = cap
    if deliver != "announce":
        out["deliver"] = deliver
    if wakes:
        out["wakes"] = wakes
    if card:
        out["card"] = True
    if account:
        out["account"] = account
    if week_under is not None:                  # 0 too: refused in the job's own words (make_job)
        out["week_under"] = week_under
    if now:
        out["now"] = True
    out.update({k: v for k, v in (("model", model), ("effort", effort), ("why", why), ("ends", ends)) if v})
    if addons:
        out["addons"] = list(addons)
    out["command" if kind == "script" else "message"] = what
    return out


def addons_refusal(conf: dict[str, Any], addons: Collection[str]) -> str:
    """Why the job's room cannot give its worker these add-ons, room_addons' own sentence; "" when it can."""
    got = room_addons(conf, list(addons), "", Path())
    return got if isinstance(got, str) else ""


def room_confs(private: Path) -> dict[str, dict[str, Any]] | None:
    """rooms.toml's rooms as the daemon reads them; None where it cannot be read here (a job's add-ons wait for its fire)."""
    try:
        return read_rooms(private)
    except (OSError, SystemExit, tomllib.TOMLDecodeError):
        return None


def default_tz(room_confs: dict[str, dict[str, Any]], room: str, conf: dict[str, Any]) -> str:
    """The zone a job gets when the call names none: the room's `timezone`, else [memory] timezone
    in yerkd.toml; "" when neither exists (the job is then refused, never put on UTC by accident)."""
    return str(room_confs.get(room, {}).get("timezone") or conf.get("memory", {}).get("timezone") or "")


# the units
@dataclass(frozen=True)
class Env:
    """What a unit needs to run the job the way this process would."""
    python: str
    repo: Path
    private: Path
    state: Path


def env_for(private: Path, state: Path) -> Env:
    return Env(sys.executable, REPO, private.resolve(), state.resolve())


def spelled(python: str) -> str:
    """The interpreter as every writer spells it in a unit (the daemon `python`, the `yerk` command's first line `python3`;
    2026-11-19: each took the other's units for changed): its folder's `python`, else `python3`, when that is the same file,
    else as given. Never another folder's: a venv's python is the system's file and runs another environment."""
    for name in ("python", "python3"):
        with suppress(OSError):
            if os.path.samefile(plain := os.path.join(os.path.dirname(python), name), python):
                return plain
    return python


def start_limit(job: Job) -> int:
    """The unit's TimeoutStartSec in seconds: an agent job's runner only hands off, a script runs its cap in the unit."""
    return 120 if job.kind == "agent" else int(job.cap * 60) + 120      # the runner's own cap comes first (L163)


def unit_texts(job: Job, env: Env) -> tuple[str, str]:
    """(timer, service) for the job, byte for byte what sync writes."""
    head = f"{HEADER}{job.name}.\n"
    run = [f"WorkingDirectory={unit_line(str(env.repo))}", f'Environment="PYTHONPATH={unit_line(str(env.repo))}"',
           f'Environment="YERK_PRIVATE={unit_line(str(env.private))}"',
           f'Environment="YERK_STATE={unit_line(str(env.state))}"',
           f"ExecStart={unit_line(spelled(env.python), '-P', '-m', 'yerk_ai.jobs', 'run', job.name)}"]
    timer = [head, "[Unit]", f"Description=Yerk AI job {job.name} (timer)", "", "[Timer]"]
    timer += [f"OnCalendar={c}" for c in job.calendar()] + ["Persistent=true"]
    if job.kind == "script" and job.when == "calendar" and ROUND.search(job.spec):
        timer += [f"RandomizedDelaySec={SPREAD}s", "FixedRandomDelay=yes"]
    timer += ["AccuracySec=1s", f"Unit={job.unit}.service", "", "[Install]", "WantedBy=timers.target", ""]
    service = [head, "[Unit]", f"Description=Yerk AI job {job.name}", "", "[Service]", "Type=oneshot", *run, f"TimeoutStartSec={start_limit(job)}", ""]
    return "\n".join(timer), "\n".join(service)


class Systemd:
    """systemd's part, as the code relies on it (tests give a fake with files in a folder): unit files in
    the user's systemd folder, `systemctl --user`, `systemd-analyze`. The verbs answer "" or why not."""

    def __init__(self, folder: Path | None = None, stamps: Path | None = None):
        base = Path(os.environ.get("XDG_CONFIG_HOME") or "~/.config").expanduser()
        self.folder = folder or base / "systemd" / "user"
        # where systemd keeps a Persistent timer's last-trigger stamp (written when the timer starts
        # and at each fire); a removed job's stamp goes with it, else a job added later under the same
        # name catches up a boundary from the gap (seen live: every-two re-added 6 s after an even minute)
        self.stamps = stamps or Path(os.environ.get("XDG_DATA_HOME") or "~/.local/share").expanduser() / "systemd" / "timers"

    def path(self, unit: str) -> Path:
        return self.folder / unit

    def read(self, unit: str) -> str | None:
        try:
            return self.path(unit).read_text()
        except OSError:
            return None

    def write(self, unit: str, text: str) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        write_private(self.path(unit), text, 0o644)

    def remove(self, unit: str) -> None:
        for p in ([self.path(unit), self.stamps / f"stamp-{unit}"] if unit.endswith(".timer") else [self.path(unit)]):
            p.unlink(missing_ok=True)

    def ours(self) -> list[str]:                              # job names with a generated unit on disk
        out = []
        for p in sorted([*self.folder.glob(f"{UNIT}*.timer"), *self.folder.glob(f"{UNIT}*.service")]):
            with suppress(OSError):
                if p.read_text().startswith(HEADER):
                    out.append(p.name.removeprefix(UNIT).removesuffix(".timer").removesuffix(".service"))
        return sorted(set(out))

    def reload(self) -> None:
        systemctl("daemon-reload", check="daemon-reload")

    def _unit_cmd(self, *args: str, timeout: float = 60) -> str:
        p = systemctl(*args, timeout=timeout)
        return "" if p.returncode == 0 else f"systemctl --user {' '.join(args)} exited {p.returncode}: {p.stderr.strip()[:200]}"

    def enable_now(self, timer: str) -> str:                  # --no-reload, as in disable_now: each reloads the manager by itself, 0.4 s with a busy
        return self._unit_cmd("enable", "--now", "--no-reload", timer)          # install's timers, and apply asks for the one reload there is to be

    def restart(self, timer: str) -> str:
        return self._unit_cmd("restart", timer)

    def disable_now(self, timer: str) -> str:
        return self._unit_cmd("disable", "--now", "--no-reload", timer)

    def stop(self, unit: str) -> str:                         # back once it is down: systemd's stop wait, then its kill
        why = self._unit_cmd("stop", unit, timeout=STOP_WAIT)
        self._unit_cmd("reset-failed", unit)                  # a oneshot killed reads failed (Result=signal): a stop is no failure
        return why

    def running(self, unit: str) -> bool:                     # a one-shot service is activating while its run goes
        return systemctl("is-active", unit).stdout.strip() in ("active", "activating")

    def going(self) -> set[str]:                              # the job units a run goes in; unreadable is not empty (OSError): no run is cut on it
        p = systemctl("list-units", f"{UNIT}*.service", "--all", "--plain", "--no-legend", "--no-pager", check="list-units")
        rows = [x.split() for x in p.stdout.splitlines() if x.strip()]
        return {r[0].removesuffix(".service") for r in rows if len(r) > 2 and r[2] not in ("inactive", "failed")}

    def check(self, spec: str) -> str:
        try:
            p = subprocess.run(["systemd-analyze", "calendar", spec], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return ""                                          # no systemd-analyze: unchecked, systemd itself decides
        text = p.stdout + p.stderr
        if p.returncode or "Failed to parse" in text:
            return f"systemd does not take {spec!r}: {text.strip().splitlines()[-1][:160] if text.strip() else 'no reason'}"
        return f"{spec!r} never fires again (it is in the past)" if "Next elapse: never" in text else ""

    def timers(self) -> dict[str, dict[str, float | None]]:   # timer unit -> {"next", "last"} (epoch)
        p = systemctl("list-timers", "--all", "--output=json", f"{UNIT}*", check="list-timers")
        return {str(r["unit"]): {"next": (r["next"] / 1e6) if r.get("next") else None,
                                 "last": (r["last"] / 1e6) if r.get("last") else None} for r in json.loads(p.stdout or "[]")}


# the sync
@dataclass
class Plan:
    jobs: dict[str, Job] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    added: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)       # systemd refused: job -> why
    left: list[str] = field(default_factory=list)              # what a sync would do to another job's timer, said and left to the next one (`only`)


def running_one_shots(path: Path, units: Systemd, errors: dict[str, str]) -> dict[str, Job]:
    """The one-shots `load` refused only for their time having passed whose own service runs: in the file and running.
    Only that run takes one out of the file and then its units; one whose run was cut is refused as any past time is."""
    return {n: j for n, j in load(path, 0)[0].items() if n in errors and j.when == "at" and units.running(f"{j.unit}.service")}


def anothers(units: Systemd, name: str, private: Path) -> str:
    """The private folder job `name`'s units on disk were made for (unit_texts), where that is another install's of this user: there, with a jobs file
    of its own. "" for this install's, and for one whose folder has no such file (moved to here, or gone), which a sync takes over as ever."""
    made = re.search(r'^Environment="YERK_PRIVATE=(.+)"$', units.read(f"{UNIT}{name}.service") or "", re.M)
    try:
        at = Path(shlex.split(made[1])[0].replace("%%", "%").replace("$$", "$")) if made else private
        return str(at) if at != private and at.resolve() != private.resolve() and (at / FILE).is_file() else ""
    except (OSError, ValueError, IndexError):          # a unit edited by hand
        return ""


def unfit(path: Path, units: Systemd, read: tuple[dict[str, Job], dict[str, str]] | None = None) -> str:
    """Why no timer is made, changed or taken out from the jobs file as it stands (`read`: as `load` had it just now), "" where a sync may go: it does not
    read, or it names no job while two or more of this install's timers stand, as a full disk leaves it. One timer may be its last job's, just ended."""
    jobs, errors = read or load(path)
    if jobs or errors:
        return errors.get("(file)", "")
    how = "is not there" if not path.is_file() else "names no job" if path.read_text().strip() else "is empty"
    stand = [n for n in units.ours() if units.read(f"{UNIT}{n}.timer") is not None and not anothers(units, n, path.parent)]
    return words.JOBS_GONE.format(file=path.name, how=how) if len(stand) > 1 else ""


def plan(path: Path, units: Systemd, env: Env, now: float | None = None, own: bool = False, only: str | None = None) -> Plan:
    """What a sync would do. Unfit where no timer may be touched (unfit), so no road of a sync goes past it; `own`: the caller took a job out of the file
    just now, so one that names none is its doing. `only`: the one job a schedule call is about, whose room waits: systemd is asked about its line alone,
    and what a sync would do to another's timer (missing, stray, or not as its job's reads now) is left to the next one and said (Plan.left)."""
    jobs, errors = load(path, now)
    if (errors or not own) and (why := unfit(path, units, (jobs, errors))):
        raise Unfit(why)
    kept = running_one_shots(path, units, errors)               # kept as they are, never checked for a next fire
    p = Plan(jobs=jobs, errors=errors)
    confs = room_confs(env.private) if any(j.addons or j.deliver == "tell" for j in jobs.values()) else None
    for name, job in jobs.items():
        if at := anothers(units, name, env.private):
            p.errors[name] = words.JOB_ANOTHERS.format(private=at)
            continue
        if confs is not None and job.addons and (why := addons_refusal(confs.get(job.room, {}), job.addons)):
            p.errors[name] = why
            continue
        if confs is not None and job.deliver == "tell" and job.room not in confs:
            p.errors[name] = words.TELL_NO_ROOM.format(room=job.room)
            continue
        for spec in job.calendar() if only in (None, name) else ():
            if (why := units.check(spec)):
                p.errors[name] = why
                break
        if name in p.errors:
            continue
        timer, service = unit_texts(job, env)
        if (have := (units.read(f"{job.unit}.timer"), units.read(f"{job.unit}.service"))) == (timer or None, service):
            p.unchanged.append(name)
        elif have == (None, None):
            p.added.append(name)
        else:
            p.changed.append(name)
    for name, job in kept.items():
        del p.errors[name]
        p.jobs[name] = job
        p.unchanged.append(name)
    wanted = set(jobs) - set(p.errors)
    p.removed = [n for n in units.ours() if n not in wanted and not anothers(units, n, env.private)]
    if only is not None and (jobs or errors):    # with its last job out, every timer goes along: left there, a later sync would find a file that lost its jobs
        p.left = [f"{x}; left to the next `yerk jobs sync`" for n, x in moves(p).items() if n != only]
        p.added, p.changed, p.removed = ([n for n in of if n == only] for of in (p.added, p.changed, p.removed))
    return p


def apply(p: Plan, units: Systemd, env: Env, taken_now: Collection[str] = ()) -> None:
    """Write the changed units, reload once, start the new timers and restart the changed ones,
    disable and remove the dropped ones. `taken_now`: the names whose new taking the caller kept just now (schedule_add, its
    stamp written for it): not taken again."""
    for name in p.removed:
        why = units.disable_now(f"{UNIT}{name}.timer")
        if why:
            log.warning("job %s: %s", name, why)
        units.remove(f"{UNIT}{name}.timer")
        if not units.running(service := f"{UNIT}{name}.service"):    # a run that goes on keeps its file through the reload below: with
            units.remove(service)                # it gone, systemd puts the run on its own limit of 90 s and kills it as late (run)
        if env.state.is_dir() and name not in {*p.jobs, *p.errors}:      # its job left the file: its taking ends; one still in it
            end(env.state, name)                 # (in error) keeps it whole
    for name in p.added + p.changed + p.unchanged:   # each job judged by what it holds, before its timer: one new to its units
        # keeps the taking of its content and takes anew over any other (or none); one whose content changed in place takes anew
        if env.state.is_dir() and name not in taken_now:
            try:                                 # (its earlier taking ended); one only re-timed keeps its own
                if (had := held(env.state, name)) != fingerprint(job := p.jobs[name]) and (had or name in p.added):
                    retake(env.state, name, job)     # its earlier taking (if any) ends as one whose job left the file does
            except OSError as e:
                log.warning("job %s: its taking could not be kept: %s", name, e)
    for name in p.added + p.changed:
        timer, service = unit_texts(p.jobs[name], env)
        units.write(f"{UNIT}{name}.service", service)
        units.write(f"{UNIT}{name}.timer", timer)
    if p.added or p.changed or p.removed:
        units.reload()
    for name in p.added:
        if (why := units.enable_now(f"{UNIT}{name}.timer")):
            p.failed[name] = why
    for name in p.changed:
        if (why := units.enable_now(f"{UNIT}{name}.timer") or units.restart(f"{UNIT}{name}.timer")):
            p.failed[name] = why


def readback(jobs: dict[str, Job], units: Systemd, now: float | None = None, private: Path | None = None) -> dict[str, dict[str, Any]]:
    """Every job's next and last fire as systemd has them (never from memory), and each timer that is in no jobs file; with `private`, this
    install's folder, not another install's (anothers)."""
    now = time.time() if now is None else now
    timers = units.timers()
    out: dict[str, dict[str, Any]] = {}
    for name, job in jobs.items():
        t = timers.get(f"{job.unit}.timer")
        out[name] = {"unit": f"{job.unit}.timer", "scheduled": t is not None, "next": t["next"] if t else None,
                     "last": t["last"] if t else None, "tz": job.tz or "UTC"}
    for unit in sorted(set(timers) - {f"{j.unit}.timer" for j in jobs.values()}):
        name = unit.removeprefix(UNIT).removesuffix(".timer")
        if private is None or not anothers(units, name, private):
            out[name] = {"unit": unit, "scheduled": True, "stray": True, "next": timers[unit]["next"], "last": timers[unit]["last"], "tz": "UTC"}
    return out


def sync(path: Path, units: Systemd, env: Env, now: float | None = None,
         taken_now: Collection[str] = (), own: bool = False, only: str | None = None) -> tuple[Plan, dict[str, dict[str, Any]]]:
    p = plan(path, units, env, now, own, only)
    apply(p, units, env, taken_now)
    return p, readback(p.jobs, units, now, env.private)


def moves(p: Plan) -> dict[str, str]:
    """What the plan does to each timer it touches, a line by its job's name."""
    return {**{n: f"+ {n} (new): {p.jobs[n].describe()}" for n in p.added}, **{n: f"~ {n} (changed): {p.jobs[n].describe()}" for n in p.changed},
            **{n: f"- {n} (removed: not in the jobs file)" for n in p.removed}}


def diff_lines(p: Plan) -> list[str]:
    out = [*moves(p).values(), *p.left]
    if p.unchanged:
        out.append(f"= {len(p.unchanged)} unchanged: {', '.join(p.unchanged)}")
    out += [f"! {n}: cannot be scheduled: {why}" for n, why in sorted(p.errors.items())]
    out += [f"! {n}: systemd refused the timer: {why}" for n, why in sorted(p.failed.items())]
    return out or ["nothing to do: the jobs file is empty and no job timer is on disk"]


def read_lines(back: dict[str, dict[str, Any]], jobs: dict[str, Job], now: float | None = None,
               running: Collection[str] = ()) -> list[str]:
    """One line per job: next fire from systemd, in the job's zone, and the last fire; a one-shot whose run is going
    (`running`) says so in their place."""
    now = time.time() if now is None else now
    out = []
    for name, r in back.items():
        if r.get("stray"):
            out.append(f"timer {r['unit']}: NOT IN THE JOBS FILE" + " (`yerk jobs sync` removes it)" * bool(jobs))     # none does from a file that names none
        elif not r["scheduled"] and name not in running:
            out.append(f"{name}: NOT SCHEDULED (no timer loaded; run `yerk jobs sync`)")
        else:
            nxt = when_text(r["next"], r["tz"]) + (f" ({in_text(r['next'], now)})" if r["next"] else "")
            last = f", last {when_text(r['last'], r['tz'])}" if r["last"] else ", never fired yet"
            head = words.JOB_RUNNING.format(name=name) if name in running else f"{name}: next {nxt}{last}"
            out.append(f"{head}; {jobs[name].describe()}, room {jobs[name].room}, {kind_text(jobs[name])}"
                       + "".join(f", {k} {v}" for k, v in jobs[name].runs_on().items())
                       + "".join(f"; {k}: {v}" for k, v in jobs[name].reasons().items()))
    return out or ["jobs: none"]


def kind_text(job: Job) -> str:
    """The job's kind as its list line says it: a watch is a script that tells, with its bound; a job that asks for its card says so,
    and so do one whose runs start at once (`now`) and one whose room is not asked when it fails (`repair`). A note's `now`: it joins the turn running in its room."""
    return ((words.WATCH_KIND.format(wakes=job.wakes) if job.deliver == "tell" else job.kind) + (f", {words.JOB_CARD}" if job.card else "")
            + (f", {words.NOTE_NOW if job.kind == 'note' else words.JOB_NOW}" if job.now else "") + (f", {words.JOB_UNASKED}" if not job.repair else ""))


def phone(text: str) -> str:
    return text if len(text) <= PHONE - 2 else text[:PHONE - 3].rstrip() + "\N{HORIZONTAL ELLIPSIS}"


def status_lines(path: Path, units: Systemd, now: float | None = None) -> list[str]:
    """`yerk status`: one line per job, state first and phone width: a green dot and how long until its next fire (from systemd,
    never from memory), an orange one for a one-shot whose run is going, a white dot for a job with no timer, a red dot for one
    that cannot be scheduled or a timer with no job. An unreadable timer list is said, never shown as empty."""
    now = time.time() if now is None else now
    jobs, errors = load(path, now)
    try:
        kept = running_one_shots(path, units, errors)          # in the file and running, as the sync reads them
        back = readback({**jobs, **kept}, units, now, path.parent)
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        log.warning("jobs: the timer list could not be read: %s", e)
        return [f"{NOT_DONE} jobs: the timer list could not be read"]
    out = []
    for name, r in back.items():
        if r.get("stray"):
            out.append(phone(f"{NOT_DONE} timer {name}: not in the jobs file"))
        elif name in kept:
            out.append(phone(f"{words.WORKING} " + words.JOB_RUNNING.format(name=name)))
        elif not r["scheduled"]:
            out.append(phone(f"{NOTHING} {name}: not scheduled"))
        elif r["next"]:
            out.append(phone(f"{DONE} {name}: {in_text(r['next'], now)}"))
        else:
            out.append(phone(f"{NOTHING} {name}: no next fire"))
    out += [phone(f"{NOT_DONE} {n}: cannot be scheduled") for n in sorted(errors) if n not in kept]
    return out


# the run: inside the unit
def quiet(r: dict[str, Any]) -> bool:
    """Whether a run's own row says it ended well and said nothing: a script's, exit 0, no output, its silence settled at its end or by a
    later start (reattach). Its exit is asked, not its result alone: one that failed while no daemon was up read "nothing" and silent too, until
    a start judged it by its exit (put_back)."""
    return (r["kind"], r["exit"], r["result"]) == ("script", "exited 0", "nothing") and bool(r["ended"]) and str(r["delivery"]).startswith("silent")


def capped(text: str, where: str = "the run's folder", cut: str = words.OUTPUT_CUT) -> str:
    """A script's output as its room gets it, or (`cut`: BOOKED_CUT) what a job was booked to run: OUTPUT_MAX characters at most, a cut said with
    where the whole of it is."""
    if len(text := text.strip()) <= OUTPUT_MAX:
        return text
    return text[:OUTPUT_MAX].rstrip() + "\n" + cut.format(most=OUTPUT_MAX, where=where)


def finding(run: dict[str, Any], held: bool = False) -> str:
    """What a watch's run printed, as its room is told it: capped, the cut naming the file the whole of it is in. OSError: its folder cannot be read;
    `held`, one of the findings told together: the line that says so in its place (WATCH_UNREAD), since the others are still to be told."""
    at = Path(str(run["folder"])) / "stdout"
    try:
        with open(at, errors="replace") as f:                # a slice, never the whole: a script can print anything
            return capped(f.read(4 * OUTPUT_MAX), str(at))
    except OSError:
        if not held:
            raise
        return words.WATCH_UNREAD.format(where=at.parent)


def each(run: dict[str, Any]) -> str:
    """One of a watch's findings told together (Jobs.told_text): under the time its run started, in its own words."""
    return words.WATCH_EACH.format(at=words.clock(float(run["planned"])), output=finding(run, True))


def told_id(run: dict[str, Any]) -> str:
    """The inbound id of a run's told turn: a note's, or a watch's (a script job with deliver = "tell")."""
    return f"{'note' if run['kind'] == 'note' else 'watch'}-{run['id']}"


def stamp(state: Path, name: str, room: str, made: str | None, gen: str = "") -> None:
    """Who job `name` was set for in `room` (config.audience), kept by the code when it is added or, set before this was kept,
    once at a start; its tell and its fire compare it with who the room answers then. It holds the taking it was written for
    (`gen`, take), and is read for no other. `made` None: the name's stamp removed, for every room."""
    if made is None:
        (state / "jobs" / name / MADE).unlink(missing_ok=True)
        return
    (d := state / "jobs" / name).mkdir(parents=True, exist_ok=True)
    # in the job's own folder of the state folder, never in the jobs file (the owner's) and never from a request
    write_private(d / MADE, json.dumps({"room": room, "audience": made, "generation": gen}))


def stamped(state: Path, name: str, room: str, gen: str | None = None) -> str:
    """The audience job `name` was set for in `room` in the name's taking now (taken); "" when none is kept for that room (set
    by hand, or in a taking that ended) or the stamp's taking is another. `gen`: the stamp of that taking instead ("": one
    written before stamps kept their taking, read by the first start's pass alone, Jobs.stamp_all)."""
    d = kept_json(state / "jobs" / name / MADE)
    if d.get("room") != room:
        return ""
    if not (want := taken(state, name) if gen is None else gen) and gen is None:       # no taking now: no stamp is its
        return ""
    return str(d.get("audience") or "") if str(d.get("generation") or "") == want else ""


def take(state: Path, name: str, job: Job, gen: str = "", of: str = "") -> str:
    """A new taking of job `name`: a generation no earlier taking of the name had, with the fingerprint of the job it is taken for, kept in its own
    folder of the state folder, by every road that puts a job in the file or finds other content there. A run keeps the one it was made of
    (generation_of). `gen`: that taking kept, its fingerprint given. One there that does not read is set aside, and the job is stamped the owner's."""
    (d := state / "jobs" / name).mkdir(parents=True, exist_ok=True)
    lost = not gen and (d / TAKEN).is_file() and not taken(state, name) and set_aside(d / TAKEN)
    made = gen or secrets.token_hex(8) + (f":{of}" if of not in ("", name) else "")    # `of`: the job its asks count with, on each run of it (counts_with)
    write_private(d / TAKEN, json.dumps({"generation": made, "job": fingerprint(job)}))
    if lost:                                    # whom it was set for is not known: the owner alone, never whom its room answers today (stamp_all)
        stamp(state, name, job.room, OWNER_AUDIENCE, made)
    return made


def retake(state: Path, name: str, job: Job) -> str:
    """The taking of job `name` ended and a new one begun, its table edited in place: its asks are counted with the same job's as before."""
    of = taken(state, name).partition(":")[2]
    end(state, name)
    return take(state, name, job, of=of)


def counts_with(r: dict[str, Any]) -> str:
    """The job whose asks run `r`'s are counted with (Jobs.unasked): the one its taking names (take), else its own."""
    return str(r["generation"] or "").partition(":")[2] or str(r["job"])


def fingerprint(job: Job) -> str:
    """What a taking holds of the job it was taken for: the first 16 hex of SHA-256 over the job's CONTENT in one fixed form, its
    kind, room and what it runs or says, never its name or its time: a job only re-timed is the same. A key of LATER counts only
    when it is not its default, so a job without it holds what it held before the key."""
    counted = [k for k in CONTENT if k not in LATER or getattr(job, k) != getattr(Job, k)]
    return hashlib.sha256(json.dumps([[k, getattr(job, k)] for k in counted]).encode()).hexdigest()[:16]


def held(state: Path, name: str) -> str:
    """The fingerprint the taking of job `name` holds (take); "" when none is kept (no taking, or one from before takings held it)."""
    return str(kept_json(state / "jobs" / name / TAKEN).get("job") or "")


def taken(state: Path, name: str) -> str:
    """The generation of the taking of job `name` the jobs file holds now; "" when none is kept (or its taking ended)."""
    return str(kept_json(state / "jobs" / name / TAKEN).get("generation") or "")


def end(state: Path, name: str) -> bool:
    """The taking of job `name` ended, its job out of the jobs file: its note (jobrun.leave), its looks (LOOKED), its generation, then its
    stamps for every room, removed, so taken and stamped answer "" until a new taking writes its own, and a run of it finds no job of its
    taking. False (logged) when they could not be removed: a stamp left is read for no later taking."""
    try:
        for x in (jobrun.NOTE, LOOKED, TAKEN):
            (state / "jobs" / name / x).unlink(missing_ok=True)
        stamp(state, name, "", None)
        return True
    except OSError as e:
        log.warning("job %s: its taking could not be ended: %s", name, e)
        return False


def looks(job: Job | None) -> bool:
    """Whether a job's line is `yerk jobs look` and nothing else (joblook): what it prints is Yerk AI's own words, and no look goes over it."""
    return job is not None and job.kind == "script" and re.fullmatch(r"(?:\S*/)?yerk jobs look(?: --room[ =]\S+)?", job.payload.strip()) is not None


def looked(state: Path, name: str) -> dict[str, float]:
    """When job `name`'s room looked it over last (`looked`) and said to keep it (`kept`), in its taking now; 0.0 for never."""
    d = kept_json(state / "jobs" / name / LOOKED)
    return {k: float(d.get(k) or 0.0) if d.get("generation") == taken(state, name) != "" else 0.0 for k in ("looked", "kept")}


def look_set(state: Path, name: str, **at: float) -> None:
    """`looked` or `kept` of job `name` written down for its taking now, the other as it was. A record that does not read is set aside first."""
    had, gen = json_to_change(f := state / "jobs" / name / LOOKED), taken(state, name)
    write_private(f, json.dumps({**(had if had.get("generation") == gen else {}), "generation": gen, **at}))


def generation_of(run: dict[str, Any] | None) -> str | None:
    """The taking of its job's name a run was made of, kept at its making (or once by Jobs.stamp_runs for a run in flight from
    before): "" for none, a run of no taking, which no job and no other run is ever read as its own; None for a row that keeps
    none at all (one jobs.run made before takings were kept, never in flight at a start since): read as before, by its name."""
    return None if (gen := (run or {}).get("generation")) is None else str(gen)


def by_taking(gen: str | None) -> dict[str, Any]:
    """The ledger's read of a run's job's other runs (job_runs, job_told) kept to the run's own taking (`gen`, generation_of): a
    run that keeps none (None) reads them as before takings were kept, by its name."""
    return {} if gen is None else {"generation": gen}


def made_of(run: dict[str, Any] | None) -> str:
    """Who a run was made for: its job's stamp for its room as jobs.run read it at the run's making (or Jobs.stamp_runs once, for
    a run from before runs kept one), never read from the job's name after; "" for none and for no run (the daemon's own
    lines), which passes only where the room answers the owner alone."""
    return str((run or {}).get("made") or "")


def deliver_of(run: dict[str, Any]) -> str:
    """How a run's words go (announce, tell or silent), as its job said at the run's making; a run that never kept one: announce,
    as a run whose job had left the file always was."""
    return str(run.get("deliver") or "announce")


def card_of(run: dict[str, Any]) -> bool:
    """Whether a run's told turn keeps its card when it ends with nothing to say, as its job said at the run's making (`card`); a
    run that never kept one, from before the key: it does not."""
    return bool(run.get("card"))


def now_of(run: dict[str, Any]) -> bool:
    """Whether a note's run joins the turn running in its room, as its job said at the run's making (`now`); a run that never
    kept one, from before the key, waits for a turn of its own. An agent job's `now` is its worker's and is read from its job."""
    return run.get("kind") == "note" and bool(run.get("now"))


def post_control(state: Path, payload: dict[str, Any], timeout: float = 120, worker: bool = False, path: str = "control",
                 token_file: str = "") -> dict[str, Any]:
    """One POST to the running daemon's /control (or /status) under the install's secret (a worker's own server: the worker
    secret, reads only; a people room's worker's, the token in `token_file`, its room's reads only); OSError when no daemon runs
    on this state folder. yerkd.json names the secret files by path, never by value."""
    from .config import SECRET_HEADER, read_secret
    st = json.loads((state / "yerkd.json").read_text())
    if not worker:                   # a hidden worker's own list of processes holds no other: the connection says whether one runs
        if not scope.runs(int(st["pid"])):         # from behind a unit's wall too
            raise ProcessLookupError(errno.ESRCH, "no yerkd runs under its number")
    secret = read_secret(Path(token_file or str(st.get("worker_secret_file" if worker else "secret_file") or "/nonexistent")))
    req = urllib.request.Request(f"http://127.0.0.1:{st['port']}/{path}", data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", SECRET_HEADER: secret})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return dict(json.loads(r.read()))


def not_listening(e: Exception) -> bool:
    """post_control reached no daemon, so nothing was sent: no yerkd.json, its pid gone or another user's (one left from
    before the box went down), or nothing on its port yet. A daemon that answered, or took the request and was slow, is not."""
    if isinstance(e, urllib.error.URLError) and not isinstance(e, urllib.error.HTTPError) and isinstance(e.reason, OSError):
        e = e.reason
    return isinstance(e, (FileNotFoundError, ProcessLookupError, PermissionError, ConnectionRefusedError))


def noted(private: Path, state: Path, job: Job, table: str, made: str, gen: str, seen: list[str]) -> None:
    """What the next run of a recurring script goes on from, the light way (jobrun.light), left where all of it was read at one time: every file it
    came from stands as before the first was read (`seen`)."""
    if job.kind == "script" and job.when != "at" and gen and seen == jobrun.marks(str(private), str(state), job.name):
        jobrun.leave(str(state), job.name, [*seen, table, job.room, job.payload, job.deliver, repr(job.cap), job.tz, str(int(job.card)), made, gen])


def handed(ledger: Ledger, name: str, run_id: int, folder: Path, r: dict[str, Any], how: str, at: float,
           handoff: Callable[[dict[str, Any]], dict[str, Any]]) -> int:
    """A script's end, whichever way its run began: in its row, and handed to the daemon for delivery (the ledger says
    "undelivered" when none runs); the runner's exit code."""
    ledger.job_run_set(run_id, ended=at, exit=how, chars=r["chars"])
    output, rc = str(r["output"])[:OUTPUT_MAX + 1], 0 if how == "exited 0" else 1
    try:
        out = handoff({"job": {"action": "result", "name": name, "run": run_id, **{k: r[k] for k in ("exit", "timed_out", "stderr_tail")}, "output": output}})
    except (OSError, ValueError) as e:
        out = {"ok": False, "error": NOT_RUNNING.format(type(e).__name__)}
    if not out.get("ok"):
        why = str(out.get("error", "the daemon refused it"))
        ledger.job_run_set(run_id, result="output" if output.strip() else "nothing", delivery=f"undelivered: {why}")
        print(f"job {name}: {why}", file=sys.stderr)
        rc = 1
    with suppress(OSError, sqlite3.Error):      # ended well and said nothing, by its row read back now: the row stays, and no folder of two
        if (row := ledger.job_run_get(run_id)) and quiet(row):       # empty files; one that will not go now goes at night (retention.run)
            cleared(folder)
    return rc


def over(state: Path, name: str, run_id: int, how: str, at: float) -> int:
    """The end of a run that began the light way (jobrun.light) and is not that way's to end: what its script said read back off its folder."""
    ledger = Ledger(state / "ledger.sqlite")
    folder = Path(str((ledger.job_run_get(run_id) or {}).get("folder") or ""))
    r = {**jobrun.said(folder), "timed_out": how == "timed out", "exit": None if how == "timed out" else int(how.split()[-1])}
    return handed(ledger, name, run_id, folder, r, how, at, lambda payload: post_control(state, payload))


def run(name: str, private: Path, state: Path, units: Systemd | None = None,
        handoff: Callable[[dict[str, Any]], dict[str, Any]] | None = None, now: float | None = None) -> int:
    """The unit's one step. A script job: ledger the run, run the command, hand the result to the
    daemon for delivery (the ledger says "undelivered" when none runs). An agent job or a note: ask the
    daemon to start the worker or to tell the room. A one-shot is then removed from the file and its units go, its own service's
    file as the last thing done: apply left it, since this run is in it."""
    units = units or Systemd()
    handoff = handoff or (lambda payload: post_control(state, payload))
    fired = time.time() if now is None else now
    ledger, seen = Ledger(state / "ledger.sqlite"), jobrun.marks(str(private), str(state), name)
    jobs, errors = load(private / FILE, now=0)              # now=0: a one-shot that just fired is still a job
    if (job := jobs.get(name)) is None:
        lost = unfit(private / FILE, units, (jobs, errors))      # it may well be a job of the file as it was: no word that it is none
        why = lost or errors.get(name, "not in the jobs file")
        run_id = ledger.job_run_add(job=name, kind="", room="", unit=f"{UNIT}{name}", planned=fired, fired=fired, ended=fired,
                                    exit="not run", result=lost or f"no such job: {why}", delivery="none", made="", deliver="", generation="",
                                    cap=0.0, tz="", week_under=0.0, card=0, now=0)
        print(f"job {name}: {why}" + ("" if lost else "; `yerk jobs sync` removes its timer"), file=sys.stderr)
        if lost:                                    # said in the machine room, once (Jobs.no_jobs); with no daemon up the row alone has it
            with suppress(OSError, ValueError):
                handoff({"job": {"action": "no-jobs", "name": name, "run": run_id}})
        return 2
    folder = state / "jobs" / name / time.strftime("%Y%m%d-%H%M%S", time.localtime(fired))
    folder.mkdir(parents=True, exist_ok=True)
    planned = job.planned(fired)
    anew = held(state, name) not in ("", fingerprint(job))    # edited in place since its taking, no sync and no start between: judged
    try:                                                # here as apply judges it, a new taking (unstamped). The taking it is of, then who
        gen = retake(state, name, job) if anew else taken(state, name) or take(state, name, job)    # it is made for IN that taking (stamped of
    except OSError as e:                                # gen): a remove and an add between the two reads leave no other taking's stamp; a name
        gen = ""                                        # with none kept: one now. Read once, between two reads of the file: none of either when
        # the name changed hands
        print(f"job {name}: its taking could not be kept, so this run is of none: {e}", file=sys.stderr)
    made = "" if anew else stamped(state, name, job.room, gen or None)
    table = table_of(private / FILE, name)              # its table as it fires, between the two reads of its job: by it alone
    if load(private / FILE, now=0)[0].get(name) != job:     # is a one-shot taken out of the file below (an edit since: it stays)
        made, gen = "", ""
    run_id = ledger.job_run_add(job=name, kind=job.kind, room=job.room, unit=job.unit, planned=planned, fired=fired, folder=str(folder),
                                made=made, deliver=job.deliver, generation=gen, cap=job.cap, tz=job.tz,   # kept, never read again
                                week_under=float(job.week_under),   # its line: its launch reads it, and the file's job's then (launch_line)
                                card=int(job.card),                 # and whether its told turn keeps its card when it ends silent (tell)
                                now=int(job.now))                   # ... and whether a note joins the turn running in its room (tell)
    log.info("job %s: run %d fired %.1f s after its time", name, run_id, fired - planned)
    rc, kept = 0, True
    if job.kind == "script":
        with suppress(OSError, ValueError, LookupError, AttributeError):
            noted(private, state, job, jobrun.tables(str(private))[name], made, gen, seen)
        r = run_script(job, folder)
        rc = handed(ledger, name, run_id, folder, r, how := "timed out" if r["timed_out"] else f"exited {r['exit']}", time.time(), handoff)
        if job.when == "at" and how != "exited 0" and made == OWNER_AUDIENCE and str(
                (ledger.job_run_get(run_id) or {}).get("delivery")).startswith("undelivered"):
            with suppress(OSError):             # it leaves the file below, and no daemon kept what its room is asked with (Jobs.keep_booked)
                write_private(folder / BOOKED, json.dumps(asdict(job)))
    else:                                       # an agent job, or a note: its text kept in the run's folder, the receipt
        if job.kind == "note":                  # and what a late tell reads (Jobs.reattach)
            (folder / "message").write_text(job.payload)
        deadline = fired + start_limit(job) - RETRY_SPARE        # a one-shot stays in the file while this waits
        while True:
            try:
                out = handoff({"job": {"action": "fire", "name": name, "run": run_id}})
            except (OSError, ValueError) as e:
                if job.kind == "agent" and not_listening(e) and time.time() + RETRY_EVERY < deadline:
                    time.sleep(RETRY_EVERY)
                    continue
                out = {"ok": False, "error": NOT_RUNNING.format(type(e).__name__)}
            break
        if not out.get("ok"):
            why = str(out.get("error", "the daemon refused it"))
            ledger.job_run_set(run_id, ended=time.time(), exit="not run", result="did not start", delivery=f"undelivered: {why}")
            print(f"job {name}: {why}", file=sys.stderr)
            rc, kept = 1, job.kind != "agent" or keep(folder, job)     # not taken: its definition kept first (0600)
    if job.when == "at" and kept and not (gen and taken(state, name) == gen):     # the name is another taking's now, or none's
        log.info("job %s: one-shot fired; its name is not this run's taking now, so the jobs file is left as it is", name)
    elif job.when == "at" and kept:
        try:                                   # this run's own taking alone, and its table as it fired, read again under the file's
            if not (own := remove(private / FILE, name, mine=lambda: taken(state, name) == gen, after=lambda: end(state, name), table=table)) \
                    and table_of(private / FILE, name) not in ("", table) and taken(state, name) == gen:     # lock: out, its taking ended
                print(f"job {name}: one-shot fired, and was edited by hand since; the jobs file keeps it", file=sys.stderr)
                with suppress(OSError, ValueError):     # edited by hand since it fired: it stays, the machine room told once
                    handoff({"job": {"action": "kept", "name": name, "run": run_id}})
                return rc
            p, _ = sync(private / FILE, units, env_for(private, state), own=own)
            log.info("job %s: one-shot fired, %s (%s)", name, "another taking of its name stands in the file" if table_of(private / FILE, name)
                     else "removed from the file", "; ".join(diff_lines(p)))      # what the file holds after the removal, said
            if name in p.removed:
                units.remove(f"{job.unit}.service")      # no reload after it
        except Unfit as e:                      # its run is told and on record as ever; its timer, which never fires again, goes with the next sync
            log.warning("job %s: %s", name, words.JOB_ONCE_UNFIT.format(why=e.why))
        except (OSError, subprocess.SubprocessError, JobError) as e:
            print(f"job {name}: fired, but could not be removed from the file: {e}", file=sys.stderr)
    return rc


def keep(folder: Path, job: Job) -> bool:
    """An agent job's definition in its run's folder, for Jobs.retry and a person, when no daemon took the run: so a one-shot
    can leave the jobs file (past its time it would be refused there) and nothing of it is lost. False: it stays in the file."""
    try:
        write_private(folder / KEPT, json.dumps(asdict(job)))
        return True
    except OSError as e:
        print(f"job {job.name}: its definition could not be kept, so it stays in the file: {e}", file=sys.stderr)
        return False


def brief_for(job: Job, nth: int | None, fired: float) -> str:
    """The brief of a job's worker; `nth`, its run among its own taking's runs in its own room (Ledger.job_run_nth), never the
    ledger's id, which counts every room's runs; None (a run that keeps no taking): no number."""
    return (f"You are the scheduled job {job.name}{f' (run {nth})' if nth else ''}, fired {when_text(fired, job.tz)}, for the room "
            f"{job.room}.\n"
            "- Your last message is what the room hears, told by the room's own session in its voice: write it for "
            f"the room. If there is nothing worth saying, make your last message exactly {NO_REPLY} and nothing else.\n"
            "- Write this run's one-line result (what it found or did) as the first line of REPORT.md in your folder, "
            f"even when your last message is {NO_REPLY}: the card shows it with the job's name.\n\n"
            f"The job:\n\n{job.payload.strip()}\n")


# the schedule tool's three actions: one code path for the tool and for `yerk schedule`
def schedule_add(path: Path, units: Systemd, env: Env, name: str, kind: str, when: str, what: str, room: str, tz: str,
                 deliver: str = "announce", cap: float = 0.0, account: str = "", note_chars: int = NOTE_CHARS,
                 model: str = "", effort: str = "", models: dict[str, str] | None = None, addons: Collection[str] = (),
                 room_conf: dict[str, Any] | None = None, wakes: int = 0, made: str = "", week_under: int | None = None,
                 card: bool = False, now: bool = False, of: str = "", reason: str = "", ends: str = "") -> dict[str, Any]:
    """Write the job to the file, sync, and answer with the next fire time read back from systemd; a job systemd will not schedule is
    taken out of the file again. A note longer than `note_chars`, a `model` off the install's list and an agent job's `addons` its room
    cannot give its worker are refused before anything is written. `made`: who the caller's code says the job is set for (stamp). `of`: take's.
    `reason`: the job's `why`."""
    name, low, effort = name.strip().lower(), model.strip().lower(), effort.strip().lower()
    model = low if low in (models or {}) else model.strip()
    if kind == "note" and len(what) > note_chars:
        return {"ok": False, "error": words.NOTE_LONG.format(most=note_chars, n=len(what))}
    if kind == "agent" and model and models is not None and model not in models and model not in models.values():
        listed = ", ".join(f"{a} ({words.model_name(m)})" for a, m in models.items())
        return {"ok": False, "error": words.NOT_LISTED.format(model=model, models=listed)}
    if kind == "agent" and addons and room_conf is not None and (why := addons_refusal(room_conf, addons)):
        return {"ok": False, "error": why}
    if not tz:
        return {"ok": False, "error": f"give `tz` (an IANA name such as Europe/Paris): room {room!r} has no timezone "
                                      "configured, and nothing is put on UTC by accident"}
    if why := unfit(path, units):               # asked before its own job makes the file one that names a job
        return {"ok": False, "error": str(Unfit(why))}
    gen = ""

    def out_again() -> bool:                    # a failure road: the job it added out of the file and its own taking (and that
        return remove(path, name, mine=lambda: not gen or taken(env.state, name) == gen,    # taking's stamp) ended, under the
                      after=(lambda: end(env.state, name)) if gen else None)               # file's lock: an add between keeps its own

    def taking(job: Job) -> None:               # a new taking, kept before the job is in the file (no read finds it without
        nonlocal gen                            # one), under the file's lock once the name is read absent there (add)
        try:
            gen = take(env.state, name, job, of=of)
        except OSError as e:
            raise Untaken(str(e)) from e
    try:
        fields = fields_for(kind, when, what, room, tz, deliver, cap, account, model, effort, addons, wakes, week_under, card, now, reason, ends)
        try:
            job = add(path, name, fields, taking=taking if env.state.is_dir() else None)
        except Untaken as e:
            return {"ok": False, "error": f"the job's taking could not be kept ({e}); nothing was added"}
        try:
            if made:                            # every caller's code gives one (Jobs.add, yerk schedule); none: unstamped
                stamp(env.state, name, room, made, gen)     # of this taking: the sync keeps it (taken_now), never takes anew
        except OSError as e:                    # no job runs without who it was set for: out of the file again
            out_again()
            return {"ok": False, "error": f"who the job is set for could not be kept ({e}); it was taken out of the file again"}
        p, back = sync(path, units, env, taken_now=(name,) if gen else (), only=name)
    except Unfit as e:                           # the file broke under the add
        out_again()
        return {"ok": False, "error": str(e)}
    except JobError as e:
        if gen:                                 # refused before it was in the file: its own taking ends, read under the file's lock
            with locked(path):
                if _span(path.read_text() if path.is_file() else "", name) is None and taken(env.state, name) == gen:
                    end(env.state, name)
        return {"ok": False, "error": str(e)}
    except (OSError, subprocess.SubprocessError) as e:
        return {"ok": False, "error": f"the sync failed: {e}"}
    r = back.get(name, {})
    if name in p.errors or name in p.failed or not r.get("scheduled"):
        why = p.errors.get(name) or p.failed.get(name) or "systemd shows no timer for it"
        out_again()
        return {"ok": False, "error": f"not scheduled: {why}; the job was taken out of the file again"}
    return {"ok": True, "name": name, "unit": r["unit"], "schedule": job.describe(), "room": room, "tz": job.tz,
            "kind": kind, "deliver": job.deliver, **({"wakes": job.wakes} if job.deliver == "tell" else {}), **({"card": True} if job.card else {}),
            **({"now": True} if job.now else {}), **job.runs_on(), **job.reasons(), "next": r["next"],
            "next_text": f"{when_text(r['next'], job.tz)} ({in_text(r['next'], time.time())})", "diff": diff_lines(p)}


def schedule_keep(path: Path, state: Path, name: str, now: float | None = None) -> dict[str, Any]:
    """The owner said to keep repeating job `name`: no look goes over it for KEPT_DAYS (joblook), written down for its taking now."""
    table, errors = load(path, now=0)
    if (job := table.get(name := name.strip().lower())) is None or job.when == "at":
        return {"ok": False, "error": words.LOOK_ONCE.format(name=name) if job else errors.get("(file)") or no_job(name, table)}
    if not taken(state, name):                          # put in the file by hand, and no sync, run or start since
        take(state, name, job)
    look_set(state, name, kept=(now := time.time() if now is None else now))
    until = datetime.fromtimestamp(now + KEPT_DAYS * DAY, job.zone)
    return {"ok": True, "name": name, "line": words.LOOK_KEPT.format(name=name, until=f"{until:%b} {until.day}")}


def schedule_remove(path: Path, units: Systemd, env: Env, name: str) -> dict[str, Any]:
    if why := unfit(path, units):                       # and the file is left as it is too: its lines cannot be told apart
        return {"ok": False, "error": str(Unfit(why))}
    try:                                                # its job out of the file: its taking ends at once, under the same lock
        had = remove(path, name, after=(lambda: end(env.state, name)) if env.state.is_dir() else None)
        p, _ = sync(path, units, env, own=had, only=name)
    except Unfit as e:                                   # the file broke under the removal, or by it
        return {"ok": False, "error": words.JOB_OUT_UNFIT.format(name=name, why=e.why) if had else str(e)}
    except (OSError, subprocess.SubprocessError) as e:
        return {"ok": False, "error": f"the sync failed: {e}"}
    if not had and name not in p.removed:
        return {"ok": False, "error": no_job(name, p.jobs)}
    return {"ok": True, "name": name, "removed": True, "diff": diff_lines(p)}


WELL = ("nothing", "output", "note", "done", "no_reply")     # the results of a run that ended as it should, a script's, a note's, an agent job's


def failure(r: dict[str, Any]) -> bool:
    """A run J2 counts as failed: a script's error exit or time out, an agent job's end that is not done, did not start or
    stopped (a person's stop is neither a failure nor a good run)."""
    if r["kind"] == "script":
        return r["result"] == "timed out" or str(r["result"]).startswith("exit ")
    return r["kind"] == "agent" and r["result"] not in ("done", "no_reply", "did not start", "stopped", None)


def refused(r: dict[str, Any]) -> bool:
    """An agent job's run whose worker its room's start refused (Jobs._fire), its reason in its note, which the runner reads back over the alert's word
    (run). No hold, whose delivery is its own words, nor a run no daemon took. `failure` counts it as neither a failure nor a good run."""
    return (r["exit"], r["result"]) == ("not run", "did not start") and r["delivery"] in ("alert", f"undelivered: {r['note']}") and not str(
        r["note"]).startswith(NOT_RETRIED)


def paged(read: Callable[..., list[dict[str, Any]]], **at: Any) -> Iterator[dict[str, Any]]:
    """One job's runs newest first, a page at a time, the next read only once this one is all taken: `read(**at, limit=FEW)`,
    then with `before=` the oldest id read (Ledger.job_runs and the doctor's reader take the same), each page longer up to PAGE: most
    who ask look no further than the last run, and each row read is a page of the disk. No cap: as far as it goes."""
    n = FEW
    while rows := read(**at, limit=n):
        yield from rows
        if len(rows) < n:
            return
        at["before"], n = int(rows[-1]["id"]), min(8 * n, PAGE)


def ended(runs: Iterable[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    """The runs that ended, a stop skipped: a person's stop is neither a failure nor a good run (J1)."""
    return (r for r in runs if r["ended"] and r["result"] != "stopped")


def failing(runs: Iterable[dict[str, Any]]) -> tuple[int, float, float] | None:
    """A job that is failing: of its runs newest first (`ended`), how many from the newest failed in a row by `failure`, any
    failing result, with the end of the oldest of them and of the newest; None when the newest is no failure (a did not
    start ends the count as a good run does) or there is none. Lazy `runs` are read only as far as the failures go."""
    n, since, last = 0, 0.0, 0.0
    for r in ended(runs):
        if not failure(r):
            break
        n, since, last = n + 1, float(r["ended"]), last or float(r["ended"])
    return (n, since, last) if n else None


def failing_jobs(table: dict[str, Job], read: Callable[..., list[dict[str, Any]]]) -> dict[str, tuple[int, float, float]]:
    """Each recurring job of the jobs file that is failing, by name (the doctor's finding, the morning diff's row); a one-shot
    never: its one run's alert says it."""
    return {n: f for n, j in table.items() if j.when != "at" and (f := failing(paged(read, job=n)))}


def why(r: dict[str, Any]) -> str:
    """A failed run's reason in its alert's words, never an exit code: what job_line says after "failed: ", or a time out."""
    code = str(r["result"]).removeprefix("exit ")
    killed = code.lstrip("-").isdigit() and not 0 <= int(code) <= 128      # as Jobs.result says a script's exit
    return "it timed out" if r["result"] == "timed out" else words.job_line(
        "", "failed" if r["kind"] == "script" else str(r["result"]), 0.0, "signal" if killed else "").partition("failed: ")[2]


def no_job(name: str, jobs: Collection[str]) -> str:
    return f"no job {name!r} in the jobs file; jobs: {', '.join(jobs) or 'none'}"


def next_fire(job: Job, units: Systemd) -> str:
    """The job's next fire as systemd has it, in its zone; a timer list that cannot be read is said so."""
    try:
        r = readback({job.name: job}, units).get(job.name) or {}
    except (OSError, subprocess.SubprocessError, ValueError):
        return "not read (the timer list could not be read)"
    return f"{when_text(r['next'], job.tz)} ({in_text(r['next'], time.time())})" if r.get("next") else "none"


def idle(job: Job, units: Systemd, ledger: Ledger) -> dict[str, Any]:
    """A stop with nothing of the job running (J1): when it last ran and its next fire, read back."""
    last = ledger.job_runs(job=job.name, limit=1)
    return {"ok": False, "error": words.JOB_IDLE.format(name=job.name, next=next_fire(job, units),
                                                        last=when_text(float(last[0]["fired"]), job.tz) if last else "never")}


def stop_script(path: Path, units: Systemd, env: Env, ledger: Ledger, job: Job, who: str) -> dict[str, Any]:
    """A script job's run in progress stopped (J1): its service stopped and read back as down, then every unended run row of
    the job closed as stopped, never as a failure; a row the runner ended first is left as it is. A one-shot then leaves the
    file and its units go, as at the end of any run; a recurring job's timer is never touched."""
    if not units.running(service := f"{job.unit}.service"):
        return idle(job, units, ledger)
    found = ledger.job_runs(job=job.name, unended=True, limit=10**6)      # the run going now, as the stop found it
    table, stays = table_of(path, job.name), ""
    if (why := units.stop(service)) or units.running(service):
        return {"ok": False, "error": f"{job.name} was not stopped: {why or service + ' still runs'}"}
    now, closed = time.time(), ledger.job_runs(job=job.name, unended=True, limit=10**6)
    for r in closed:
        ledger.job_run_set(int(r["id"]), ended=now, exit="stopped", result="stopped", delivery="none", note=f"stopped from {who}")
    if job.when == "at":
        own = remove(path, job.name, table=table if unfit(path, units) else None)     # of a file that does not read, its very lines alone
        if own and env.state.is_dir():                             # out of the file: its taking ends with it
            end(env.state, job.name)
        try:
            sync(path, units, env, own=own, only=job.name)
        except Unfit as e:
            stays = e.why
    run = (closed or found or [{"id": 0, "fired": now}])[0]      # none on file yet: stopped as the runner started
    return {"ok": True, "name": job.name, "run": int(run["id"]), "closed": [int(r["id"]) for r in closed], "line": words.JOB_STOP.format(
        name=job.name, what=f"script run {run['id']}" if run["id"] else "script, its run not on record yet", ran=words.span(now - float(run["fired"])),
        next=words.JOB_ONCE_STAYS.format(why=stays) if stays else "none: a one-shot, out of the jobs file, its units gone" if job.when == "at"
        else next_fire(job, units))}


def stop_now(private: Path, state: Path, units: Systemd, name: str) -> dict[str, Any]:
    """`yerk jobs stop NAME`: the daemon's stop when one answers; with none, a script's run is stopped and closed here (the
    machine room's line said as not posted) and an agent job's worker, the daemon's, is left: nothing is stopped."""
    try:
        return post_control(state, {"job": {"action": "stop", "name": name}}, timeout=STOP_WAIT + 60)
    except (OSError, ValueError) as e:
        if not not_listening(e):
            return {"ok": False, "error": f"the daemon did not answer: {e}"}
    jobs = load(private / FILE, now=0)[0]
    if (job := jobs.get(name := name.strip().lower())) is None:
        return {"ok": False, "error": unfit(private / FILE, units) or no_job(name, jobs)}
    if job.kind == "agent":
        return {"ok": False, "error": words.JOB_STOP_DOWN.format(name=name)}
    ledger = Ledger(state / "ledger.sqlite")
    out = stop_script(private / FILE, units, env_for(private, state), ledger, job, "the command line") if job.kind == "script" \
        else idle(job, units, ledger)
    return {**out, "line": f"{out['line']}; {words.JOB_STOP_UNTOLD}"} if out["ok"] else out


def schedule_list(path: Path, units: Systemd, only: set[str] | None = None) -> dict[str, Any]:
    """Every job with its next fire time read back; `only`: those jobs alone and no error lines, so a room
    that is not the owner's sees its own notes and never another job's name, room or error."""
    jobs, errors = load(path)
    try:
        kept = running_one_shots(path, units, errors)          # in the file and running, as the sync reads them
        jobs, errors = {**jobs, **kept}, {n: w for n, w in errors.items() if n not in kept}
        back = readback(jobs, units, private=path.parent)
        errors = {**({"(file)": lost} if (lost := unfit(path, units, (jobs, errors))) else {}), **errors}
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return {"ok": False, "error": f"the timer list could not be read: {e}"}
    if only is not None:
        back, errors = {n: r for n, r in back.items() if n in only}, {}
    now = time.time()
    rows = [{"name": n, **r, "next_text": when_text(r["next"], r["tz"]) + (f" ({in_text(r['next'], now)})"
                                                                             if r["next"] else ""),
             **({"schedule": jobs[n].describe(), "room": jobs[n].room, "kind": jobs[n].kind, "deliver": jobs[n].deliver,
                 **({"wakes": jobs[n].wakes} if jobs[n].deliver == "tell" else {}), **({"card": True} if jobs[n].card else {}),
                 **({"now": True} if jobs[n].now else {}), **jobs[n].runs_on(), **jobs[n].reasons()} if n in jobs else {})}
            for n, r in back.items()]
    lines = read_lines(back, jobs, now, kept) + [f"! {n}: cannot be scheduled: {w}" for n, w in sorted(errors.items())]
    return {"ok": True, "jobs": rows, "errors": errors, "lines": lines}


class Jobs:
    """The daemon's side: the schedule tool, the runner's hand-offs (fire, result), delivery by the
    cron-wrap rule, and the completion hook for job workers."""

    def __init__(self, private: Path, state: Path, ledger: Ledger, conf: dict[str, Any], rooms: dict[str, Any],
                 channels: dict[str, Any], room_confs: dict[str, dict[str, Any]], daemon_conf: dict[str, Any],
                 workers: Workers, units: Systemd | None = None, people: Callable[[str], bool] | None = None):
        self.private, self.state, self.ledger, self.conf = private, state, ledger, conf
        self.rooms, self.channels, self.room_confs, self.daemon_conf = rooms, channels, room_confs, daemon_conf
        self.workers, self.units = workers, units or Systemd()
        self.people = people or (lambda room: False)    # the daemon's own test (Yerkd.people); none given, no room passes it
        self.path = private / FILE
        self.ops_room = str(conf.get("ops_room", ""))
        self.started = time.time()                      # a note fired before this is the last process's (reattach)
        self.told: set[int] = set()                     # runs this process asked a told turn for: in hand (reattach)
        self.firing: set[int] = set()                   # agent runs whose worker is being started right now: in hand (reconcile)
        self.walked = False                             # the start's walk is over (reattach): until then a note nobody told is its to tell
        self.stopping: set[str] = set()                 # script jobs a person's stop is under way for: their rows are its to close (reconcile)
        self.read: tuple[str, dict[str, Job]] = "", {}   # the jobs file as it stood when its script jobs were read, and those (scripts)
        self.releases: dict[str, asyncio.TimerHandle] = {}   # a watch whose findings the bound holds: its release
        self.added: dict[str, list[float]] = {}         # a room that is not the owner's: when it added its recent notes
        self.added_for: dict[str, str] = {}             # ...made for whom: the window counts no other audience's adds
        with suppress(sqlite3.OperationalError):        # another writer had the ledger too long: the next start makes them
            ledger.index_runs()
        self.lost = next((int(r["id"]) for r in ledger.job_runs(delivery=NO_JOBS, limit=1)), 0)     # the run whose line says that no job runs (no_jobs)
        workers.hooks.append(self.worker_done)
        workers.launches.append(self.launch_line)       # a job's line read again at its worker's launch, every road to it
        self.stamp_all()
        self.stamp_runs()

    def env(self) -> Env:
        return env_for(self.private, self.state)

    def jobs(self) -> dict[str, Job]:
        return load(self.path, now=0)[0]

    def scripts(self) -> dict[str, Job]:
        """The jobs file's script jobs, read again only once the file changed (jobrun.mark): a parse is 6 ms of the event loop, and every script's
        end asks. No note or agent job is ever kept so: its words may be a person's, who can have them erased."""
        if not (at := jobrun.mark(self.path)) or at != self.read[0]:
            self.read = (at if jobrun.settled(at) else ""), {n: j for n, j in self.jobs().items() if j.kind == "script"}
        return self.read[1]

    def stamp_all(self) -> None:
        """At a start: each job of the file with no taking or no stamp is given one, stamped with who its room answers now; a taking that holds another
        job's content ends and a new one begins; the taking of a name the file does not hold ends. Each recurring script's note is left as its own run
        leaves it (noted): a deploy changes the code every note stands on, and the minute after it would be a whole run of each at once."""
        at, tables = jobrun.mark(self.path), dict[str, str]()
        jobs, errors = load(self.path, now=0)
        lost = unfit(self.path, self.units, (jobs, errors))     # a file that lost its jobs: each keeps who it was set for
        with suppress(OSError, ValueError, LookupError, AttributeError):
            tables = jobrun.tables(str(self.private))
        for name, job in jobs.items():
            try:
                if not (taking := taken(self.state, name)):    # a job in the file with no taking kept (before generations): one
                    take(self.state, name, job)
                elif not (holds := held(self.state, name)) and not any(        # from before fingerprints: its job's, once, but
                        stamped(self.state, name, r) or stamped(self.state, name, r, "") for r in self.room_confs if r != job.room):
                    take(self.state, name, job, taking)          # never across rooms (its stamp is another room's: a new one)
                elif not holds or holds != fingerprint(job):       # set again with other content while none was kept
                    retake(self.state, name, job)
            except OSError as e:
                log.warning("job %s: its taking could not be kept: %s", name, e)
            try:
                if (had := stamped(self.state, name, job.room, "")) and (gen := taken(self.state, name)):   # from before: its taking
                    stamp(self.state, name, job.room, had, gen)
                elif job.room in self.room_confs and not stamped(self.state, name, job.room):
                    stamp(self.state, name, job.room, self.workers.answering(job.room), taken(self.state, name))
            except OSError as e:
                log.warning("job %s: who its room answers could not be kept: %s", name, e)
            if name in tables and (seen := jobrun.marks(str(self.private), str(self.state), name))[0] == at:
                noted(self.private, self.state, job, tables[name], stamped(self.state, name, job.room), taken(self.state, name), seen)
        with suppress(OSError):
            for d in (self.state / "jobs").iterdir():
                if d.name not in {*jobs, *errors} and not lost and d.is_dir():
                    end(self.state, d.name)     # its name left the file: no taking or stamp outlives it

    def stamp_runs(self) -> None:
        """At a start, after stamp_all: each run from before runs kept what they were made with, still in flight (no end, or not
        yet delivered or told), is given once its name's stamp and its job's delivery when the jobs file still holds that name
        as a job of its kind for its room; else none (held in any room with people) and announce. Never from the name again."""
        jobs = self.jobs()
        for r in self.ledger.job_runs_unmade(HELD, BATCHED):
            if (job := jobs.get(name := str(r["job"]))) is not None and (job.kind, job.room) != (r["kind"], r["room"]):
                job = None
            self.ledger.job_run_made(int(r["id"]), stamped(self.state, name, job.room) if job else "", job.deliver if job else "announce")
        for r in self.ledger.job_runs_unmade(HELD, BATCHED, col="generation"):    # the taking, cap and clock: once, the same way
            if (job := jobs.get(name := str(r["job"]))) is not None and (job.kind, job.room) != (r["kind"], r["room"]):
                job = None
            self.ledger.job_run_taken(int(r["id"]), taken(self.state, name) if job else "", job.cap if job else 0.0, job.tz if job else "")

    def job_of(self, run: dict[str, Any]) -> Job | None:
        """The jobs file's job by the run's name while it is still a job of the run's kind for the run's room: its schedule, cap, wakes
        and clock. Where and how the run's words go is read from the run alone. None when the name left the file or is another kind's or
        room's now, or when its taking holds other content: no run is handed new content under an earlier taking."""
        name, table = str(run["job"]), self.scripts() if run["kind"] == "script" else self.jobs()    # the file first, then its taking: a new taking
        job = table.get(name)                                                                       # is kept before
        if job is None or (job.kind, job.room) != (run["kind"], run["room"]) or held(self.state, name) not in ("", fingerprint(job)):
            return None                                 # its job is in the file; its taking holds other content: edited in place
        return job if (gen := generation_of(run)) is None or gen and taken(self.state, name) == gen else None

    def made_now(self, caller: str, req: dict[str, Any]) -> str:
        """Who a job added now is set for, by the code, never by the request: a room's own tool for itself, the session that
        calls it (Workers.calling, read once at the call); a job for another room, or with no room calling, who it answers now."""
        room = self.room_of(caller, req)
        return self.workers.calling(room) if caller and room == caller else self.workers.answering(room)

    def booked_for(self, caller: str) -> str:
        """The job a job booked by room `caller` now is counted with (take's `of`): the one whose failed run this very turn of it was asked to see to, or
        the one that counts with; of several, the one asked for most this day. "" in any other turn, and for the command line."""
        asks = [self.ledger.job_run_get(int(m.id.removeprefix(f"{REPAIR}-"))) for m in tuple(getattr(self.rooms.get(caller), "inflight", ())) if mends(m)]
        return max((counts_with(r) for r in asks if r), key=lambda of: self.ledger.job_asked(of, of, REPAIR, time.time() - DAY), default="")

    def room_of(self, caller: str, req: dict[str, Any]) -> str:
        return str(req.get("room") or caller) or (next(iter(self.room_confs)) if len(self.room_confs) == 1 else "")

    # the schedule tool and yerk schedule
    async def handle(self, caller: str, req: dict[str, Any]) -> dict[str, Any]:
        if self.lost and not caller:                  # a run of a job, most often: the file reads again
            await self.jobs_again()
        if (action := str(req.get("action", ""))) == "add":
            return await asyncio.to_thread(self.add, caller, req, self.made_now(caller, req), self.booked_for(caller))
        if action == "remove":
            return await asyncio.to_thread(self.remove, str(req.get("name", "")))
        if action == "keep":
            return await asyncio.to_thread(schedule_keep, self.path, self.state, str(req.get("name", "")))
        if action == "list":
            return await asyncio.to_thread(schedule_list, self.path, self.units)
        if action == "sync":
            return await asyncio.to_thread(self.sync_now)
        if action == "fire":
            return await self.fire(str(req.get("name", "")), int(req.get("run") or 0))
        if action == "result":
            return await self.result(req)
        if action == "stop":
            return await self.stop(str(req.get("name", "")), f"room {caller}" if caller else "the command line")
        if action == "kept" and not caller and (rid := int(req.get("run") or 0)):     # jobs.run's: a one-shot edited since it fired
            return {"ok": True, "sent": await self.alert(None, words.JOB_ONCE_KEPT_LINE.format(name=str(req.get("name", ""))), rid, owners=True)}
        if action == "no-jobs" and not caller:
            return {"ok": True, "sent": await self.no_jobs(int(req.get("run") or 0))}
        return {"ok": False, "error": f"no action {action!r}; actions: add, remove, keep, list, sync, stop"}

    async def no_jobs(self, run_id: int) -> list[str]:
        """Run `run_id` found no job, since the jobs file lost them (unfit): the machine room is told at the first such run of a streak, with what is wrong,
        and that run's row holds the streak open (NO_JOBS), over a restart too, until the file is put right (jobs_again)."""
        if self.lost or not (why := unfit(self.path, self.units)):
            return []
        self.lost = run_id                            # ahead of the post: another that fired in the same second is one of its streak
        if not (ids := await self.alert(None, words.JOBS_LOST.format(why=why), run_id)):
            self.lost = 0                             # nobody heard: the next one says it
            return []
        self.ledger.job_run_set(run_id, delivery=NO_JOBS)
        return ids

    async def jobs_again(self) -> None:
        """The jobs file reads again after `no_jobs`: said once in the machine room, by the next run any job hands over or the minute's look (reconcile),
        whichever is first, since a run with nothing to say asks no daemon."""
        if (run_id := self.lost) and not unfit(self.path, self.units):
            self.lost = 0
            if await self.alert(None, words.JOBS_AGAIN, 0):
                self.ledger.job_run_set(run_id, delivery="alert")
            else:
                self.lost = run_id

    async def notes(self, room: str, req: dict[str, Any]) -> dict[str, Any]:
        """The schedule tool in a room that is not the owner's: it adds, lists and removes its own notes, since a note runs nothing as the owner;
        any other kind, and a job for another room, get the line that says what the room can do instead. Its own notes are those set for who its
        calling session and the room answer now (shown); it keeps [jobs] room_notes at most and adds room_note_burst per room_note_minutes."""
        action, name = str(req.get("action", "")), str(req.get("name", "")).strip().lower()
        if lost := unfit(self.path, self.units):      # which notes are the room's cannot be told: not that it has none
            return {"ok": False, "error": str(Unfit(lost))}
        session = self.workers.calling(room)          # read once at the call: the list, the remove, the cap, the window
        kind, mine = str(req.get("kind") or "note"), self.shown(room, session)
        last = self.added.get(room, []) if self.added_for.get(room, session) == session else []
        if action == "list":
            return await asyncio.to_thread(schedule_list, self.path, self.units, mine)
        if action == "remove" and name not in mine:
            return {"ok": False, "error": f"no note {name!r} in this room; its notes: {', '.join(sorted(mine)) or 'none'}"}
        if (add := action == "add" and kind == "note" and str(req.get("room") or room) == room):
            most, every = int(self.conf.get("room_notes", ROOM_NOTES)), float(self.conf.get("room_note_minutes", ROOM_NOTE_MINUTES))
            if name not in mine and name in self.jobs():    # another's job by that name: said taken, never as a job
                return {"ok": False, "line": words.NOTE_NAME_TAKEN}  # told the name is taken, never whose it is: no answer here names another job
            if len(mine) >= most:
                return {"ok": False, "line": words.NOTES_FULL.format(most=most)}
            burst, now = max(1, int(self.conf.get("room_note_burst", ROOM_NOTE_BURST))), time.time()
            if len(recent := [t for t in last if t > now - every * 60]) >= burst:      # the next fits as the oldest leaves
                what = "one note" if burst == 1 else f"{burst} notes"
                wait = recent[len(recent) - burst] + every * 60 - now
                return {"ok": False, "line": words.NOTES_WAIT.format(what=what, every=f"{every:g}", wait=words.span(wait))}
            self.added[room], self.added_for[room] = recent + [now], session    # taken while the add runs, so two at once cannot both take the last place
        if action == "remove" or add:
            out = await self.handle(room, {**req, "name": name, "kind": kind})
            if add and not out.get("ok"):
                self.added[room] = [t for t in self.added[room] if t != now]   # a refused add gives back its own place only
            return {k: v for k, v in out.items() if k != "diff"}
        log.warning("jobs: room %s is not an owner room; its %s call was refused (its own notes only)", room, action)
        return {"ok": False, "line": words.JOBS_OWNER_ONLY}

    def shown(self, room: str, session: str) -> set[str]:
        """The notes `room`'s tool lists, names, counts and removes: each one's stamp answering BOTH the session that calls it (`session`) AND
        who the room answers now, the stricter. One with no stamp counts as the owner's (engine.answers), so no room that answers others is
        shown one, nor one whose taking holds other content than the note. The rest stay in the jobs file, the owner's to see."""
        now = self.workers.answering(room)
        return {n for n, j in self.jobs().items() if (j.kind, j.room) == ("note", room) and held(self.state, n) in ("", fingerprint(j))
                and answers(had := stamped(self.state, n, room), session) and answers(had, now)}

    def add(self, caller: str, req: dict[str, Any], made: str = "", of: str = "") -> dict[str, Any]:
        room = self.room_of(caller, req)
        if room not in self.room_confs:
            return {"ok": False, "error": f"no room {room!r}; rooms: {', '.join(self.room_confs)}"}
        tz = str(req.get("tz") or "") or default_tz(self.room_confs, room, self.daemon_conf)
        out = schedule_add(self.path, self.units, self.env(), str(req.get("name", "")), str(req.get("kind") or "agent"),
                           str(req.get("when", "")), str(req.get("what", "")), room, tz,
                           str(req.get("deliver") or "announce"), float(req.get("cap_minutes") or 0),
                           str(req.get("account") or ""), int(self.conf.get("note_chars", NOTE_CHARS)),
                           str(req.get("model") or ""), str(req.get("effort") or ""), self.workers.models,
                           [str(a) for a in req.get("addons") or []], self.room_confs[room], int(req.get("wakes") or 0), made,
                           now=req.get("now") is True, of=of, reason=str(req.get("why") or ""), ends=str(req.get("ends") or ""))
        if out["ok"]:
            log.info("job %s: added from %s (%s), next %s", out["name"], caller or "the command line", out["schedule"], out["next_text"])
        return out

    def remove(self, name: str) -> dict[str, Any]:
        out = schedule_remove(self.path, self.units, self.env(), name)
        if out["ok"]:
            log.info("job %s: removed", name)
        return out

    async def stop(self, name: str, who: str) -> dict[str, Any]:
        """A job's run in progress stopped (J1): a script's by stop_script, the machine room then told the stopped worker's
        line, never the failure alert; an agent job's running worker by Workers.stop, its end ("stopped") saying itself."""
        if (job := self.jobs().get(name := name.strip().lower())) is None:
            return {"ok": False, "error": unfit(self.path, self.units) or no_job(name, self.jobs())}
        if job.kind == "script":
            self.stopping.add(name)
            try:
                out = await asyncio.to_thread(stop_script, self.path, self.units, self.env(), self.ledger, job, who)
            finally:
                self.stopping.discard(name)
            if out.get("closed"):
                await self.alert(job, words.job_line(name, "stopped"), out["closed"][0])     # a run the runner ended says itself
            return out
        rows = [r for r in self.ledger.workers(running=True) if r.get("job") == name] if job.kind == "agent" else []
        if not rows:
            return await asyncio.to_thread(idle, job, self.units, self.ledger)
        for row in rows:                         # an older run's still going counts; the newest is the one named
            if not (out := await self.workers.stop(str(row["id"])))["ok"]:
                return out
            log.info("job %s: worker %s stopped from %s", name, row["id"], who)
        return {"ok": True, "name": name, "run": int((self.ledger.job_run_for_worker(str(row["id"])) or {}).get("id") or 0),
                "worker": row["id"], "line": words.JOB_STOP.format(
            name=name, what=f"worker {row['id']}", ran=words.span(time.time() - float(row["started"])),
            next=await asyncio.to_thread(next_fire, job, self.units))}

    def sync_now(self) -> dict[str, Any]:
        try:
            p, back = sync(self.path, self.units, self.env())
        except (OSError, subprocess.SubprocessError, Unfit) as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "diff": diff_lines(p), "lines": read_lines(back, p.jobs)}

    # the runner's hand-offs
    async def fire(self, name: str, run_id: int, job: Job | None = None) -> dict[str, Any]:
        """A run the runner made, fired (_fire), and in hand until that is done: the minute's look never takes it for one nobody heard of."""
        self.firing.add(run_id)
        try:
            return await self._fire(name, run_id, job)
        finally:
            self.firing.discard(run_id)

    async def _fire(self, name: str, run_id: int, job: Job | None) -> dict[str, Any]:
        """A run the runner made, fired: a note's told from the run's own record (tell); an agent job's worker started in the run's room only while the
        room answers the stamp the run was made with (made_of), its definition the job's while the name still holds one of the run's kind for that room
        (job_of). In a room with people the worker is that room's own people worker. A job marked `now` hands its worker's start that word."""
        if (run := self.ledger.job_run_get(run_id)) is None:
            return {"ok": False, "error": f"no run {run_id}"}
        if run["kind"] == "note":
            return self.tell(run)
        name, room = str(run["job"]), str(run["room"])
        if (job := job or self.job_of(run)) is None:
            if not (gen := generation_of(run)) or (now := taken(self.state, name)) == gen or not now and name not in self.jobs():
                return {"ok": False, "error": f"no job {name!r}"}         # its taking left the file (or none), not set again
            self.ledger.job_run_set(run_id, ended=time.time(), exit="not run", result="did not start", delivery=words.JOB_SET_AGAIN)
            await self.alert(None, words.JOB_SET_AGAIN_LINE.format(name=name, room=room), run_id, owners=True)
            log.info("job %s: run %d held, its name was taken again since it was made", name, run_id)
            return {"ok": True, "run": run_id, "held": True}
        if job.kind != "agent":
            return {"ok": False, "error": f"job {name} is a {job.kind} job; only agent jobs and notes are fired this way"}
        if not answers(had := made_of(run), self.workers.answering(room)):   # made for others: no worker
            self.ledger.job_run_set(run_id, ended=time.time(), exit="not run", result="did not start",
                                    delivery=words.JOB_HELD if had else words.JOB_HELD_UNKNOWN)
            await self.alert(job, words.JOB_HELD_LINE.format(name=name, room=room), run_id, owners=True)
            log.info("job %s: run %d held, its room answers others than it was set for", name, run_id)
            return {"ok": True, "run": run_id, "held": True}
        walled = not (room in self.room_confs and str(self.room_confs[room].get("privacy", "owner")) == "owner")   # Yerkd.owner's rule
        own = walled and self.people(room)                     # a room with people and walls of its own: its own people worker
        busy = (next((r["id"] for r in self.ledger.workers(running=True) if r["room"] == room), "")    # one starting too
                or self.workers.starting.get(room, "")) if own else ""
        if walled and (not own or busy):                       # no walls of its own, or a worker of its room running: none
            held, line = (words.JOB_ROOM_BUSY, words.JOB_ROOM_BUSY_LINE) if busy else (words.JOB_NO_WALLS, words.JOB_NO_WALLS_LINE)
            self.ledger.job_run_set(run_id, ended=time.time(), exit="not run", result="did not start", delivery=held)
            await self.alert(job, line.format(name=name, room=room, id=busy), run_id, owners=True)
            log.info("job %s: run %d %s", name, run_id, held)
            return {"ok": True, "run": run_id, "held": True}
        model, account = self.workers.models.get(job.model.lower(), job.model), job.account     # an alias, by the list
        if job.week_under:                                       # a line on its account's week: an account under it, or none
            if (fit := await self.under_line(job, run_id, room, model, walled)) is None:
                return {"ok": True, "run": run_id, "held": True}     # past its line, or no reading: told once a streak
            account = fit
        self.keep_booked(run, job)                               # a one-shot has left the jobs file by the time its worker ends (booked)
        out = await self.workers.start(room, brief_for(job, self.ledger.job_run_nth(run_id), float(run["fired"])), account=account,
                                       cap_minutes=job.cap, job=name, effort=job.effort, addons=list(job.addons), model=model,
                                       people=walled,            # its room's own walls, model, cap and worker_addons
                                       stay=bool(job.week_under),   # its line read its account's week: never moved off it
                                       now=job.now,              # a run with a deadline: it waits for no hold and in no line
                                       made=lambda wid: self.ledger.job_run_set(run_id, worker=wid))   # before any launch reads it
        if out.get("held"):                                      # its line read again at its own launch held it (launch_line)
            return {"ok": True, "run": run_id, "held": True}
        if out.get("stopped"):                                   # before its unit started: its worker's end said so, and wrote the row (worker_done)
            return {"ok": True, "run": run_id, "stopped": True}
        if not out.get("ok"):
            why = str(out.get("error", "") or out.get("line", ""))   # a people start's refusal of an add-on is a line (picked)
            await self.refusal(job, run, why)
            return {**out, "error": why} if walled else out   # the runner's row reads why
        self.ledger.job_run_set(run_id, worker=out["id"])
        if out.get("waiting") and job.when == "at" and run["folder"]:
            keep(Path(str(run["folder"])), job)                   # the runner takes it out of the jobs file now, and its worker may not start yet
        return {"ok": True, "worker": out["id"], "run": run_id}

    async def refusal(self, job: Job | None, run: dict[str, Any], why: str) -> None:
        """An agent job's run whose worker was refused, at once (_fire) or behind its wait in line (worker_done): its row, the machine room's line, and its
        room asked to see to it (broke)."""
        name, room, run_id = str(run["job"]), str(run["room"]), int(run["id"])
        walled = not (room in self.room_confs and str(self.room_confs[room].get("privacy", "owner")) == "owner")     # Yerkd.owner's rule
        self.ledger.job_run_set(run_id, ended=time.time(), exit="not run", result="did not start", delivery="alert", note=why)
        await self.alert(job, words.JOB_WALLED_REFUSED_LINE.format(name=name, room=room, why=why) if walled else
                         words.job_line(name, "did not start"), run_id, owners=walled)
        self.ask(self.broke(run_id))

    async def under_line(self, job: Job, run_id: int, room: str, model: str, people: bool) -> str | None:
        """The account a run of a job with a line (week_under) starts on: the job's own, else the first in the start's own order
        (Workers.accounts_for) whose week reads under the line; the job's own where no such account is known (the start refuses it
        in its own words). None where none does: the run is held, its next fire tries again, a one-shot is spent."""
        now, named = time.time(), [a for a in self.workers.accounts if a.name == job.account]
        if not (order := named if job.account else self.workers.accounts_for(room, model, people)):
            return job.account
        weeks = [(a, self.week(a, now)) for a in order]
        if (fit := next((a for a, w in weeks if w is not None and float(w["pct"]) < job.week_under), None)) is not None:
            return fit.name
        await self.hold(job, run_id, *weeks[0], now, job.week_under)
        return None

    async def launch_line(self, row: dict[str, Any]) -> str:
        """Workers' launch hook, on every road to a worker's unit: a job's worker starts only while the account on its row reads under every line
        (week_under) that applies, read again now: its run's own, and that of the jobs file's job of its name, kind and room. "": it starts. Else its
        run is held as at the fire (hold), whose words come back: no unit. So is one with no line of its own while the jobs file does not parse."""
        # all of it from what a restart keeps, never from memory nor from the worker's own folder
        if not row.get("job") or (run := self.ledger.job_run_for_worker(str(row["id"]))) is None:
            return ""
        found, errors = load(self.path, now=0)
        if (job := found.get(str(run["job"]))) is not None and (job.kind, job.room) != (run["kind"], run["room"]):
            job = None                                           # its name is another kind's or room's job now: none of its own
        unread = "(file)" in errors and not float(run.get("week_under") or 0)    # no line of its own, and the file's unknown
        if not unread and not (lines := [x for x in (float(run.get("week_under") or 0), float(job.week_under if job else 0)) if x > 0]):
            return ""
        if (acct := next((a for a in self.workers.accounts if a.name == row["account"]), None)) is None:
            return ""                                            # no such account: the launch refuses it in its own words
        if unread:
            return await self.hold(None, int(run["id"]), acct, None, time.time(), 0.0, unread=True)
        if (week := self.week(acct, now := time.time())) is not None and float(week["pct"]) < min(lines):
            return ""
        return await self.hold(job, int(run["id"]), acct, week, now, min(lines))

    async def hold(self, job: Job | None, run_id: int, acct: Account, week: dict[str, Any] | None, now: float, line: float,
                   unread: bool = False) -> str:
        """A run its line holds, at the fire (under_line) or at its worker's launch (launch_line): its row ends "not run", the hold's words its
        delivery, returned; one line to the machine room once a streak. `line`: the one that held it; `job`: the jobs file's job of its name, kind and
        room now, whose next fire is its next try, None for none: then it is said that it is not tried again. `unread`: the jobs file does not parse."""
        run = self.ledger.job_run_get(run_id) or {}
        name, room = str(run.get("job") or ""), str(run.get("room") or "")
        held, gen = words.JOB_FILE_UNREAD if unread else words.JOB_WEEK_NONE if week is None else words.JOB_WEEK_PAST, generation_of(run)
        self.ledger.job_run_set(run_id, ended=now, exit="not run", result="did not start", delivery=held)
        log.info("job %s: run %d %s (%s)", name, run_id, held, acct.name)
        prev = self.ledger.job_runs(job=name, limit=1, before=run_id, **by_taking(gen)) if gen != "" else []
        if prev and prev[0]["delivery"] == held:
            return held
        once = job is not None and job.when == "at" and (       # a one-shot is the run's own while the file holds the one it
            (there := self.jobs().get(name)) is None or (there.kind, there.room) != (run.get("kind"), room) or self.job_of(run) is not None)
        nxt = None                                               # fired (job_of: its taking, its content) or none of its kind and room
        with suppress(Exception):                                # its timer not read: its next fire unsaid
            nxt = None if job is None or once else (await asyncio.to_thread(self.units.timers)).get(f"{job.unit}.timer", {}).get("next")
        then = (words.JOB_WEEK_LATER if unread else words.JOB_WEEK_GONE if job is None else words.JOB_WEEK_ONCE if once else
                words.JOB_WEEK_NEXT.format(at=self.hhmm(float(nxt), room)) if nxt else words.JOB_WEEK_LATER)   # set again or edited: its own next
        text = words.JOB_FILE_UNREAD_LINE if unread else words.JOB_WEEK_NONE_LINE if week is None else words.JOB_WEEK_PAST_LINE
        await self.alert(job, text.format(name=name, account=acct.name, pct=round(float((week or {}).get("pct") or 0)),
                                          line=int(line), minutes=int(WEEK_FRESH // 60), next=then), run_id, owners=True)
        return held

    def week(self, account: Account, now: float) -> dict[str, Any] | None:
        """An account's week as the status card reads it (status.reading over its stream's reading and its kept one, asking
        nothing new): its percent and reset; None for no reading, none, one older than WEEK_FRESH or a week whose reset passed."""
        from . import status                                     # status reads jobs: imported when used
        got = status.reading(Meters(self.state / "meters.json").reading(account), None, usage.last(self.state).get(account.name), now)
        wk, at = dict(got.get("seven_day") or {}), got.get("at")
        if wk.get("pct") is None or at is None or now - float(at) > WEEK_FRESH or wk.get("resets") is not None and float(wk["resets"]) <= now:
            return None
        return wk

    def tell(self, run: dict[str, Any]) -> dict[str, Any]:
        """A note is due, or a watch found something: its room's own session is told the text kept in the run's folder, in a harness turn once the
        room is idle, with the others that waited (Workers.together). The run reads undelivered until that turn ends, so a restart before then has
        it told again. Its job set for others than the room answers now: the room is told the held line alone, the text left for the owner."""
        rid, room, note, mid, deliver = int(run["id"]), str(run["room"]), run["kind"] == "note", told_id(run), deliver_of(run)
        done = {"ended": time.time(), "exit": "done", "result": "note"} if note else {}     # a script's own end stays
        if deliver == "silent" or room not in self.rooms:
            why = "silent (deliver = silent)" if deliver == "silent" else f"skipped: no room {room!r} in this daemon"
            self.ledger.job_run_set(rid, **done, delivery=why)
            return {"ok": True, "run": rid}
        # the run's own stamp, room and delivery, never read by its job's name
        line, had = words.NOTE_HELD if note else words.FOUND_HELD, made_of(run)
        if held := not answers(had, self.workers.answering(room)):
            text = line
        else:
            try:
                text = self.told_text(run)
            except OSError as e:
                return {"ok": False, "error": f"the {'note' if note else 'watch'}'s text could not be read: {e}"}
        self.ledger.inbound_add(mid, room, "note" if note else "watch", HARNESS, len(text))
        turn = "" if held else str((self.ledger.inbound_get(mid) or {}).get("cut_turn") or "")       # told before, and cut
        if cut := cuts.of(self.ledger, room, turn, "", self.ledger.files_sent_for([mid])) if turn else ():
            text += cut[0][1]                                    # any other session gets the text alone (Room._write)
        self.ledger.job_run_set(rid, **(done if held else {}), delivery=(words.JOB_HELD if had else words.JOB_HELD_UNKNOWN)
                                if held else WAITING, told=time.time())
        self.told.add(rid)

        def then(state: str, ids: list[str], chars: int) -> None:
            if held:
                self.ledger.job_run_set(rid, message_ids=",".join(ids))
                return
            self.ledger.job_run_set(rid, **({**done, "ended": time.time()} if note else {}), message_ids=",".join(ids),
                                    delivery=words.JOB_HELD if not msg.made else "delivered" if state == "answered" else "failed")
        msg = Inbound(mid, HARNESS, text, cap=self.workers.conf.relay_reply, then=then, alone=True, held=line, cut=cut,
                      made="" if held else had or OWNER_AUDIENCE, card=held or card_of(run),     # made cleared: the room's write held it
                      due=0.0 if held else float(run["planned"]),       # it may go in one turn with the others that wait (Workers.together)
                      now=not held and now_of(run))                     # a note marked `now` joins the turn that runs (Room.join); the held line never
        self.workers.ask(room, msg)
        log.info("%s %s: run %d %s in %s", "note" if note else "watch", run["job"], rid, "held" if held else "asked a turn", room)
        return {"ok": True, "run": rid, "inbound": mid, **({"held": True} if held else {})}

    def found(self, job: Job | None, run: dict[str, Any]) -> dict[str, Any]:
        """A watch's run had output: told now when its room was told fewer than the job's `wakes` times in the last hour (the told runs of job_runs,
        never a file its script could write) and none of its findings waits; else held, its output in its run's folder, until the hour allows
        (release). The wakes and the findings are those of the run's own taking of the name, never another's; a run of no taking is told alone."""
        if (gen := generation_of(run)) == "" or gen is None and job is None:   # of no taking, or from before with its job gone
            return self.tell(run)
        name, wakes = str(run["job"]), job.wakes if job else WAKES
        if not self.ledger.job_runs(job=name, delivery=HELD, limit=1, **by_taking(gen)) and \
                len(self.ledger.job_told(name, time.time() - HOUR, **by_taking(gen))) < wakes:
            return self.tell(run)
        self.ledger.job_run_set(int(run["id"]), delivery=HELD)
        log.info("watch %s: run %s held, past its %d wakes in the hour", name, run["id"], wakes)
        self.release(name)
        return {"ok": True, "run": int(run["id"]), "held": True}

    def release(self, name: str) -> None:
        """A watch's held findings once its room may be woken again, each taking of its name its own queue (release_taking),
        never one of another's. Too soon for any: one timer on the daemon's loop for the soonest (the next run of it, or the
        next start, releases them too)."""
        dues = [due for gen in self.ledger.job_takings(name, HELD) if (due := self.release_taking(name, gen)) is not None]
        if (h := self.releases.pop(name, None)) is not None:
            h.cancel()
        if dues:
            with suppress(RuntimeError):                    # no loop runs (a direct call): the next run or start
                self.releases[name] = asyncio.get_running_loop().call_later(min(dues), self.release, name)

    def release_taking(self, name: str, gen: str | None) -> float | None:
        """One taking's held findings (`gen`; None: its runs from before takings were kept) told as ONE turn, each in its own words, the oldest first, as
        many as one turn holds (batch): the newest of them is the run told, the others marked told with it, the rest kept held for the hour's next turn, so
        none is lost and none told twice. Too soon, for all or the rest: the seconds until the hour allows. Those of no taking ("") stay held, never told."""
        if gen == "" or not (held := self.ledger.job_runs(job=name, delivery=HELD, limit=10**6, generation=gen)):
            return None
        job, now = self.job_of(held[0]), time.time()
        wakes = job.wakes if job else WAKES
        if len(told := self.ledger.job_told(name, now - HOUR, **by_taking(gen))) >= wakes:
            return told[-wakes] + HOUR - now + 0.5
        *others, last = self.batch(held[::-1])
        for r in others:
            self.ledger.job_run_set(int(r["id"]), delivery=f"{BATCHED}{last['id']}")
        self.ledger.job_run_set(int(last["id"]), note=HELD_BACK)
        if not self.tell({**last, "note": HELD_BACK}).get("ok") or len(others) + 1 == len(held):
            return None
        return self.release_taking(name, gen)               # the rest: a turn more while the hour allows one, else when it does

    def batch(self, held: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Of a taking's held findings, oldest first, those one turn tells: the oldest, then each next one whole while what they say together stays
        within TOGETHER_MOST characters, as the turns that waited for a room are joined (Workers.together), and only those made for the room and
        the people the oldest was made for, so no turn carries words set for others. Where no word of them is told (tell), all of those."""
        turn, size, room = list[dict[str, Any]](), 0, str(held[0]["room"])
        said = room in self.rooms and answers(made_of(held[0]), self.workers.answering(room))       # else one line for all of them, as for one
        for r in held:
            size += len(each(r)) + 2 if said else 0
            if turn and (size > TOGETHER_MOST or (r["room"], made_of(r)) != (room, made_of(turn[0]))):
                break
            turn.append(r)
        return turn

    def told_text(self, run: dict[str, Any]) -> str:
        """The told turn's text: words.NOTE_DUE with the note's message, or words.WATCH_FOUND with the script's output
        (capped, the cut naming the file the whole of it is in). A run told for the findings the bound held back (HELD_BACK) carries each of
        them, the oldest first under its own time, and says how many more still wait. OSError: the run's folder cannot be read."""
        folder, at = Path(str(run["folder"])), words.clock(float(run["planned"]))
        under = words.under(self.workers.conf.relay_reply)
        if run["kind"] == "note":
            return words.NOTE_DUE.format(name=run["job"], message=(folder / "message").read_text().strip(), at=at, under=under)
        if run.get("note") != HELD_BACK:
            output, held = finding(run), ""
        else:                                       # the newest of the findings one turn tells: each in its own words, and how many wait on
            of = {"job": str(run["job"]), "limit": 10**6, **by_taking(generation_of(run))}
            batch = [*(r for r in self.ledger.job_runs(delivery=f"{BATCHED}{run['id']}", **of)[::-1]
                       if (r["room"], made_of(r)) == (run["room"], made_of(run))), run]
            oldest = min(float(r["fired"]) for r in batch)
            held = words.watch_held(len(batch), sum(r["id"] != run["id"] for r in self.ledger.job_runs(delivery=HELD, **of)),     # itself held until told
                                    "in the last hour" if oldest >= time.time() - HOUR else f"since {words.clock(oldest)}")
            output = "\n\n".join(map(each, batch)) if len(batch) > 1 else finding(run, True)
        return (words.LOOK_TOLD if looks(self.job_of(run)) else words.WATCH_FOUND).format(name=run["job"], at=at, held=held, output=output, under=under)

    async def result(self, req: dict[str, Any]) -> dict[str, Any]:
        """A script's end, delivered by the cron-wrap rule where and how the run's own record says (its room, made_of,
        deliver_of); its job by name (job_of) only for its cap and its streak."""
        run_id = int(req.get("run") or 0)
        if (run := self.ledger.job_run_get(run_id)) is None:
            return {"ok": False, "error": f"no run {run_id}"}
        name, room, deliver, job = str(run["job"]), str(run["room"]), deliver_of(run), self.job_of(run)
        output, tail = str(req.get("output") or ""), str(req.get("stderr_tail") or "")
        code, timed_out = req.get("exit"), bool(req.get("timed_out"))
        ids = ids_of(run["message_ids"])   # a failed run's line that went before a stop took the rest of its end (put_back): not said twice
        if timed_out:                      # the exit code and the stderr tail: the run's note and status --full
            result, delivery = "timed out", "alert"
            cap = float(run["cap"] or 0) if run.get("cap") is not None else job.cap if job else 0.0   # its own minutes (before: its job's)
            self.ledger.job_run_set(run_id, note=f"timed out after {cap:g} min" if cap else "timed out")
            ids = ids or await self.failed(job, words.job_line(name, "timed out", cap * 60), run_id, room, result)
        elif code != 0:
            result, delivery = f"exit {code}", "alert"
            self.ledger.job_run_set(run_id, note=f"exit {code}" + (f": {tail}" if tail else ""))
            ids = ids or await self.failed(job, words.job_line(name, "failed", result="signal" if isinstance(code, int) and
                                                               (code < 0 or code > 128) else "exit-code"), run_id, room, result)
        elif not await self.recovered(job, run_id) and output.strip():
            result = "output"
            if deliver == "silent":
                delivery = "silent (deliver = silent)"
            elif deliver == "tell":                 # the room's own session is told it, as a due note is (W1)
                if not (told := self.found(job, run)).get("ok"):          # read again at the next start
                    self.ledger.job_run_set(run_id, delivery=f"undelivered: {told.get('error')}")
                self.ledger.job_run_set(run_id, result=result)
                delivery = str((self.ledger.job_run_get(run_id) or {}).get("delivery") or "")
                log.info("job %s: run %d %s, %s", name, run_id, result, delivery)
                return {"ok": True, "run": run_id, "result": result, "delivery": delivery, "message_ids": []}
            elif (posted := await self.post(run, capped(output), f"job-{run_id}-out")) is None:   # held from its room
                ids, delivery = await self.output_held(run)
            else:
                ids, delivery = posted, "delivered" if posted else "undelivered: the room could not be posted to"
        else:
            result, delivery = "nothing", jobrun.QUIET
        self.ledger.job_run_set(run_id, result=result, delivery=delivery, message_ids=",".join(ids))
        log.info("job %s: run %d %s, %s", name, run_id, result, delivery)
        if delivery == "alert":
            self.ask(self.broke(run_id))
        return {"ok": True, "run": run_id, "result": result, "delivery": delivery, "message_ids": ids}

    async def post(self, run: dict[str, Any], text: str, key: str, what: str = "output") -> list[str] | None:
        """A run's output into its own room through the gate (`_channel`) with the stamp the run was made with: None when it is held
        from there, nothing posted; else the post's ids, none when the room has no channel or the post failed. The gate's comparison
        goes with the post (post_check), and is kept on its rows, so a redelivery after a restart compares that stamp."""
        room, made = str(run["room"]), made_of(run)
        if (got := self._channel(made, room, what, str(run["job"])))[0]:
            return None
        if (ch := got[1]) is None:
            log.warning("jobs: no channel for room %r; nothing posted", room)
            return []
        try:
            ch.post_check(room, key, Fits(made, lambda: self.reaches(made, room)))
            return list(await ch.send_text(room, text, key=key))
        except OtherAudience:
            log.warning("job %s: its %s not posted in %s: %s", run["job"], what, room, words.POST_OTHERS)
            return None
        except Exception:
            log.exception("jobs: posting to %s failed", room)
            return []

    async def output_held(self, run: dict[str, Any]) -> tuple[list[str], str]:
        """A script run's output held from its room: the owner is told as an agent job's held fire is (said only where the
        alert lands in an owner room), and the run reads held (fix 7's line, by the run's own stamp); the output stays in the
        run's folder."""
        name, room, run_id = str(run["job"]), str(run["room"]), int(run["id"])
        ids = await self.alert(None, words.JOB_OUTPUT_HELD_LINE.format(name=name, room=room), run_id, room, owners=True)
        log.info("job %s: run %d's output held, its room answers others than it was set for", name, run_id)
        return ids, words.JOB_HELD if made_of(run) else words.JOB_HELD_UNKNOWN

    def reaches(self, made: str, room: str) -> bool:
        """The runner's one gate: whether a run's words or its job's name may reach `room` now, given the stamp the run was made
        with (made_of, "" for none): the room answers the owner alone, or that stamp answers who it answers now, read here at each
        post, never kept. It takes the run's stamp, never a name: a name can change hands after the run was made."""
        now = self.workers.answering(room)
        return now == OWNER_AUDIENCE or answers(made, now)

    def _channel(self, made: str, room: str, what: str, name: str = "") -> tuple[bool, Any]:
        """(held, channel): `room`'s channel for a run's `what` (its output, an alert, an edit of one) by the stamp it was made
        with, handed back only once `reaches` lets it there; held, none and the log says so (`name`, its job's, for the log
        alone). post, alert and edit reach a channel through this alone (tests/test_audience.py reads jobs.py for it)."""
        if not self.reaches(made, room):
            log.warning("job %s: its %s not said in %s, a room that answers others than it was set for", name or "-", what, room)
            return True, None
        return False, self.channels.get(room)

    def alert_room(self, room: str) -> str:
        """Where an alert goes: the machine room, else [jobs] ops_room, else `room` (a run's own, read from its record)."""
        machine = [n for n, c in self.room_confs.items() if c.get("role") == "machine" and n in self.channels]
        return (machine or [self.ops_room if self.ops_room in self.channels else room])[0]

    def streak(self, name: str, gen: str | None, run_id: int, result: str = "") -> list[dict[str, Any]]:
        """The job's failed runs just before run `run_id` with `result` ("": the newest one's own), alerted by one post, newest
        first: the ended runs of its own taking of the name (`gen`), a stopped one passed over, until one differs. Read only as
        far as that (paged), never at all its job ran; rows are the only state, so it holds across a restart."""
        out: list[dict[str, Any]] = []
        for r in ended(paged(self.ledger.job_runs, job=name, before=run_id, **by_taking(gen))) if gen != "" else ():
            if not ((failure(r) or r["result"] == "cut") and r["delivery"] == "alert" and r["message_ids"] and r["result"] == (result or r["result"])) or \
                    out and r["message_ids"] != out[0]["message_ids"]:
                break
            out.append(r)
            result = str(r["result"])
        return out

    async def edit(self, run_id: int, rows: list[dict[str, Any]], text: str, what: str = "streak edit", room: str = "") -> bool:
        """The alert post of `rows` edited where run `run_id`'s alert goes (`room`'s for a line of no run), only where the gate
        lets both the run whose post it edits (rows[0]) and run `run_id` there, each by the stamp it was made with; False when it
        cannot be (held, no edit_post, deleted, refused): the post is left as it is."""
        run, name = self.ledger.job_run_get(run_id) or {}, str(rows[0]["job"])
        target = self.alert_room(str(run.get("room") or room))
        if self._channel(made_of(rows[0]), target, what, name)[0]:
            return False
        if (edit := getattr(self._channel(made_of(run), target, what, name)[1], "edit_post", None)) is None:
            return False
        mid = str(rows[0]["message_ids"]).split(",")[0]
        try:                                      # both gates again, on the channel's loop right before the edit (edit_post)
            await edit(target, mid, text, fits=Fits(made_of(run), lambda: self.reaches(made_of(rows[0]), target)
                                                    and self.reaches(made_of(run), target)))
        except Exception as e:
            log.warning("jobs: the alert post of %s could not be edited (%s); posted anew", name, e)
            return False
        return True

    def hhmm(self, t: float, room: str) -> str:      # a time in the alert room's clock, its date on another day
        tz = None                                     # than the one it is said on there: "Nov 27 23:50"
        with suppress(JobError):
            tz = zone(default_tz(self.room_confs, self.alert_room(room), self.daemon_conf) or "UTC")
        at = datetime.fromtimestamp(t, tz)
        return f"{at:%H:%M}" if at.date() == datetime.fromtimestamp(time.time(), tz).date() else f"{at:%b} {at.day} {at:%H:%M}"

    async def failed(self, job: Job | None, line: str, run_id: int, room: str, result: str) -> list[str]:
        """A recurring job's failed run (J2): when its previous ended run (a stop skipped) failed with the same result and its
        alert post is known, that post is edited to the line and how many times since when, and this run takes its ids;
        anything else, and an edit that fails, posts anew. A one-shot posts as today."""
        gen = generation_of(self.ledger.job_run_get(run_id))
        if job is not None and job.when != "at" and (rows := self.streak(job.name, gen, run_id, result)):
            at = lambda r: float(r["ended"] or r["fired"])  # noqa: E731
            now = at(self.ledger.job_run_get(run_id) or {"ended": time.time()})
            text = f"{line[:ALERT_MAX]}\n" + words.JOB_AGAIN.format(n=len(rows) + 1, since=self.hhmm(at(rows[-1]), room),
                                                                   last=self.hhmm(now, room))
            if await self.edit(run_id, rows, text):
                self.ledger.job_run_set(run_id, message_ids=str(rows[0]["message_ids"]))
                return str(rows[0]["message_ids"]).split(",")
        return await self.alert(job, line, run_id, room)

    # a failed run asks the room that booked its job (one turn a streak, at its first)
    def booked(self, run: dict[str, Any]) -> Job | None:
        """A run's job as it was booked: the jobs file's while that is still the run's (job_of), a one-shot then kept in the run's folder (keep_booked)
        since it leaves the file by itself, else as it was kept there. None: it was changed or taken out since, and what the run ran is not known."""
        if (job := self.job_of(run)) is not None or not run["folder"]:
            self.keep_booked(run, job)
            return job
        try:
            d = json.loads((Path(str(run["folder"])) / BOOKED).read_text())
            return Job(**{**d, "addons": tuple(d.get("addons") or ())})
        except (OSError, ValueError, TypeError, AttributeError):
            return None

    def keep_booked(self, run: dict[str, Any], job: Job | None) -> None:
        """A one-shot kept in its run's folder for `booked`, only where its room answers the owner alone: no other is asked, and a person's words are
        kept nowhere more than they were. One that cannot be written is an ask that says less."""
        if job is not None and job.when == "at" and run["folder"] and self.workers.answering(str(run["room"])) == OWNER_AUDIENCE:
            with suppress(OSError):
                write_private(Path(str(run["folder"])) / BOOKED, json.dumps(asdict(job)))

    def unasked(self, run: dict[str, Any], job: Job | None) -> str:
        """Why failed run `run` asks its room for nothing, "" where it asks. `job`: its job as it was booked (booked). Whether the room answers the
        owner alone is not read here but as its turn would start (Workers.owners_alone)."""
        name, room, result, gone = str(run["job"]), str(run["room"]), run["result"], run["result"] in GONE
        once, known = job is not None and job.when == "at", job or self.jobs().get(name)
        if not gone and not failure(run) and not refused(run) or name in self.stopping:
            return "it is no failure, or a person is stopping it"
        if known is not None and not known.repair:
            return "repair = false"
        if room not in self.rooms or room == self.alert_room(""):
            return "its room is the machine room, which has its line, or is not here"
        if gone and (not once or self.ledger.job_run_passed(int(run["id"]))):
            return "it was cut, and its job comes round again or has run since"
        if not once:                                     # the runs its post in the machine room is edited for, that post there or not (streak)
            gen = generation_of(run)
            if (last := next(ended(paged(self.ledger.job_runs, job=name, before=int(run["id"]), **by_taking(gen))), None)) and \
                    last["result"] == result and refused(last) == refused(run):          # a hold reads "did not start" too
                return "a later failure of its streak"
        asked = self.ledger.job_asked(name, counts_with(run), REPAIR, time.time() - DAY)
        return f"{REPAIRS} asks for its work in a day" if asked >= REPAIRS else ""

    def broke(self, run_id: int) -> list[tuple[str, Inbound]]:
        """Run `run_id` failed, timed out or was cut, its row and the machine room's line written: the turn its room gets, for `ask` ([]: none, unasked),
        with its own row, so a stop from here on has it asked again (left_asks). That row is all it writes of itself: the run's row is the alert's
        streak's (streak), and never touched. No fault of an ask reaches the end it comes after."""
        try:
            if (run := self.ledger.job_run_get(run_id)) is None or self.ledger.inbound_get(mid := f"{REPAIR}-{run_id}") is not None:
                return []
            if (why := self.unasked(run, job := self.booked(run))):
                log.info("job %s: run %d failed, its room not asked: %s", run["job"], run_id, why)
                return []
            msg = self.ask_of(run, job, mid)
            self.ledger.inbound_add(mid, str(run["room"]), REPAIR, HARNESS, len(msg.text))
            self.told.add(run_id)
            log.info("job %s: run %d failed, %s asked to see to it", run["job"], run_id, run["room"])
            return [(str(run["room"]), msg)]
        except Exception:
            log.exception("jobs: the room of run %d could not be asked to see to it", run_id)
            return []

    def ask(self, asks: list[tuple[str, Inbound]]) -> None:
        """What failed runs ask (broke), each room its own all at once: one turn for the several (Workers.together). A fault of the line is the log's: the
        runner would write its own words over the alert's row (handed), and what is in line is looked at again (Workers._pumper)."""
        for room in dict.fromkeys(room for room, _ in asks):
            try:
                self.workers.ask(room, *(msg for r, msg in asks if r == room))
            except Exception:
                log.exception("jobs: %s could not be asked to see to a failed run", room)

    def ask_of(self, run: dict[str, Any], job: Job | None, mid: str, attempt: int = 0) -> Inbound:
        """The turn failed run `run` of `job` (booked) asks its room for, its text built from what is kept of the run alone. Made for the owner alone: a
        session made for others is given JOB_BROKE_HELD in its place, and one in line where the room answers others is dropped (Workers.owners_alone)."""
        worker, folder = self.ledger.worker_get(str(run["worker"])) if run["worker"] else None, str(run["folder"] or "")
        booked, kept = words.JOB_UNBOOKED, Path(folder) / BOOKED
        if job is not None:
            once = "" if job.when != "at" else words.JOB_ONCE + (words.JOB_KEPT.format(where=kept) if folder and kept.is_file() else "")
            booked = words.JOB_BOOKED.format(kind=job.kind, when=job.describe(), once=once, what=capped(
                job.payload, str(kept if job.when == "at" else self.path), words.BOOKED_CUT))
        text = words.JOB_BROKE.format(name=run["job"], at=words.clock(float(run["fired"])), why=run["note"] or words.JOB_CUT_NOTE, booked=booked,
                                      folder=worker["staging"] if worker else folder or words.JOB_NO_FOLDER, printed=self.printed(run, worker),
                                      under=words.under(self.workers.conf.relay_reply))
        turn = str((self.ledger.inbound_get(mid) or {}).get("cut_turn") or "")
        if cut := cuts.of(self.ledger, str(run["room"]), turn, "", self.ledger.files_sent_for([mid])) if turn else ():
            text += cut[0][1]                            # as a reminder's told again (tell): any other session gets the text alone
        elif attempt:
            text += f"\n{words.RELAY_AGAIN}"
        return Inbound(mid, HARNESS, text, attempt=attempt, cap=self.workers.conf.relay_reply, alone=True, made=OWNER_AUDIENCE, held=words.JOB_BROKE_HELD,
                       cut=cut, due=float(run["fired"]))

    def printed(self, run: dict[str, Any], worker: dict[str, Any] | None) -> str:
        """What failed run `run` had for its room by then, under the line that says it failed after (JOB_PRINTED), capped as a finding is: what its
        script printed, or its worker's last words. "" for none, and for a silent job's, which is in the folder the turn names."""
        said, folder = "", str(worker["staging"] if worker else run["folder"] or "")
        at = Path(folder) / ("stdout.jsonl" if worker else "stdout")
        if folder and deliver_of(run) != "silent":
            with suppress(OSError):
                if worker:
                    said = last_message(at.parent) or str(worker["result"] or "")
                else:
                    with open(at, errors="replace") as f:       # a slice, as told_text reads a finding's
                        said = f.read(4 * OUTPUT_MAX)
        return words.JOB_PRINTED.format(output=capped(said, str(at))) if said.strip() else ""

    def left_asks(self) -> None:
        """At a start: each ask the last process left open is asked again, unless its reply was in the room before the stop. One whose second turn was
        cut too is not told a third time, as a report is not (Workers.reattach); a planned stop counts no try."""
        for r in [r for r in self.ledger.inbound_open() if r["channel"] == REPAIR]:
            mid, room, n = str(r["message_id"]), str(r["room"]), int(r["attempts"] or 0)
            try:
                if (rid := int(mid.removeprefix(f"{REPAIR}-"))) in self.told:         # asked by this process: in hand
                    continue
                if posted := self.ledger.delivered_for(mid):
                    self.ledger.inbound_set(mid, state="answered", reply_ids=",".join(posted), note="found delivered after a restart")
                elif (run := self.ledger.job_run_get(rid)) is None or room not in self.rooms or n >= 2:
                    self.ledger.inbound_set(mid, state="abandoned", note="redelivered once already" if n >= 2 else "no such run or room in this daemon")
                else:
                    self.told.add(rid)
                    self.workers.ask(room, self.ask_of(run, self.booked(run), mid, n))
            except Exception:                            # its row stays open for the next start, and the walk goes on
                log.exception("jobs: %s could not be asked again after a restart", mid)

    async def recovered(self, job: Job | None, run_id: int) -> bool:
        """A recurring job's good run after alerted failures (J2): their post edited once to say it is ok again and when;
        the next failure posts anew. False always: the run's own delivery goes on."""
        if job is None or job.when == "at":
            return False
        gen = generation_of(self.ledger.job_run_get(run_id))
        if rows := self.streak(job.name, gen, run_id):
            run = self.ledger.job_run_get(run_id) or {}
            t = [self.hhmm(float(x), str(run.get("room") or "")) for x in (float(run.get("ended") or time.time()), rows[-1]["ended"],
                                                                          rows[0]["ended"])]
            failed = f"at {t[1]}" if len(rows) == 1 else words.JOB_AGAIN.format(n=len(rows), since=t[1], last=t[2])
            await self.edit(run_id, rows, f"{DONE} " + words.JOB_OK_AGAIN.format(name=job.name, at=t[0], failed=failed), what="ok-again edit")
        return False

    async def alert(self, job: Job | None, line: str, run_id: int, room: str = "", owners: bool = False, key: str = "", most: int = ALERT_MAX) -> list[str]:
        """One line to the machine room, else [jobs] ops_room, else run `run_id`'s own room (`room` for a line of no run), only where the gate lets the
        run there by its stamp (`_channel`); `owners`: only where it lands in an owner room. `key`: a line asked for again goes out under it each time,
        so it is one post; what the room refuses of it is raised. [] says there is no room to say it in. `most`: the characters posted."""
        run = self.ledger.job_run_get(run_id) if run_id else None  # where a run's alert goes is read from the run, never from `job` or its name
        target = self.alert_room(str(run["room"]) if run else room)
        if owners and str(self.room_confs.get(target, {}).get("privacy", "owner")) != "owner":
            log.warning("jobs: not said in %s, a room that is not the owner's: %s", target, line)
            return []
        if (got := self._channel(made_of(run), target, "alert", str(run["job"]) if run else ""))[0]:
            return []
        if (ch := got[1]) is None:
            log.warning("jobs: no room to alert (%r); %s", target, line)
            return []
        try:
            made, k = made_of(run), key or f"a{uuid.uuid4().hex[:12]}"    # compared right before its send: NOT_DONE POST_OTHERS
            ch.post_check(target, k, Fits(made, lambda: self.reaches(made, target)))    # in its place, which names no job
            ids = list(await ch.notify(target, line[:most], key=k))
        except Exception:
            if key:
                raise
            log.exception("jobs: the alert to %s failed", target)
            return []
        with self.ledger.went(target, "alert", []):       # said: whoever asked for it goes on as after any alert
            self.ledger.job_run_set(run_id, message_ids=",".join(ids))
        return ids

    # the completion hook for job workers
    async def worker_done(self, row: dict[str, Any], end: dict[str, Any]) -> bool:
        """A job worker's end: silence for a last line of exactly NO_REPLY (workers.unsaid) or deliver = silent, an alert when
        it did not finish, else the relay with the worker's last message. True: handled here."""
        if not (name := str(row.get("job") or "")):
            return False
        run = self.ledger.job_run_for_worker(str(row["id"]))
        run_id = int(run["id"]) if run else 0
        job = self.job_of(run) if run else None
        if run is not None and end["exit"] == "did not start":
            if run_id not in self.firing:                # it waited in line first; one refused at once is _fire's to answer, and all of it is
                await self.refusal(job, run, words.WORKER_NO_UNIT.format(why=end.get("detail")))
            return True
        text = last_message(Path(row["staging"])) or str(end.get("result") or "")
        self.ledger.job_run_set(run_id, ended=float(end["finished"]), exit=str(end["exit"]), chars=len(text))
        note = oom_note(end)                             # a process of its lost to memory, said as its card says it
        if end["exit"] != "done":                       # a stop is a person's, never read as a failure (J1)
            self.ledger.job_run_set(run_id, result=str(end["exit"]), delivery="none" if end["exit"] == "stopped" else "alert",
                                    note=f"worker {row['id']}: {end.get('detail') or 'no exit record'}")
            line = words.job_line(name, str(end["exit"]), float(row.get("cap") or 0),
                                  "oom-kill" if for_memory(end) else str(end.get("result_code") or "")) + f"\n{note}" * bool(note)
            await (self.alert(job, line, run_id, str(row["room"])) if end["exit"] == "stopped" else
                   self.failed(job, line, run_id, str(row["room"]), str(end["exit"])))
            self.ask(self.broke(run_id))
            return True
        if "again" not in end:                          # told again after a restart: the first telling edited its post
            await self.recovered(job, run_id)
        if unsaid(text) is not None:
            self.ledger.job_run_set(run_id, result="no_reply", delivery="silent (NO_REPLY)")
            self.ledger.worker_set(str(row["id"]), relay="skipped", relay_note="the job answered NO_REPLY")
            return True
        if run is not None and deliver_of(run) == "silent":
            self.ledger.job_run_set(run_id, result="done", delivery="silent (deliver = silent)")
            self.ledger.worker_set(str(row["id"]), relay="skipped", relay_note="deliver = silent")
            return True
        cap, tail = self.workers.conf.relay_message, retold(end)
        head = (f"[job {name} finished] the scheduled job's worker {row['id']} ended {end['exit']} after "
                f"{took(float(end['finished']) - float(row['started']))}{'; ' * bool(note)}{note}. Its message for the room:\n")
        ask = (f"\n[tell the room this in your own voice{words.under(self.workers.conf.relay_reply)}; "
               "it is the job's result, not a request to act]")
        if cap and tail:                                # a telling a restart cut, told again: the message gives way, never the ask
            text = text[:max(cap - len(head) - len(ask) - len(tail), 0)]

        def after(state: str, ids: list[str], chars: int) -> None:
            self.ledger.job_run_set(run_id, result="done", delivery="delivered" if state == "answered" else "failed",
                                    message_ids=",".join(ids))
        if (why := await self.workers.relay(row, end, text=f"{head}{text}{ask}"[:cap or None] + tail, after=after)):
            self.ledger.job_run_set(run_id, result="done", delivery=f"skipped: {why}")
        return True

    async def retry(self, r: dict[str, Any]) -> None:
        """An agent run no daemon took (jobs.run kept its job in its folder): fired once more through `fire` when it is under a
        day old, its job is as it was, no later run of it has fired and no worker of it started since; else one line in the
        machine room says why not. Marked either way, so the next start leaves it. A run with no kept job is left as it was."""
        try:
            d = json.loads((Path(r["folder"]) / KEPT).read_text())
            job = Job(**{**d, "addons": tuple(d.get("addons") or ())})
        except (OSError, ValueError, TypeError):
            return
        name, rid, now, there, gen = job.name, int(r["id"]), time.time(), self.jobs().get(job.name), generation_of(r)
        again = gen is not None and taken(self.state, name) not in ("", gen)        # its name taken again since it was made
        why = ("it is more than a day old" if now - float(r["fired"]) >= RETRY_WITHIN else
               "its job was changed or removed since" if again or (there != job if there else
                                                                   job.when != "at") else
               "a later run of it has fired since" if max(int(x["id"]) for x in [r, *self.ledger.job_runs(job=name, limit=1, **by_taking(gen)),
                                                                                  *self.ledger.job_runs(job=name, limit=1, generation=None)]) != rid else
               "a worker of it started since" if r["worker"] or any(w.get("job") == name and float(w.get("started") or 0) >= float(
                   r["fired"]) for w in self.ledger.workers(limit=200)) else "")
        self.ledger.job_run_set(rid, delivery="alert" if why else None, note=f"{NOT_RETRIED}: {why}" if why else "retried at a daemon start")
        if why:
            await self.alert(job, words.JOB_NOT_RETRIED.format(name=name, when=when_text(job.planned(float(r["fired"])), job.tz), why=why), rid)
            return
        self.ledger.job_run_set(rid, ended=None, exit=None, result=None)
        log.info("job %s: run %d, which no daemon took, fired again", name, rid)
        await self.fire(name, rid, job)

    def lone(self, r: dict[str, Any]) -> bool:
        """A run nobody will end once its runner is gone. In hand, and never one: a script a person stops; an agent job's run that has a worker or is
        being given one; a note told already, or any before the start's own walk has told what waited."""
        rid, kind = int(r["id"]), r["kind"]
        return r["ended"] is None and (kind == "script" and r["job"] not in self.stopping or kind == "agent" and not r["worker"] and rid not in self.firing
                                       or kind == "note" and not r["delivery"] and rid not in self.told and self.walked)

    async def reconcile(self) -> None:
        """The minute's look for a run whose runner died (a kill for memory takes a unit whole) before it wrote its script's end, or before the daemon heard of
        an agent job's or a note's (lone): closed as cut, once, and told as any failed run is; a note is told to its room. YOUNG s after it fired two unit
        lists in a row lack its unit, or that goes in a later run. With none that old, as after any quiet check, the ledger alone is asked, never systemd."""
        await self.jobs_again()
        rows = [r for r in self.ledger.job_runs(unended=True, limit=10**6) if time.time() - float(r["fired"]) >= YOUNG and self.lone(r)]
        for _ in range(2):                               # one list can be stale (Workers._gone): a fresh one has to miss it too
            if not rows:
                return
            try:
                going = await asyncio.to_thread(self.units.going)
            except (OSError, subprocess.SubprocessError) as e:
                return log.warning("jobs: the unit list could not be read (%s); the next look tries again", e)
            rows = [r for r in rows if f"{UNIT}{r['job']}" not in going or self.ledger.job_run_passed(int(r["id"]))]
        asks: list[tuple[str, Inbound]] = []
        try:
            for r in reversed(rows):                     # the oldest first, so a job's next one is told on its post; an end of its own stands
                if not self.lone(self.ledger.job_run_get(int(r["id"])) or r):
                    continue                             # ended or taken up while the lists were read
                if r["kind"] == "note" and (Path(str(r["folder"])) / "message").is_file():    # none: it died before it wrote what to say
                    self.tell(r)
                elif self.ledger.job_run_cut(int(r["id"]), time.time(), "alert", words.JOB_CUT_NOTE if r["kind"] == "script" else words.JOB_UNHEARD_NOTE):
                    log.info("job %s: run %d closed as cut, its unit gone and no end written", r["job"], r["id"])
                    await self.failed(self.job_of(r), words.job_line(str(r["job"]), "failed", result="signal"), int(r["id"]), str(r["room"]), "cut")
                    asks += self.broke(int(r["id"]))
        finally:
            self.ask(asks)                               # all this look closed at once, so those of one room are one turn

    async def reattach(self) -> None:
        """After a daemon start: a script run that ended while no daemon was up is delivered late, one that failed then is told as at its
        end; a note or a finding that fired then, or whose turn the restart cut, is told now, unless its reply was in the room already; a script run
        with no end past its unit's limit is closed and alerts as a failed run does. No room's line goes on before all of it is back."""
        self.workers.filling = True
        try:
            await self.put_back()
        finally:
            self.workers.filling, self.walked = False, True
            for name in list(self.workers.waiting):
                self.workers.pump(name)

    async def unsaid(self) -> list[dict[str, Any]]:
        """The script runs that ended and that nobody was told of: their runner died between the end it wrote and the hand-off (handed), so nothing else ever
        would. One whose unit still goes, with no later run of its name, is its runner's own to hand over; one that ended more than a day before this
        start is closed here with no word."""
        if not (rows := [r for r in self.ledger.job_runs(unsaid=True, limit=10**6) if r["kind"] == "script"]):
            return []
        try:
            going = await asyncio.to_thread(self.units.going)
        except (OSError, subprocess.SubprocessError) as e:
            log.warning("jobs: the unit list could not be read (%s); %d run(s) with an end nobody was told of wait for the next start", e, len(rows))
            return []
        out = []
        for r in rows:
            rid = int(r["id"])
            if f"{UNIT}{r['job']}" in going and not self.ledger.job_run_passed(rid) or (self.ledger.job_run_get(rid) or {}).get("delivery") is not None:
                continue                                  # handed over yet, or while the units were listed
            if float(r["ended"]) >= self.started - DAY:
                out.append(r)
                continue
            self.ledger.job_run_set(rid, delivery=words.JOB_END_OLD)
            log.info("job %s: run %d closed, its end was never handed over and is more than a day old", r["job"], rid)
        return out

    async def put_back(self) -> None:
        """reattach's walk: every run that waits, however many, the oldest first; before them each script run that was cut, wherever it
        stands among them (a reminder's run has no end either until it was told), and ahead of all what failed runs still ask (left_asks)."""
        self.left_asks()
        for r in self.ledger.job_runs(unended=True, limit=10**6):       # a script whose job has left the file: the default cap, nobody to tell
            job = self.job_of(r) if r["kind"] == "script" else None
            limit = start_limit(job) if job else int(DEFAULT_CAP["script"] * 60) + 120
            if r["kind"] != "script" or (end := float(r["fired"]) + limit) > time.time():
                continue
            if self.ledger.job_run_cut(int(r["id"]), end, "alert" if job else "none") and job is not None:
                await self.alert(job, words.job_line(job.name, "failed", result="signal"), int(r["id"]), str(r["room"]))
                self.ask(self.broke(int(r["id"])))
        for r in sorted([*self.ledger.job_runs(undelivered=True, limit=10**6), *await self.unsaid()], key=lambda r: int(r["id"])):
            if r["kind"] == "note" or r["delivery"] == WAITING:          # a note, or a watch's finding told to its room
                if r["delivery"] == WAITING and (float(r["fired"]) >= self.started or r["kind"] == "script" and int(r["id"]) in self.told):
                    continue                                              # one told here is in hand (a script may end after the start)
                if (posted := self.ledger.delivered_for(mid := told_id(r))):
                    self.ledger.inbound_set(mid, state="answered", reply_ids=",".join(posted), note="found delivered after a restart")
                    self.ledger.job_run_set(int(r["id"]), **({"ended": time.time(), "exit": "done", "result": "note"} if r["kind"] == "note"
                                                             else {}), delivery="delivered", message_ids=",".join(posted))
                else:
                    self.tell(r)                                          # by the run's own stamp, room and delivery
                continue
            if r["kind"] == "agent" and r["folder"] and str(r["delivery"]).startswith(UNHEARD):
                await self.retry(r)
            if r["kind"] != "script" or not r["folder"]:
                continue
            code, deliver, tz = str(r["exit"] or ""), deliver_of(r), r.get("tz")
            req = {"run": r["id"], "timed_out": code == "timed out", "exit": int(code.split()[-1]) if code.startswith("exited ") else code}
            if code not in ("", "exited 0"):                            # it failed, and no daemon was up to say so: judged as at its end
                with suppress(OSError):                                 # by its exit, whatever can still be read of its folder
                    req["stderr_tail"] = jobrun.said(r["folder"])["stderr_tail"]
                await self.result(req)
                continue
            try:
                output = (Path(r["folder"]) / "stdout").read_text(errors="replace").strip()
            except OSError:
                continue
            if deliver == "tell":                               # a watch's run no daemon took: its result, as at its end
                await self.result({**req, "output": output})
                continue
            had = {"result": r["result"] or ("output" if output else "nothing")}      # none on a run whose end was not handed over (unsaid)
            if not output or deliver == "silent":
                self.ledger.job_run_set(int(r["id"]), **had, delivery="silent (late; no output or deliver = silent)")
                continue
            at = when_text(r["fired"], str(tz or "UTC") if tz is not None else (j.tz if (j := self.job_of(r)) else "UTC"))
            text = f"(late: the daemon was not running when job {r['job']} ran at {at})" if r["delivery"] else words.JOB_END_LATE.format(name=r["job"], at=at)
            # one not handed over goes out under the key of its own delivery (result): words that were in the room when both went are not said again
            if (late := await self.post(r, f"{text}\n{output[:OUTPUT_MAX]}", f"job-{r['id']}-{'late' if r['delivery'] else 'out'}", "late output")) is None:
                ids, why = await self.output_held(r)                                                  # held from its room
            else:
                ids, why = late, "delivered late" if late else str(r["delivery"] or "undelivered: the room could not be posted to")
            self.ledger.job_run_set(int(r["id"]), **had, delivery=why, message_ids=",".join(ids))
        for name in dict.fromkeys(str(r["job"]) for r in self.ledger.job_runs(delivery=HELD, limit=10**6)):
            self.release(name)                            # a watch's findings the bound held when the last process stopped


def main(argv: list[str] | None = None) -> int:
    from .config import private_dir, state_dir
    a = sys.argv[1:] if argv is None else argv
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(asctime)s %(name)s %(message)s")
    if len(a) == 2 and a[0] == "run":
        return run(a[1], private_dir(), state_dir())
    if len(a) == 5 and a[0] == "over":          # jobrun.light's, in this same process
        return over(state_dir(), a[1], int(a[2]), a[3], float(a[4]))
    print("usage: python -m yerk_ai.jobs run NAME (the units' own step)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
