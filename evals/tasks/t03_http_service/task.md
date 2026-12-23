# A service for short notes

Write `{{SOLUTION_FILE}}`, an HTTP service that keeps short notes.
It is started with `{{RUN}}`, listens on `127.0.0.1`, port `{{PORT}}`, and
runs until it is stopped from outside. It starts without notes, and nothing
has to survive a restart.

A note is a JSON object with exactly two fields: `id`, a whole number, and
`text`, a string that is not empty.

| Request | Answer |
|---|---|
| `GET /health` | 200, `{"status": "ok"}` |
| `POST /notes` | 201 and the new note, or 400 |
| `GET /notes` | 200 and a JSON array of all notes in increasing `id` order (`[]` when there are none) |
| `GET /notes?contains=abc` | 200 and the same array with only the notes whose text contains `abc` |
| `GET /notes/<id>` | 200 and the note, or 404 |
| `DELETE /notes/<id>` | 204 after removing the note, or 404 |

## Rules

- The body of `POST /notes` is a JSON object in UTF-8 with the field `text`.
  Other fields are ignored, and so is the `Content-Type` of the request, which
  may be absent. The text is stored and returned unchanged.
- The answer is 400 when the body is empty or is not JSON, when it is JSON
  but not an object, and when `text` is missing, is not a string or is the
  empty string. Nothing else is refused: a text of spaces only is valid, and
  so is a text that another note already has.
- The first note gets the `id` 1, each further note the next number. A
  request answered with 400 uses no number. The number of a deleted note is
  never used again.
- `contains` ignores the difference between upper and lower case, also for
  accented letters. It looks for plain text: no character is a wildcard. The
  value arrives percent-encoded as UTF-8, as usual in a URL. An empty value
  keeps all notes.
- An `<id>` that is not a number is answered like a note that does not
  exist: 404.
- Any path that is not in the table is answered with 404, for `GET`, `POST` and
  `DELETE`: `/healthy` and `/notes/1/more`, for example.
- The body of every 400 is `{"error": "..."}` with any text that is not empty.
  The body of every 404 is `{"error": "not found"}`.
- Every answer with a body is JSON and has the header `Content-Type` with the
  media type `application/json` (parameters such as a charset are allowed).
  An answer with status 204 has no body.
- The service listens within 20 seconds of its start. Every answer arrives
  within 3 seconds of its request.

## Example

These requests, sent in this order to a service that has just started, get
these answers:

    POST /notes  {"text": "Buy milk"}    201  {"id": 1, "text": "Buy milk"}
    POST /notes  {"text": ""}            400  {"error": "text is required"}
    POST /notes  {"text": "Call Ada"}    201  {"id": 2, "text": "Call Ada"}
    GET /notes?contains=MILK             200  [{"id": 1, "text": "Buy milk"}]
    DELETE /notes/2                      204
    GET /notes/2                         404  {"error": "not found"}

Your program is checked on other data of the same shape.
