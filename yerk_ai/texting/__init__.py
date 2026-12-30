"""Texting as you: some of your iMessage and SMS threads answered in your name, for the people on your reply list and no one else, through your Mac.
`[texting]` in yerkd.toml sets it up (off, dry or live), off when absent; the files here go from reading a text off the Mac to handing a reply back to it."""
from typing import Any

INTAKE = {"burst_quiet": 20, "burst_cap": 120, "catch_up_hours": 6}      # [texting]'s numbers and their defaults: these at every start that is on,
REPORT = {"decide_seconds": 240, "parallel": 2, "hold_hours": 6, "check_seconds": 120, "stale_minutes": 30, "claim_seconds": 180,     # and these with a
          "first_shot_window": 300}                                      # report room, the sender's three as a bare number above 0
SENDER = ("stale_minutes", "claim_seconds", "first_shot_window")


def number(conf: dict[str, Any], key: str) -> float:
    """One of them as a start takes it, whose own reading `yerk doctor` asks too: a ValueError says that it is none, and keeps texting off."""
    v = conf.get(key, {**INTAKE, **REPORT}[key])
    if key in SENDER and (isinstance(v, bool) or not isinstance(v, (int, float)) or not v > 0):
        raise ValueError(f"{key}: not a number above 0")
    try:
        return int(v) if key == "parallel" else float(v)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{key}: not a number") from None
