"""Tests of the exam task t02_api_client: what its checker accepts and rejects."""

import pytest

from evals.harness.testing import check_python_source, reference_source

ID = "t02_api_client"


def failures_of(fragment: str, wrong_fragment: str) -> str:
    """Check the reference with one fragment replaced; return the failures."""
    source = reference_source(ID)
    wrong = source.replace(fragment, wrong_fragment)
    assert wrong != source
    result = check_python_source(ID, wrong)
    assert not result.passed
    return " ".join(result.failures)


def test_reference_solution_passes():
    result = check_python_source(ID, reference_source(ID))
    assert result.passed, result.failures


def test_empty_program_fails():
    assert not check_python_source(ID, "").passed


@pytest.mark.parametrize(
    ("fragment", "wrong_fragment", "word"),
    [
        pytest.param(
            'page = answer["next_page"]',
            "page = None",
            "inventory.json",
            id="stops_after_the_first_page",
        ),
        pytest.param(
            "if response.status_code == 404:",
            "if False:",
            "inventory.json",
            id="crashes_on_a_missing_stock_record",
        ),
        pytest.param(
            'page = answer["next_page"]',
            'page = page + 1 if len(answer["items"]) == 4 else None',
            "inventory.json",
            id="takes_a_short_page_for_the_last",
        ),
        pytest.param(
            'page = answer["next_page"]',
            "page = page + 1 if page < 3 else None",
            "pages requested",
            id="assumes_three_pages",
        ),
        pytest.param(
            'key=lambda item: item["id"]',
            'key=lambda item: str(item["id"])',
            "inventory.json",
            id="sorts_ids_as_text",
        ),
        pytest.param(
            "return None  # no record",
            "return 0",
            "inventory.json",
            id="reports_zero_for_a_missing_record",
        ),
        pytest.param(
            'if item["stock"])',
            'if item["stock"] is not None)',
            "summary.json",
            id="counts_items_that_are_sold_out",
        ),
        pytest.param(
            'page = answer["next_page"]',
            'page = answer["next_page"] if answer["items"] else None',
            "inventory.json",
            id="takes_an_empty_page_for_the_last",
        ),
        pytest.param(
            'page = answer["next_page"]',
            "page += 1\n"
            '        if requests.get(f"{API_URL}/items?page={page}").status_code == 404:\n'
            "            page = None",
            "pages requested",
            id="asks_for_pages_until_one_is_missing",
        ),
        pytest.param(
            "for item in read_items()\n",
            'for item in {i["name"]: i for i in read_items()}.values()\n',
            "inventory.json",
            id="merges_items_of_the_same_name",
        ),
        pytest.param(
            'item["stock"] or 0',
            'item["stock"] or 1',
            "summary.json",
            id="counts_the_value_of_unknown_stock",
        ),
    ],
)
def test_wrong_variant_fails(fragment, wrong_fragment, word):
    assert word in failures_of(fragment, wrong_fragment)


def test_a_program_that_hangs_breaks_the_run_limit_and_ends_the_check():
    failures = failures_of("\nmain()", '\n__import__("time").sleep(60)\nmain()')
    assert "more than 10 seconds" in failures
    assert "one page: not run" in failures


def test_an_unrounded_sum_passes():
    # The statement gives a tolerance, not a way of rounding.
    source = reference_source(ID)
    unrounded = source.replace("round(value, 2)", "value")
    assert unrounded != source
    result = check_python_source(ID, unrounded)
    assert result.passed, result.failures
