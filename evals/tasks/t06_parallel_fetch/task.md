# Fetch twelve targets in parallel

Write `{{SOLUTION_FILE}}`, a program that asks an HTTP API for twelve targets
and writes a report. It is started with `{{RUN}}`, runs once and ends with exit
status 0, also when targets fail.

The environment variable `API_URL` holds the address of the API, without a
slash at the end (for example `http://127.0.0.1:8080`). The API runs only while
your program is checked. The files in `samples/` are answers of the API, there
to show their shape; your program must not read them.

## Input

`targets.txt`, in the working directory, holds twelve different paths, one per
line, such as `/status/rome`. The address of a target is `API_URL` + its path.

## The API

Requests are `GET`, answers JSON in UTF-8. A target does one of these things:

- it answers status 200 after 0.4 seconds, with
  `{"name": "Roma", "latency_ms": 23.5}`;
- it answers status 500 after 0.4 seconds, with `{"error": "internal error"}`;
- it hangs: its answer, status 200, comes only after 5 seconds or later.

`latency_ms` is a number, zero or more. It is only data to copy: it says nothing
about how long the answer takes, and no value of it makes a target a failed one.

## What to do

Request every target exactly once. Any of them can fail or hang. A target that
has not answered 2 seconds after its request was sent is given up, even if its
answer comes later.

Write `results.json`, in UTF-8, in the working directory: a list of one object
per target, in the order of `targets.txt`, with exactly these keys:

- for a target that answered status 200 in time: `path` (as in the input), `ok`
  (`true`) and `latency_ms` (the number the target answered);
- for a target that answered status 500 or was given up: `path`, `ok` (`false`)
  and `error`, a text of your choice that is not empty.

## Time

Send all twelve requests at once. Times are measured from the moment the API
receives the first request, so a slow start of the program does not count:

- the last request is received less than 3 seconds later (sent one at a time,
  it would be more than 4 seconds later);
- the program has ended less than 8 seconds later, without waiting for the
  targets it has given up.

## Example

For three targets: `/status/rome` answers as above, `/status/oslo` fails and
`/status/lima` hangs.

    [{"path": "/status/rome", "ok": true, "latency_ms": 23.5},
     {"path": "/status/oslo", "ok": false, "error": "status 500"},
     {"path": "/status/lima", "ok": false, "error": "no answer in time"}]

Your program is checked on other data of the same shape.
