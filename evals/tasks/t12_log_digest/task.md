# Digest of an application log

Write a program in `{{SOLUTION_FILE}}` that reads `app.log` and writes
`digest.json`. It is started with `{{RUN}}` in the directory that holds
`app.log`, and must exit with status 0.

## Input

`app.log` is a UTF-8 text file without empty lines. Each line is one of:

- An entry: `<timestamp> <LEVEL> <component>: <message>`, with single spaces
  as shown. The timestamp looks like `2026-03-01T10:15:02Z` (always a real
  date and time). `LEVEL` is `DEBUG`, `INFO`, `WARN` or `ERROR`. The component
  is one or more characters, none of them a space or a colon. The message is
  the rest of the line, is not empty, and may itself hold colons.
- A continuation of the previous entry: a line that starts with a space or a
  tab. It is ignored, whatever it holds.
- A malformed line: any other line.

Entries are not in time order.

## Output

`digest.json` is a JSON object with exactly these keys:

- `entries`: the number of entries.
- `malformed`: the number of malformed lines.
- `levels`: an object with exactly the keys `DEBUG`, `INFO`, `WARN` and
  `ERROR`, each the number of entries of that level (0 if there is none).
- `first` and `last`: the earliest and the latest timestamp of all entries,
  written as in the log.
- `top_error_components`: a list of at most three objects with the keys
  `component` and `errors` (its number of `ERROR` entries), for the components
  with the most `ERROR` entries: most errors first, equal numbers by component
  name A to Z. Components without an `ERROR` entry are not listed.
- `error_messages`: the messages of the `ERROR` entries, each with every run
  of digits `0`-`9` replaced by `<n>`; then without duplicates, and sorted by
  Unicode code point (so upper case comes before lower case).

## Example

    2026-03-01T10:15:02Z INFO api: started
    2026-03-01T10:14:00Z ERROR db: no reply after 30 s
        while connecting
    2026-03-01T10:16:00Z ERROR db: no reply after 120 s
    oops

gives

    {"entries": 3, "malformed": 1,
     "levels": {"DEBUG": 0, "INFO": 1, "WARN": 0, "ERROR": 2},
     "first": "2026-03-01T10:14:00Z", "last": "2026-03-01T10:16:00Z",
     "top_error_components": [{"component": "db", "errors": 2}],
     "error_messages": ["no reply after <n> s"]}

Your program is checked on other data of the same shape.
