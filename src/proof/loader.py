"""Load a module from a file under a throwaway name."""

import itertools
import sys
import types
from pathlib import Path

_counter = itertools.count()


def load_source(source: str, filename: str) -> types.ModuleType:
    name = f"_proof_loaded_{next(_counter)}"
    module = types.ModuleType(name)
    module.__file__ = filename
    sys.modules[name] = module  # dataclasses look their module up by name
    try:
        exec(compile(source, filename, "exec"), module.__dict__)
    finally:
        del sys.modules[name]
    return module


def load_path(path: Path) -> types.ModuleType:
    return load_source(path.read_text(encoding="utf-8"), str(path))
