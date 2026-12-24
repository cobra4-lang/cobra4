"""What cobra4 1.0 removed: the words, and what a user is told about each.

This table is data. The parser, the plugin loader, the resolver and the command
line look their words up here and show the text they find, so no other module of
the package spells a removed feature. ``docs/migration-1.0.md`` tells the same
story at length: a row added here needs one there.
"""

from __future__ import annotations

from dataclasses import dataclass

# The end of every help text. The guide belongs to the project's documentation.
SEE_GUIDE = "See docs/migration-1.0.md."


@dataclass(frozen=True)
class Removal:
    """What a user is told about one removed form.

    ``sentence`` says what was removed. ``help`` is the text after ``help:``; it
    says what to do instead when that fits in a few words.
    """

    sentence: str
    help: str = SEE_GUIDE


@dataclass(frozen=True)
class RemovedStatement:
    """A statement that began with a word and a name, such as ``word NAME =``.

    ``follower`` is the token after the name; without it the word is an ordinary
    name. ``any_target`` says that a longer expression, such as ``a.b`` or
    ``f(x)``, could stand in place of the name.
    """

    follower: str
    removal: Removal
    any_target: bool = False


# Statement forms, by their first word.
STATEMENTS = {
    "deploy": RemovedStatement(
        follower="to",
        removal=Removal("the `deploy` statement was removed in cobra4 1.0"),
        any_target=True,
    ),
    "resource": RemovedStatement(
        follower="=",
        removal=Removal("the `resource` block was removed in cobra4 1.0"),
    ),
}

# `use` with a string in place of a module name.
USE_PATH = Removal(
    "use with a file path was removed in cobra4 1.0",
    f"write the module name without quotes (`use json`). {SEE_GUIDE}",
)

# Names that `lang use` accepted.
PLUGINS = {
    name: Removal(
        f"unknown language plugin '{name}': "
        f"the `{name}` plugin was removed in cobra4 1.0"
    )
    for name in ("regex", "yaml", "prom", "graphql", "llm")
}

# Names every program could use without defining them.
NAMES = {
    name: Removal(f"the `{name}` built-in was removed in cobra4 1.0")
    for name in (
        "Host",
        "inventory",
        "fan_out",
        "env_from",
        "aws",
        "gcp",
        "azure",
        "k8s",
        "fly",
    )
}

# Names in an effect list: `with [...]` and `sandbox [...]`.
EFFECTS = {
    "ssh": Removal(
        "the `ssh` effect was removed in cobra4 1.0",
        f"`run` needs `proc`. {SEE_GUIDE}",
    ),
    "deploy": Removal("the `deploy` effect was removed in cobra4 1.0"),
}

# Options of `each ... in parallel(...)`.
PARALLEL_OPTIONS = {
    "mode": Removal("the `mode` option of `parallel` was removed in cobra4 1.0"),
}

# Keyword arguments, by built-in function and then by name.
ARGUMENTS = {
    "run": {
        "host": Removal("the `host` argument of `run` was removed in cobra4 1.0"),
    },
}

# Commands of `c4`. Each prints one line, so its pointer stands in the sentence.
COMMANDS = {
    name: f"the `{name}` command was removed in cobra4 1.0. {SEE_GUIDE}"
    for name in ("infra", "plugin", "deps", "bench")
} | {
    "idle": "the `idle` command was removed in cobra4 1.0; "
    f"use `c4 studio`. {SEE_GUIDE}",
}
