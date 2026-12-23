"""Split the records of signups.jsonl into valid.jsonl and rejected.jsonl."""

import json

COUNTRIES = ("IT", "FR", "DE", "ES")
PLANS = ("free", "pro", "team")


def valid_email(value):
    """One "@", something before it, a dot after it, and no space."""
    if not isinstance(value, str) or " " in value or value.count("@") != 1:
        return False
    local, domain = value.split("@")
    return local != "" and "." in domain


def valid_name(value):
    """A string of 1 to 50 characters once trimmed."""
    return isinstance(value, str) and 1 <= len(value.strip()) <= 50


def valid_age(value):
    """An integer in range; the exact type test keeps booleans out."""
    return type(value) is int and 18 <= value <= 120


# One rule per required field.
RULES = {
    "email": valid_email,
    "name": valid_name,
    "age": valid_age,
    "country": lambda value: value in COUNTRIES,
    "plan": lambda value: value in PLANS,
}


def errors_of(record):
    """Return the sorted names of the wrong fields, or ["json"]."""
    if not isinstance(record, dict):
        return ["json"]
    return sorted(
        field
        for field, is_valid in RULES.items()
        if field not in record or not is_valid(record[field])
    )


def parse(line):
    """Return the JSON value of a line, None when it is not JSON."""
    try:
        return json.loads(line)
    except (ValueError, RecursionError):
        return None


def write_lines(path, values):
    """Write one JSON value per line."""
    with open(path, "w", encoding="utf-8") as target:
        for value in values:
            target.write(json.dumps(value, ensure_ascii=False) + "\n")


def main():
    """Read the records, judge each and write both files."""
    with open("signups.jsonl", encoding="utf-8") as source:
        lines = source.read().split("\n")
    valid, rejected = [], []
    for number, line in enumerate(lines, start=1):
        # Empty lines are skipped, after they have been numbered.
        if not line:
            continue
        record = parse(line)
        errors = errors_of(record)
        if errors:
            rejected.append({"line": number, "errors": errors})
        else:
            valid.append(record)
    write_lines("valid.jsonl", valid)
    write_lines("rejected.jsonl", rejected)


if __name__ == "__main__":
    main()
