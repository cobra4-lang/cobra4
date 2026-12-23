"""The checker of t05_job_queue accepts the reference, rejects wrong ones."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from evals.harness.testing import check_python_source, reference_source

ID = "t05_job_queue"

# name: (fragment of the reference, wrong replacement, word in the failures)
VARIANTS = {
    "works_inside_the_request": ("jobs.put(job)", "finish(job)", "background"),
    "skips_the_invalid_job": (
        'line = {"id": job["id"], "error": "invalid n"}',
        "return",
        "results.jsonl",
    ),
    "stops_at_the_invalid_job": (
        'line = {"id": job["id"], "error": "invalid n"}',
        "raise SystemExit",
        "results.jsonl",
    ),
    "one_thread_per_job": (
        "jobs.put(job)",
        "threading.Thread(target=finish, args=(job,), daemon=True).start()",
        "one at a time",
    ),
    "last_job_first": ("queue.Queue()", "queue.LifoQueue()", "results.jsonl"),
    "accepts_a_boolean": (" and not isinstance(n, bool)", "", "results.jsonl"),
    "job_in_progress_is_not_counted": (
        "accepted - done",
        "jobs.qsize()",
        "queued plus done",
    ),
    "answers_wait_for_the_worker": (
        "    time.sleep(WORK_SECONDS)\n",
        "    with lock:\n        time.sleep(WORK_SECONDS)\n",
        "background",
    ),
    "invalid_job_takes_no_time": (
        "    time.sleep(WORK_SECONDS)\n",
        '    time.sleep(WORK_SECONDS if type(job.get("n")) in (int, float) else 0)\n',
        "one at a time",
    ),
    "takes_no_time": (
        "WORK_SECONDS = 0.3\n",
        "WORK_SECONDS = 0.0\n",
        "one at a time",
    ),
    "counts_before_the_line_is_written": (
        "    time.sleep(WORK_SECONDS)\n",
        "    done += 1\n    time.sleep(WORK_SECONDS)\n    done -= 1\n",
        "results.jsonl",
    ),
    "queue_of_two_makes_requests_wait": (
        "queue.Queue()",
        "queue.Queue(maxsize=2)",
        "0.25 seconds or more",
    ),
    "queue_of_three_makes_requests_wait": (
        "queue.Queue()",
        "queue.Queue(maxsize=3)",
        "0.25 seconds or more",
    ),
    "writes_the_id_without_escapes": (
        "json.dumps(line)",
        """json.dumps(line).replace(json.dumps(job["id"]), '"' + job["id"] + '"')""",
        "results.jsonl",
    ),
    "stops_at_an_array": (
        "isinstance(n, (int, float)) and not isinstance(n, bool)",
        "not isinstance(n, (str, bool, type(None)))",
        "jobs were ever done",
    ),
    "stops_after_a_second_without_jobs": (
        "jobs.get()",
        "jobs.get(timeout=1)",
        "jobs were ever done",
    ),
    "refuses_the_empty_id": (
        'not isinstance(job.get("id"), str)',
        'not job.get("id")',
        "202",
    ),
    "one_second_per_job": ("WORK_SECONDS = 0.3", "WORK_SECONDS = 1.0", "0.7"),
    "answers_200": ("self.reply(202,", "self.reply(200,", "202"),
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
