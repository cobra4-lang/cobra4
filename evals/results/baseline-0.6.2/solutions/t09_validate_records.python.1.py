"""Split the records of signups.jsonl into valid.jsonl and rejected.jsonl."""

import json
import sys

# Allowed values of the two enumerated fields.
COUNTRIES = ("IT", "FR", "DE", "ES")
PLANS = ("free", "pro", "team")


def valid_email(value):
    """One '@', a non-empty local part, a dot after the '@', and no spaces."""
    if not isinstance(value, str) or value.count("@") != 1 or " " in value:
        return False
    local, domain = value.split("@")
    return bool(local) and "." in domain


def valid_name(value):
    """A string of 1 to 50 characters once surrounding spaces are removed."""
    return isinstance(value, str) and 1 <= len(value.strip(" ")) <= 50


def valid_age(value):
    """A true integer (bool is excluded) between 18 and 120."""
    return type(value) is int and 18 <= value <= 120


# Field name to validation function; every field is mandatory.
CHECKS = {
    "email": valid_email,
    "name": valid_name,
    "age": valid_age,
    "country": lambda value: value in COUNTRIES,
    "plan": lambda value: value in PLANS,
}


def reject_constant(token):
    """NaN and Infinity are accepted by Python but are not JSON."""
    raise ValueError("not JSON: " + token)


def errors_of(raw):
    """Return the sorted list of errors of one line given as bytes."""
    try:
        record = json.loads(raw.decode("utf-8"), parse_constant=reject_constant)
    except (ValueError, RecursionError):
        return ["json"]
    if not isinstance(record, dict):
        return ["json"]
    # A missing field fails in the same way as a wrong one.
    return sorted(
        field
        for field, check in CHECKS.items()
        if field not in record or not check(record[field])
    )


def main():
    """Read the input once and write both output files in input order."""
    # Very long integers are legal JSON, so lift the conversion limit.
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)

    with open("signups.jsonl", "rb") as source:
        data = source.read()
    # Tolerate a byte order mark at the start of the file.
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]

    with open("valid.jsonl", "wb") as valid, open("rejected.jsonl", "wb") as rejected:
        # Split on newline only: other Unicode separators may occur in strings.
        for number, line in enumerate(data.split(b"\n"), start=1):
            line = line.rstrip(b"\r")
            if not line:
                continue
            errors = errors_of(line)
            if errors:
                entry = json.dumps({"line": number, "errors": errors})
                rejected.write(entry.encode("utf-8") + b"\n")
            else:
                # Copy the original text so that no value is altered.
                valid.write(line + b"\n")


if __name__ == "__main__":
    main()
