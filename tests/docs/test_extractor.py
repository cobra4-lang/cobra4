"""Tests of how code blocks are found in Markdown; each writes its own pages."""

from pathlib import Path

import pytest

from tests.docs.blocks import DocumentationError, extract_blocks, source_files


def blocks_of(tmp_path: Path, text: str):
    """Write ``text`` as a page and return its blocks."""
    page = tmp_path / "page.md"
    page.write_bytes(text.encode("utf-8"))
    return extract_blocks(page, tmp_path)


def mistake_in(tmp_path: Path, text: str) -> str:
    """Return the message of the mistake that ``text`` must cause."""
    with pytest.raises(DocumentationError) as caught:
        blocks_of(tmp_path, text)
    return str(caught.value)


# ---------- Fences ----------


def test_a_block_knows_its_page_index_line_and_text(tmp_path):
    """Both info strings are found, counted from one, with the line of the code."""
    first, second = blocks_of(
        tmp_path, "# T\n\n```cobra4\na = 1\n\nb = 2\n```\ntext\n```c4\nc = 3\n```\n"
    )
    assert (first.path, first.index, first.line) == ("page.md", 1, 4)
    assert first.text == "a = 1\n\nb = 2\n"
    assert (first.fragment, first.output) == (None, None)
    assert (second.key, second.line, second.text) == ("page.md#2", 10, "c = 3\n")


def test_a_longer_fence_holds_shorter_ones(tmp_path):
    """Only a fence at least as long as the opening one closes a block."""
    (block,) = blocks_of(tmp_path, "````cobra4\na = 1\n```\nb = 2\n````\n")
    assert block.text == "a = 1\n```\nb = 2\n"


def test_a_fence_shown_inside_another_block_is_not_a_block(tmp_path):
    """A page about Markdown may show fences and markers as text."""
    text = (
        "````markdown\n<!-- c4-doc: fragment -->\n```cobra4\na = 1\n```\n````\n"
        "```cobra4\nb = 2\n```\n"
    )
    assert [block.text for block in blocks_of(tmp_path, text)] == ["b = 2\n"]


def test_tildes_open_and_close_a_block(tmp_path):
    """Backticks do not close a block opened with tildes."""
    (block,) = blocks_of(tmp_path, "~~~cobra4\na = 1\n```\n~~~\n")
    assert block.text == "a = 1\n```\n"


def test_fences_in_lists_lose_the_indentation_of_the_list(tmp_path):
    """The code keeps its own indentation, also right after a list marker."""
    text = (
        "1. Step:\n\n    ```cobra4\n    if x {\n        y()\n\n    }\n    ```\n"
        "- ```c4\n  z = 1\n  ```\n\t```c4\n\tw = 1\n\t```\n"
    )
    assert [block.text for block in blocks_of(tmp_path, text)] == [
        "if x {\n    y()\n\n}\n",
        "z = 1\n",
        "w = 1\n",
    ]


def test_fences_in_quotes_lose_the_quote_marks(tmp_path):
    """The marks are not code, with or without the space after them."""
    text = (
        "> Note\n>\n> ```cobra4\n> a = 1\n>\n>     b = 2\n>c = 3\n> ```\n"
        "> > ```c4\n> > d = 4\n> > ```\n"
        "- > 1. ```c4\n  >    e = 5\n  >    ```\n"
    )
    assert [block.text for block in blocks_of(tmp_path, text)] == [
        "a = 1\n\n    b = 2\nc = 3\n",
        "d = 4\n",
        "e = 5\n",
    ]


def test_other_languages_are_ignored(tmp_path):
    """Neither another language, nor none, nor code in a sentence is a block."""
    text = (
        "```python\na\n```\n```\nb\n```\n```cobra4x\nc\n```\n"
        "```cobra4``` in a sentence\n"
    )
    assert blocks_of(tmp_path, text) == []


@pytest.mark.parametrize(
    "info", [" cobra4", 'cobra4 title="x.c4"', "{ .cobra4 .annotate }", "{.c4}", "C4"]
)
def test_attributes_of_a_fence_do_not_hide_the_block(tmp_path, info):
    """The site accepts more than the bare name of the language."""
    assert len(blocks_of(tmp_path, f"```{info}\na = 1\n```\n")) == 1


