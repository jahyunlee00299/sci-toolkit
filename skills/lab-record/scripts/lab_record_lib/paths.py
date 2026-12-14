"""Path-valued fields: `@/` project-relative resolution and existence checks (never read, never mtime)."""
from __future__ import annotations

import os
import posixpath
import re
from pathlib import Path
from typing import Iterator

from .model import Record, as_list

AT_PREFIX = "@/"
PATH_FIELDS = ("raw_data", "workbook", "matrix_config")


def _join(root: Path, value: str) -> Path:
    p = Path(value).expanduser()
    return p if p.is_absolute() else root / p


_DRIVE_RE = re.compile(r"^[A-Za-z]:")


def _inside(base: str, target: str) -> bool:
    b, t = os.path.normcase(base), os.path.normcase(target)
    try:
        return os.path.commonpath([b, t]) == b
    except ValueError:  # different drives
        return False


def resolve(root: Path, projects: dict, project, value, subject: str = "record") -> tuple[Path | None, str | None]:
    """Return (path, None) or (None, problem). `@/x` resolves against the project's folder
    and may not leave it. Backslashes are refused so every OS gives the same verdict."""
    s = str(value)
    if "\\" in s:
        return None, "use / separators (no backslashes)"
    if not s.startswith(AT_PREFIX):
        return _join(root, s), None
    if not isinstance(project, str) or not project.strip():
        return None, f"uses @/ but the {subject} has no project"
    if project not in projects:
        return None, f"unknown project key {project!r} (not in the projects config)"
    folder = (projects.get(project) or {}).get("folder")
    if not folder:
        return None, f"uses @/ but project {project!r} has no folder in the config"
    if "\\" in str(folder):
        return None, f"project {project!r} folder uses backslashes (use / separators)"
    rest = s[len(AT_PREFIX):]
    if rest.startswith("/") or _DRIVE_RE.match(rest) or Path(rest).is_absolute():
        return None, "escapes project folder (absolute path after @/)"
    base = os.path.abspath(_join(root, folder))
    target = os.path.abspath(os.path.join(base, rest))
    if not _inside(base, target):
        return None, "escapes project folder"
    return Path(target), None


def exists(path: Path) -> bool:
    try:
        return path.exists()  # existence only
    except OSError:
        return False


def iter_path_values(rec: Record) -> Iterator[tuple[str, str]]:
    """Yield (label, raw value) for every path-valued field of a record."""
    for fld in PATH_FIELDS:
        for v in as_list(rec.fm.get(fld)):
            yield fld, str(v)
    for item in as_list(rec.fm.get("links")):
        if isinstance(item, dict) and item.get("path"):
            yield f"{item.get('rel') or 'link'} link", str(item["path"])


# ---- RULE14: a cited file must be reachable by everyone who shares the library ----
def _canon(s: str) -> str:
    """Comparable form of a path string, identical on Windows and WSL: `/` separators, case folded,
    drive letter `C:/x` -> `/mnt/c/x` (what WSL calls it), `.`/`..` collapsed."""
    s = s.replace("\\", "/")
    m = _DRIVE_RE.match(s)
    if m:
        s = "/mnt/" + s[0].lower() + "/" + s[2:].lstrip("/")
    return posixpath.normpath(s).casefold()


def library_dirs(root: Path) -> list[str]:
    """The shared library = the synced folder holding the record root (`<library>/lab-records`).
    The resolved real path is a second candidate so a
    symlinked synced-folder root on WSL is not mistaken for 'outside'."""
    out = []
    for base in (os.path.abspath(root), os.path.realpath(root)):
        c = posixpath.dirname(_canon(str(base)))
        if c not in out:
            out.append(c)
    return out


def _outside_kind(canon: str) -> str:
    segs = canon.split("/")
    if any(x.startswith("onedrive") for x in segs):
        return "another OneDrive (not the shared lab library)"
    # "바탕 화면" / "다운로드" are the localized (Korean) Desktop and Downloads folder names.
    if any(x in ("desktop", "downloads", "scratch", "tmp", "temp", "바탕 화면", "다운로드") for x in segs) \
            or "appdata/local/temp" in canon:
        return "one-machine/ephemeral location (Desktop, Downloads, scratch or a temp dir)"
    if re.match(r"^/(mnt/[a-z]/)?(users|home)/[^/]+(/|$)", canon):
        return "one-machine location (a user's home folder on one PC)"
    return "instrument or other drive (reachable from one machine only)"


def _synced_tail(canon: str) -> str | None:
    """`/onedrive - labA/lib/x` from `/mnt/c/users/<u>/onedrive - labA/lib/x`: the part of a path that is the
    same on every machine syncing the library (home prefix and user name differ)."""
    segs = canon.split("/")
    for i, seg in enumerate(segs):
        if seg.startswith("onedrive"):
            return "/" + "/".join(segs[i:])
    return None


def _inside_by_synced_tail(libs: list[str], canon: str) -> bool:
    """An absolute path into the SAME synced library written under another user's home or mount."""
    tail = _synced_tail(canon)
    return bool(tail) and any((t := _synced_tail(lib)) and _inside(t, tail) for lib in libs)


def library_problem(root: Path, projects: dict, project, value, subject: str = "record") -> str | None:
    """None when the value points inside the shared library, else a message naming the kind of
    location and the fix. Judged on the string, not on existence: a file that exists on THIS
    machine but outside the library is still a one-machine citation. Cases `resolve` already
    refuses (backslashes, @/ escapes, unknown project) return None here: they have their own message."""
    s = str(value)
    if "\\" in s:
        return None
    if s.startswith(AT_PREFIX):
        target, problem = resolve(root, projects, project, value, subject)
        if problem:
            return None
        canon = _canon(str(target))
    else:
        s = os.path.expanduser(s) if s.startswith("~") else s
        absolute = s.startswith("/") or bool(_DRIVE_RE.match(s))
        canon = _canon(s if absolute else str(os.path.join(os.path.abspath(root), s)))
    libs = library_dirs(root)
    if any(_inside(lib, canon) for lib in libs) or _inside_by_synced_tail(libs, canon):
        return None
    return (f"is outside the shared library, kind: {_outside_kind(canon)}. Other machines cannot open it. "
            "Copy the file into the project folder and cite it as @/..., "
            "and write the original location in the record body as text")
