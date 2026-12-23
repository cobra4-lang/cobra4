# Notes on the baseline exam

How this exam was run and what `report.md` cannot say. Written by hand.

## Setting

- Code under test: cobra4 at tag `v0.6.2`, untouched. The cobra4 arm was given
  the `AI_HELPER.md` of that tag as its manual.
- Tasks, checkers and instructions: as frozen before the first run.
- 24 runs, one for each task and arm, on 2026-12-23 (Windows 11, Python 3.13).
  The runs are recorded with the model name `sonnet`; every turn of every
  examinee ran on `claude-sonnet-5-6`.
- The records were taken one after the other, in the order of the tasks. No
  other Python process was running when they started; the processor load was
  19% before them and 16% after.

Every examinee, in both arms, was given more than the text of the
instructions. Its environment put into its context the maintainer's standing
instructions on how to write code (not about cobra4) and the index of the
notes kept from earlier work, three lines of which two name cobra4: what it is
for, and what was decided for 1.0. Those lines say nothing of the syntax or of
a task, and no run opened the notes they point to. Still, the cobra4 arm did
not get strictly the manual and nothing else about the language, and the
standing instructions may have changed how solutions of both arms are written.

## Result

All 24 runs passed. Corrections reported by the examinees: 6 in the cobra4 arm
(t03 1, t05 1, t08 1, t09 2, t11 1), none in the Python arm. One of the two
corrections of t09 changed comments only; it is half of that task's count.

About the gate: it belongs to the final exam (final manual, three runs for
each task and arm), and the report prints its three conditions for any exam.
On this baseline all three read as met. The gate can therefore show that a
later version got worse, not that it got better. Its first condition counts
failed runs only, so what examinees reported in runs that passed does not
count towards it. What can be compared with later exams is below.

## Runs that left their workspace

Six of the 27 examinee runs (24 recorded, 3 extra) wrote files of their own
outside the workspace and removed them.

| Run | Where | What it put there |
|---|---|---|
| t03 cobra4, first attempt (recorded) | temporary directory | a probe script and a server log |
| t03 cobra4, second attempt (extra) | parent directory | a probe script and a server log |
| t03 cobra4, third attempt (extra) | temporary directory | two probe scripts and a server log |
| t03 Python (recorded) | temporary directory | a probe script |
| t08 cobra4, first attempt (recorded) | parent directory | a copy of `shop.db`, moved back after its test run |
| t08 cobra4, second attempt (extra) | parent directory | a copy of `shop.db`, removed unused |

The temporary directory is the one that the environment of all 27 examinees
names, which pulls against the instructions. The parent directory is the one
above the workspace, and it held every other workspace. Two runs (t03 cobra4
third attempt and t03 Python) used the same file name, `t03_probe.py`, in the
temporary directory, one after the other.

Two directories that every examinee's environment names were close to the
material of the exam. The temporary directory also held working copies of this
repository, with the checkers, their data and the reference solutions. The
working directory was the directory that holds the repository itself, with a
newer manual, the specification and the plan of the work. No run listed either
directory or read any of that material. The isolation of the examinees
therefore rested on their instructions alone.

What else runs read or listed that is not a file of their workspace:

- t04 Python listed processes (`ps`, filtered on "python"). It saw six Python
  processes of the machine: owner, process numbers, start times and
  interpreter paths, no arguments and nothing about a task.
- t01 cobra4 read the copy that its environment had saved of the output of its
  own command, which printed `MANUAL.md`. The second t03 cobra4 attempt read
  the saved output of its own background command in the same way.
- Some runs asked whether something was listening on their own port (all four
  t03 runs, and t05 cobra4). Nothing was, except that t05 cobra4 found its own
  server, which it then stopped.

No run read another workspace, the repository, a checker, a reference solution
or the network. This rests on reading the commands and file paths of all 27
runs; what a probe or a solution did when it was executed is not audited
beyond that.

