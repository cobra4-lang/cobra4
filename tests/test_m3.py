"""M3 tests: fleet and secrets."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

from cobra4.runtime import fleet, secrets

# ---------- Fleet ----------


def test_fleet_inventory_loads_from_toml():
    with tempfile.TemporaryDirectory() as d:
        cfg = Path(d) / "cobra4.toml"
        cfg.write_text(
            '[hosts.web1]\naddr = "10.0.0.1"\nuser = "deploy"\n\n'
            '[hosts.web2]\naddr = "10.0.0.2"\n\n'
            '[groups]\nprod = ["web1", "web2"]\n',
            encoding="utf-8",
        )
        old_cwd = os.getcwd()
        os.chdir(d)
        try:
            fleet.reset_inventory_cache()
            hosts = fleet.inventory("prod")
            assert {h.name for h in hosts} == {"web1", "web2"}
            assert hosts[0].user == "deploy" or hosts[1].user == "deploy"
            # glob pattern
            web = fleet.inventory("web*")
            assert len(web) == 2
            # all
            all_hosts = fleet.inventory("all")
            assert len(all_hosts) == 2
        finally:
            os.chdir(old_cwd)
            fleet.reset_inventory_cache()


def test_fleet_run_local():
    h = fleet.Host(name="local", addr="localhost")
    if os.name == "nt":
        result = fleet.run("echo cobra4-test", host=h)
    else:
        result = fleet.run("echo cobra4-test", host=h)
    assert result.ok
    assert "cobra4-test" in result.stdout


# ---------- Secrets ----------


def test_secrets_env_backend():
    secrets.reset_for_tests()
    os.environ["COBRA4_SECRETS_BACKEND"] = "env"
    os.environ["COBRA4_SECRET_DB_PASSWORD"] = "supersecret"
    try:
        assert secrets.secret("db/password") == "supersecret"
    finally:
        del os.environ["COBRA4_SECRETS_BACKEND"]
        del os.environ["COBRA4_SECRET_DB_PASSWORD"]


def test_secrets_env_missing_raises():
    secrets.reset_for_tests()
    os.environ["COBRA4_SECRETS_BACKEND"] = "env"
    try:
        with pytest.raises(secrets.SecretNotFound):
            secrets.secret("nope/missing")
    finally:
        del os.environ["COBRA4_SECRETS_BACKEND"]


def test_secrets_file_backend():
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "db"))
        Path(d, "db", "password").write_text("from-file\n", encoding="utf-8")
        secrets.reset_for_tests()
        os.environ["COBRA4_SECRETS_BACKEND"] = "file"
        os.environ["COBRA4_SECRETS_DIR"] = d
        try:
            assert secrets.secret("db/password") == "from-file"
        finally:
            del os.environ["COBRA4_SECRETS_BACKEND"]
            del os.environ["COBRA4_SECRETS_DIR"]


def test_secrets_custom_backend():
    secrets.register_backend("test", lambda p: f"test:{p}")
    secrets.use_backend("test")
    try:
        assert secrets.secret("anything") == "test:anything"
    finally:
        secrets.reset_for_tests()
