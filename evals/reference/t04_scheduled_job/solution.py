"""Reference solution of t04_scheduled_job: two periodic jobs in one loop."""

import json
import re
import time
from pathlib import Path

READING_PERIOD = 1.0
SUMMARY_PERIOD = 3.0

records = []  # every record written so far


def read_sensor():
    """Return the whole number in sensor.txt; raise when there is none."""
    # Only spaces and line ends may surround the number, no other white space.
    text = Path("sensor.txt").read_text(encoding="utf-8").strip(" \r\n")
    # int() alone would also accept +5, 1_000 and digits of other scripts.
    if not re.fullmatch(r"-?[0-9]+", text):
        raise ValueError("not a whole number")
    return int(text)


def take_reading():
    """Append one record to readings.jsonl."""
    seq = len(records) + 1
    try:
        record = {"seq": seq, "value": read_sensor()}
    except (OSError, ValueError):
        record = {"seq": seq, "error": "bad reading"}
    # Closing the file hands the line over to the system at once.
    with open("readings.jsonl", "a", encoding="utf-8") as out:
        out.write(json.dumps(record) + "\n")
    records.append(record)


def write_summary():
    """Replace summary.json with a summary of the records so far."""
    values = [record["value"] for record in records if "value" in record]
    summary = {
        "count": len(records),
        "min": min(values, default=None),
        "max": max(values, default=None),
        "last": values[-1] if values else None,
    }
    Path("summary.json").write_text(json.dumps(summary), encoding="utf-8")


def main():
    """Run each job when it is due, for ever."""
    next_reading = next_summary = time.monotonic()
    while True:
        if time.monotonic() >= next_reading:
            take_reading()
            next_reading += READING_PERIOD
        if time.monotonic() >= next_summary:
            write_summary()
            next_summary += SUMMARY_PERIOD
        time.sleep(0.02)


if __name__ == "__main__":
    main()
