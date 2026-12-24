"""cobra4 works with nothing but its two dependencies installed.

A plain ``pip install cobra4`` brings no optional package. The first two tests
prove that this is enough: in an interpreter where the optional packages, and
those of the removed features, cannot be imported, one runs a program and the
other imports every module there is. The last test keeps the list of extras in
``pyproject.toml`` short.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

from tests.test_no_removed_features import REMOVED_PACKAGES

ROOT = Path(__file__).resolve().parent.parent

# The modules behind the extras that stay, and those of the removed features.
BLOCKED = ("yaml", "sqlalchemy", *REMOVED_PACKAGES)

# The start of a script for an interpreter of its own, which has imported nothing of
# cobra4 yet. Arguments: the root of the project, one more for the script, then the
# packages to block.
BLOCK = """
import sys
from pathlib import Path

root, argument, *blocked = sys.argv[1:]
attempts = []


class Blocker:
    '''Refuse the packages, whether they are installed or not.'''

    def find_spec(self, name, path=None, target=None):
        if name.partition(".")[0] in blocked:
            attempts.append(name)
            raise ModuleNotFoundError(f"blocked by the test: {name}", name=name)


# Some packages are loaded by the interpreter's own start-up files; such a
# module would be handed out without asking the hook.
for name in list(sys.modules):
    if name.partition(".")[0] in blocked:
        del sys.modules[name]
sys.meta_path.insert(0, Blocker())

import cobra4

if Path(cobra4.__file__).resolve().parent.parent != Path(root):
    sys.exit(f"the wrong cobra4 was imported: {cobra4.__file__}")
"""

# Checks and runs the program named by the argument.
RUN_PROGRAM = """
import cobra4.runtime
import cobra4.cli

for command in ("check", "run"):
    status = cobra4.cli.main([command, argument])
    if status != 0:
        sys.exit(f"c4 {command} ended with status {status}")

# An attempt that the package caught would not have stopped anything above.
loaded = [name for name in sys.modules if name.partition(".")[0] in blocked]
if attempts or loaded:
    sys.exit(f"optional packages: tried {attempts}, loaded {loaded}")
print("no optional package was needed")
"""

# Imports every module and prints, as JSON, the names of all and what went wrong.
IMPORT_ALL = """
import importlib
import json
import pkgutil

broken = {}


def failed(name):
    # Called by the walk for a package that it cannot enter.
    broken[name] = repr(sys.exc_info()[1])


names = [m.name for m in pkgutil.walk_packages(cobra4.__path__, "cobra4.", failed)]
# The walk knows Python files only.
library = Path(cobra4.__file__).parent / "stdlib"
names += sorted(f"cobra4.stdlib.{path.stem}" for path in library.glob("*.c4"))
for name in names:
    before = len(attempts)
    try:
        importlib.import_module(name)
    except BaseException as error:
        broken[name] = repr(error)
    else:
        # An attempt that the module caught would not have stopped the import.
        if attempts[before:]:
            broken[name] = f"tried to import {attempts[before:]}"
print(json.dumps({"names": names, "broken": broken}))
"""

# Reads and saves JSON, logs, loops in parallel and tells Ok from Err.
PROGRAM = """
fn half(n) {
    if n % 2 != 0 { return Err("odd: {n}") }
    return Ok(n // 2)
}

numbers = read("numbers.json")
halves = each n in numbers in parallel(workers=2) { half(n) }
for h in halves {
    match h {
        case Ok(value) { print("ok", value) }
        case Err(error) { print("err", error) }
    }
}
save({"count": len(halves)}, "result.json")
log("done", count=len(halves))
"""


def _run_blocked(script: str, argument: str, cwd: Path) -> subprocess.CompletedProcess:
    """Run ``script`` where the optional packages cannot be imported."""
    # No setting of the caller may choose a backend or a log format.
    env = {k: v for k, v in os.environ.items() if not k.startswith("COBRA4_")}
    env["PYTHONPATH"] = str(ROOT)
    return subprocess.run(
        [sys.executable, "-c", BLOCK + script, str(ROOT), argument, *BLOCKED],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )


def test_every_module_imports_without_any_optional_package(tmp_path: Path) -> None:
    """No module needs, or even asks for, an optional package when it is imported."""
    done = _run_blocked(IMPORT_ALL, "", tmp_path)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout.splitlines()[-1])
    # The list is not empty by mistake: one module of each kind.
    assert {
        "cobra4.idle",
        "cobra4.plugins.builtin.sql",
        "cobra4.tools.lsp",
        "cobra4.stdlib.strings",
    } <= set(result["names"])
    assert result["broken"] == {}


def test_import_and_run_without_any_optional_package(tmp_path: Path) -> None:
    """Importing, checking and running a program needs no optional package."""
    (tmp_path / "program.c4").write_text(PROGRAM, encoding="utf-8")
    (tmp_path / "numbers.json").write_text("[4, 7]", encoding="utf-8")
    done = _run_blocked(RUN_PROGRAM, "program.c4", tmp_path)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[-3:] == [
        "ok 2",
        "err odd: 7",
        "no optional package was needed",
    ]
    assert "msg=done count=2" in done.stderr
    result = (tmp_path / "result.json").read_text(encoding="utf-8")
    assert "".join(result.split()) == '{"count":2}'


def test_the_extras_are_yaml_sql_and_dev() -> None:
    """The project offers no extra for a removed feature.

    The file is read, not the metadata of an installed cobra4, which may be
    another version than the tree under test.
    """
    with (ROOT / "pyproject.toml").open("rb") as file:
        project = tomllib.load(file)["project"]
    assert set(project["optional-dependencies"]) == {"yaml", "sql", "dev"}
