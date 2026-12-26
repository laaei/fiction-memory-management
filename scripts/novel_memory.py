#!/usr/bin/env python3
"""Initialize, inspect, validate, promote, audit, and build context for long-form novel memory."""
from __future__ import annotations

import importlib as _importlib

_MOD_ORDER = ('constants', 'io', 'lifecycle', 'terms_match', 'source_check', 'context_sections', 'blind', 'coined', 'qc', 'deslop', 'deslop_prose', 'deslop_dialogue', 'style', 'terms', 'terms_report', 'validate', 'draft', 'context_build', 'promote', 'promote_batch', 'excerpt', 'audit', 'cli')

def __getattr__(name: str):
    for sub in _MOD_ORDER:
        mod = _importlib.import_module(f"novel_mem.{sub}")
        if hasattr(mod, name):
            val = getattr(mod, name)
            globals()[name] = val
            return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

def __dir__():
    names = set(globals())
    for sub in _MOD_ORDER:
        names.update(dir(_importlib.import_module(f"novel_mem.{sub}")))
    return sorted(names)

if __name__ == "__main__":
    from novel_mem.cli import main as _cli_main
    raise SystemExit(_cli_main())
