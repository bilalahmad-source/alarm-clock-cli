"""JSON persistence for alarms. Atomic writes; never overwrites a corrupt file."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from alarm_clock.core import Alarm

ENV_VAR = "ALARM_CLOCK_FILE"


class StorageError(Exception):
    """The alarm file could not be read, parsed, or written."""


@dataclass
class State:
    next_id: int = 1
    alarms: list[Alarm] = field(default_factory=list)


def default_path() -> Path:
    override = os.environ.get(ENV_VAR)
    return Path(override) if override else Path.home() / ".alarm_clock.json"


def load(path: Path) -> State:
    """Read state from `path`. A missing file is an empty state."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return State()
    except (OSError, ValueError) as exc:
        raise StorageError(f"Cannot read {path}: {exc}") from exc
    try:
        return _state_from_data(json.loads(text))
    except (ValueError, TypeError, KeyError) as exc:
        raise StorageError(f"{path} is corrupt: {exc}") from exc


def save(path: Path, state: State) -> None:
    """Atomically write state: temp file in the same directory, then os.replace."""
    payload = json.dumps(_state_to_data(state), indent=2)
    tmp_name = ""
    try:
        fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as tmp:
            tmp.write(payload)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp_name, path)
    except OSError as exc:
        if tmp_name:
            Path(tmp_name).unlink(missing_ok=True)
        raise StorageError(f"Cannot write {path}: {exc}") from exc


def _state_to_data(state: State) -> dict[str, Any]:
    return {"next_id": state.next_id, "alarms": [_alarm_to_data(a) for a in state.alarms]}


def _alarm_to_data(alarm: Alarm) -> dict[str, Any]:
    return {
        "id": alarm.id,
        "time": alarm.time,
        "label": alarm.label,
        "fire_at": alarm.fire_at.isoformat(),
    }


def _state_from_data(data: Any) -> State:
    if not isinstance(data, dict):
        raise ValueError("top level must be an object")
    next_id, raw_alarms = data["next_id"], data["alarms"]
    if not _is_int(next_id) or not isinstance(raw_alarms, list):
        raise ValueError('"next_id" must be an integer and "alarms" a list')
    alarms = [_alarm_from_data(item) for item in raw_alarms]
    if any(a.id >= next_id for a in alarms):
        raise ValueError('"next_id" must be greater than every alarm id')
    return State(next_id=next_id, alarms=alarms)


def _alarm_from_data(item: Any) -> Alarm:
    if not isinstance(item, dict):
        raise ValueError("each alarm must be an object")
    alarm_id, time, label, fire_at = item["id"], item["time"], item["label"], item["fire_at"]
    if not (_is_int(alarm_id) and isinstance(time, str) and isinstance(label, str)):
        raise ValueError("alarm fields have the wrong types")
    if not isinstance(fire_at, str):
        raise ValueError('"fire_at" must be an ISO datetime string')
    return Alarm(id=alarm_id, time=time, label=label, fire_at=datetime.fromisoformat(fire_at))


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)
