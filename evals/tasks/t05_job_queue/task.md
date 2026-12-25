# A job queue

Write `{{SOLUTION_FILE}}`, an HTTP service that accepts jobs and works on them
in the background. It is started with `{{RUN}}`, listens on `127.0.0.1`, port
`{{PORT}}`, and runs until it is stopped from outside. It starts without jobs
and without `results.jsonl`, and nothing has to survive a restart.

## Requests

- `POST /jobs` with a JSON object such as `{"id": "a1", "n": 12}` accepts a
  job. The answer is 202 with `{"queued": "a1"}`, for a job with an invalid
  `n` too. It is sent at once, without waiting for any work.
- `GET /stats` answers 200 with `{"queued": 2, "done": 5}`. `queued` is the
  number of jobs accepted and not finished, the one being worked on included;
  `done` is the number of jobs finished. A job counts as accepted before its
  `POST` is answered, so `queued` plus `done` is always the number of jobs
  accepted so far.

Every body sent to `/jobs` is a JSON object with an `id`, any string, different
for every job, and usually an `n`. The `id` can be empty or hold any characters,
quotes and backslashes too. Only `n` can be missing or wrong. Every answer has
the `Content-Type` `application/json` (parameters such as a charset are
allowed).

## Work

- The jobs are worked on one at a time, in the order in which they were
  accepted.
- Every job takes 0.3 seconds, whether `n` is valid or not. The time stands for
  real work: nothing else has to happen in it.
- When that time is over, one line is appended to `results.jsonl` in the
  current directory, and then the job counts as done:
  - `{"id": "a1", "result": 144}`, where `result` is `n` multiplied by itself;
  - `{"id": "a1", "error": "invalid n"}` when `n` is missing or is not a JSON
    number (`"7"`, `true`, `null` and `[3]` are not numbers). `n` can be
    negative or have decimals. Results are compared with a tolerance of 0.005,
    and `4` and `4.0` are the same number.
- Work goes on after an invalid job, and starts again when a job arrives after
  the queue was empty for a while.
- `results.jsonl` holds one JSON object per line, and every line ends with a
  line feed. The file is read while your program runs, and your program is
  stopped without warning: each line must be on disk before its job is
  counted as done.

## What is measured

- The service listens within 30 seconds of its start. Every answer arrives
  within 3 seconds of its request.
- Twelve jobs are posted one right after the other, with a `GET /stats` after
  each. Of the 12 answers to `POST` at most 2 take 0.25 seconds or more, and
  the same holds for the 12 answers to `GET /stats`. The counters show jobs
  still queued.
- Those 12 jobs are finished in at most 0.7 seconds each on average, counted
  from the first `POST`.
- Counted from the moment a job is posted while nothing is queued, the next `k`
  jobs are finished no sooner than after `k` times 0.3 seconds.
- While jobs are queued, one is finished at least every 3 seconds.

## Example

After `{"id": "a1", "n": 12}` and `{"id": "b2", "n": "x"}` were posted in this
order and 0.6 seconds of work, `GET /stats` answers `{"queued": 0, "done": 2}`
and `results.jsonl` is

    {"id": "a1", "result": 144}
    {"id": "b2", "error": "invalid n"}

Your program is checked on other data of the same shape.
