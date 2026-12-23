"""Request twelve targets at once and report the state of each."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

API_URL = os.environ["API_URL"]


def fetch(path):
    """Request one target and return its entry of the report."""
    try:
        # The server is silent until it answers, so this limit on silence is
        # also the limit on the whole request.
        response = requests.get(API_URL + path, timeout=3.0)
        response.raise_for_status()
        return {"path": path, "ok": True, "latency_ms": response.json()["latency_ms"]}
    except requests.RequestException as error:
        reason = str(error) or type(error).__name__
        return {"path": path, "ok": False, "error": reason}


def main():
    """Fetch every target in its own thread and write the report."""
    lines = Path("targets.txt").read_text(encoding="utf-8").splitlines()
    targets = [line.strip() for line in lines if line.strip()]
    with ThreadPoolExecutor(max_workers=len(targets)) as pool:
        # map returns the results in the order of its input.
        results = list(pool.map(fetch, targets))
    Path("results.json").write_text(json.dumps(results), encoding="utf-8")


main()
