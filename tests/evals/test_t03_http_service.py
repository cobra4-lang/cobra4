"""The checker of t03_http_service accepts the reference, rejects wrong ones."""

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
        "body = json.loads(raw)",
        "body = json.JSONDecoder().raw_decode(raw.decode('utf-8'))[0]",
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
    "plain_text_answers": ("application/json", "text/plain", "Content-Type"),
}


def test_reference_solution_passes():
    """A correct program passes."""
    result = check_python_source(ID, reference_source(ID))
    assert result.passed, result.failures


def test_empty_program_fails():
    """A program that does nothing fails."""
    assert not check_python_source(ID, "").passed


@pytest.mark.parametrize("name", VARIANTS)
def test_wrong_variant_fails(name):
    """Each wrong variant fails for the reason it is wrong."""
    right, changed, word = VARIANTS[name]
    wrong = reference_source(ID).replace(right, changed)
    assert wrong != reference_source(ID)
    result = check_python_source(ID, wrong)
    assert not result.passed and word in " ".join(result.failures), result.failures
