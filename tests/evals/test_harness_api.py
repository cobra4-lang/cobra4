"""Test of the names that checkers import from one place."""

from evals.harness import api


def test_api_offers_every_name_a_checker_needs():
    names = """CheckResult Daemon Expect FixtureServer HttpResult Request Response
    RunOutcome Solution http_call load_json load_jsonl""".split()
    assert sorted(api.__all__) == names
    assert all(getattr(api, name).__name__ == name for name in names)
