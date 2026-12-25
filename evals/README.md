# The cobra4 exam

The exam answers one question: does cobra4 make sense for an author that is a
model? The same model solves the same twelve tasks in cobra4 and in Python, and
a checker that does not care about the language judges what the programs do.
The rules come from section 7 of `docs/rfc/0004-road-to-1.0.md`. They were
fixed before any result existed, except as listed under "Changes after the
freeze".

## Contents

| Path | What it holds |
|---|---|
| `tasks/<id>/` | `task.md` (the statement), `meta.toml`, `check.py` (the checker), `fixtures/` (inputs the examinee sees) and `check_data/` (inputs only the checker uses); the last two only where a task needs them |
| `reference/<id>/` | a Python solution that passes |
| `harness/` | the command line described below |
| `results/<exam>/` | the recorded runs of an exam |

The name of a directory in `results/` ends with the version of the cobra4 it was
recorded on, after a hyphen: `baseline-0.6.2`.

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
  a directory that holds only the statement, the inputs and the tools, may use
  any `c4` command (in the cobra4 arm) and Python, and may execute and correct
  its program up to three times before handing it in. Then the checker runs.
- **Recorded for each run.** Pass or fail, the number of corrections, the size
  of the solution in tokens (counted by each language's own lexer, without
  comments) and in lines, and for each failed run why it failed: language
  defect, manual gap, misleading message, model error or exam fault.
- **What the two measures count.** A line counts unless it is blank or starts
  with `#`. Comments, line ends and indentation are no tokens. A documentation
  string is not a comment: it is one token, and its lines count like any other
  line. cobra4 marks a block with braces and pays a token for each,
  while the indentation of Python is free; a brace alone on its line also counts
  as a line.
- **Three exams.**
  - *Baseline*, on the untouched 0.6.2 with its own manual, `AI_HELPER.md`: one
    run per task and arm.
  - *Mid-term*, after phase 3, with the draft of the new manual: one run per task
    and arm.
  - *Final*, before the release, with the final manual: three runs per task and
    arm. A task is solved when at least two of its three runs pass. One more
    cobra4 run per task, with a smaller model, is reported and does not count
    for the gate.
- **Gate for the release**, on the final exam:
  1. No failed run is attributable to cobra4: no language defect, no manual gap,
     no misleading message. Each such failure becomes a contract and a fix, and
     the task is run again (see "Recording").
  2. At least eleven of the twelve tasks are solved in cobra4.
  3. The comparison with Python is published with the release, whatever it says.
     If the cobra4 solutions of the home tasks are not smaller than the Python
     ones, in total tokens, work stops and the owner decides before the release.
- **Frozen tasks.** The tasks are written before the baseline exam and are not
  edited afterwards, except to fix a bug of a checker. Every such change is
  listed at the end of this file.
- **Fair cases.** Every case a checker tries can be passed in both languages on
  the version under test. A case that cannot is left out and listed at the end
  of this file.
- The sample is small. Results are evidence to look into, not statistics.
  Examinees are run during development, not in CI; the tests of the checkers are
  ordinary tests.

## How an exam is run

- Every examinee is a fresh worker that sees only its workspace.
- The environment of an examinee names a working directory and a directory for
  temporary files. Neither of them, nor the parent directory of its workspace,
  holds the repository, a manual other than its own or another workspace.
- The final check of a workspace is its `record`, which runs the checker itself.
  The person who runs the exam does it, not the examinee, exactly once per
  workspace and without a `check` before it. Its verdict is the one that counts.
  "Recording" names the one case in which a workspace is recorded twice.
- Checks run one at a time, on a machine that is otherwise quiet: several
  checkers measure time.
- Two workspaces of the same daemon task are never checked at once.
- The transcript of every examinee is scanned for paths outside its workspace
  and for commands that look at the machine (processes, ports, environment).
  A run is void when its own commands or tool calls took in, from outside the
  workspace, anything about the task, the language, the exam or another run:
  another workspace, the repository, a checker, a reference solution, a manual
  other than its own, the network. A run that used files of its own outside
  the workspace or the saved output of its own commands, or looked at the
  state of the machine (a list of processes or ports), broke its instructions:
  it stays valid and is listed in the notes.
