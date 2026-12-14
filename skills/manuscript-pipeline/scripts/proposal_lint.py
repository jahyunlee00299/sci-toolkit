#!/usr/bin/env python3
"""Lint a candidate sentence or paragraph BEFORE it is shown to the author.

Why: wording options shown in chat that were never run through a rule check bring back a colon
splice, or a word the author already rejected, in every fresh proposal. A hook that merely
triggers the manuscript skill does not close that gap; a lint run on each option does.

Three checks, one exit code:
  1. mslint (academic-term-rules notation + AI-tell packs) when the academic-term-rules skill ships
     it; otherwise the AI-tell patterns of `ai_tells_lint.py` in this folder (advisory findings).
  2. `rejected_terms` of the paper profile: words and constructions this author has turned
     down for this paper, each with the date and the reason.
  3. A NEW citation's source is in the store . Every unformatted `{Author, Year #RecNum}`
     marker in the candidate is resolved against the paper's refs store with
     `ref_pdf_locate.py`; a marker whose source is MISSING is a finding, so the sentence is
     not shown before the source is collected.

Why check 3: a sentence carrying four numbers can go into the Main citing `{Doe, 2026 #11}`
while the store holds no copy of that paper, and nothing catches it. The standing rule is "re-read
the source before touching a cited sentence", which fires on REWORDING an existing citation;
writing a NEW one for a reference that has no source is ungated at both ends. A whole-list
coverage sweep reads the reference LIST, and an unformatted marker is not in the list yet, so a
later sweep cannot see it either.

Usage:
  proposal_lint.py --paper example-paper candidate.txt
  printf '%s' "A later cascade reached 71%." | proposal_lint.py --paper example-paper
Exit: 0 clean, 1 findings, 2 BLIND (no text, unknown profile, mslint or the store check
could not run). A candidate that carries a citation marker and is linted with no --paper
reports the markers it could not check and returns 2: an unchecked citation is never a pass.
Read-only: the candidate is copied to a temp file that is removed on every path.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
MSLINT = HERE.parents[1] / "academic-term-rules" / "scripts" / "mslint" / "mslint.py"
LOCATE = HERE / "ref_pdf_locate.py"

#: An unformatted EndNote marker, the form a NEW citation is written in before the one
#: pre-submission CWYW pass. Group 1 is the first surname, group 2 the year. The surname
#: class carries Latin-1/Latin Extended-A letters and the two apostrophes, because a name
#: like `Müller-Aster` or `O’Brien` is a real first author and an ASCII-only class drops the
#: marker silently, which reads as "no citation here" rather than as a failed match.
CITE_RE = re.compile(
    r"\{\s*([A-Z][A-Za-zÀ-ɏ'’\-]*)[^}]*?,\s*((?:19|20)\d{2})[^}]*?#\s*\d+\s*\}")


def citation_markers(text):
    """(surname, year) of each unformatted citation marker, first occurrence kept, in order."""
    out, seen = [], set()
    for m in CITE_RE.finditer(text):
        key = (m.group(1), m.group(2))
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out


def citation_source_hits(text, paper):
    """Findings for cited references with no source in the store; None when it cannot run.

    Returns ([], []) when the candidate carries no marker, so a sentence without a new
    citation costs nothing. `None` means BLIND: the locator is absent or could not resolve
    the store, and an unchecked citation is never reported as clean.
    """
    marks = citation_markers(text)
    if not marks:
        return []
    if not LOCATE.is_file():
        return None
    out = []
    for surname, year in marks:
        try:
            p = subprocess.run([sys.executable, str(LOCATE), "--paper", paper, f"{surname} {year}"],
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=120)
        except (OSError, subprocess.SubprocessError):
            return None
        if p.returncode == 2:
            return None
        if p.returncode != 0:
            out.append({"rule": "source/missing", "matched": f"{{{surname}, {year} ...}}",
                        "offset": -1, "date": "",
                        "message": ("no source in the refs store for %s %s; collect it and read it "
                                    "before this sentence is shown " % (surname, year)),
                        "use_instead": "",
                        "locator": (p.stdout or "").strip().splitlines()[:1]})
    return out


def _stdio():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def rejected_hits(text, terms):
    """One finding per occurrence of a profile `rejected_terms` entry."""
    out = []
    for t in terms or []:
        if not isinstance(t, dict) or not t.get("term"):
            raise ValueError(f"rejected_terms entry needs a 'term': {t!r}")
        pat = t["term"] if t.get("regex") else r"(?<![A-Za-z])" + re.escape(t["term"]) + r"(?![A-Za-z])"
        for m in re.finditer(pat, text, re.I):
            out.append({"rule": "profile/rejected-term", "matched": m.group(0),
                        "offset": m.start(), "date": str(t.get("date", "")),
                        "message": t.get("why", ""), "use_instead": t.get("use_instead", "")})
    return out


def run_mslint(text):
    """mslint findings for `text`, or None when mslint could not be run (BLIND)."""
    if not MSLINT.is_file():
        return run_ai_tells(text)
    fd, tmp = tempfile.mkstemp(suffix=".txt", prefix="proposal_lint_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        p = subprocess.run([sys.executable, str(MSLINT), tmp, "--json"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=120)
        try:
            d = json.loads(p.stdout)
        except ValueError:
            return None
        return list(d.get("DETERMINISTIC", [])) + list(d.get("NEEDS_JUDGMENT", []))
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def run_ai_tells(text):
    """Fallback lint: the AI-tell patterns of ai_tells_lint.py, mapped to proposal_lint findings."""
    tells = HERE / "ai_tells_lint.py"
    if not tells.is_file():
        return None
    fd, tmp = tempfile.mkstemp(suffix=".txt", prefix="proposal_lint_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        p = subprocess.run([sys.executable, str(tells), tmp, "--json"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=120)
        try:
            rows = json.loads(p.stdout)
        except ValueError:
            return None
        return [{"rule": "ai-tell/" + str(r.get("category", "?")), "matched": r.get("match", ""),
                 "message": r.get("suggestion", "")} for r in rows]
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def main(argv=None) -> int:
    _stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", nargs="?", type=Path, help="text file; omit to read stdin")
    ap.add_argument("--paper", help="paper profile id (enables rejected_terms)")
    ap.add_argument("--no-mslint", action="store_true", help="profile check only")
    ap.add_argument("--no-cite-check", action="store_true",
                    help="skip the citation-source gate ; use only when the store is offline")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--self-test", action="store_true", help="check marker extraction and exit")
    a = ap.parse_args(argv)

    if a.self_test:
        return _self_test()

    try:
        text = a.file.read_text(encoding="utf-8") if a.file else sys.stdin.buffer.read().decode("utf-8", "replace")
    except OSError as e:
        print(f"BLIND: cannot read candidate: {e}")
        return 2
    if not text.strip():
        print("BLIND: empty candidate text")
        return 2

    terms = []
    if a.paper:
        sys.path.insert(0, str(HERE))
        import paper_profile
        try:
            terms = paper_profile.load(a.paper).get("rejected_terms") or []
        except KeyError as e:
            print(f"BLIND: {e}")
            return 2
    try:
        prof = rejected_hits(text, terms)
    except (ValueError, re.error) as e:
        print(f"BLIND: bad rejected_terms entry: {e}")
        return 2

    ms = [] if a.no_mslint else run_mslint(text)

    marks = citation_markers(text)
    if a.no_cite_check:
        cites, cite_note = [], "skipped"
    elif not marks:
        cites, cite_note = [], "0 markers"
    elif not a.paper:
        cites, cite_note = None, "%d marker(s), no --paper" % len(marks)
    else:
        cites = citation_source_hits(text, a.paper)
        cite_note = "BLIND" if cites is None else "%d of %d marker(s) unsourced" % (len(cites), len(marks))

    blind = ms is None or cites is None
    findings = prof + (ms or []) + (cites or [])
    if a.json:
        print(json.dumps({"status": "blind" if blind else ("findings" if findings else "clean"),
                          "paper": a.paper, "rejected_terms_loaded": len(terms),
                          "citation_markers": [list(m) for m in marks],
                          "profile": prof, "mslint": ms, "citation_source": cites},
                         ensure_ascii=False, indent=1))
    else:
        print("proposal_lint: %d words | profile rejected-term hits %d (of %d terms) | mslint %s"
              " | citation source %s"
              % (len(text.split()), len(prof), len(terms),
                 "BLIND" if ms is None else len(ms), cite_note))
        for f in cites or []:
            print("  NO-SOURCE %s %s" % (f["matched"], f["message"]))
        for f in prof:
            print("  REJECTED  '%s' (%s) %s%s" % (f["matched"], f["date"], f["message"],
                                                  " -> " + f["use_instead"] if f["use_instead"] else ""))
        for f in ms or []:
            print("  %-9s '%s' %s" % (f.get("rule", "?"), str(f.get("matched", "")).strip(), f.get("message", "")))
    if ms is None:
        print("BLIND: no notation/AI-tell linter could run; the profile check alone is not a pass")
        return 2
    if cites is None:
        print("BLIND: %d citation marker(s) could not be resolved against a refs store (%s); "
              "an unchecked citation is not a pass" % (len(marks), cite_note))
        return 2
    return 1 if findings else 0


#: (candidate text, expected (surname, year) pairs). Every case is a marker shape a
#: manuscript really produces, or one that a careless class would swallow.
_SELF_TEST_CASES = [
    ("Doe et al. (2026){Doe, 2026 #11} converted 67%.", [("Doe", "2026")]),
    ("Two markers {Doe, 2022 #11} and {Roe, 2016 #43}.", [("Doe", "2022"), ("Roe", "2016")]),
    ("Repeat {Doe, 2026 #11} then {Doe, 2026 #11} again.", [("Doe", "2026")]),
    ("Accented first author {Müller-Aster, 2020 #7}.", [("Müller-Aster", "2020")]),
    ("Several authors {Doe, Roe and Poe, 2024 #43}.", [("Doe", "2024")]),
    ("Formatted numeric citation 54. is not a marker.", []),
    ("A set notation {x, 2026} with no RecNum is not a marker.", []),
    ("Plain prose with a year 2026 and a number 1119.", []),
]


def _self_test() -> int:
    bad = 0
    for text, want in _SELF_TEST_CASES:
        got = citation_markers(text)
        ok = got == want
        bad += not ok
        print("%-4s %-52s -> %s" % ("PASS" if ok else "FAIL", text[:52], got))
        if not ok:
            print("     expected %s" % (want,))
    print("proposal_lint self-test: %d case(s), %d failure(s)" % (len(_SELF_TEST_CASES), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
