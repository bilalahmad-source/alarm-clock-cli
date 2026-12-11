"""Pure alarm logic. No I/O; the current time is always passed in as `now`."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

MISSED_AFTER = timedelta(seconds=60)

_TIME_RE = re.compile(r"(\d{2}):(\d{2})", re.ASCII)


@dataclass(frozen=True)
class Alarm:
    id: int
    time: str  # canonical "HH:MM"
    label: str
    fire_at: datetime


def parse_time(text: str) -> tuple[int, int]:
    """Parse a 24h "HH:MM" string into (hour, minute). Raises ValueError."""
    match = _TIME_RE.fullmatch(text.strip())
    if match is None:
        raise ValueError(f"Invalid time {text!r}: expected HH:MM (24h), e.g. 07:30")
    hour, minute = int(match[1]), int(match[2])
    if hour > 23 or minute > 59:
        raise ValueError(f"Invalid time {text!r}: hour must be 00-23, minute 00-59")
    return hour, minute


def next_occurrence(hour: int, minute: int, now: datetime) -> datetime:
    """Next moment strictly after `now` whose clock reads hour:minute."""
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= now:
        candidate += timedelta(days=1)
    return candidate


def is_duplicate(alarms: list[Alarm], time: str, label: str) -> bool:
    """True if an alarm with the same "HH:MM" and label (case-insensitive) exists."""
    wanted = label.casefold()
    return any(a.time == time and a.label.casefold() == wanted for a in alarms)


def due_alarms(alarms: list[Alarm], now: datetime) -> list[Alarm]:
    """Alarms whose fire time has been reached, in their original order."""
    return [a for a in alarms if a.fire_at <= now]


def is_missed(alarm: Alarm, now: datetime) -> bool:
    """True if the alarm is more than 60 seconds past its fire time."""
    return now - alarm.fire_at > MISSED_AFTER
