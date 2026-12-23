"""Tests of the expectations and of the JSON loaders."""

import pytest

from evals.harness.expect import Expect, load_json, load_jsonl


def test_expect_close_compares_nested_json_with_tolerance():
    e = Expect()
    assert e.close({"a": [1, 2.004]}, {"a": [1.0, 2.0]}, "x")
    assert e.result().passed
    assert not e.close({"a": True}, {"a": 1}, "bool is not a number")
    assert not e.close([1, 2], [1], "length")
    assert not e.close({"a": 1.006}, {"a": 1.0}, "too far")
    assert not e.close({"a": 1}, {"a": 1, "b": 2}, "missing key")
    assert not e.close(float("nan"), 1, "nan")
    assert not e.close(10**400, 1.5, "huge integer")
    assert not e.result().passed
    assert len(e.result().failures) == 6


def test_expect_equal_is_exact_and_collects_every_failure():
    e = Expect()
    assert e.equal({"a": 12, "b": [None, "x"]}, {"b": [None, "x"], "a": 12.0}, "same")
    assert not e.equal(2.004, 2.0, "first")
    assert not e.equal([True], [1], "second")
    assert not e.that(False, "third")
    failures = e.result().failures
    assert [text.split(":")[0] for text in failures] == ["first", "second", "third"]


def test_load_json_and_jsonl_return_none_for_bad_files(tmp_path):
    path = tmp_path / "data"
    assert load_json(path) is None and load_jsonl(path) is None
    path.write_bytes(b"\xff\xfe\x00")
    assert load_json(path) is None and load_jsonl(path) is None
    path.write_text('{"a": NaN}', encoding="utf-8")
    assert load_json(path) is None
    path.write_text('{"a": "\u2028"}\n[1]\n', encoding="utf-8")
    assert load_jsonl(path) == [{"a": "\u2028"}, [1]]
    path.write_text('{"a": 1}\nnope\n', encoding="utf-8")
    assert load_jsonl(path) is None


def test_tolerance_includes_its_boundary():
    e = Expect()
    # These differ by 0.005 on paper, by slightly more or less in binary.
    for actual, expected in ((10.12, 10.125), (10.13, 10.125), (1.015, 1.01)):
        assert e.close(actual, expected, "boundary")
    assert not e.close(10.1301, 10.125, "beyond")


def test_equal_compares_large_integers_exactly():
    e = Expect()
    assert not e.equal(2**53 + 1, 2.0**53, "large")
    assert e.equal(2**53, 2.0**53, "same")


def test_result_without_any_expectation_is_an_error():
    e = Expect()
    with pytest.raises(RuntimeError, match="no expectation"):
        e.result()
    e.that(True, "one")
    assert e.result().passed
