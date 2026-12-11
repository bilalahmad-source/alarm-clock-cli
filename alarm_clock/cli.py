"""Command-line interface: add, list, remove."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from alarm_clock.core import Alarm, is_duplicate, next_occurrence, parse_time
from alarm_clock.storage import StorageError, default_path, load, save

Clock = Callable[[], datetime]


class CliError(Exception):
    """A user-facing error: printed to stderr, exit code 1."""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="alarm-clock", description="A simple CLI alarm clock.")
    parser.add_argument(
        "--file", type=Path, help="alarm file (default: $ALARM_CLOCK_FILE or ~/.alarm_clock.json)"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    add = commands.add_parser("add", help="add an alarm")
    add.add_argument("time", help="24h time, HH:MM")
    add.add_argument("--label", default="", help="optional label")

    commands.add_parser("list", help="list pending alarms")

    remove = commands.add_parser("remove", help="remove an alarm by id")
    remove.add_argument("id", type=int, help="alarm id, as shown by 'list'")
    return parser


def main(argv: Sequence[str] | None = None, now_fn: Clock = datetime.now) -> int:
    args = build_parser().parse_args(argv)
    path: Path = args.file or default_path()
    try:
        if args.command == "add":
            cmd_add(path, args.time, args.label, now_fn())
        elif args.command == "list":
            cmd_list(path)
        else:
            cmd_remove(path, args.id)
    except (CliError, StorageError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def cmd_add(path: Path, time_text: str, label: str, now: datetime) -> None:
    try:
        hour, minute = parse_time(time_text)
    except ValueError as exc:
        raise CliError(str(exc)) from exc
    time = f"{hour:02d}:{minute:02d}"

    state = load(path)
    if is_duplicate(state.alarms, time, label):
        raise CliError(f"an alarm at {time} with label {label!r} already exists")

    alarm = Alarm(state.next_id, time, label, next_occurrence(hour, minute, now))
    state.alarms.append(alarm)
    state.next_id += 1
    save(path, state)
    print(f"Alarm {alarm.id} set for {alarm.fire_at:%Y-%m-%d %H:%M}{_label_suffix(alarm)}")


def cmd_list(path: Path) -> None:
    alarms = sorted(load(path).alarms, key=lambda a: (a.fire_at, a.id))
    if not alarms:
        print("No alarms.")
        return
    for alarm in alarms:
        print(f"{alarm.id:>3}  {alarm.fire_at:%Y-%m-%d %H:%M}{_label_suffix(alarm)}")


def cmd_remove(path: Path, alarm_id: int) -> None:
    state = load(path)
    remaining = [a for a in state.alarms if a.id != alarm_id]
    if len(remaining) == len(state.alarms):
        raise CliError(f"no alarm with id {alarm_id}")
    state.alarms = remaining  # next_id is deliberately untouched: ids are never reused
    save(path, state)
    print(f"Removed alarm {alarm_id}")


def _label_suffix(alarm: Alarm) -> str:
    return f"  {alarm.label}" if alarm.label else ""
