"""Command-line interface: add, list, remove."""

from __future__ import annotations

import argparse
import sys
import time as time_module
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from alarm_clock.core import (
    Alarm,
    due_alarms,
    is_duplicate,
    is_missed,
    next_occurrence,
    parse_time,
)
from alarm_clock.storage import StorageError, default_path, load, save

Clock = Callable[[], datetime]
Sleeper = Callable[[float], None]

TICK_SECONDS = 1.0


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

    commands.add_parser("run", help="watch the alarm file and ring alarms (Ctrl+C to stop)")
    return parser


def main(
    argv: Sequence[str] | None = None,
    now_fn: Clock = datetime.now,
    sleep_fn: Sleeper = time_module.sleep,
    max_ticks: int | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    path: Path = args.file or default_path()
    try:
        if args.command == "add":
            cmd_add(path, args.time, args.label, now_fn())
        elif args.command == "list":
            cmd_list(path)
        elif args.command == "remove":
            cmd_remove(path, args.id)
        else:
            cmd_run(path, now_fn, sleep_fn, max_ticks)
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


def cmd_run(path: Path, now_fn: Clock, sleep_fn: Sleeper, max_ticks: int | None) -> None:
    print("Watching for alarms. Press Ctrl+C to stop.", flush=True)
    ticks = 0
    try:
        while max_ticks is None or ticks < max_ticks:
            tick(path, now_fn())
            ticks += 1
            sleep_fn(TICK_SECONDS)
    except KeyboardInterrupt:
        print("\nStopped.")


def tick(path: Path, now: datetime) -> None:
    """One pass: reload the file, and fire whatever is due.

    Fired alarms are removed and saved *before* ringing, so a crash or Ctrl+C
    while ringing can never make one fire twice. Nothing is written unless an
    alarm fired, which keeps the window for racing with a concurrent `add` small.
    """
    state = load(path)
    due = sorted(due_alarms(state.alarms, now), key=lambda a: (a.fire_at, a.id))
    if not due:
        return
    fired_ids = {a.id for a in due}
    state.alarms = [a for a in state.alarms if a.id not in fired_ids]
    save(path, state)
    for alarm in due:
        ring(alarm, now)


def ring(alarm: Alarm, now: datetime) -> None:
    """Terminal bell plus a message; flagged '(missed)' if more than 60s late."""
    if is_missed(alarm, now):
        message = f"ALARM (missed, was due {alarm.fire_at:%Y-%m-%d %H:%M})"
    else:
        message = f"ALARM {alarm.time}"
    print(f"\a{message}{_label_suffix(alarm)}", flush=True)


def _label_suffix(alarm: Alarm) -> str:
    return f"  {alarm.label}" if alarm.label else ""
