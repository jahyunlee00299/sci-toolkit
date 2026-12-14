"""Scan orchestration: pragmas, file walking, exit contract and the safe fixer."""
from __future__ import annotations

import difflib
import fnmatch
import re
from dataclasses import dataclass, field
from pathlib import Path

from .english import check_english
from .korean import check_korean
from .masking import kind_of, prepare
from .model import CRITICAL, INFO, SEVERITY_ORDER, WARNING, Finding
from .script_check import check_latin_foreign, check_scripts

ALL_CHECKS = ("script", "latin", "en", "ko")
TEXT_EXTS = {".md", ".markdown", ".py", ".json", ".txt", ".html", ".htm", ".tsv", ".toml",
             ".yaml", ".yml", ".sh", ".ps1", ".csv", ".rst", ".js", ".ts", ".css", ".ini", ".cfg"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".pytest_cache", "synced"}

EXIT_CLEAN, EXIT_FINDINGS, EXIT_BLIND = 0, 1, 2

SKIP_FILE_RE = re.compile(r"lang-gate:\s*skip-file")
OFF_RE = re.compile(r"lang-gate:\s*off\b")
ON_RE = re.compile(r"lang-gate:\s*on\b")
IGNORE_LINE_RE = re.compile(r"lang-gate:\s*ignore\b")
ALLOW_FOREIGN_RE = re.compile(r"lang-gate:\s*allow-foreign\b")


@dataclass
class Options:
    checks: tuple = ALL_CHECKS
    use_codespell: bool = True
    en_dictionary: bool = True      # INFO-only layer; no-op if pyspellchecker is missing
    ko_kiwi: bool = False
    fail_on: str = WARNING          # lowest severity that makes the exit code 1


@dataclass
class ScanResult:
    findings: list = field(default_factory=list)
    checked: list = field(default_factory=list)
    skipped: list = field(default_factory=list)       # (path, reason)
    unreadable: list = field(default_factory=list)    # (path, reason)

    def counts(self) -> dict:
        c = {CRITICAL: 0, WARNING: 0, INFO: 0}
        for f in self.findings:
            c[f.severity] += 1
        return c

    def exit_code(self, fail_on: str = WARNING) -> int:
        if not self.checked:
            return EXIT_BLIND
        limit = SEVERITY_ORDER[fail_on]
        bad = any(SEVERITY_ORDER[f.severity] <= limit for f in self.findings) or self.unreadable
        return EXIT_FINDINGS if bad else EXIT_CLEAN


def _pragma_filter(text: str, found: list[Finding]) -> list[Finding]:
    lines = text.split("\n")
    off = set()
    state = False
    for i, ln in enumerate(lines, 1):
        if OFF_RE.search(ln):
            state = True
        elif ON_RE.search(ln):
            state = False
        if state:
            off.add(i)
    keep = []
    for f in found:
        ln = lines[f.line - 1] if 0 < f.line <= len(lines) else ""
        if f.category == "foreign-script":
            if not ALLOW_FOREIGN_RE.search(ln):
                keep.append(f)
            continue
        if f.line in off or IGNORE_LINE_RE.search(ln):
            continue
        keep.append(f)
    return keep


def check_text(text: str, kind: str = "txt", path: str = "", opts: Options | None = None
               ) -> list[Finding]:
    """Run the selected checks on one text; returns findings sorted by position."""
    opts = opts or Options()
    doc = prepare(text, kind)
    found: list[Finding] = []
    if "script" in opts.checks:
        found += check_scripts(doc, path)
    if "latin" in opts.checks:
        found += check_latin_foreign(doc, path)
    if "en" in opts.checks:
        found += check_english(doc, path, opts.use_codespell, opts.en_dictionary)
    if "ko" in opts.checks:
        found += check_korean(doc, path, opts.ko_kiwi)
    found = _pragma_filter(text, found)
    return sorted(found, key=lambda f: (f.line, f.col, SEVERITY_ORDER[f.severity]))


def iter_files(paths, exclude=()):
    for p in paths:
        p = Path(p)
        if p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file() and f.suffix.lower() in TEXT_EXTS and \
                        not (set(f.parts) & SKIP_DIRS) and not _excluded(f, exclude):
                    yield f
        else:
            if not _excluded(p, exclude):
                yield p


def _excluded(p: Path, exclude) -> bool:
    s = p.as_posix()
    return any(fnmatch.fnmatch(s, g) or fnmatch.fnmatch(p.name, g) for g in exclude)


def read_text(p: Path) -> str:
    with open(p, encoding="utf-8", newline="") as fh:
        return fh.read()


def scan_paths(paths, opts: Options | None = None, exclude=()) -> ScanResult:
    opts = opts or Options()
    res = ScanResult()
    for f in iter_files(paths, exclude):
        if not f.exists():
            res.unreadable.append((str(f), "not found"))
            continue
        try:
            text = read_text(f)
        except UnicodeDecodeError:
            res.unreadable.append((str(f), "not UTF-8 text"))
            continue
        except OSError as e:
            res.unreadable.append((str(f), str(e)))
            continue
        head = "\n".join(text.split("\n", 10)[:10])
        if SKIP_FILE_RE.search(head):
            res.skipped.append((str(f), "lang-gate: skip-file pragma"))
            continue
        if not text.strip():
            res.skipped.append((str(f), "empty"))
            continue
        res.checked.append(str(f))
        res.findings += check_text(text, kind_of(f.name), str(f), opts)
    return res


# -- fixer ---------------------------------------------------------------------------------

FIXABLE = ("en-british", "en-typo")


def _fixable(f: Finding) -> bool:
    return (f.certain and f.fix is not None and not f.protected and f.fix != f.token
            and (f.category in FIXABLE or f.category.startswith("ko-")))


def apply_fixes(text: str, findings: list[Finding]) -> tuple[str, list[Finding]]:
    """Apply certain fixes right-to-left per line; a fix whose token no longer sits at its
    recorded position is skipped (never guess)."""
    lines = text.split("\n")
    applied = []
    by_line: dict[int, list[Finding]] = {}
    for f in findings:
        if _fixable(f):
            by_line.setdefault(f.line, []).append(f)
    for ln, fs in by_line.items():
        s = lines[ln - 1]
        last_start = len(s) + 1
        for f in sorted(fs, key=lambda f: -f.col):
            if f.end > last_start or s[f.col:f.end] != f.token:
                continue
            s = s[:f.col] + f.fix + s[f.end:]
            last_start = f.col
            applied.append(f)
        lines[ln - 1] = s
    return "\n".join(lines), applied


def fix_paths(paths, opts: Options | None = None, apply: bool = False, exclude=()):
    """Return (unified diff text, applied findings, ScanResult)."""
    res = scan_paths(paths, opts, exclude)
    diffs, applied_all = [], []
    by_file: dict[str, list[Finding]] = {}
    for f in res.findings:
        by_file.setdefault(f.path, []).append(f)
    for path, fs in by_file.items():
        p = Path(path)
        old = read_text(p)
        new, applied = apply_fixes(old, fs)
        if not applied:
            continue
        diffs += difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                      fromfile=path, tofile=path + " (fixed)")
        applied_all += applied
        if apply:
            with open(p, "w", encoding="utf-8", newline="") as fh:
                fh.write(new)
    return "".join(diffs), applied_all, res
