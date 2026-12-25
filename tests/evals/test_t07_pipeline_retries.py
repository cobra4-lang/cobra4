"""Tests of the exam task t07_pipeline_retries: what its checker accepts and rejects."""

import pytest

from evals.harness.testing import check_python_source, reference_source

ID = "t07_pipeline_retries"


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
            'fetch("/orders", attempts=4)',
            'fetch("/orders", attempts=1)',
            "invoice.json",
            id="does_not_retry_orders",
        ),
        pytest.param(
            'discounts = fetch("/discounts", attempts=3)',
            'discounts = fetch("/discounts", attempts=1)\n'
            '    if discounts is None and fetch("/discounts", attempts=2) is not None:\n'
            "        discounts = {}",
            "invoice.json",
            id="loses_the_discounts_of_a_retry",
        ),
        pytest.param(
            'discounts = fetch("/discounts", attempts=3)',
            'discounts = {} if fetch("/discounts", attempts=1) is not None else None\n'
            "    if discounts is None:\n"
            '        discounts = fetch("/discounts", attempts=2)',
            "invoice.json",
            id="loses_the_discounts_of_the_first_attempt",
        ),
        pytest.param(
            'fetch("/orders", attempts=4)',
            'fetch("/orders", attempts=3)',
            "invoice.json",
            id="gives_up_on_orders_too_early",
        ),
        pytest.param(
            'fetch("/orders", attempts=4)',
            'fetch("/orders", attempts=9)',
            "requests to /orders",
            id="retries_orders_too_often",
        ),
        pytest.param(
            'fetch("/discounts", attempts=3)',
            'fetch("/discounts", attempts=6)',
            "requests to /discounts",
            id="retries_discounts_too_often",
        ),
        pytest.param(
            "if discounts is not None else",
            "if discounts else",
            "invoice.json",
            id="takes_no_discounts_for_unavailable",
        ),
        pytest.param(
            "eur = round(eur, 2)",
            "pass",
            "invoice.json",
            id="does_not_round",
        ),
        pytest.param(
            'order["amount"] / rates[order["currency"]] *',
            'round(order["amount"] / rates[order["currency"]], 2) *',
            "invoice.json",
            id="rounds_before_the_discount",
        ),
        pytest.param(
            'sum(row["eur"] for row in rows)',
            'sum(o["amount"] / rates[o["currency"]] for o in orders)',
            "total_eur",
            id="adds_up_exact_amounts",
        ),
        pytest.param(
            "invoice = {",
            'fetch("/rates", attempts=1)\n    invoice = {',
            "requests to /rates",
            id="repeats_a_request_that_succeeded",
        ),
        pytest.param(
            "sys.exit(",
            "return print(",
            "exit status",
            id="hides_that_orders_failed",
        ),
        pytest.param(
            'fetch("/discounts", attempts=3)',
            'fetch("/discounts", attempts=2)',
            "requests to /discounts",
            id="gives_up_on_discounts_too_early",
        ),
        pytest.param(
            '(discounts or {}).get(order["id"], 0)',
            'discounts.get(order["id"], 0)',
            "invoice.json",
            id="cannot_go_on_without_discounts",
        ),
        pytest.param(
            '(discounts or {}).get(order["id"], 0)',
            '(discounts or {}).get(order["id"], 0) // 1',
            "invoice.json",
            id="drops_the_fraction_of_a_percent",
        ),
        pytest.param(
            "for order in orders:",
            'for order in sorted(orders, key=lambda order: order["id"]):',
            "invoice.json",
            id="sorts_the_orders",
        ),
        pytest.param(
            "rows.append(",
            "eur and rows.append(",
            "invoice.json",
            id="leaves_out_an_order_that_costs_nothing",
        ),
        pytest.param(
            "sys.exit(",
            'Path("invoice.json").write_text("{}")\n        sys.exit(',
            "invoice.json must not be written",
            id="writes_an_invoice_without_orders",
        ),
        pytest.param(
            '"applied" if discounts is not None else "unavailable"',
            '"applied"',
            "invoice.json",
            id="never_says_that_discounts_are_unavailable",
        ),
    ],
)
def test_wrong_variant_fails(fragment, wrong_fragment, word):
    assert word in failures_of(fragment, wrong_fragment)


def test_long_pauses_break_the_run_limit_and_end_the_check():
    failures = failures_of(
        "        if response.status_code == 200:",
        '        __import__("time").sleep(0 if response.ok else 6)\n'
        "        if response.status_code == 200:",
    )
    assert "more than 20 seconds" in failures
    assert "orders always fail: not run" in failures