def test_windows_line_ends_give_the_same_block(tmp_path):
    """The text and its hash do not depend on how the page was checked out."""
    text = "\n```cobra4\na = 1\nb = 2\n```\n\n```output\n1\n```\n"
    unix = blocks_of(tmp_path, text)
    windows = blocks_of(tmp_path, text.replace("\n", "\r\n"))
    assert windows == unix
    assert windows[0].sha1 == unix[0].sha1
    assert "\r" not in windows[0].text + windows[0].output


def test_the_hash_is_the_sha1_of_the_text(tmp_path):
    """The lists hold this value, so it must never change by itself."""
    (block,) = blocks_of(tmp_path, "```cobra4\na = 1\n```\n")
    # printf 'a = 1\n' | sha1sum
    assert block.sha1 == "31bd2185b0feac6e0c3da31b83b83819ef32a9a6"


def test_the_hash_covers_the_expected_output(tmp_path):
    """A listed block whose page now shows another output is another block."""
    code = "```cobra4\na = 1\n```\n"
    fences = ["", "```output\n```\n", "```output\n1\n```\n", "```output\n2\n```\n"]
    hashes = [blocks_of(tmp_path, code + fence)[0].sha1 for fence in fences]
    # Stating that nothing is printed is not the same as stating nothing.
    assert len(set(hashes)) == 4
    # printf 'a = 1\n\0001\n' | sha1sum
    assert hashes[2] == "a0d1a1149fd349ff2bace8583fbd46b54189439c"
    # What moves from the code to the output changes the hash as well.
    (moved,) = blocks_of(tmp_path, "```cobra4\na = 1\n1\n```\n```output\n```\n")
    assert moved.sha1 not in hashes


@pytest.mark.parametrize(
    "text",
    [
        "\n```cobra4\na = 1\n",
        "\n```python\na = 1\n",
        "\n````cobra4\na = 1\n```\n",
        "\n> ```cobra4\n> a = 1\n\n```python\n```\n",
        "\n> ```cobra4\n1 > 0\n> ```\n",
    ],
)
def test_a_fence_that_never_closes_is_a_mistake(tmp_path, text):
    """In any language: what follows it would be hidden."""
    assert mistake_in(tmp_path, text).startswith("page.md:2: this fence never closes")


@pytest.mark.parametrize(
    "text",
    [
        "\n```python\nx\n\nText\n\n```cobra4\nfn (\n```\n",
        "\n~~~python\nx\n\nText\n\n~~~cobra4\nfn (\n~~~\n",
        "\n```\nx\n\nText\n\n````{ .cobra4 }\nfn (\n````\n",
        "\n```cobra4\na = 1\n\nText\n\n```bash\nls\n```\n",
        "\n```python\nx\n\n- ```cobra4\n  fn (\n  ```\n",
        "\n```python\nx\n\n1. Step:\n\n    ```cobra4\n    fn (\n    ```\n\n```\n",
        "\n```python\nx\n\n> ```cobra4\n> fn (\n> ```\n\n```\n",
        "\n- ```python\n  x\n\n  ```cobra4\n  fn (\n  ```\n",
        "\n> ```python\n> x\n>\n> ```cobra4\n> fn (\n> ```\n",
    ],
    ids=[
        "backticks",
        "tildes",
        "no-language",
        "open-cobra4",
        "next-after-a-list-marker",
        "next-in-a-list",
        "next-in-a-quote",
        "both-in-a-list",
        "both-in-a-quote",
    ],
)
def test_a_fence_left_open_before_another_block_is_a_mistake(tmp_path, text):
    """The end of the next block must not pass for the end of this one."""
    assert mistake_in(tmp_path, text).startswith("page.md:2: ")


