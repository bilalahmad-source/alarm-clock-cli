from datetime import datetime
from pathlib import Path

import pytest

from alarm_clock.cli import main
from alarm_clock.storage import load

NOW = datetime(2026, 12, 11, 12, 0, 0)


class Cli:
    """Runs the CLI against a temp alarm file with a fixed clock."""

    def __init__(self, path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        self.path = path
        self._capsys = capsys

    def run(self, *args: str) -> tuple[int, str, str]:
        code = main(["--file", str(self.path), *args], now_fn=lambda: NOW)
        out, err = self._capsys.readouterr()
        return code, out, err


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
