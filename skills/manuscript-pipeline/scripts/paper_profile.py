#!/usr/bin/env python3
"""Per-paper profile resolver for manuscript-pipeline (read-only).

A profile (references/papers/<id>.yaml) holds what is specific to one manuscript:
folder, Main/SI file patterns, journal, audience, reference stores, number gates,
domain terms and abbreviations, and paper-level author decisions. The skill's
rules stay generic; anything a rule needs from one paper is read from here.

Commands:
  list                      every profile with its resolved folder (or MISSING)
  show <id>                 the profile plus resolved paths
  detect <docx-or-folder>   which profile owns this path (exit 1 if none)
  field <id> <key>          one field, printed as JSON (for shell use)
  current <id>              newest Main / SI by version in the profile's version_dir
  validate                  schema check of every profile (exit 1 on a problem)
  brief <id> [--json]       one-screen resume brief: canonical file, promotion state, open branches

Folders are resolved under Path.home() by glob, so a non-ASCII folder name never has to be typed
on a command line. Directory listings are one level only (no recursive walk of a synced folder).
Exit codes: 0 ok | 1 not found / invalid | 2 profile dir unreadable (BLIND).
"""
import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

# PAPER_PROFILE_DIR / PAPER_PROFILE_HOME override the profile dir and the folder_glob base
# (test hook only; unset = profiles shipped under references/papers/ and the real home directory).
PROFILE_DIR = Path(os.environ.get("PAPER_PROFILE_DIR")
                   or Path(__file__).resolve().parent.parent / "references" / "papers")
REQUIRED = ("id", "folder_glob", "kind", "lang")
KINDS = {"research", "review", "thesis", "thesis-chapter"}
OPTIONAL = {
    "argument_plan",
    "journal", "audience", "version_dir", "roles", "version_scheme", "manifest",
    "manifest_index", "superseded_dir", "archive_dir", "refs_dirs", "gates",
    "domain_terms", "abbrevs", "decisions", "limits", "repo", "notes", "status", "banned_constructions", "rejected_terms",
    "branch_name", "version_major", "legacy_baseline",
}


def _yaml():
    try:
        import yaml
        return yaml
    except ImportError:
        raise SystemExit("BLIND: PyYAML not importable")


def load_all():
    if not PROFILE_DIR.is_dir():
        print(f"BLIND: profile dir missing: {PROFILE_DIR}")
        sys.exit(2)
    yaml = _yaml()
    out = {}
    for p in sorted(PROFILE_DIR.glob("*.yaml")):
        if p.name.startswith("_"):
            continue
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        data["_file"] = p.name
        out[data.get("id", p.stem)] = data
    return out


def load(pid):
    profiles = load_all()
    if pid not in profiles:
        raise KeyError(f"no profile {pid!r}; have: {', '.join(sorted(profiles))}")
    return profiles[pid]


def resolve_folder(profile):
    """First existing match of folder_glob under the home directory, else None."""
    for cand in Path(os.environ.get("PAPER_PROFILE_HOME") or Path.home()).glob(profile["folder_glob"]):
        if cand.is_dir():
            return cand
    return None


def resolve_sub(profile, key):
    """Resolve a relative path (or list of them) under the paper folder."""
    root = resolve_folder(profile)
    val = profile.get(key)
    if root is None or val is None:
        return None
    if isinstance(val, list):
        return [root / v for v in val]
    return root / val


def detect(path):
    """Profile whose resolved folder contains `path`."""
    target = Path(path).resolve()
    for pid, prof in load_all().items():
        root = resolve_folder(prof)
        if root is None:
            continue
        try:
            target.relative_to(root.resolve())
            return pid
        except ValueError:
            continue
    return None


def _ver_key(s):
    return tuple(int(x) for x in re.findall(r"\d+", s))


# ---- branch-model version labels -------------------------------------------------------
# A branch-model paper (roles.main + roles.branch) numbers its branches either with the legacy
# running counter (`r<N>`, group `rev`) or, when `branch_name` carries `{ver}`, as
# vMAJOR.MINOR.PATCH (group `semver`). MAJOR = submission round (profile `version_major`, by hand),
# MINOR = canonical promotions since the baseline, PATCH = branch counter since the last promotion.
# `legacy_baseline: {rev: 265, ver: "1.0.0"}` records which canonical the old counter ended on.
SEMVER_TOKEN = re.compile(r"(?<![A-Za-z0-9.])v(\d+)\.(\d+)\.(\d+)(?![0-9]|\.\d)")
CANONICAL_VERSION_FILE = "canonical.version.json"      # in <version_dir>/_lineage/


def semver_mode(profile):
    """True when the profile's branch_name uses `{ver}` (a profile without it behaves as before)."""
    return "{ver}" in (profile.get("branch_name") or "")


def fmt_semver(t):
    return "v" + ".".join(str(x) for x in t)


