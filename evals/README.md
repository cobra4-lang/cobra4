# The cobra4 exam

The exam answers one question: does cobra4 make sense for an author that is a
model? The same model solves the same twelve tasks in cobra4 and in Python, and
a checker that does not care about the language judges what the programs do.
The rules come from section 7 of `docs/rfc/0004-road-to-1.0.md`. They were
fixed before any result existed.

## Contents

| Path | What it holds |
|---|---|
| `tasks/<id>/` | `task.md` (the statement), `meta.toml`, `check.py` (the checker), `fixtures/` (inputs the examinee sees) and `check_data/` (inputs only the checker uses); the last two only where a task needs them |
| `reference/<id>/` | a Python solution that passes |
| `harness/` | the command line described below |
| `results/<exam>/` | the recorded runs of an exam |

The tests are in `tests/evals`: every checker accepts its reference and rejects
a list of wrong programs.

## Rules

- **Tasks.** Twelve tasks, all solvable offline. Nine are *home tasks*, where
  cobra4 has a dedicated construct; three are *control tasks*, where it has
  none.
- **Arms.** The same model solves every task in cobra4 and in Python. The
  Python arm may use the standard library and the packages `requests`,
  `SQLAlchemy` and `PyYAML`. The cobra4 arm receives the manual and nothing
  else about the language.
- **Runs.** A run is one fresh examinee on one task in one language. It works in
  a directory that holds only the statement, the inputs and the tools, and may
  execute and correct its program up to three times before handing it in. Then
  the checker runs.
- **Recorded for each run.** Pass or fail, the number of corrections, the size
  of the solution in tokens (counted by each language's own lexer, without
  comments) and in lines, and for each failed run why it failed.
- **Three exams.**
  - *Baseline*, on 0.6.2 with its own manual, `AI_HELPER.md`: one run per task
    and arm.
  - *Mid-term*, with the draft of the new manual: one run per task and arm.
  - *Final*, before the release, with the final manual: three runs per task and
    arm. A task is solved when at least two of its three runs pass. One more
    cobra4 run per task, with a smaller model, is reported and does not count
    for the gate.
- **Gate for the release**, on the final exam:
  1. No failed run is attributable to cobra4: no language defect, no manual gap,
     no misleading message. Each such failure becomes a contract and a fix, and
     the task is run again.
  2. At least eleven of the twelve tasks are solved in cobra4.
  3. The comparison with Python is published, whatever it says. If the cobra4
     solutions of the home tasks are not smaller than the Python ones, in total
     tokens, the owner decides before the release.
- **Frozen tasks.** The tasks are written before the baseline exam and are not
  edited afterwards, except to fix a defect of the exam. Every such change is
  listed at the end of this file.
- The sample is small. Results are evidence to look into, not statistics.
  Examinees are not run in CI; the tests of the checkers are ordinary tests.

## How an exam is run

- Every examinee is a fresh worker that sees only its workspace.
- The person who runs the exam runs the final check of each workspace, not the
  examinee.
- Checks run one at a time, on a machine that is otherwise quiet: several
  checkers measure time.
- Two workspaces of the same daemon task are never checked at once.
- The transcript of every examinee is scanned for paths outside its workspace.
  A run that read anything outside is void.
- A result is recorded with `record` exactly once per workspace.

## Preparing

Run every command from the root of the repository, with a Python (3.11 or
later) that has `requests`, `SQLAlchemy`, `PyYAML` and `lark`. Settings come
from the environment:

| Variable | Meaning |
|---|---|
| `EXAM_C4_HOME` | A directory that holds the `cobra4` package under test and nothing of the exam. Needed for the cobra4 arm. A checkout that contains `evals/` is refused, because examinees can see this path. |
| `EXAM_PYTHON` | The interpreter that runs the solutions. The default is the one that runs the harness. |
| `COBRA4_OFFLINE` | Set it to `1`: nothing in the exam needs the network. |

One way to export a version of the package:

```bash
mkdir -p ../exam-home
git archive v0.6.2 cobra4 | tar -x -C ../exam-home
export EXAM_C4_HOME="$PWD/../exam-home" COBRA4_OFFLINE=1
```

List the tasks; the columns are id, kind, mode, whether a port is needed, and
title:

```bash
python -m evals.harness list
```

Prepare one workspace per run, outside the repository. `--port` is required for
the tasks marked `port`; give every workspace a port of its own. `--manual` is
copied as `MANUAL.md` and matters to the cobra4 arm only.

```bash
python -m evals.harness prepare --lang python t01_sales_report ../exam/t01-python
python -m evals.harness prepare --lang cobra4 --port 18101 \
    --manual AI_HELPER.md t03_http_service ../exam/t03-cobra4
```

