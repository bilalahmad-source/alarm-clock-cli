# Alarm Clock CLI: Requirements, Design and Implementation Plan

Constraints: Python 3.12, CLI only, no web UI, no database, standard library preferred, pytest for tests. Timebox: 30 minutes.

## 1. Requirements and scope

### User stories
1. **Set:** set an alarm for a time (`HH:MM`, optional label).
2. **Ring:** when the time arrives, the program alerts the user (terminal bell and printed message).
3. **List:** list pending alarms with id, time and label.
4. **Delete:** cancel an alarm by id.
5. **Persist:** alarms live in a JSON file, so `add`, `list` and `remove` work from another terminal while `run` is active.

### MUST (about 15 minutes of coding)
- `add`, `list`, `remove` and `run` subcommands (argparse).
- Pure core logic with an injectable clock, so tests never sleep.
- Time parsing and validation (24h `HH:MM`).
- Foreground `run` loop that ticks once per second, reloads the file every tick, rings, and exits cleanly on Ctrl+C.
- JSON file storage in one module, with the path overridable for tests.

### OUT OF SCOPE (listed under "Future work" in the README)
- Background daemon, OS service or Task Scheduler.
- Repeat or daily alarms (one-shot only).
- Snooze.
- Audio files or custom sounds, OS notifications.
- Time zones and DST.
- File locking (the read-modify-write race is accepted and documented).
- Multi-user support, config files, TUI.

## 2. Decisions

1. **Foreground only.** An alarm rings only while `run` is open. No daemon, no Task Scheduler.
2. **Shared JSON file.** Alarms live in a JSON file. `run` reloads it every tick, so `add`, `list` and `remove` from another terminal take effect without restarting `run`.
3. **One-shot only.** Once an alarm fires it is removed from the file, so it cannot fire twice. No repeat or daily alarms.
4. **Ring means** terminal bell (`\a`) plus a printed message. No audio files.
5. **Past times roll** to the next occurrence (tomorrow) with no error. A time exactly equal to now also rolls to tomorrow.
6. **Duplicates are rejected** with a clear error (same `HH:MM` and same label, label compared case-insensitively).
7. **Remove and save before ringing.** `run` removes a fired alarm from the file and saves it *before* ringing. A crash or Ctrl+C during the ring can then never cause a second fire.
8. **Save only when something fired.** `run` writes the file only on ticks where at least one alarm fired. Idle ticks are read-only, which shrinks the read-modify-write race with a concurrent `add`.
9. **Missed alarms.** An alarm whose `fire_at` is more than 60 seconds in the past when it is detected is labelled "missed" in the message. It still rings immediately. Within 60 seconds it is treated as a normal ring.
10. **Errors** go to stderr with exit code 1 and no traceback (invalid time, duplicate, unknown id, corrupt file).

## 3. Design

### Layout
- `alarm_clock/`
  - `core.py`: pure logic
  - `storage.py`: JSON I/O
  - `cli.py`: argparse and the run loop
  - `__main__.py`
- `tests/`: `test_core.py`, `test_storage.py`, `test_cli.py`
- `README.md` with usage and a "Future work" section
- `docs/plan.md`: this document

### Data model
- `Alarm` is a frozen dataclass with `id` (int), `time` (`"HH:MM"`), `label` (str) and `fire_at` (ISO datetime, resolved at creation).
- Storing the resolved `fire_at` means rollover happens once, at `add`. `run` only compares `now >= fire_at`.
- File format: `{"next_id": N, "alarms": [...]}`. `next_id` is a monotonic counter, so ids are never reused after removal.

### core.py (pure, no I/O, clock injected)
- `parse_time(str) -> (hour, minute)`: 24h `HH:MM`, raises `ValueError` with a clear message.
- `next_occurrence(hour, minute, now) -> datetime`: today if strictly in the future, otherwise tomorrow.
- `is_duplicate(alarms, time, label)`: same `HH:MM` and same label (case-insensitive).
- `due_alarms(alarms, now)`: alarms with `fire_at <= now`.
- `is_missed(alarm, now)`: true if `now - fire_at > 60s`.

### storage.py
- `load(path)`: a missing file gives an empty state. Corrupt JSON raises `StorageError` and the file is never overwritten.
- `save(path, state)`: writes a temp file in the same directory, then `os.replace` (atomic, so other terminals never read a half-written file).
- Default path is `~/.alarm_clock.json`, overridable by `--file` or the `ALARM_CLOCK_FILE` env var. Tests use `tmp_path`.

### cli.py
- Subcommands: `add HH:MM [--label]`, `list`, `remove ID`, `run`.
- `main(argv)` returns an exit code, so tests call it directly.
- `add` prints the resolved date and time, for example "Alarm 3 set for 2026-12-12 07:00".
- `list` shows id, fire time and label, sorted by `fire_at`.
- `run` loop, once per tick (1s):
  1. Reload the file.
  2. Find due alarms. If none, do nothing else (no write).
  3. If at least one is due: remove all due alarms from the state and save the file.
  4. Only then ring each one: print `\a` and the message, with "(missed)" if more than 60s late.
- `run` catches `KeyboardInterrupt` and exits with code 0.
- The loop takes injectable `now_fn`, `sleep_fn` and `max_ticks`, so tests run instantly.

### Known limitations
- A read-modify-write race between `add` in one terminal and a firing `run` in another is possible but has a very small window, because `run` writes only when something fires. It is documented, not locked.
- Alarms do not ring if `run` is not open. They fire as "missed" (if over 60s late) the next time `run` starts.

## 4. Implementation plan (5 steps, about 25 minutes)

1. **Scaffold and core logic (~6 min).**
   Create the package, `Alarm`, `parse_time`, `next_occurrence`, `is_duplicate`, `due_alarms`, `is_missed`.
   Tests: valid and invalid times, past, future and exactly-now rollover, midnight wrap, duplicates, due and not due, missed threshold (59s vs 61s).

2. **Storage (~4 min).**
   `load` and `save` with atomic write, `next_id` counter and `StorageError`.
   Tests: missing file, round trip, corrupt JSON raises and leaves the file intact, ids not reused after remove.

3. **CLI: add, list, remove (~6 min).**
   argparse wiring, `main(argv)` returning an exit code, errors to stderr.
   Tests with `capsys` and `tmp_path`: add then list, duplicate rejected, remove unknown id, invalid time gives exit 1.

4. **CLI: run loop (~6 min).**
   Tick loop with injected clock, sleep and `max_ticks`; reload each tick; remove and save before ringing; save only when something fired; Ctrl+C handling.
   Tests with a fake clock:
   - the alarm fires once and is gone from the file
   - the file is saved before the bell is emitted
   - idle ticks do not write the file
   - an alarm added mid-run is picked up
   - a late alarm is labelled "missed" and a recent one is not
   - `\a` appears in the output

5. **Polish and README (~3 min).**
   Usage examples, "Future work" list (daemon or Task Scheduler, repeat, snooze, audio, file locking), known race note. Run the full pytest suite, then a manual two-terminal smoke test (`run` in one, `add` in the other).

**Cut line:** if behind at minute 20, shrink step 5 to a minimal README and keep steps 1 to 4.