def parse_semver(text):
    """'1.2.3' / 'v1.2.3' -> (1, 2, 3); anything else -> None."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(text).strip())
    return tuple(int(x) for x in m.groups()) if m else None


def semver_tokens(text):
    """Every vX.Y.Z token in a text, as tuples."""
    return {tuple(int(x) for x in m.groups()) for m in SEMVER_TOKEN.finditer(text)}


def branch_key(bre, name):
    """Sort key of a branch file name, or None when `bre` does not read it as a branch.

    (0, (rev,), (date,)) for a legacy r-counter name, (1, (MAJOR, MINOR, PATCH), (date,)) for a
    semver name: every legacy name sorts before every semver name, whatever the dates say."""
    m = bre.search(name)
    if not m:
        return None
    g = m.groupdict()
    date = _ver_key(g.get("ver") or g.get("date") or "0")
    if g.get("semver"):
        return (1, _ver_key(g["semver"]), date)
    if g.get("rev"):
        return (0, _ver_key(g["rev"]), date)
    return (0, (0,), date)


def branch_label(bre, name):
    """'r12' / 'v1.0.1' / None."""
    m = bre.search(name)
    if not m:
        return None
    g = m.groupdict()
    return f"v{g['semver']}" if g.get("semver") else (f"r{g['rev']}" if g.get("rev") else None)


def legacy_baseline(profile):
    """(rev:int, ver:(M,m,p)) from `legacy_baseline`, else None."""
    b = profile.get("legacy_baseline") or {}
    v = parse_semver(b.get("ver", ""))
    try:
        return (int(b["rev"]), v) if v and "rev" in b else None
    except (TypeError, ValueError):
        return None


def profile_major(profile):
    """MAJOR (submission round): `version_major`, else the baseline's major, else 1."""
    if profile.get("version_major") is not None:
        return int(profile["version_major"])
    b = legacy_baseline(profile)
    return b[1][0] if b else 1


def canonical_version(profile, vdir):
    """(version tuple, source) of the canonical, or (None, reason).

    source 'record' = `_lineage/canonical.version.json` (written when a branch is promoted to canonical);
    'baseline' = the profile's legacy_baseline (no promotion since the counter was retired)."""
    rec = Path(vdir) / "_lineage" / CANONICAL_VERSION_FILE
    if rec.is_file():
        try:
            v = parse_semver(json.loads(rec.read_text(encoding="utf-8")).get("version", ""))
        except (OSError, ValueError):
            v = None
        if v:
            return v, "record"
        return None, f"{rec.name} unreadable"
    b = legacy_baseline(profile)
    if b:
        return b[1], f"baseline r{b[0]}"
    return None, "no canonical.version.json and no legacy_baseline in the profile"


def branch_base(profile, cur):
    """(MAJOR, MINOR) a new branch hangs under: the canonical's, or (new MAJOR, 0) after a hand bump."""
    major = profile_major(profile)
    return (cur[0], cur[1]) if cur[0] == major else (major, 0)


def current(profile):
    """Newest file per role by the version group of its regex (never by name order or mtime)."""
    vdir = resolve_sub(profile, "version_dir") or resolve_folder(profile)
    roles = profile.get("roles") or {}
    if vdir is None or not vdir.is_dir():
        return {}
    names = [p.name for p in vdir.iterdir() if p.is_file() and p.suffix == ".docx"]
    out = {}
    for role, rx in roles.items():
        cre = re.compile(rx)
        # An optional `rev` group is a running revision number (r62) and outranks the date group:
        # with a date-only key, three branches of one day were ordered by their topic words and the
        # alphabetically last one was reported as current (r62 was once chosen over r63 and r64).
        # A `semver` group (vMAJOR.MINOR.PATCH) ranks above every `rev` name (branch_key).
        hits = [(branch_key(cre, n), n) for n in names if cre.search(n)]
        if hits:
            out[role] = max(hits, key=lambda h: (h[0], h[1]))[1]
    return out


