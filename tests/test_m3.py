"""M3 tests: local commands and secrets."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

from cobra4.runtime import process, secrets

# ---------- Commands ----------


def test_run_local():
    """`run` starts a program of this machine and captures its output."""
    result = process.run("echo cobra4-test")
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
