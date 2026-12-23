"""Checker of t03_http_service: one conversation with the service.

The requests depend on each other, so they are sent in a fixed order. The
expected notes are kept here, never taken from the answers of the service.
"""

import json
import time

from evals.harness.api import Expect, http_call

START_LIMIT = 30.0  # seconds the service may need until it listens
ANSWER_LIMIT = 3.0  # seconds for each answer
PAUSE = 2.0  # seconds without a request before the last one
PATIENCE = 3  # requests without an answer in time before no more are sent

JSON_TYPE = {"Content-Type": "application/json"}

TEXTS = [
    "  Water the BASIL plants ",
    "Caff\u00e8 with Marta at 9.30",
    "Discount of 5% on basil seeds",
    "Pay 50 euros, then 9130 more",
    'She said "never\\again"',
    "   ",
    "Tom & Ann = 2",
    "CAFF\u00c8, first line\nsecond line",
    "Discount of 5% on basil seeds",
    # 204,000 characters, just over the 200 kB of the statement, and different
    # everywhere, so that no part can go missing.
    "".join(f"Long line {number:05d}.\n" for number in range(12000)),
]

# Search text (already encoded for a URL) and the ids of the notes it keeps.
SEARCHES = [
    ("basil", [1, 3, 9], "contains in lower case"),
    ("bAsIL", [1, 3, 9], "contains in mixed case"),
    ("CAFF%C3%88", [2, 8], "contains with an accented capital"),
    ("caff%C3%A8", [2, 8], "contains with an accented letter"),
    ("%26%20ANN%20%3D", [7], "contains with signs that separate parameters"),
    ("with%20marta", [2], "contains with a space"),
    ("5%25", [3, 9], "contains with a percent sign"),
    ("9.30", [2], "contains with a dot"),
    ("zebra", [], "contains without a match"),
    ("text", [], "contains with the name of a field"),
    ("7", [10], "contains with a number that is also an id"),
    ("", [1, 2, 3, 4, 5, 6, 7, 8, 9, 10], "contains with an empty value"),
]

BAD_BODIES = [
    (b"this is not json", "a body that is not JSON"),
    (b'{"text": "cut of', "a body that is not JSON but starts like it"),
    (b"", "an empty body"),
    (b'{"text": "caf\xe9"}', "a body that is not UTF-8"),
    (b'{"text": "one"} more', "text after the object"),
    (b'{"text": "one"}{"text": "two"}', "an object after the object"),
    (b"{'text': 'single quotes'}", "a body that is not JSON but a relative"),
    (b"17", "a JSON number, not an object"),
    (b'["text"]', "a JSON array, not an object"),
    (b'"text"', "a JSON string, not an object"),
    (b"null", "a JSON null, not an object"),
    (b'{"note": "no text"}', "text is missing"),
    (b'{"text": ""}', "text is empty"),
    (b'{"text": 42}', "text is not a string but a number"),
    (b'{"text": ["a"]}', "text is not a string but an array"),
    (b'{"text": true}', "text is not a string but a boolean"),
    (b'{"text": {"text": "a"}}', "text is not a string but an object"),
    (b'{"text": null}', "text is not a string but null"),
]


def last_words(daemon):
    """Stop the program and return the end of its error output."""
    text = daemon.stop().stderr.strip()
    return f"; it said: {text[-300:]}" if text else ""