- Whether a run is void is decided from its transcript before its `record`, by
  the wording of this file at that moment; what is found later is listed in the
  notes and changes no record.
- A void run is repeated with a fresh examinee in a fresh workspace, at most
  twice. The first attempt that is not void is the one that counts. If all
  three are void, that run of the task and language has no valid result: it is
  not counted, and the notes say so.
- What the report cannot say is written by hand in `notes.md`, beside
  `report.md`: how the exam was run, the runs that left their workspace, the
  attempts that do not count, and what the examinees reported.

## Preparing

Run every command from the root of the repository, with Python 3.11 or later.
The interpreter that runs the solutions needs `requests`, `SQLAlchemy`, `PyYAML`
and `lark`. Settings come from the environment:

| Variable | Meaning |
|---|---|
| `EXAM_C4_HOME` | A directory that holds the `cobra4` package under test and nothing of the exam. Needed for the cobra4 arm. A checkout that contains `evals/` is refused, because examinees can see this path. |
| `EXAM_PYTHON` | The interpreter that runs the solutions. The default is the one that runs the harness. |

One way to export a version of the package:

```bash
mkdir -p ../exam-home
git archive v0.6.2 cobra4 | tar -x -C ../exam-home
export EXAM_C4_HOME="$PWD/../exam-home"
```

List the tasks; the columns are id, kind, mode, whether a port is needed, and
title:

```bash
python -m evals.harness list
```

Prepare one workspace per run, outside the repository. Give every workspace a
parent directory of its own, so that an examinee that writes to `../` cannot
meet another workspace. `--port` is required for the tasks marked `port`; give
every workspace a port of its own. Always pass `--manual` for a cobra4
workspace: the file is copied as `MANUAL.md`. Without the option the workspace
is made all the same, but it has no manual, and the examinee is told to read
one. For a Python workspace the option has no effect.

```bash
python -m evals.harness prepare --lang python t01_sales_report \
    ../exam/t01-python/work
python -m evals.harness prepare --lang cobra4 --port 18101 \
    --manual AI_HELPER.md t03_http_service ../exam/t03-cobra4/work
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

To try a checker on a program without recording anything:

```bash
python -m evals.harness check --lang python t01_sales_report \
    ../exam/t01-python/work
```

The solution file is copied to a temporary directory with fresh inputs and run
there, so nothing else in the workspace counts. The command prints a JSON object
with `passed`, `failures`, `tokens` and `lines`; `tokens` is `null` when the
program is missing or cannot be split into tokens. Before the program runs, the
harness confirms that the interpreter can import `requests`, `SQLAlchemy` and
`PyYAML` and, in the cobra4 arm, the cobra4 under test. The exit status is 0
for a pass, 1 for a failure, and 2 for a mistake in the use of the harness or a
defect of the exam, which is no verdict on the solution.

## Recording

```bash
python -m evals.harness record --lang python --model NAME --run 1 \
    --corrections 0 evals/results/EXAM t01_sales_report ../exam/t01-python/work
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
| `exam fault` | the exam made the run fail: the machine stalled, a checker was wrong |
| `model error` | anything else |

A run that passed cannot be triaged. A failure in the Python arm is examined
first as a possible bug of the checker.

Two kinds of runs stay in `runs.jsonl` but do not count. Their record says why,
in its field `not_counted`, which is empty for a run that counts.

- *The exam was at fault.* Triage the run as `exam fault`, with a note that says
  what happened. This takes it out of the count. Then record the same workspace
  again under the next free run number; this is the one case in which a
  workspace is recorded twice. A checker that was wrong is first corrected and
  listed under "Changes after the freeze".
- *cobra4 was fixed after a failure.* Triage the failure, then retire every run
  of that task and language recorded so far:

  ```bash
  python -m evals.harness retire --lang cobra4 --reason "TEXT" \
      evals/results/EXAM t01_sales_report
  ```

  Then run the task again with fresh examinees in fresh workspaces, as many runs
  as the exam asks for, under new run numbers. The numbers of retired runs are
  not used again.

## Reporting

```bash
python -m evals.harness report evals/results/EXAM
```

