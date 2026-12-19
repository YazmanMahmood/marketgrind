"""No function in the backend uses a name nothing defines.

Python only finds an undefined name when the line runs. The prices route
had `markets_of(user)` where its parameter was `_user` from 18 December
until 19 December, and every request to the Prices page failed with a
500 while every test passed, because no test called that route. This
reads each module's symbol tables (the standard library's `symtable`, no
import and no linter needed) and fails on any global a function reads
that the module never defines and Python does not provide.
"""

from __future__ import annotations

import builtins
import pathlib
import symtable

ROOT = pathlib.Path(__file__).resolve().parent.parent / "app"
BUILTINS = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__spec__", "__package__", "__builtins__"}


def _defined_at_module(table: symtable.SymbolTable) -> set[str]:
    return {
        symbol.get_name()
        for symbol in table.get_symbols()
        if symbol.is_assigned() or symbol.is_imported() or symbol.is_namespace()
    }


def _undefined(table: symtable.SymbolTable, module_names: set[str], found: list[str], where: str) -> None:
    for child in table.get_children():
        name = f"{where}.{child.get_name()}"
        if child.get_type() == "function":
            for symbol in child.get_symbols():
                if (
                    symbol.is_global()
                    and symbol.is_referenced()
                    and not symbol.is_declared_global()
                    and symbol.get_name() not in module_names
                    and symbol.get_name() not in BUILTINS
                ):
                    found.append(f"{name}: {symbol.get_name()}")
        _undefined(child, module_names, found, name)


def test_every_global_a_function_reads_is_defined() -> None:
    found: list[str] = []
    for path in sorted(ROOT.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        table = symtable.symtable(source, str(path), "exec")
        module = path.relative_to(ROOT.parent).with_suffix("").as_posix().replace("/", ".")
        _undefined(table, _defined_at_module(table), found, module)
    assert not found, "names used but never defined:\n" + "\n".join(found)