@pytest.mark.parametrize(
    "text",
    [
        "````markdown\n```cobra4\nfn (\n```\n````\n",
        "~~~markdown\n```cobra4\nfn (\n```\n~~~\n",
        "```markdown\n~~~~cobra4\nfn (\n~~~~\n```\n",
        "> ````markdown\n> ```cobra4\n> fn (\n> ```\n> ````\n",
    ],
)
def test_a_block_may_show_fences_that_cannot_close_it(tmp_path, text):
    """Shorter fences and those of the other character are text."""
    assert blocks_of(tmp_path, text) == []


def test_code_left_of_its_fence_is_a_mistake(tmp_path):
    """Renderers disagree about where such a block ends."""
    text = "- a\n\n    ```cobra4\n    a = 1\nb = 2\n    ```\n"
    assert mistake_in(tmp_path, text).startswith("page.md:5: ")


# ---------- Fragments ----------


def test_a_marker_makes_the_next_block_a_fragment(tmp_path):
    """The reason is kept; the block after it is an ordinary one."""
    text = (
        "<!-- c4-doc: fragment: shows: one clause -->\n```cobra4\na\n```\n"
        "```cobra4\nb\n```\n"
        "> <!-- c4-doc: fragment: quoted -->\n> ```cobra4\n> c\n> ```\n"
    )
    reasons = [block.fragment for block in blocks_of(tmp_path, text)]
    assert reasons == ["shows: one clause", None, "quoted"]


@pytest.mark.parametrize(
    "marker",
    [
        "<!-- c4-doc: fragment -->",
        "<!-- c4-doc: fragment: -->",
        "<!-- c4-doc: fragment:   -->",
        "<!-- c4-doc: fragmnt: reason -->",
        "<!-- c4-doc fragment: reason -->",
        "<!-- c4-doc: fragment: not closed",
        "<!-- c4-doc: fragment: --> text -->",
        "<!-- c4-doc: fragment: reason --> text -->",
        "text <!-- c4-doc: fragment: reason -->",
    ],
)
def test_a_marker_that_is_not_complete_is_a_mistake(tmp_path, marker):
    """A marker without a reason, or misspelt, is never ignored."""
    message = mistake_in(tmp_path, f"\n{marker}\n```cobra4\na\n```\n")
    assert message.startswith("page.md:2: ")
    assert "<!-- c4-doc: fragment: REASON -->" in message


@pytest.mark.parametrize(
    "after", ["", "\n```cobra4\na\n```\n", "```python\na\n```\n", "text\n"]
)
def test_a_marker_without_its_block_is_a_mistake(tmp_path, after):
    """The marker belongs on the line right before a cobra4 fence."""
    message = mistake_in(tmp_path, f"\n<!-- c4-doc: fragment: r -->\n{after}")
    assert message.startswith("page.md:2: ")
    assert "not followed by a cobra4 block" in message


def test_a_marker_quoted_in_a_sentence_is_text(tmp_path):
    """A page may explain the marker."""
    text = "Write `<!-- c4-doc: fragment: REASON -->` before it.\n"
    assert blocks_of(tmp_path, text) == []


# ---------- Expected output ----------


def test_output_is_attached_when_only_blank_lines_are_between(tmp_path):
    """With or without a blank line, and also when nothing is printed."""
    text = (
        "```cobra4\na\n```\n```output\n1\n 2\n```\n"
        "```cobra4\nb\n```\n\n\n```output\n```\n"
    )
    assert [b.output for b in blocks_of(tmp_path, text)] == ["1\n 2\n", ""]


@pytest.mark.parametrize("between", ["text\n", "```bash\nc4 run x\n```\n"])
def test_output_after_something_else_is_not_attached(tmp_path, between):
    """It describes whatever stands between."""
    text = f"```cobra4\na\n```\n{between}```output\n1\n```\n"
    assert [block.output for block in blocks_of(tmp_path, text)] == [None]


def test_a_fragment_with_output_is_a_mistake(tmp_path):
    """A fragment is never executed, so its output would never be compared."""
    text = "<!-- c4-doc: fragment: r -->\n```cobra4\na\n```\n```output\n1\n```\n"
    assert mistake_in(tmp_path, text).startswith("page.md:5: ")


