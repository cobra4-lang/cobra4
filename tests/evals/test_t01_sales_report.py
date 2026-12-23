"""Tests of the exam task t01_sales_report: its checker and its reference."""

from evals.harness.testing import check_python_source, reference_source

ID = "t01_sales_report"


def failures_of(old: str, new: str) -> str:
    """Check the reference with one fragment replaced; return the failures."""
    source = reference_source(ID)
    wrong = source.replace(old, new)
    assert wrong != source
    result = check_python_source(ID, wrong)
    assert not result.passed
    return " ".join(result.failures)


def failures_with(*swaps: tuple[str, str]) -> str:
    """Check the reference with several fragments replaced; return the failures."""
    source = reference_source(ID)
    for old, new in swaps:
        assert old in source, old
        source = source.replace(old, new)
    result = check_python_source(ID, source)
    assert not result.passed
    return " ".join(result.failures)


def test_reference_solution_passes():
    result = check_python_source(ID, reference_source(ID))
    assert result.passed, result.failures


def test_empty_program_fails():
    assert not check_python_source(ID, "").passed


def test_counting_refunded_orders_fails():
    found = failures_of(
        'row["status"] != "paid"', 'row["status"] not in ("paid", "refunded")'
    )
    assert "countries" in found


def test_sorting_ascending_fails():
    found = failures_of('(-entry["total"],', '(entry["total"],')
    assert "country order" in found


def test_ignoring_the_tie_between_customers_fails():
    found = failures_of(
        "key=lambda name: (-by_customer[name], name)",
        "key=lambda name: -by_customer[name]",
    )
    assert "top_customer" in found


def test_counting_every_empty_amount_as_skipped_fails():
    found = failures_of(
        'if row["status"] != "paid":',
        'skipped += row["amount"] == "" and row["status"] != "paid"\n'
        '            if row["status"] != "paid":',
    )
    assert "skipped" in found


def test_listing_countries_without_counted_orders_fails():
    found = failures_of(
        'if row["status"] != "paid":',
        'totals[row["country"]][row["customer"]] += 0\n'
        '            if row["status"] != "paid":',
    )
    assert "country order" in found


def test_ignoring_the_tie_between_countries_fails():
    found = failures_of(
        'key=lambda entry: (-entry["total"], entry["country"])',
        'key=lambda entry: -entry["total"]',
    )
    assert "country order" in found


def test_naming_the_customer_of_the_largest_single_order_fails():
    source = reference_source(ID)
    keep = 'totals[row["country"]][row["customer"]] += Decimal(row["amount"])'
    key = "key=lambda name: (-by_customer[name], name)"
    assert keep in source and key in source
    # Remember each customer's largest order and rank by it instead of the sum.
    wrong = source.replace(
        keep,
        keep + '\n            spot = (row["country"], row["customer"])'
        '\n            BIGGEST[spot] = max(BIGGEST.get(spot, 0), Decimal(row["amount"]))',
    ).replace(key, "key=lambda name: (-BIGGEST[(country, name)], name)")
    wrong = wrong.replace("def read_orders", "BIGGEST = {}\n\n\ndef read_orders")
    result = check_python_source(ID, wrong)
    assert not result.passed and "top_customer" in " ".join(result.failures)


TOP_KEY = "key=lambda name: (-by_customer[name], name)"
TOP_LINE = "top = min(by_customer, key=lambda name: (-by_customer[name], name))"
SORT_KEY = 'key=lambda entry: (-entry["total"], entry["country"])'
SORT_LINE = f"countries.sort({SORT_KEY})"


def test_taking_the_last_customer_and_reversing_an_ascending_sort_fails():
    found = failures_with(
        (TOP_LINE, "top = sorted(by_customer, key=by_customer.get)[-1]"),
        (
            SORT_LINE,
            'countries.sort(key=lambda entry: entry["total"])\n'
            "    countries.reverse()",
        ),
    )
    assert "top_customer" in found and "country order" in found


def test_breaking_country_ties_by_order_count_fails():
    found = failures_with(
        (SORT_KEY, 'key=lambda entry: (-entry["total"], -entry["orders"])')
    )
    assert "country order" in found


def test_reversing_the_whole_country_key_fails():
    found = failures_with(
        (
            SORT_KEY,
            'key=lambda entry: (entry["total"], entry["country"]), reverse=True',
        )
    )
    assert "country order" in found


def test_ranking_customers_by_their_sum_over_all_countries_fails():
    found = failures_with(
        (
            TOP_KEY,
            "key=lambda name: (\n"
            "            -sum(other.get(name, 0) for other in totals.values()),\n"
            "            name,\n"
            "        )",
        )
    )
    assert "top_customer" in found


def test_ranking_customers_by_their_number_of_orders_fails():
    keep = 'totals[row["country"]][row["customer"]] += Decimal(row["amount"])'
    found = failures_with(
        (
            keep,
            keep + '\n            spot = (row["country"], row["customer"])'
            "\n            COUNTS[spot] = COUNTS.get(spot, 0) + 1",
        ),
        (TOP_KEY, "key=lambda name: (-COUNTS[(country, name)], name)"),
        ("def read_orders", "COUNTS = {}\n\n\ndef read_orders"),
    )
    assert "top_customer" in found


def test_putting_every_capital_first_fails():
    found = failures_with(
        (TOP_KEY, "key=lambda name: (-by_customer[name], not name[0].isupper(), name)")
    )
    assert "second file, countries, DE: top_customer" in found


def test_adding_amounts_up_in_binary_fails():
    """In binary floats 105.15 + 84.95 is more than the 190.10 it ties with."""
    found = failures_with(
        ("defaultdict(Decimal)", "defaultdict(float)"),
        ('Decimal(row["amount"])', 'float(row["amount"])'),
    )
    assert "second file, countries, DE: top_customer" in found


def test_a_run_that_hangs_skips_the_second_file():
    found = failures_with(
        ("def main():", "def main():\n    __import__('time').sleep(60)")
    )
    assert "second file, not run" in found
