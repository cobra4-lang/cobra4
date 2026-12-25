"""The servers of the exam tests listen without looking up their own name.

``http.server.HTTPServer`` asks the resolver for the name of its address
between binding and listening. Where that answer takes long, the server
listens too late and a checker gives up on a program that is correct.
"""

from pathlib import Path

import pytest

from evals.harness.solution import Solution
from evals.harness.testing import reference_source
from evals.harness.web import free_port
from tests.evals.conftest import SERVER

# Python imports a module of this name at startup when it finds one on its path.
# It notes that it was loaded, and every name lookup of the process. It answers
# at once, so that even a server that does look up listens in time everywhere.
RECORD_LOOKUPS = """\
import socket
from pathlib import Path

def recording_getfqdn(name=""):
    Path("looked_up").touch()
    return name


socket.getfqdn = recording_getfqdn
Path("recording").touch()
"""

# What a server looks like that does nothing about the lookup.
PLAIN_SERVER = """\
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

address = ("127.0.0.1", int(os.environ["PORT"]))
HTTPServer(address, BaseHTTPRequestHandler).serve_forever()
"""


def looks_up_its_name(source: str, directory: Path) -> bool:
    """Run a server until it listens; tell whether it did a name lookup."""
    hook = directory / "hook"
    workdir = directory / "work"
    hook.mkdir()
    workdir.mkdir()
    (hook / "sitecustomize.py").write_text(RECORD_LOOKUPS, encoding="utf-8")
    (workdir / "solution.py").write_text(source, encoding="utf-8")
    solution = Solution("python", workdir, free_port())
    with solution.start(env={"PYTHONPATH": str(hook)}) as daemon:
        # The lookup comes before listening, so by now it has been noted.
        assert daemon.wait_for_port(solution.port), daemon.stop().stderr
    # Without this, a hook that was never loaded would look like no lookup.
    assert (workdir / "recording").exists(), "the lookups were not recorded"
    return (workdir / "looked_up").exists()


def test_a_lookup_of_a_plain_server_is_noticed(tmp_path):
    """The means of observation work: the standard server is caught."""
    assert looks_up_its_name(PLAIN_SERVER, tmp_path)


@pytest.mark.parametrize("name", ["test server", "t03_http_service", "t05_job_queue"])
def test_server_listens_without_a_lookup(name, tmp_path):
    """Neither the test server nor a reference solution asks for its name."""
    source = SERVER if name == "test server" else reference_source(name)
    assert not looks_up_its_name(source, tmp_path)
