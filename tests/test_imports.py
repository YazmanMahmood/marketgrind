"""Every module in the application imports.

This test exists because of a bug that five hundred passing tests did not
catch: `app/cli.py` was committed with a broken f-string and would not even
parse. Nothing in the suite imports it -- the command line is driven by a
person, not by a test -- so the file was syntactically invalid in a commit
that reported itself green, and the first person to find out would have been
whoever typed `python -m app.cli` next.

A module nothing imports is exactly the module that needs this, which is why
the test walks the package rather than listing the files somebody remembered.
It is the cheapest test in the suite and it covers the whole of `app/`.
"""

from __future__ import annotations

import importlib
import pkgutil

import pytest

import app

#: Every importable module under `app/`, found rather than listed -- a list
#: would be missing precisely the file somebody forgot about.
MODULES = sorted(
    name
    for _, name, _ in pkgutil.walk_packages(app.__path__, prefix="app.")
)


def test_the_package_has_modules_to_check() -> None:
    """Guards the guard: a walk that silently found nothing would make every
    test below pass by doing no work at all."""
    assert len(MODULES) > 20, MODULES


@pytest.mark.parametrize("name", MODULES)
def test_every_module_imports(name: str) -> None:
    importlib.import_module(name)


def test_the_command_line_builds_its_parser() -> None:
    """One step past importing: every subcommand is registered and every
    `set_defaults(func=...)` names something that exists.

    `--help` exits with SystemExit(0) once the parser is whole, so reaching
    the exception is the pass.
    """
    from app import cli

    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--help"])
    assert exit_info.value.code == 0


@pytest.mark.parametrize(
    "command",
    [
        "verify-sources", "sync-sources", "collect", "extract", "test-groq", "analyse",
        "review", "create-admin", "seed-demo", "match", "send", "test-email",
        "preview-email", "estimate",
    ],
)
def test_every_documented_command_exists(command: str) -> None:
    """The README lists these. A command named there and missing here is a
    broken instruction, which is worse than no instruction."""
    from app import cli

    with pytest.raises(SystemExit) as exit_info:
        cli.main([command, "--help"])
    assert exit_info.value.code == 0