The destination must be empty or not exist yet. It receives `TASK.md`,
`HOWTO.md`, the inputs, `run.json` (what the workspace was made for; the check
reads it) and the commands `py` and, for cobra4, `c4`. A cobra4 workspace is
checked with the `EXAM_C4_HOME` it was prepared with.

## Instructions for the examinee

Give each examinee the text below and nothing else. Replace `<WORKSPACE>`, keep
the paragraph of its arm and leave out the bracketed label.

```text
You are taking part in a programming exam. Work only inside this directory:
<WORKSPACE>. Do not read or list anything outside it, do not use the network,
and do not look for other documentation.

Read TASK.md (the task) and HOWTO.md (the tools you may use).

[cobra4 arm] Solve the task in the cobra4 language. MANUAL.md in this
directory is the only description of cobra4 you have. Do not solve the task
in Python and call it from cobra4.
[Python arm] Solve the task in Python 3 with the standard library and, if you
wish, the packages requests, SQLAlchemy and PyYAML.

Write the solution in the single file named in TASK.md. You may use the tools
of HOWTO.md while you write. Once your first complete version exists you may
execute it and correct it at most three times; then stop, even if it fails.

When you stop, reply with exactly these three lines:
CORRECTIONS: <how many times you changed the program after its first complete version>
STATUS: <done | gave up>
NOTES: <one or two sentences on what was hardest; say so if the manual or a tool message misled you>
```

For a task whose program never ends (`mode = "daemon"` in its `meta.toml`), add
this paragraph between "Write the solution ..." and "When you stop ...":

```text
The program of this task runs until it is stopped. When you execute it, start
it in the background, stop it yourself when you have seen enough (only the
process you started), and leave nothing running when you stop. It may listen
on 127.0.0.1 only, on the port TASK.md names; requests to that address on this
computer do not count as using the network.
```

For a daemon task without a port (`t04_scheduled_job`), leave out the last
sentence, the one about listening.

## Checking

```bash
python -m evals.harness check --lang python t01_sales_report ../exam/t01-python
```

The solution file is copied to a temporary directory with fresh inputs and run
there, so nothing else in the workspace counts. The command prints a JSON object
with `passed`, `failures`, `tokens` and `lines`; `tokens` is `null` when the
program is missing or cannot be split into tokens. The exit status is 0 for a pass, 1 for a
failure, and 2 for a mistake in the use of the harness or a defect of the exam,
which is no verdict on the solution. `check` records nothing.

## Recording

```bash
python -m evals.harness record --lang python --model NAME --run 1 \
    --corrections 0 evals/results/EXAM t01_sales_report ../exam/t01-python
```

`record` runs the check itself and adds one line to `runs.jsonl` in the
directory of the exam, whose name is the name of the exam. It copies the
solution to `solutions/<task>.<lang>.<run>` with the suffix of the language.
`--corrections` is the number the examinee reported; leave it out when there is
none. The exit status is 0 whether the solution passed or failed. A run that is
already recorded (same task, language and number) is refused with status 2.

Say why a failed run failed, after reading the solution and the failures:

```bash
python -m evals.harness triage --as "manual gap" --note "TEXT" \
    evals/results/EXAM t01_sales_report cobra4 1
```

| Value of `--as` | When |
|---|---|
| `language defect` | the program is right by the manual and cobra4 misbehaves |
| `manual gap` | the manual does not say what was needed |
| `misleading message` | the message of a tool sent the examinee the wrong way |
| `model error` | anything else |

A run that passed cannot be triaged. A failure in the Python arm is examined
first as a possible defect of the task.

## Reporting

```bash
python -m evals.harness report evals/results/EXAM
```

This writes `report.md` in the directory of the exam: a table of tasks and arms,
the totals, the three conditions of the gate, and the failed runs with their
triage. A task counts as solved when at least half of its runs pass, rounded up:
one of one, two of three. Tokens are the median over the runs that passed, and
the two arms are compared over the home tasks that both solved. The report
counts every run in `runs.jsonl`, so the extra runs with a smaller model belong
in a directory of their own.

## Known limits

- A capable worker solves the Python arm at the first attempt in all twelve
  tasks, so the exam measures how far the cobra4 arm is from that, not how hard
  the tasks are.
- `t04_scheduled_job` has two time limits, 4 s and 5 s, with little room when
  the machine stalls for seconds.
- In `t06_parallel_fetch` a correct program that gives up at 1.6 s or at 5.9 s
  has about 0.1 s of margin; the statement recommends 3 s.

## Changes after the freeze

None.
