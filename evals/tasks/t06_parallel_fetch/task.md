# Fetch twelve targets in parallel

Write `{{SOLUTION_FILE}}`, a program that asks an HTTP API for twelve targets
and writes a report. It is started with `{{RUN}}`, runs once and ends with exit
status 0, also when targets fail.

The environment variable `API_URL` holds the address of the API, without a
slash at the end (for example `http://127.0.0.1:8080`). The API runs only while
your program is checked. The files in `samples/` are answers of the API, there
to show their shape; the data your program is checked with is different.

## Input

`targets.txt`, in the working directory, holds twelve different paths, one per
line, such as `/status/rome`. The address of a target is `API_URL` + its path.

## The API

Requests are `GET`, answers JSON in UTF-8. The API answers no request in less
than 1.5 seconds. A target does one of these things:

- it answers status 200 about 1.5 seconds after the request, with
  `{"name": "Roma", "latency_ms": 23.5}`;
- it answers status 500 about 1.5 seconds after the request, with
  `{"error": "internal error"}`;
- it hangs: it does not answer in time.

Any target, and more than one, can fail or hang. `latency_ms` is a number, zero
or more. It is only data to copy: it says nothing about how long the answer
takes, and no value of it makes a target a failed one.

## What to do

Request every target exactly once.

Write `results.json`, in UTF-8, in the working directory: a list of one object
per target, in the order of `targets.txt`, with exactly these keys:

- for every target that answers status 200: `path` (as in the input), `ok`
  (`true`) and `latency_ms` (the number the target answered, compared with a
  tolerance of 0.005);
- for every target that answers status 500 or hangs: `path`, `ok` (`false`) and
  `error`, a text of your choice that is not empty.

## Time

- All twelve requests have to be in flight together: the API must have received
  the last of them before it sends its first answer, 1.5 seconds after it
  received the first request. Fewer requests at a time cannot do this, because
  the next one would have to wait for an answer.
- The program must end within 6 seconds of the moment the API received its first
  request. A timeout of 3 seconds per target does this, and leaves the targets
  that answer enough time.
- A run that takes more than 20 seconds, counted from its start, fails.

## Example

For three targets: `/status/rome` answers as above, `/status/oslo` fails and
`/status/lima` hangs.

    [{"path": "/status/rome", "ok": true, "latency_ms": 23.5},
     {"path": "/status/oslo", "ok": false, "error": "status 500"},
     {"path": "/status/lima", "ok": false, "error": "no answer in time"}]

Your program is checked on other data of the same shape.
