"""What a log line is allowed to carry.

`log.info("...", extra={...})` puts each key onto the LogRecord. The stdlib
refuses to overwrite its own attributes -- `created`, `name`, `msg` and the
rest -- and refuses by raising, from inside the logging call, in whatever
request happened to be running. One `extra={"created": n}` in the matcher
turned every settings save into a 500 for a day, and nothing in the suite
noticed because the suite has no database and the line only ran against one.

So this reads every module under `app/` and checks each `extra=` literal
against the same reserved set `app/logging.py` uses to decide what is ours.
A keyword that is not a dict literal is left alone: it cannot be checked
statically, and there are none today.
"""

from __future__ import annotations

import ast
from pathlib import Path

from app.logging import _STANDARD_RECORD_FIELDS

APP = Path(__file__).resolve().parent.parent / "app"


def _extra_keys(tree: ast.AST):
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        for keyword in node.keywords:
            if keyword.arg != "extra" or not isinstance(keyword.value, ast.Dict):
                continue
            for key in keyword.value.keys:
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    yield key.value, node.lineno


def test_no_log_extra_shadows_a_logrecord_attribute() -> None:
    offending = []
    for path in sorted(APP.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for key, lineno in _extra_keys(tree):
            if key in _STANDARD_RECORD_FIELDS:
                offending.append(f"{path.relative_to(APP.parent)}:{lineno} extra key {key!r}")
    assert not offending, "\n".join(offending)


def test_the_reserved_set_matches_the_stdlib() -> None:
    """The set in app/logging.py is typed by hand. If a Python release adds
    an attribute (3.12 added `taskName`), a key we think is ours would start
    being dropped from the JSON -- or, worse, start raising."""
    import logging

    record = logging.LogRecord("x", logging.INFO, "p", 1, "m", None, None)
    actual = set(vars(record)) | {"message", "asctime"}
    assert actual <= _STANDARD_RECORD_FIELDS, sorted(actual - _STANDARD_RECORD_FIELDS)