This writes `report.md` in the directory of the exam: a table of tasks and arms,
the totals with the corrections of each arm, the three conditions of the gate,
the failed runs with their triage, and the runs that do not count with the
reason, if there are any. Tasks without any run are named. Every figure comes
from the runs that count. A task counts as solved when more than half of its
runs pass: one of one, two of three, but not one of two. Tokens are the median
over the runs that passed, and the two arms are compared over the home tasks
that both solved. The report does not tell models apart, so the extra runs with
a smaller model belong in a directory of their own.

## Known limits

- A capable worker solves the Python arm at the first attempt in all twelve
  tasks, so the exam measures how far the cobra4 arm is from that, not how hard
  the tasks are.
- `t04_scheduled_job` has two time limits, 4 s and 5 s, with little room when
  the machine stalls for seconds.
- In `t06_parallel_fetch` a correct program that gives up at 1.6 s or at 5.9 s
  has about 0.1 s of margin; the statement recommends 3 s. The checker runs the
  program once, so a program that is wrong at random can pass a check.
- The exam has run only on Windows with Python 3.13. The half of the process
  control that is for POSIX systems (`harness/process_tree.py`) has not been
  executed.
- The output of a solution goes to files whose size is bounded only by the time
  limit of the run.
- The environment of a worker may name a directory for temporary files that
  lies outside its workspace. In the baseline exam six of 27 examinees put a
  probe, a log or a backup of their own outside their workspace: three in that
  directory, three in the parent directory of the workspace.
- The environment of a worker may also put text of its own in front of the
  examinee. In the baseline exam it did, in both arms, and some of it named
  cobra4; the notes of that exam say what.
- Solutions are not sandboxed. The harness removes the proxy variables,
  `PYTHONPATH`, `PORT` and every `COBRA4_` setting of the shell. Apart from
  that, solutions run with the rights and the environment of the person who runs
  the exam. The harness guards against accidents, not against a hostile program.
- The commands `c4` and `py` of a workspace set `COBRA4_HTTP_BIND` but keep the
  other `COBRA4_` settings of an examinee's shell: these reach the examinee's own
  runs, not the check.
- The gate belongs to the final exam, and the report prints its three
  conditions for any exam. On the baseline, on 0.6.2, all three read as met:
  the gate can show that a later version got worse, not that it got better. Its
  first condition counts failed runs only, so what examinees report in runs
  that pass does not count towards it. The corrections, the sizes and those
  reports are what can tell two versions of cobra4 apart.

## Changes after the freeze

The tasks are frozen from the first run of the baseline exam; changes before it
are in the history and are not listed here.

- The rule on void runs was reworded twice during the baseline exam. Before
  any run was checked it was narrowed from "read anything outside" to "took in
  anything it had not written itself"; after the results were recorded it was
  restated by its purpose (see "How an exam is run" and the notes of that
  exam). No task changed.
- Added after the baseline exam: a void run is repeated at most twice and the
  first attempt that is not void counts.
- Added after the baseline exam: every workspace has a parent directory of its
  own. The baseline was not run this way.
- After the baseline exam: a task is solved when more than half of its runs
  pass; before, half was enough. No cell of the baseline changes, because each
  has one run.
- After the baseline exam: a failure can be triaged as `exam fault`, and the
  runs of a task can be retired after a fix to cobra4. Such runs are listed in
  the report and no longer counted. The baseline has none.
- After the baseline exam: a solution no longer receives the `COBRA4_` settings
  of the person who runs the exam, and `COBRA4_HTTP_BIND` is always `127.0.0.1`.
- After the baseline exam: when the interpreter lacks one of the allowed
  packages, a check ends as a defect of the exam (status 2) and gives no
  verdict.
- Rules added after the baseline exam: whether a run is void is decided before
  its `record`; the scan of a transcript also looks for commands that look at
  the machine; no directory named to an examinee, nor the parent of its
  workspace, holds the repository, a manual other than its own or another
  workspace; every case of a checker can be passed in both languages. What the
  two measures count is now written down; the measures themselves did not
  change.
- After the baseline exam: the commands `c4` and `py` of a workspace also set
  `COBRA4_HTTP_BIND` to `127.0.0.1`, as the check does.
- After the baseline exam: the port chooser of the harness chooses the number
  itself, from 20000 to 32767, and never returns the same one twice in a process.
  Before, it let the system choose and closed the socket, so two checks that ran
  side by side could receive the same port. No task, checker or result changes.
