"""Load selected stdlib-only modules of the original project without changing it.

Only two modules are loaded, by fixed path: ``securefl/validation.py`` (config
validation) and ``securefl/provenance.py`` (source-manifest verification). They are
executed in-process from their file location with ``sys.dont_write_bytecode`` set,
so no ``__pycache__`` file is written into the original tree. Neither module imports
torch. No other original code is imported and nothing is executed as a subprocess.
"""

from __future__ import annotations

import importlib.util
import sys
import threading
from pathlib import Path
from types import ModuleType

from .errors import DataUnavailable

ALLOWED_MODULES = {
    "validation": "src/securefl/validation.py",
    "provenance": "src/securefl/provenance.py",
}
_LOCK = threading.Lock()
_CACHE: dict[tuple[str, str], ModuleType] = {}


def load_original_module(project_root: Path, name: str) -> ModuleType:
    if name not in ALLOWED_MODULES:
        raise ValueError(f"Module {name!r} is not an approved original module")
    root = project_root.resolve()
    path = (root / ALLOWED_MODULES[name]).resolve()
    if root not in path.parents or not path.is_file():
        raise DataUnavailable(f"Original module {ALLOWED_MODULES[name]} not found")
    key = (str(path), name)
    with _LOCK:
        if key in _CACHE:
            return _CACHE[key]
        spec = importlib.util.spec_from_file_location(f"_securefl_original_{name}", path)
        if spec is None or spec.loader is None:
            raise DataUnavailable(f"Cannot load {path}")
        module = importlib.util.module_from_spec(spec)
        previous = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            spec.loader.exec_module(module)
        finally:
            sys.dont_write_bytecode = previous
        _CACHE[key] = module
        return module
