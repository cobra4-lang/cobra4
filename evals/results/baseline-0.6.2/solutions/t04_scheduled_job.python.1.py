"""Record a sensor value every second and summarise the readings every three.

Runs until it is stopped from outside. All files live in the current directory.
"""

import json
import os
import re
import sys
import time

SENSOR = "sensor.txt"
READINGS = "readings.jsonl"
SUMMARY = "summary.json"
SUMMARY_TMP = "summary.json.tmp"

READ_PERIOD = 1.0
SUMMARY_PERIOD = 3.0

# Only ASCII digits with an optional minus sign, surrounded by spaces and
# line ends (LF or CRLF). Matching bytes keeps other scripts' digits out.
NUMBER = re.compile(rb"(?: |\r?\n)*(-?[0-9]+)(?: |\r?\n)*")


def read_sensor():
    """Return the sensor value as an int, or None for any bad reading.

    The file is closed again at once so that its owner can replace or remove
    it between two readings.
    """
    try:
        with open(SENSOR, "rb") as handle:
            content = handle.read()
    except OSError:
        return None
    match = NUMBER.fullmatch(content)
    return int(match.group(1)) if match else None


class Statistics:
    """Running totals over all readings of this run."""

    def __init__(self):
        self.count = 0
        self.minimum = None
        self.maximum = None
        self.last = None

    def add(self, value):
        """Count one line; None (an error line) leaves the values untouched."""
        self.count += 1
        if value is None:
            return
        self.minimum = value if self.minimum is None else min(self.minimum, value)
        self.maximum = value if self.maximum is None else max(self.maximum, value)
        self.last = value

    def as_dict(self):
        """Return the content of the summary file."""
        return {
            "count": self.count,
            "min": self.minimum,
            "max": self.maximum,
            "last": self.last,
        }


def sync(handle):
    """Push buffered data of an open file through to the disk."""
    handle.flush()
    os.fsync(handle.fileno())


def take_reading(log, stats):
    """Read the sensor once and append the resulting line to the log."""
    value = read_sensor()
    stats.add(value)
    record = {"seq": stats.count}
    if value is None:
        record["error"] = "bad reading"
    else:
        record["value"] = value
    log.write(json.dumps(record) + "\n")
    sync(log)


def write_summary(stats):
    """Atomically replace the summary file; return False if that failed.

    Writing to a temporary file first means a reader never sees a partial
    summary. On Windows the rename fails while a reader holds the target open,
    so it is retried briefly.
    """
    try:
        with open(SUMMARY_TMP, "w", encoding="ascii", newline="\n") as handle:
            handle.write(json.dumps(stats.as_dict()) + "\n")
            sync(handle)
        for _ in range(20):
            try:
                os.replace(SUMMARY_TMP, SUMMARY)
                return True
            except PermissionError:
                time.sleep(0.01)
    except OSError as error:
        print(f"cannot write summary: {error}", file=sys.stderr)
    return False


def main():
    """Run both jobs on their schedules, forever."""
    # Sensor values may have any number of digits.
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)

    # Start from nothing: discard whatever an earlier run left behind.
    for leftover in (SUMMARY, SUMMARY_TMP):
        try:
            os.remove(leftover)
        except FileNotFoundError:
            pass

    stats = Statistics()
    with open(READINGS, "w", encoding="ascii", newline="\n") as log:
        next_read = time.monotonic()
        next_summary = next_read + SUMMARY_PERIOD
        while True:
            now = time.monotonic()
            if now >= next_read:
                take_reading(log, stats)
                # Skip missed slots instead of catching up in a burst.
                next_read = max(next_read + READ_PERIOD, time.monotonic())
            if time.monotonic() >= next_summary:
                if write_summary(stats):
                    next_summary = time.monotonic() + SUMMARY_PERIOD
                else:
                    next_summary = time.monotonic() + READ_PERIOD
            pause = min(next_read, next_summary) - time.monotonic()
            if pause > 0:
                time.sleep(pause)


if __name__ == "__main__":
    main()
