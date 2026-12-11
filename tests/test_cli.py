from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from alarm_clock.cli import main
from alarm_clock.core import Alarm
from alarm_clock.storage import State, load, save

NOW = datetime(2026, 12, 11, 12, 0, 0)


class Cli:
    """Runs the CLI against a temp alarm file with a fixed clock."""

    def __init__(self, path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        self.path = path
        self._capsys = capsys

    def run(
        self,
        *args: str,
        now_fn: Callable[[], datetime] = lambda: NOW,
        sleep_fn: Callable[[float], None] = lambda seconds: None,
        max_ticks: int | None = None,
    ) -> tuple[int, str, str]:
        code = main(
            ["--file", str(self.path), *args],
            now_fn=now_fn,
            sleep_fn=sleep_fn,
            max_ticks=max_ticks,
        )
        out, err = self._capsys.readouterr()
        return code, out, err


def clock(*times: datetime) -> Callable[[], datetime]:
    """A fake clock that returns each given time once, in order."""
    it: Iterator[datetime] = iter(times)
    return lambda: next(it)


@pytest.fixture
def cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Cli:
    return Cli(tmp_path / "alarms.json", capsys)


def test_add_then_list_shows_resolved_times_sorted(cli: Cli) -> None:
    assert cli.run("add", "07:00", "--label", "Gym") == (
        0,
        "Alarm 1 set for 2026-12-12 07:00  Gym\n",  # 07:00 already passed: rolls to tomorrow
        "",
    )
    assert cli.run("add", "18:30")[1] == "Alarm 2 set for 2026-12-11 18:30\n"

    code, out, _ = cli.run("list")
    assert code == 0
    assert out.splitlines() == [
        "  2  2026-12-11 18:30",
        "  1  2026-12-12 07:00  Gym",
    ]


def test_list_with_no_alarms(cli: Cli) -> None:
    assert cli.run("list") == (0, "No alarms.\n", "")


def test_duplicate_is_rejected_but_other_label_is_allowed(cli: Cli) -> None:
    cli.run("add", "07:00", "--label", "Gym")

    code, out, err = cli.run("add", "07:00", "--label", "gym")
    assert (code, out) == (1, "")
    assert "already exists" in err
    assert len(load(cli.path).alarms) == 1

    assert cli.run("add", "07:00", "--label", "Work")[0] == 0


@pytest.mark.parametrize("bad", ["25:00", "abc", "7:30", ""])
def test_invalid_time_exits_1_without_touching_the_file(cli: Cli, bad: str) -> None:
    code, out, err = cli.run("add", bad)
    assert (code, out) == (1, "")
    assert err.startswith("error: Invalid time")
    assert "Traceback" not in err
    assert not cli.path.exists()


def test_remove_and_ids_are_not_reused(cli: Cli) -> None:
    cli.run("add", "07:00")
    cli.run("add", "08:00")

    assert cli.run("remove", "2") == (0, "Removed alarm 2\n", "")
    assert [a.id for a in load(cli.path).alarms] == [1]

    assert cli.run("add", "09:00")[1] == "Alarm 3 set for 2026-12-12 09:00\n"


def test_remove_unknown_id_and_corrupt_file_exit_1(cli: Cli) -> None:
    code, _, err = cli.run("remove", "42")
    assert (code, err) == (1, "error: no alarm with id 42\n")

    cli.path.write_text("{not json", encoding="utf-8")
    code, _, err = cli.run("list")
    assert code == 1
    assert "corrupt" in err
    assert cli.path.read_text(encoding="utf-8") == "{not json"


# --- run loop -------------------------------------------------------------


def test_run_fires_alarm_once_and_removes_it(cli: Cli) -> None:
    cli.run("add", "12:01", "--label", "Tea")  # fires at 12:01 today

    code, out, _ = cli.run(
        "run",
        now_fn=clock(
            NOW + timedelta(seconds=30),
            NOW + timedelta(seconds=60),  # due
            NOW + timedelta(seconds=90),  # must not fire again
        ),
        max_ticks=3,
    )

    assert code == 0
    assert out.count("ALARM") == 1
    assert "\aALARM 12:01  Tea\n" in out
    assert "(missed" not in out
    assert load(cli.path).alarms == []


def test_run_saves_removal_before_ringing(
    cli: Cli, monkeypatch: pytest.MonkeyPatch
) -> None:
    cli.run("add", "12:01")
    alarms_on_disk_when_ringing: list[list[Alarm]] = []
    monkeypatch.setattr(
        "alarm_clock.cli.ring",
        lambda alarm, now: alarms_on_disk_when_ringing.append(load(cli.path).alarms),
    )

    cli.run("run", now_fn=lambda: NOW + timedelta(minutes=1), max_ticks=1)

    assert alarms_on_disk_when_ringing == [[]]


def test_run_does_not_write_the_file_on_idle_ticks(
    cli: Cli, monkeypatch: pytest.MonkeyPatch
) -> None:
    cli.run("add", "18:00")  # far in the future
    saves: list[object] = []
    monkeypatch.setattr("alarm_clock.cli.save", lambda *args: saves.append(args))

    cli.run("run", max_ticks=3)

    assert saves == []


def test_run_picks_up_alarm_added_while_running(cli: Cli) -> None:
    sleeps: list[float] = []

    def add_alarm_during_first_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 1:  # as if added from another terminal
            cli.run("add", "12:01", "--label", "Late add")

    _, out, _ = cli.run(
        "run",
        now_fn=clock(NOW, NOW + timedelta(minutes=1)),
        sleep_fn=add_alarm_during_first_sleep,
        max_ticks=2,
    )

    assert "ALARM 12:01  Late add" in out
    assert load(cli.path).alarms == []


def test_run_flags_only_alarms_more_than_60s_late_as_missed(cli: Cli) -> None:
    save(
        cli.path,
        State(
            next_id=3,
            alarms=[
                Alarm(1, "11:58", "late", NOW - timedelta(seconds=61)),
                Alarm(2, "11:59", "recent", NOW - timedelta(seconds=59)),
            ],
        ),
    )

    _, out, _ = cli.run("run", max_ticks=1)

    assert "ALARM (missed, was due 2026-12-11 11:58)  late" in out
    assert "ALARM 11:59  recent" in out
    assert out.count("missed") == 1
    assert load(cli.path).alarms == []


def test_run_exits_cleanly_on_ctrl_c(cli: Cli) -> None:
    def interrupt(seconds: float) -> None:
        raise KeyboardInterrupt

    code, out, err = cli.run("run", sleep_fn=interrupt)

    assert (code, err) == (0, "")
    assert out.rstrip().endswith("Stopped.")