# ---------- Included files ----------


def test_an_included_file_is_the_text_of_the_block(tmp_path):
    """Readers of the site see the file, not the line that includes it."""
    (tmp_path / "examples").mkdir()
    (tmp_path / "examples" / "x.c4").write_bytes(b"a = 1\r\n\r\nb = 2\r\n")
    (block,) = blocks_of(tmp_path, '```cobra4\n--8<-- "examples/x.c4"\n```\n')
    assert block.text == "a = 1\n\nb = 2\n"


@pytest.mark.parametrize(
    "line",
    [
        '--8<-- "missing.c4"',
        '--8<-- "../outside.c4"',
        '--8<-- "page.md:part"',
        "--8<--",
        '--8<--"page.md"',
        ';--8<-- "page.md"',
        '--8<-- "nested.c4"',
    ],
)
def test_an_include_that_cannot_be_followed_is_a_mistake(tmp_path, line):
    """Taken as code, such a line is a valid comparison and would pass."""
    root = tmp_path / "root"
    root.mkdir()
    (tmp_path / "outside.c4").write_bytes(b"a = 1\n")
    (root / "nested.c4").write_bytes(b'--8<-- "page.md"\n')
    message = mistake_in(root, f"```cobra4\na = 1\n{line}\n```\n")
    assert message.startswith("page.md:3: ")


def test_a_page_may_not_bring_in_blocks_that_no_source_has(tmp_path):
    """A page that includes another file shows the blocks of that file."""
    (tmp_path / "NEWS.md").write_bytes(b"# News\n")
    text = '\n--8<-- "NEWS.md"\n'
    assert blocks_of(tmp_path, text) == []
    (tmp_path / "NEWS.md").write_bytes(b"```cobra4\na = 1\n```\n")
    message = mistake_in(tmp_path, text)
    assert message.startswith("page.md:2: ") and "NEWS.md" in message
    # The blocks of a source are checked where they are written.
    (tmp_path / "README.md").write_bytes(b"```cobra4\na = 1\n```\n")
    assert blocks_of(tmp_path, '--8<-- "README.md"\n') == []


# ---------- Source files ----------


def test_text_that_is_not_utf8_is_a_mistake_with_its_line(tmp_path):
    """A page that cannot be read is not a page without blocks."""
    page = tmp_path / "page.md"
    page.write_bytes(b"one\ntwo \xff\n")
    with pytest.raises(DocumentationError, match=r"^page\.md:2: .*UTF-8"):
        extract_blocks(page, tmp_path)
    with pytest.raises(DocumentationError, match=r"^gone\.md:1: .*cannot be read"):
        extract_blocks(tmp_path / "gone.md", tmp_path)


def test_the_sources_are_the_readme_the_manual_and_the_pages(tmp_path):
    """Design records and other files are left out; the order is fixed."""
    for name in [
        "README.md",
        "AI_HELPER.md",
        "CHANGELOG.md",
        "docs/index.md",
        "docs/B.md",
        "docs/a/x.md",
        "docs/a/rfc/y.md",
        "docs/a/style.css",
        "docs/rfc/0001.md",
        "docs/rfc/deep/0002.md",
    ]:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"")
    names = [path.relative_to(tmp_path).as_posix() for path in source_files(tmp_path)]
    assert names == [
        "AI_HELPER.md",
        "README.md",
        "docs/B.md",
        "docs/a/rfc/y.md",
        "docs/a/x.md",
        "docs/index.md",
    ]


@pytest.mark.parametrize("missing", ["README.md", "AI_HELPER.md", "docs"])
def test_a_source_that_is_gone_is_a_mistake(tmp_path, missing):
    """Renaming the manual must not end the checks of its blocks."""
    for name in {"README.md", "AI_HELPER.md"} - {missing}:
        (tmp_path / name).write_bytes(b"")
    if missing != "docs":
        (tmp_path / "docs").mkdir()
        (tmp_path / "docs" / "index.md").write_bytes(b"")
    with pytest.raises(DocumentationError, match=missing):
        source_files(tmp_path)