def _md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def brief(profile):
    """Read-only resume brief. Returns (fields dict, exit code). Single-level listing only."""
    out = {"id": profile.get("id")}
    root = resolve_folder(profile)
    if root is None:
        out["folder"] = "NOT FOUND (BLIND)"
        return out, 2
    out["folder"] = str(root)
    vdir = resolve_sub(profile, "version_dir") or root
    if not vdir.is_dir():
        out["version_dir"] = f"NOT FOUND (BLIND): {vdir}"
        return out, 2
    roles = profile.get("roles") or {}
    files = [p for p in vdir.iterdir() if p.is_file() and p.suffix == ".docx"]
    code = 0

    main = None
    if roles.get("main"):
        mre = re.compile(roles["main"])
        hits = [p for p in files if mre.search(p.name)]
        main = max(hits, key=lambda p: _ver_key(p.name)) if hits else None
    main_md5 = _md5(main) if main else None
    if main:
        out["main"] = f"{main.name} md5={main_md5[:8]} size={main.stat().st_size}"
    else:
        out["main"] = "NOT FOUND in version_dir"
        code = 1

    branches = []  # (rank, path)
    if roles.get("branch"):
        bre = re.compile(roles["branch"])
        for p in files:
            k = branch_key(bre, p.name)
            if k is not None:
                branches.append(((k[0], k[1], k[2], p.name), p))
    branches.sort(key=lambda b: b[0])
    if branches:
        nb = branches[-1][1]
        out["newest_branch"] = f"{nb.name} md5={_md5(nb)[:8]}"
    else:
        out["newest_branch"] = "none"

    equal = None
    if main:
        msize = main.stat().st_size
        same = [b for b in branches if b[1].stat().st_size == msize and _md5(b[1]) == main_md5]
        equal = same[-1] if same else None
    out["main_equals"] = equal[1].name if equal else "none"
    if equal:
        later = [b[1].name for b in branches if b[0][:3] > equal[0][:3]]
        out["open_branches"] = (f"{len(later)} " + ", ".join(later[:10])
                                + (f" (+{len(later) - 10} more)" if len(later) > 10 else "")).strip()
        out["open_branches_count"] = len(later)
        if later:
            code = 1
    else:
        out["open_branches"] = "unknown (main matches no branch)"
        code = 1

    if semver_mode(profile):
        cv, src = canonical_version(profile, vdir)
        out["canonical_version"] = f"{fmt_semver(cv)} ({src})" if cv else f"unknown ({src})"
    mf = resolve_sub(profile, "manifest")
    head = None
    if mf is not None and mf.is_file():
        for line in mf.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip() and re.search(r"canonical|정본", line, re.I):
                head = line.strip()[:400]
                break
        out["manifest_head"] = head or f"no line with the canonical marker in {mf.name}"
    else:
        out["manifest_head"] = "manifest missing"

    opens = [str(d)[:200] for d in (profile.get("decisions") or []) if str(d).startswith("OPEN")]
    out["decisions_open"] = opens or "none"
    return out, code


def validate():
    problems = []
    for pid, prof in load_all().items():
        f = prof["_file"]
        for k in REQUIRED:
            if k not in prof:
                problems.append(f"{f}: missing required key {k}")
        if prof.get("kind") not in KINDS:
            problems.append(f"{f}: kind must be one of {sorted(KINDS)}")
        if f != f"{pid}.yaml":
            problems.append(f"{f}: file name must be <id>.yaml")
        unknown = set(prof) - set(REQUIRED) - OPTIONAL - {"_file"}
        if unknown:
            problems.append(f"{f}: unknown keys {sorted(unknown)}")
        for role, rx in (prof.get("roles") or {}).items():
            try:
                re.compile(rx)
            except re.error as e:
                problems.append(f"{f}: roles.{role} bad regex ({e})")
        if semver_mode(prof):
            bre = (prof.get("roles") or {}).get("branch")
            if not bre or "(?P<semver>" not in bre:
                problems.append(f"{f}: branch_name uses {{ver}} but roles.branch has no (?P<semver>...) group")
            if prof.get("legacy_baseline") is not None and legacy_baseline(prof) is None:
                problems.append(f"{f}: legacy_baseline needs {{rev: <int>, ver: \"X.Y.Z\"}}")
            if legacy_baseline(prof) is None and prof.get("version_major") is None:
                problems.append(f"{f}: semver branch_name needs legacy_baseline or version_major")
    return problems


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("validate")
    for name in ("show", "current"):
        sub.add_parser(name).add_argument("id")
    bp = sub.add_parser("brief")
    bp.add_argument("id")
    bp.add_argument("--json", action="store_true")
    sub.add_parser("detect").add_argument("path")
    fp = sub.add_parser("field")
    fp.add_argument("id")
    fp.add_argument("key")
    a = ap.parse_args()

    if a.cmd == "brief":
        try:
            prof = load(a.id)
        except KeyError as e:
            print(f"BLIND: {e}")
            return 2
        info, code = brief(prof)
        if a.json:
            print(json.dumps(dict(info, exit_code=code), ensure_ascii=False, indent=2))
            return code
        for k, v in info.items():
            if k == "open_branches_count":
                continue
            if k == "decisions_open" and isinstance(v, list):
                print(f"{k}: {len(v)}")
                for d in v:
                    print(f"  - {d}")
            else:
                print(f"{k}: {v}")
        return code
    if a.cmd == "list":
        for pid, prof in load_all().items():
            root = resolve_folder(prof)
            print(f"{pid:22s} {prof.get('kind', '?'):14s} {prof.get('journal') or '-':10s} "
                  f"{'MISSING' if root is None else 'ok'}")
        return 0
    if a.cmd == "validate":
        probs = validate()
        for p in probs:
            print("FAIL", p)
        print(f"{len(load_all())} profiles, {len(probs)} problems")
        return 1 if probs else 0
    if a.cmd == "detect":
        pid = detect(a.path)
        print(pid or "NONE")
        return 0 if pid else 1
    try:
        prof = load(a.id)
    except KeyError as e:
        print(e)
        return 1
    if a.cmd == "field":
        print(json.dumps(prof.get(a.key), ensure_ascii=False))
        return 0
    if a.cmd == "current":
        cur = current(prof)
        for role, name in cur.items():
            print(f"{role:6s} {name}")
        return 0 if cur else 1
    root = resolve_folder(prof)
    shown = {k: v for k, v in prof.items() if not k.startswith("_")}
    shown["_resolved_folder"] = str(root) if root else None
    print(json.dumps(shown, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
