# Readings of a sensor on a schedule

Write `{{SOLUTION_FILE}}`, a program that is started with `{{RUN}}` and runs
until it is stopped from outside. It works in the current directory, where
another program keeps the latest value of a sensor in `sensor.txt` and
replaces or removes that file at any moment. Your program only reads
`sensor.txt` and never prevents such a change between two readings.

## Every second: take a reading

Read `sensor.txt` and append one line to `readings.jsonl`:

- `{"seq": 1, "value": 21}` when the file holds a whole number: one or more of
  the digits 0 to 9, with a minus sign in front when it is negative (`-4`).
  Spaces and line ends (`\n` or `\r\n`) around the number are ignored.
- `{"seq": 1, "error": "bad reading"}` in every other case: the file holds
  something else (`oops`, `12.5`, `1_000`, `+5`, `1 2`, digits of another
  script, nothing at all), is missing at that moment or cannot be read (there
  is a directory with that name, for example). The program then goes on with
  the next reading.

`seq` is 1 in the first line and grows by one with every line, whether it has
a value or an error.

## Every three seconds: write a summary

Replace the content of `summary.json` with one JSON object:
`{"count": 4, "min": 21, "max": 30, "last": 30}`

- `count` is the number of lines written to `readings.jsonl` so far, error
  lines included.
- `min`, `max` and `last` are the smallest, the largest and the most recent
  value among those lines. Error lines have no value and do not matter here.
  All three are `null` when there is no value yet:
  `{"count": 1, "min": null, "max": null, "last": null}`

## Rules

- `readings.jsonl` and `summary.json` do not exist when the program starts. The
  program may be started more than once in the same directory, and each start
  begins from nothing: it relies on nothing that an earlier run left.
- Numbers are compared exactly; `21` and `21.0` are the same number.
- Each job runs for the first time either right after the start or one period
  later, as you prefer.
- `readings.jsonl` holds one JSON object per line, and every line ends with a
  line feed. Both files are read while your program runs, and your program is
  stopped without warning: each line and each summary must be on disk as soon
  as it is produced.
- The schedule need not be exact. What is measured: the first line is written
  within 30 seconds of the start. A new content of `sensor.txt` shows in a line
  within 4 seconds. Every line is counted in a summary at most 5 seconds later,
  and two summaries are at most 5 seconds apart.
  A summary counts at least the lines that are older than 1.5 seconds. The
  median interval between lines is between 0.6 and 1.6 seconds. In any stretch
  of `t` seconds `summary.json` is written at most `t / 3 + 2` times.

## Example

`sensor.txt` holds `21` for the first two readings, `30` for the third and
`oops` for the fourth. Then `readings.jsonl` is

    {"seq": 1, "value": 21}
    {"seq": 2, "value": 21}
    {"seq": 3, "value": 30}
    {"seq": 4, "error": "bad reading"}

and a summary written now is `{"count": 4, "min": 21, "max": 30, "last": 30}`.

Your program is checked on other data of the same shape.
