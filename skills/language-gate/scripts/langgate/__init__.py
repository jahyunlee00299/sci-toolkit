"""language-gate: Korean/English-only text gate (foreign script, spelling, spacing).

Importable API (deck QC, pre-push and Stop-hook wrappers):
    from langgate import check_text, scan_paths, fix_paths, Options, Finding
"""
from .engine import (ALL_CHECKS, EXIT_BLIND, EXIT_CLEAN, EXIT_FINDINGS, Options, ScanResult,
                     apply_fixes, check_text, fix_paths, scan_paths)
from .model import CRITICAL, INFO, WARNING, Finding

__all__ = ["ALL_CHECKS", "EXIT_BLIND", "EXIT_CLEAN", "EXIT_FINDINGS", "Options", "ScanResult",
           "apply_fixes", "check_text", "fix_paths", "scan_paths", "Finding", "CRITICAL",
           "WARNING", "INFO"]
__version__ = "0.1.0"
