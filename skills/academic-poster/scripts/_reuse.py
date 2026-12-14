"""Path-based imports of sibling skills (never copied). A failed import is reported, never swallowed:
callers turn `missing(name)` into a BLIND result (exit 2)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ACTIVE = Path(__file__).resolve().parents[2]      # the skills directory that holds the sibling skills
SKILL = Path(__file__).resolve().parents[1]

_CACHE: dict = {}
_ERR: dict = {}

TARGETS = {
    "qc_layout": ACTIVE / "journal-ppt" / "scripts" / "qc_layout.py",
    "caption_academic_lint": ACTIVE / "publication-figures" / "scripts" / "caption_academic_lint.py",
}
CLI = {
    "lang_gate": ACTIVE / "language-gate" / "scripts" / "lang_gate.py",
}


def load(name: str):
    """Return the module or None; the reason is kept in missing(name)."""
    if name in _CACHE:
        return _CACHE[name]
    path = TARGETS[name]
    mod = None
    try:
        if not path.exists():
            raise FileNotFoundError(str(path))
        spec = importlib.util.spec_from_file_location("ap_reuse_" + name, path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        sys.path.insert(0, str(path.parent))
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.path.pop(0)
    except Exception as e:                        # noqa: BLE001 - reported, not swallowed
        _ERR[name] = f"{type(e).__name__}: {e}"
        mod = None
    _CACHE[name] = mod
    return mod


def missing(name: str) -> str | None:
    """None when the module loads; otherwise the import error text."""
    load(name)
    return _ERR.get(name)


def cli_path(name: str) -> Path | None:
    p = CLI[name]
    return p if p.exists() else None
