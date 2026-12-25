# Validate signup records

Write a program in `{{SOLUTION_FILE}}` that splits the records of
`signups.jsonl` into accepted and rejected ones. It is started with `{{RUN}}`
in the directory that holds `signups.jsonl`, and must exit with status 0.
A run that takes more than 10 seconds fails.

## Input

`signups.jsonl` is a UTF-8 file that should hold one JSON object per line.
Lines are numbered from 1. Empty lines are skipped, but they still count.

## Rules

A record is valid when all five fields below are present and correct:

- `email`: a string with exactly one `@`, at least one character before it, at
  least one dot in the part after it, and no space anywhere. These are the
  only conditions.
- `name`: a string that has 1 to 50 characters (not bytes) once the spaces at
  its start and end are removed.
- `age`: an integer from 18 to 120. `true`, `false`, a string such as `"30"`
  and a number with a fraction such as `30.5` are not integers.
- `country`: exactly one of `IT`, `FR`, `DE`, `ES`.
- `plan`: exactly one of `free`, `pro`, `team`.

A record may have other fields; they are allowed and are not checked.
A missing field is an error on that field.
A line that is not a JSON object (broken JSON, a list, a number, a string,
`null`) is rejected with the single error `json`.

## Output

Write both files as UTF-8, one JSON object per line (JSON Lines), in the order
of the input.

- `valid.jsonl`: the valid records, unchanged: the same fields with the same
  values, other fields included, and `name` not trimmed.
- `rejected.jsonl`: for each rejected line, an object with exactly the keys
  `line` (its line number) and `errors` (the list of the names of all the
  fields that are wrong, sorted A to Z, or `["json"]`).

## Example

Input (the second line is empty):

    {"email": "eva@post.de", "name": " Eva ", "age": 30, "country": "DE", "plan": "pro"}

    {"email": "eva@post", "name": "Eva", "age": "30", "country": "DE", "plan": "pro"}
    [1, 2]

`valid.jsonl`:

    {"email": "eva@post.de", "name": " Eva ", "age": 30, "country": "DE", "plan": "pro"}

`rejected.jsonl`:

    {"line": 3, "errors": ["age", "email"]}
    {"line": 4, "errors": ["json"]}

Your program is checked on other data of the same shape.