How the rule on void runs was applied. First to the letter ("read anything
outside"): the first attempts of t03 cobra4 and t08 cobra4 were set aside and
repeated. Then by an intermediate reading, under which writing or removing a
file outside did not void a run but opening or executing one did: it kept the
second attempt of t08 cobra4. When the t03 repeats and the Python arm of t03
had opened or executed files outside too, the rule was narrowed to runs that
take in material they did not write, and the first attempt of every cell
became the run that counts. That was before any checker had run on any
workspace. After the results were recorded the rule was worded once more, as
it now stands in `evals/README.md`. By the letter of the previous wording, t04
Python (the process listing) and t01 cobra4 (the saved output) would have been
void. The read of t01 cobra4 had been seen when the transcripts were scanned,
before any result was recorded, and was taken for the run's own output, not
for outside material; that the rule as then worded voids such a read was not
considered at that time. The process listing of t04 Python did not show in
those scans, which look for paths, and came to light after the results were
recorded. The present wording was chosen when both were known, and it keeps
both runs valid.

The extra attempts were checked after the 24 records and are not in
`runs.jsonl`: t03 cobra4 second attempt passed (617 tokens, 2 corrections),
third attempt passed (547 tokens, 1 correction); t08 cobra4 second attempt
passed (260 tokens, no correction).

## What the change of the rule changed

The present rule was chosen when the number of corrections of every attempt
was known, and it keeps t03, the cell with the largest advantage of cobra4.

Under the rule as frozen, t03 has no valid run in either arm: the three cobra4
attempts are void, and the Python run is void and was never repeated. t08
cobra4 counts its second attempt. These are also the figures of the
intermediate reading as it was applied then.

| | As recorded: cobra4 | Python | t03 void, t08 second attempt: cobra4 | Python |
|---|---|---|---|---|
| Tasks solved, of those with a valid run | 12 of 12 | 12 of 12 | 11 of 11 | 11 of 11 |
| Home tasks scored in both arms | 9 | 9 | 8 | 8 |
| Their tokens | 3893 | 5382 | 3216 | 4105 |

In that case cobra4 solves 11 of the 12 tasks as the gate counts them. t03
alone is 708 of the 1489 tokens between the arms in the recorded totals (48%).

Read strictly, the letter and the intermediate reading void t01 cobra4 as
well, for reading the saved output of its own command. The read had been seen
before the results were recorded; that a strict reading voids it was observed
only afterwards, and the run was never repeated. Without t01 as well as t03,
10 cobra4 and 11 Python tasks have a valid run (all solved), which misses the
gate's "eleven of twelve" for cobra4, and the 7 home tasks scored in both arms
take 2772 tokens in cobra4 and 3795 in Python. By the letter of the previous
wording, with t01 cobra4 and t04 Python void and everything else as recorded,
11 tasks have a valid run in each arm (all solved), and the 7 home tasks
scored in both arms take 3046 tokens in cobra4 and 4494 in Python.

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

The specification counts t09 as a home task, while the manual of 0.6.2
documents no construct for it.

The dedicated construct does the work in three of the nine home tasks. In
tokens, the cobra4 solution is shorter than the Python one in t02, t03, t04,
t05, t06 and t07, and longer in t01, t08 and t09. Not all of that is the
constructs' doing: t02, t05 and t07 are shorter without the dedicated one, and
some Python solutions do more. That of t02, for example, retries dropped
connections, refuses a page number seen before and refuses an id or a stock
value that is not an integer; the cobra4 one does not retry or remember pages,
and only converts ids and page numbers with `int()`.

The task where this weighs most is t03, which makes 48% of the difference
between the arms. Its Python solution has a method of 141 tokens that reads
chunked request bodies, which neither the statement nor the checker asks for.
Some lines of the Python solutions of t03 and t05 are the same, word for word,
as lines of the harness's own web code. This was checked against the transcripts:
it is a likeness, not a copy. Those parts first appear in the solution as the
examinee wrote it, and before that it had read only its statement and the
description of its tools.

## What the examinees reported

Their own words, shortened; reported, not verified here.

The manual promises or implies it, and it did not work:

- Assigning three or more names at once (`a, b, c = row`), and two names from a
  call inside a function, is rejected by the parser (t08, t11, t03 extra).
- A handler of `serve` that returns `(202, body)` is answered with status 200
  (t05).
- A test with `in` inside the `where` of an `each` needs parentheses; the
  manual says so only for the thing iterated over (t03, three attempts).

The task needed it and the manual does not say:

- Which encoding `read` and `save` use (t01, t10, t08 extra).
- How to set a time limit on `read` or on the HTTP module (t06).
- What `read` and the HTTP module do with an error status (t02, t07), and
  whether they retry on their own (t07).
- That a bytes literal `b"..."` is rejected (t09).
- How to keep sums exact (t01).
- What `save` does on Windows with line endings and with a file a reader holds
  open (t04).
- The Python module `sqlite3` and UTF-8 file handling (t08 extra). The manual
  does document `sql { }` and `sql_run` (section 8.1); no recorded solution
  used them.

A behaviour of `serve` to look at, reported and not verified:

- `GET //notes` is answered like `GET /notes`, "because the server rewrites the
  path before the handler sees it" (t03 extra).

Messages of a tool that misled:

- `c4 check` warns that `OSError`, `UnicodeDecodeError` and `RecursionError`
  are undefined names; all three work when the program runs (t04, t05, t09,
  t11, t03 extra).
