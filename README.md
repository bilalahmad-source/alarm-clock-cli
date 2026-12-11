# alarm-clock-cli

A small command-line alarm clock. Python 3.12+, standard library only (pytest for tests).

Alarms are stored in a JSON file. A foreground `run` process watches that file and rings
when an alarm is due, so you can `add`, `list` and `remove` from another terminal while it runs.

## Usage

```
python -m alarm_clock add 07:30 --label "Gym"   # 24h HH:MM, label optional
python -m alarm_clock list
python -m alarm_clock remove 1
python -m alarm_clock run                        # keep this open; Ctrl+C to stop
```

Typical session, with two terminals:

```
# terminal 1
$ python -m alarm_clock run
Watching for alarms. Press Ctrl+C to stop.

# terminal 2
$ python -m alarm_clock add 07:30 --label Gym
Alarm 1 set for 2026-12-12 07:30  Gym

# terminal 1, at 07:30
ALARM 07:30  Gym
```

`run` rings with the terminal bell (`\a`) plus a printed message. There are no audio files.

### Behaviour

- **Time format:** strict 24h `HH:MM` (`07:30`, not `7:30`). Invalid input exits with code 1.
- **Past times roll forward:** if the time has already passed today (or is exactly now), the alarm is
  set for tomorrow. `add` prints the resolved date and time.
- **Duplicates are rejected:** same `HH:MM` and same label (case-insensitive). The same time with a
  different label is allowed.
- **One-shot:** when an alarm fires it is removed from the file, so it cannot fire twice.
- **Ids are never reused,** even after `remove`.
- **Missed alarms:** if `run` was not open when an alarm came due, it rings as soon as `run` starts.
  It is marked `(missed, was due ...)` when it is more than 60 seconds late.
- **Errors** (invalid time, duplicate, unknown id, corrupt file) go to stderr with exit code 1.
  A corrupt alarm file is never overwritten.

### Alarm file

Default location is `~/.alarm_clock.json`. Override it with the `ALARM_CLOCK_FILE` environment
variable, or per command with `--file` (placed before the subcommand):

```
python -m alarm_clock --file ./alarms.json list
```

## Design notes

- `alarm_clock/core.py`: pure logic (parsing, next occurrence, duplicates, due/missed). The current
  time is always passed in as `now`, so nothing in it reads the clock.
- `alarm_clock/storage.py`: JSON load/save. Saves write a temp file in the same directory and then
  `os.replace`, so another terminal never reads a half-written file.
- `alarm_clock/cli.py`: argparse commands and the `run` loop. The clock, sleep function and tick
  count are injectable, so tests run instantly.
- `run` ticks once per second and reloads the file every tick. When alarms are due it removes them
  and saves **before** ringing, so a crash or Ctrl+C mid-ring can never cause a double fire. It
  writes the file only on ticks where something fired.

## Tests

```
pip install pytest
python -m pytest
```

## Known limitations

- **Alarms only ring while `run` is open.** There is no background daemon.
- **Read-modify-write race:** if `add` or `remove` saves at the same instant `run` saves a fired
  alarm, one change can overwrite the other. The window is tiny because `run` writes only when an
  alarm fires, and there is no file locking.
- **A read error stops `run`.** On Windows, reading the file at the exact moment another process
  replaces it can fail with a permission error, which ends `run` with an error. Restart it.
- Local time only: no time zones, and no DST handling.

## Future work

- Run in the background (daemon, Windows Task Scheduler, or a service).
- Repeating alarms (daily, weekdays).
- Snooze.
- Audio and desktop notifications.
- File locking, and retrying transient read errors in `run`.
- 12-hour input and relative times such as `in 10m`.
