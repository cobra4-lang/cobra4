"""M4 tests: scheduler / event loop / HTTP."""

from __future__ import annotations

import threading
import time
import urllib.request

from cobra4.runtime import core as core_rt
from cobra4.runtime import schedule
from cobra4.runtime.schedule import (
    InMemoryQueue,
    queue,
    serve_forever,
)


def test_in_memory_queue_put_poll():
    q = InMemoryQueue("orders")
    q.put({"id": 1})
    events = list(q.poll(timeout=0.1))
    assert events == [{"id": 1}]


def test_queue_factory_idempotent():
    a = queue("foo")
    b = queue("foo")
    assert a is b


def run_daemon_until(monkeypatch, done):
    """Run the daemon in a thread until ``done()`` holds, then stop it.

    How fast the daemon gets there depends on the machine, so no fixed run time
    will do. The limits only matter when the daemon is broken: the caller then
    finds its condition still unmet.
    """
    # The daemon keeps its order to stop in this object.
    state = schedule._DaemonState()
    monkeypatch.setattr(schedule, "_DaemonState", lambda: state)
    t = threading.Thread(target=serve_forever, kwargs={"timeout": 60.0}, daemon=True)
    t.start()
    try:
        deadline = time.monotonic() + 30
        while not done() and time.monotonic() < deadline:
            time.sleep(0.01)
    finally:
        state.stop_event.set()
        t.join(timeout=30)
    assert not t.is_alive()


def test_scheduler_runs_and_stops(monkeypatch):
    """Verify that `every` callbacks fire when the daemon runs briefly."""
    core_rt.reset_registries()
    counter = {"n": 0}
    core_rt.every(0.05, lambda: counter.update(n=counter["n"] + 1))
    run_daemon_until(monkeypatch, lambda: counter["n"] >= 2)
    assert counter["n"] >= 2


def test_event_loop_dispatches_to_handler(monkeypatch):
    core_rt.reset_registries()
    q = InMemoryQueue("events-test")
    received = []
    core_rt.on_event(q, lambda ev: received.append(ev))
    # populate before serve so first poll picks them up
    q.put("a")
    q.put("b")
    q.put("c")
    run_daemon_until(monkeypatch, lambda: set(received) >= {"a", "b", "c"})
    assert set(received) == {"a", "b", "c"}


def test_http_server_responds(monkeypatch):
    """A registered handler answers over HTTP while the daemon runs.

    The system chooses a free port, and the daemon runs until the answer is
    there, so neither another program nor a slow machine can get in the way.
    """
    core_rt.reset_registries()

    def handler(req):
        return {"hello": "cobra4"}

    core_rt.serve_handler(handler, port=0)
    monkeypatch.setenv("COBRA4_HTTP_BIND", "127.0.0.1")
    # The daemon keeps its servers and its order to stop in this object.
    state = schedule._DaemonState()
    monkeypatch.setattr(schedule, "_DaemonState", lambda: state)

    # Both limits only matter when the daemon is broken.
    t = threading.Thread(target=serve_forever, kwargs={"timeout": 60.0}, daemon=True)
    t.start()
    try:
        deadline = time.monotonic() + 30
        while not state.servers and time.monotonic() < deadline:
            time.sleep(0.01)
        (server,) = state.servers
        assert server.server_address[0] == "127.0.0.1"
        # Without the proxy a developer may have set up.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        url = f"http://127.0.0.1:{server.server_port}/"
        with opener.open(url, timeout=30) as resp:
            body = resp.read().decode("utf-8")
        assert '"hello": "cobra4"' in body
    finally:
        state.stop_event.set()
        t.join(timeout=30)
        for running in state.servers:
            running.server_close()
        core_rt.reset_registries()
    assert not t.is_alive()
