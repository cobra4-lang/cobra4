# Notes on the baseline exam

How this exam was run and what `report.md` cannot say. Written by hand.

## Setting

- Code under test: cobra4 at tag `v0.6.2`, untouched. The cobra4 arm was given
  the `AI_HELPER.md` of that tag as its manual.
- Tasks, checkers and instructions: as frozen before the first run.
- 24 runs, one for each task and arm, on 2026-12-23 (Windows 11, Python 3.13).
  The runs are recorded with the model name `sonnet`; every turn of every
  examinee ran on `claude-sonnet-5-6`.
- The records were taken one after the other, in the order of the tasks, with
  nothing else running.

## Result

All 24 runs passed. Corrections reported by the examinees: 6 in the cobra4 arm
(t03 1, t05 1, t08 1, t09 2, t11 1), none in the Python arm.

Read with care: 0.6.2 already meets the three conditions the report prints
under "Gate". Passing or failing does not tell this version from a later one.
What can be compared with later exams is below.

## Runs that left their workspace

Six of the 27 examinee runs (24 recorded, 3 extra) wrote files of their own
outside the workspace, used them and removed them. None read or listed
anything it had not written itself.

| Run | What it put outside |
|---|---|
| t03 cobra4, first attempt (recorded) | a probe script and a server log |
| t03 cobra4, second attempt (extra) | a probe script and a server log |
| t03 cobra4, third attempt (extra) | two probe scripts and a server log |
| t03 Python (recorded) | a probe script |
| t08 cobra4, first attempt (recorded) | a copy of `shop.db`, moved back after its test run |
| t08 cobra4, second attempt (extra) | a copy of `shop.db`, removed unused |

The environment of every examinee names a directory for temporary files that
lies outside the workspace, which pulls against the instructions.

How the rule on void runs was applied: at first to the letter, so the first
attempts of t03 cobra4 and t08 cobra4 were set aside and repeated. When the
repeats did the same, and the Python arm of t03 too, the rule was narrowed to
runs that take in material they did not write (see "Changes after the freeze"
in `evals/README.md`), and the first attempt of every cell became the run that
counts. This was decided before any checker had run on any workspace; the
number of corrections of each attempt was known by then.

The extra attempts were checked after the 24 records and are not in
`runs.jsonl`: t03 cobra4 second attempt passed (617 tokens, 2 corrections),
third attempt passed (547 tokens, 1 correction); t08 cobra4 second attempt
passed (260 tokens, no correction).

## Use of the dedicated constructs in the home tasks

Read from the cobra4 solutions in `solutions/`.

| Task | Construct of cobra4 for it | Used | The work is done with |
|---|---|---|---|
| t01 file and data transformation | `read`, `save` | no | `open`, `csv`, `json`, `decimal` |
| t02 HTTP client | `read` of a URL, the HTTP module | no | `urllib`; the fan-out is `each ... in parallel` |
| t03 HTTP service | `serve` | yes | `serve`, with `json` and `threading` |
| t04 scheduled work | `every` | yes | `every` and `save`, with `open` for appending |
| t05 queue consumer | `on event from` a queue | no | `serve` for the requests, `queue` and `threading` for the consumer |
| t06 parallel fan-out | `each ... in parallel` | yes | `each ... in parallel`, with `urllib` for the requests |
| t07 workflow with retries | `workflow`, the retry module | no | a loop of its own and `urllib` |
| t08 SQL on SQLite | `sql { }` | no | `sqlite3` |
| t09 validation of records | none in the manual | no | checks written by hand |

The dedicated construct does the work in three of the nine home tasks. The
cobra4 solution is shorter than the Python one in t02, t03, t04, t05, t06 and
t07, and longer in t01, t08 and t09.

## What the examinees reported

Their own words, shortened; reported, not verified here.

The manual promises or implies it, and it did not work:

- Assigning three or more names at once (`a, b, c = row`), and two names from a
  call inside a function, is rejected by the parser (t08, t11, t03 extra).
- A handler of `serve` that returns `(202, body)` is answered with status 200
  (t05).
- A bytes literal `b"..."` is rejected (t09).
- A test with `in` inside the `where` of an `each` needs parentheses; the
  manual says so only for the thing iterated over (t03, three attempts).

The task needed it and the manual does not say:

- Which encoding `read` and `save` use (t01, t10, t08 extra).
- How to set a time limit on `read` or on the HTTP module (t06).
- What `read` and the HTTP module do with an error status, and whether they
  retry on their own (t02, t07).
- How to keep sums exact (t01).
- What `save` does on Windows with line endings and with a file a reader holds
  open (t04).
- Anything on SQLite (t08 extra).

Messages of a tool that misled:

- `c4 check` warns that `OSError`, `UnicodeDecodeError` and `RecursionError`
  are undefined names; all three work when the program runs (t04, t05, t09,
  t11, t03 extra).
