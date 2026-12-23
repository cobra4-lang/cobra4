"""The sizes recorded in ``evals/results`` still follow from the solutions there.

A change of the measures would make later exams incomparable with the recorded
ones without a word. So every recorded solution is measured again.
"""

import re
from pathlib import Path

import pytest

from evals.harness.config import c4_home
from evals.harness.measure import Size, measure
from evals.harness.results import RunRecord, load_records
from evals.harness.tasks import SOLUTION_FILE
from tests.evals.conftest import REPO

EXAMS = sorted(path.parent for path in REPO.glob("evals/results/*/solutions"))


def solution_path(exam: Path, record: RunRecord) -> Path:
    """Return where the solution of a run is kept."""
    suffix = Path(SOLUTION_FILE[record.lang]).suffix
    name = f"{record.task}.{record.lang}.{record.run}{suffix}"
    return exam / "solutions" / name


def differences(exam: Path, lang: str) -> dict[str, tuple[Size, Size]]:
    """Return the recorded and the present size of each solution that differs."""
    found = {}
    records = [record for record in load_records(exam) if record.lang == lang]
    assert records, f"{exam.name} has no run in {lang}"
    for record in records:
        path = solution_path(exam, record)
        # A run without a solution has a size too: no tokens and no lines.
        sizes = Size(record.tokens, record.lines), measure(path, lang)
        if sizes[0] != sizes[1]:
            found[path.name] = sizes
    return found


def home_version(home: Path) -> str:
    """Return the version of the cobra4 in ``home`` without importing it."""
    text = (home / "cobra4" / "__init__.py").read_text(encoding="utf-8")
    found = re.search(r"""^__version__ = ["']([^"']+)["']""", text, re.MULTILINE)
    assert found, f"the cobra4 in {home} does not name its version"
    return found[1]


def check_cobra4_sizes(exam: Path) -> None:
    """Measure the cobra4 solutions of an exam again, if that can be done.

    Another version of cobra4 may split a program into other tokens, so only
    the version that the name of the exam ends with can confirm its sizes.
    """
    if c4_home() is None:
        pytest.skip("EXAM_C4_HOME is not set: no lexer to count cobra4 tokens with")
    version = home_version(c4_home())
    if not exam.name.endswith(f"-{version}"):
        pytest.skip(f"{exam.name} was not recorded on the cobra4 under test, {version}")
    assert differences(exam, "cobra4") == {}


def test_there_is_a_recorded_exam():
    assert EXAMS


@pytest.mark.parametrize("exam", EXAMS, ids=lambda path: path.name)
def test_every_kept_solution_belongs_to_a_run(exam):
    recorded = {solution_path(exam, record) for record in load_records(exam)}
    assert set((exam / "solutions").iterdir()) <= recorded


@pytest.mark.parametrize("exam", EXAMS, ids=lambda path: path.name)
def test_recorded_python_sizes_are_measured_again(exam):
    assert differences(exam, "python") == {}


def test_cobra4_sizes_of_another_version_are_skipped(tmp_path, monkeypatch):
    package = tmp_path / "home" / "cobra4"
    package.mkdir(parents=True)
    # Importing this package would fail: its version is only read.
    text = '__version__ = "10.6.2"\nraise RuntimeError("imported")\n'
    (package / "__init__.py").write_text(text, encoding="utf-8")
    monkeypatch.setenv("EXAM_C4_HOME", str(tmp_path / "home"))
    with pytest.raises(pytest.skip.Exception, match="exam-0.6.2.*10.6.2"):
        check_cobra4_sizes(tmp_path / "exam-0.6.2")


@pytest.mark.parametrize("exam", EXAMS, ids=lambda path: path.name)
def test_recorded_cobra4_sizes_are_measured_again(exam):
    check_cobra4_sizes(exam)
