"""The checker of t03_http_service accepts the reference, rejects wrong ones."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from evals.harness.testing import check_python_source, reference_source

ID = "t03_http_service"

# The first process starts a second one that serves, and ends when that one has
# answered a request to delete.
LEAVES_A_CHILD = """\
if __name__ == "__main__" and "SECOND" not in os.environ:
    import subprocess, sys, time

    subprocess.Popen([sys.executable, __file__], env={**os.environ, "SECOND": "1"})
    while not os.path.exists("deleted"):
        time.sleep(0.002)
    os._exit(0)
if __name__ == "__main__":
    delete = Notes.do_DELETE
    Notes.do_DELETE = lambda self: (delete(self), open("deleted", "w").close())
"""

# The same, but the first process ends one second after the note that the check
# creates last. All answers are right: only the pause of the check shows it.
ENDS_AFTER_THE_LAST_NOTE = """\
if __name__ == "__main__" and "SECOND" not in os.environ:
    import subprocess, sys, time

    subprocess.Popen([sys.executable, __file__], env={**os.environ, "SECOND": "1"})
    while not os.path.exists("last"):
        time.sleep(0.002)
    time.sleep(1)
    os._exit(0)
if __name__ == "__main__":
    post = Notes.do_POST
    Notes.do_POST = lambda self: (post(self), 13 in self.notes and open("last", "w"))
"""

# name: (fragment of the reference, wrong replacement, word in the failures)
VARIANTS = {
    "create_answers_200": ("self.reply(201, note)", "self.reply(200, note)", "201"),
    "contains_is_case_sensitive": (
        'wanted.lower() in note["text"].lower()',
        'wanted in note["text"]',
        "contains",
    ),
    "contains_is_ignored": (
        'if wanted.lower() in note["text"].lower()',
        "",
        "contains",
    ),
    "ids_are_reused": (
        "note_id = next(self.ids)",
        "note_id = max(self.notes, default=0) + 1",
        "never used again",
    ),
    "text_of_any_type": (
        "isinstance(text, str) and text",
        "text",
        "text is not a string",
    ),
    "body_that_is_not_an_object": (
        'body.get("text") if isinstance(body, dict) else None',
        'body.get("text")',
        "not an object",
    ),
    "body_that_is_not_json": ("except ValueError:", "except KeyError:", "not JSON"),
    "id_that_is_not_a_number": (
        "int(tail) if tail.isdecimal() else None",
        "int(tail)",
        "not a number",
    ),
    "id_with_an_underscore": (
        "int(tail) if tail.isdecimal() else None",
        'int(tail) if tail.replace("_", "").isdecimal() else None',
        "/notes/1_0 (the id is not a number)",
    ),
    "delete_keeps_the_note": (
        "self.notes.pop(note_id, None)",
        "self.notes.get(note_id)",
        "deleted",
    ),
    "blank_text_is_refused": (
        "isinstance(text, str) and text",
        "isinstance(text, str) and text.strip()",
        "POST /notes (create)",
    ),
    "same_text_is_refused": (
        "isinstance(text, str) and text",
        "isinstance(text, str) and text and text not in str(self.notes)",
        "POST /notes (create)",
    ),
    "text_is_trimmed": (
        '{"id": note_id, "text": text}',
        '{"id": note_id, "text": text.strip() or text}',
        "POST /notes (create)",
    ),
    "searches_the_whole_note": (
        'note["text"].lower()',
        "json.dumps(note).lower()",
        "contains",
    ),
    "sorts_ids_as_text": (
        "in self.notes.values()",
        "in sorted(self.notes.values(), key=lambda note: str(note['id']))",
        "at the end",
    ),
    "matches_paths_by_their_start": (
        'url.path == "/health"',
        'url.path.startswith("/health")',
        "unknown path",
    ),
    "posts_to_any_path": ('.path != "/notes"', '.path == ""', "unknown path"),
    "drops_a_body_that_is_not_utf8": (
        "except ValueError:",
        "except json.JSONDecodeError:",
        "not UTF-8",
    ),
    "accepts_text_after_the_object": (
        'json.loads(raw.decode("utf-8"))',
        'json.JSONDecoder().raw_decode(raw.decode("utf-8"))[0]',
        "after the object",
    ),
    "long_text_is_refused": (
        "isinstance(text, str) and text",
        "isinstance(text, str) and 0 < len(text) <= 100",
        "a long text",
    ),
    "reads_the_start_of_the_body": (
        "self.rfile.read(size)",
        "self.rfile.read(min(size, 1000))",
        "a long text",
    ),
    "lists_notes_at_a_longer_path": (
        'url.path == "/notes"',
        'url.path in ("/notes", "/notesabc")',
        "/notesabc",
    ),
    "health_for_any_method": (
        'if urlsplit(self.path).path != "/notes":',
        'if urlsplit(self.path).path == "/health":\n'
        '            self.reply(200, {"status": "ok"})\n'
        "            return\n"
        '        if urlsplit(self.path).path != "/notes":',
        "another method",
    ),
    "more_than_an_error_in_a_400": (
        '{"error": "text is required"}',
        '{"error": "text is required", "field": "text"}',
        "one key",
    ),
    "leaves_a_child_behind": (
        'if __name__ == "__main__":\n',
        LEAVES_A_CHILD,
        "ended by itself",
    ),
    "ends_after_the_last_note": (
        'if __name__ == "__main__":\n',
        ENDS_AFTER_THE_LAST_NOTE,
        "ended by itself",
    ),
    "long_text_is_cut": (
        '{"id": note_id, "text": text}',
        '{"id": note_id, "text": text[:199_999]}',
        "a long text",
    ),
    "plain_text_answers": ("application/json", "text/plain", "Content-Type"),
}


def test_reference_solution_passes():
    """A correct program passes."""
    result = check_python_source(ID, reference_source(ID))
    assert result.passed, result.failures


def test_empty_program_fails():
    """A program that does nothing fails."""
    assert not check_python_source(ID, "").passed


@pytest.fixture(scope="module")
def verdicts():
    """Check the wrong variants a few at a time: they spend their time waiting."""
    pool = ThreadPoolExecutor(5)
    source = reference_source(ID)
    yield {
        name: pool.submit(check_python_source, ID, source.replace(right, changed))
        for name, (right, changed, _word) in VARIANTS.items()
    }
    pool.shutdown(cancel_futures=True)


@pytest.mark.parametrize("name", VARIANTS)
def test_wrong_variant_fails(name, verdicts):
    """Each wrong variant fails for the reason it is wrong."""
    right, changed, word = VARIANTS[name]
    assert right in reference_source(ID) and right != changed
    result = verdicts[name].result()
    assert not result.passed and word in " ".join(result.failures), result.failures
