from datetime import datetime
from pathlib import Path

import pytest

from alarm_clock.core import Alarm
from alarm_clock.storage import ENV_VAR, State, StorageError, default_path, load, save


def make_alarm(id: int, label: str = "") -> Alarm:
    return Alarm(id=id, time="07:00", label=label, fire_at=datetime(2026, 12, 12, 7, 0))


def test_missing_file_gives_empty_state(tmp_path: Path) -> None:
    path = tmp_path / "alarms.json"
    assert load(path) == State(next_id=1, alarms=[])
    assert not path.exists()  # loading never creates the file


def test_round_trip_is_atomic_and_leaves_no_temp_files(tmp_path: Path) -> None:
    path = tmp_path / "alarms.json"
    state = State(next_id=3, alarms=[make_alarm(1, "Gym"), make_alarm(2)])

    save(path, state)
    save(path, state)  # overwriting an existing file must also work

    assert load(path) == state
    assert [p.name for p in tmp_path.iterdir()] == ["alarms.json"]


@pytest.mark.parametrize(
    "content",
    [
        "{not json",  # corrupt JSON
        "",  # empty file
        "[]",  # wrong top-level type
        '{"alarms": []}',  # missing next_id
        '{"next_id": "1", "alarms": []}',  # wrong type
        '{"next_id": 1, "alarms": [{"id": 1}]}',  # incomplete alarm
        '{"next_id": 1, "alarms": [{"id": 1, "time": "07:00", "label": "", '
        '"fire_at": "2026-12-12T07:00:00"}]}',  # next_id would reuse id 1
    ],
)
def test_corrupt_or_wrong_shape_raises_and_leaves_file_intact(
    tmp_path: Path, content: str
) -> None:
    path = tmp_path / "alarms.json"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(StorageError):
        load(path)

    assert path.read_text(encoding="utf-8") == content


def test_ids_are_not_reused_after_remove(tmp_path: Path) -> None:
    path = tmp_path / "alarms.json"
    save(path, State(next_id=3, alarms=[make_alarm(1), make_alarm(2)]))

    state = load(path)
    state.alarms = [a for a in state.alarms if a.id != 2]  # remove the highest id
    save(path, state)

    reloaded = load(path)
    assert [a.id for a in reloaded.alarms] == [1]
    assert reloaded.next_id == 3  # counter persisted, not recomputed from max(id) + 1


def test_default_path_honours_env_var(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(ENV_VAR, str(tmp_path / "custom.json"))
    assert default_path() == tmp_path / "custom.json"

    monkeypatch.delenv(ENV_VAR)
    assert default_path() == Path.home() / ".alarm_clock.json"