def check(sol):
    """Create, search, read and delete notes, with bad requests in between."""
    expect = Expect()
    late = []  # requests that got no answer in time

    def call(method, path, status, what, body=None, raw=None, headers=JSON_TYPE):
        """Send a request, check status and type, return the parsed body."""
        label = f"{method} {path} ({what})"
        if len(late) >= PATIENCE:
            expect.that(False, f"{label}: not sent, the service stopped answering")
            return None
        got = http_call(
            method,
            f"http://127.0.0.1:{sol.port}{path}",
            json_body=body,
            raw_body=raw,
            headers=headers if raw is not None else None,
            timeout=ANSWER_LIMIT,
        )
        if not expect.that(got.status != 0, f"{label}: no answer"):
            # A request that is dropped at once costs no time and is not counted.
            if got.seconds > ANSWER_LIMIT / 2:
                late.append(label)
            return None
        expect.equal(got.status, status, f"{label}: status")
        if status == 204:
            expect.equal(got.body, b"", f"{label}: a 204 has no body")
            return None
        kind = got.headers.get("content-type", "").split(";")[0].strip().lower()
        expect.equal(kind, "application/json", f"{label}: Content-Type")
        try:
            return json.loads(got.body)
        except ValueError:
            expect.that(False, f"{label}: the body is not JSON")
            return None

    def missing(method, path, what):
        """Expect the answer to something that does not exist."""
        body = {"text": "nowhere"} if method == "POST" else None
        answer = call(method, path, 404, what, body=body)
        expect.equal(answer, {"error": "not found"}, f"{method} {path} ({what})")

    def listed(path, ids, what):
        """Expect a list of the notes with these ids."""
        wanted = [notes[note_id] for note_id in ids]
        expect.equal(call("GET", path, 200, what), wanted, f"GET {path} ({what})")

    def create(note_id, text, what, **extra):
        """Create a note and expect it to get the given id."""
        notes[note_id] = {"id": note_id, "text": text}
        answer = call("POST", "/notes", 201, what, body={**extra, "text": text})
        expect.equal(answer, notes[note_id], f"POST /notes ({what})")

    notes = {}
    with sol.start() as service:
        if not service.wait_for_port(sol.port, START_LIMIT):
            reason = (
                f"the service does not listen on port {sol.port} within "
                f"{START_LIMIT:.0f} seconds, so the requests were not sent"
            )
            expect.that(False, reason + last_words(service))
            return expect.result()

        def healthy(what):
            """Expect the service to say that it is well."""
            answer = call("GET", "/health", 200, what)
            expect.equal(answer, {"status": "ok"}, f"GET /health ({what})")

        healthy("at the start")
        listed("/notes", [], "no notes yet")
        missing("GET", "/notes/1", "no notes yet")
        for note_id, text in enumerate(TEXTS, start=1):
            create(note_id, text, "a long text" if len(text) > 1000 else "create")
        listed("/notes", [1, 2, 3, 4, 5, 6, 7, 8, 9, 10], "all notes")
        for note_id in (3, 9):
            answer = call("GET", f"/notes/{note_id}", 200, "one note")
            expect.equal(answer, notes[note_id], f"GET /notes/{note_id}")
        for query, ids, what in SEARCHES:
            listed(f"/notes?contains={query}", ids, what)

        # None of these may store a note, use a number or harm the service.
        for raw, what in BAD_BODIES:
            answer = call("POST", "/notes", 400, what, raw=raw)
            error = answer.get("error") if isinstance(answer, dict) else None
            expect.that(
                isinstance(error, str) and error != "" and len(answer) == 1,
                f"POST /notes ({what}): the body is not an object with one key, "
                "error, and a text",
            )
        healthy("after bad requests")
        create(11, "Basil again", "an id after refused requests", id=77, done=True)
        # The body as it is: UTF-8 without escapes, and no Content-Type.
        notes[12] = {"id": 12, "text": "Citt\u00e0"}
        raw = '{"text": "Citt\u00e0"}'.encode("utf-8")
        what = "a UTF-8 body without a Content-Type"
        answer = call("POST", "/notes", 201, what, raw=raw, headers={})
        expect.equal(answer, notes[12], f"POST /notes ({what})")

        missing("GET", "/notes/99", "unknown id")
        missing("GET", "/notes/0", "unknown id")
        missing("GET", "/notes/abc", "the id is not a number")
        missing("GET", "/notes/2x", "the id is not a number")
        # Note 10 exists, and the number readers of some languages take this for 10.
        missing("GET", "/notes/1_0", "the id is not a number")
        missing("GET", "/notes/-1", "the id is not a number of a note")
        missing("DELETE", "/notes/abc", "the id is not a number")
        missing("DELETE", "/notes/99", "unknown id")
        for method in ("GET", "POST", "DELETE"):
            missing(method, "/nothing/here", "unknown path")
            missing(method, "/notes/2/more", "unknown path")
        missing("GET", "/healthy", "unknown path")
        missing("GET", "/notesabc", "unknown path")
        for method, path in (
            ("POST", "/health"),
            ("DELETE", "/health"),
            ("DELETE", "/notes"),
            ("POST", "/notes/2"),
        ):
            missing(method, path, "another method")

        # Delete one note in the middle and the one with the highest number.
        for note_id in (3, 12):
            call("DELETE", f"/notes/{note_id}", 204, "delete")
            missing("GET", f"/notes/{note_id}", "a deleted note")
            missing("DELETE", f"/notes/{note_id}", "a deleted note")
        listed("/notes", [1, 2, 4, 5, 6, 7, 8, 9, 10, 11], "after two were deleted")
        listed("/notes?contains=BASIL", [1, 9, 11], "contains after two were deleted")
        create(13, "Last one", "the id of a deleted note is never used again")
        listed("/notes", [1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 13], "at the end")
        # A service that ends by itself, or whose first process does, needs time.
        # After a failure the verdict is known, and waiting adds nothing.
        if expect.result().passed:
            time.sleep(PAUSE)
        healthy("after a pause")
        if not service.alive():
            expect.that(False, "the service ended by itself" + last_words(service))
    return expect.result()
