from datetime import datetime, timedelta

import pytest

from alarm_clock.core import (
    Alarm,
    due_alarms,
    is_duplicate,
    is_missed,
    next_occurrence,
    parse_time,
)

NOW = datetime(2026, 12, 11, 12, 0, 0)


def make_alarm(fire_at: datetime, *, id: int = 1, label: str = "") -> Alarm:
    return Alarm(id=id, time=fire_at.strftime("%H:%M"), label=label, fire_at=fire_at)


@pytest.mark.parametrize(
    ("text", "expected"),
    [("07:30", (7, 30)), ("00:00", (0, 0)), ("23:59", (23, 59)), (" 09:05 ", (9, 5))],
)
def test_parse_time_valid(text: str, expected: tuple[int, int]) -> None:
    assert parse_time(text) == expected


@pytest.mark.parametrize(
    "text", ["", "abc", "7:30", "24:00", "12:60", "25:61", "12:30:15", "-1:00", "12.30"]
)
def test_parse_time_invalid(text: str) -> None:
    with pytest.raises(ValueError, match="Invalid time"):
        parse_time(text)


def test_past_time_rolls_to_tomorrow() -> None:
    assert next_occurrence(7, 0, NOW) == datetime(2026, 12, 12, 7, 0)


def test_future_time_stays_today() -> None:
    assert next_occurrence(18, 30, NOW) == datetime(2026, 12, 11, 18, 30)


def test_exactly_now_rolls_to_tomorrow() -> None:
    assert next_occurrence(12, 0, NOW) == datetime(2026, 12, 12, 12, 0)
    # Same minute but later seconds is already in the past too.
    assert next_occurrence(12, 0, NOW.replace(second=30)) == datetime(2026, 12, 12, 12, 0)


def test_midnight_wrap_crosses_year_boundary() -> None:
    now = datetime(2026, 12, 31, 23, 59, 30)
    assert next_occurrence(0, 0, now) == datetime(2027, 1, 1, 0, 0)


def test_is_duplicate_matches_time_and_label_case_insensitively() -> None:
    alarms = [make_alarm(datetime(2026, 12, 12, 7, 0), label="Gym")]
    assert is_duplicate(alarms, "07:00", "gym")
    assert not is_duplicate(alarms, "07:00", "work")  # different label is allowed
    assert not is_duplicate(alarms, "07:01", "Gym")  # different time is allowed
    assert not is_duplicate([], "07:00", "Gym")


def test_due_not_due_and_missed() -> None:
    future = make_alarm(NOW + timedelta(seconds=1), id=1)
    exact = make_alarm(NOW, id=2)
    recent = make_alarm(NOW - timedelta(seconds=59), id=3)
    late = make_alarm(NOW - timedelta(seconds=61), id=4)

    assert [a.id for a in due_alarms([future, exact, recent, late], NOW)] == [2, 3, 4]

    assert not is_missed(exact, NOW)
    assert not is_missed(recent, NOW)  # 59s late: a normal ring
    assert not is_missed(make_alarm(NOW - timedelta(seconds=60)), NOW)  # boundary
    assert is_missed(late, NOW)  # 61s late: "missed"
