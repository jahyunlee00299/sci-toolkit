#!/usr/bin/env python3
"""Citation-hole loop of a dictate run: one pool, one pass per document, pool-only citing.

Dictate mode (references/dictate_design.md; rule 2.3 "every sentence is sourced",
section 5 "two-phase citing, cite only from a retrieved pool"). A statement about the field
is a `cite` hole until a source is IN the run's citation pool, STORED (its full text or a
stored quote file is on disk) and carries a verbatim quote that supports that hole. Nothing
here searches the literature and nothing here edits prose: the loop decides, by rule, which
holes the pool closes, and records that as a ledger fact. The packet then hands the drafting
lane the marker to write, the gate refuses any marker the pool cannot back, and a source that
disappears reopens its hole on the next gate.

    dictate_cite.py init <run>                    create citations/pool.json (empty) and
                                                  citations/sources/ (refuses nothing; an
                                                  existing pool is kept as it is)
    dictate_cite.py holes <run> [--json OUT]      every cite hole of the run, once: CLOSED,
                                                  OPEN (with the reason), CLOSE-PENDING
                                                  (the pool closes it, resolve not applied),
                                                  REOPENED; plus `ref:` numbers and pool records
    dictate_cite.py needs <run> [--out OUT]       the holes a search step must supply candidates
                                                  for, with the statement to support (JSON)
    dictate_cite.py ingest <run> <candidates.json>  merge a search step's candidates into the pool
    dictate_cite.py resolve <run> [--apply]       compute each cite_wish item's `cites` from the
                                                  pool; --apply writes them into ledger.json

Pool (`<run>/citations/pool.json`, schema 1):
    {"schema": 1, "store_roots": [],
     "records": [{"key": "R1", "recnum": 9001, "first_author": "Aster", "year": 2019,
                  "authors": ["Aster, A."], "title": "...", "journal": "...", "doi": "...",
                  "stored": "sources/R1.txt",
                  "supports": [{"hole": "I25", "quote": "verbatim text", "loc": "p. 2"}]}]}
    key        stable pool key (letters, digits, '.', '_', '-'); never reused for another work
    recnum     EndNote record number; the marker carries it. A record without one can be
               stored and quoted but is not citable yet (its hole stays open)
    stored     path of the stored full text or stored quote file, relative to the pool's own
               directory (`citations/`). A path outside it is read only when a `store_roots`
               entry (an explicit, read-only root such as a paper's reference store) holds it.
               No `stored`, or a file that is not there, = a CANDIDATE, never a citation.
               Read: .txt .md .xml .html .htm; .pdf through pypdf or PyMuPDF when importable
    supports   one entry per hole this record can serve: the hole id (the cite_wish item id),
               the verbatim quote (at least 5 words) and its location (page or section). The
               quote counts only when it is found in the stored text (whitespace, case and
               typographic quotes normalised)

Closing rule (resolve): a live `cite_wish` item is closed by every record that has a RecNum,
is stored, and carries a support for that item whose quote is found in the stored text; the
item's `cites` becomes those keys (sorted by year, then key). The packet re-checks the same
rule on every build, so a ledger `cites` whose source is gone is a hole again immediately;
resolve --apply only brings the ledger back in line.

Marker: the EndNote temporary citation `{First author, Year #RecNum}`, several records as
`{A, 2019 #9001; B, 2020 #9002}`. It survives the Word renderer as literal text and EndNote's
CWYW pass formats it (references/ledger_schema.md, "Citations").

Candidates file (written by a search step, merged by `ingest`): {"schema": 1, "from": "<which
search>", "records": [<pool records, usually without stored>]}. A record is matched to the pool
by DOI (case-insensitive), then by key; an existing record only gains empty fields and new
supports. Nothing here downloads a file or writes outside the run directory.

Exit codes (shared 0/1/2 contract):
    0  holes: no open cite hole | needs: nothing to supply | resolve: the ledger already
       agrees with the pool (or --apply wrote it) | ingest/init: written
    1  holes: an open, pending or reopened hole | needs: holes need candidates | resolve: the
       ledger disagrees with the pool (dry run) or the pool has problems | ingest: a record
       was refused
    2  BLIND: no run, no or unreadable ledger, (resolve, ingest) no or unreadable pool.
       Never a pass.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import html
import io
import json
import os
import re
import sys
import tempfile
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import draft_ground as dg  # noqa: E402
import hole_check  # noqa: E402

SCHEMA = 1
POOL_REL = Path("citations") / "pool.json"
SOURCES_REL = Path("citations") / "sources"
KEY_RE = re.compile(r"[A-Za-z0-9._-]+")
MIN_QUOTE_WORDS = 5
TEXT_SUFFIXES = (".txt", ".md", ".xml", ".html", ".htm")
# One part of a marker: `Author, Year #RecNum` (the year may carry a letter, 2019a).
PART_RE = re.compile(r"^\s*(?P<author>[^,#;{}]+?)\s*,\s*(?P<year>(?:19|20)\d{2}[a-z]?)\s*"
                     r"#\s*(?P<rec>\d+)\s*$")
REF_RE = re.compile(r"^ref:(?P<rec>\d+)(?:#(?P<loc>.*))?$")


class Blind(Exception):
    """Something needed to judge the citations is missing or unreadable."""


# --------------------------------------------------------------------------- #
# text
# --------------------------------------------------------------------------- #
def norm(text: str) -> str:
    """Comparison form of a quote or a stored text: NFKC, plain quotes and dashes, single
    spaces, case folded. A hyphen broken across a line end is not repaired."""
    s = unicodedata.normalize("NFKC", text)
    for a, b in (("‘", "'"), ("’", "'"), ("“", '"'), ("”", '"'),
                 ("–", "-"), ("—", "-"), ("­", "")):
        s = s.replace(a, b)
    return re.sub(r"\s+", " ", s).strip().casefold()


def _read_pdf(path: Path) -> str | None:
    try:
        from pypdf import PdfReader  # noqa: PLC0415
        return "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)
    except ImportError:
        pass
    try:
        import fitz  # noqa: PLC0415
        with fitz.open(str(path)) as d:
            return "\n".join(page.get_text() for page in d)
    except ImportError:
        return None


def read_stored(path: Path) -> str | None:
    """The text of a stored source, or None when it cannot be read as text."""
    suf = path.suffix.lower()
    try:
        if suf in TEXT_SUFFIXES:
            text = path.read_text(encoding="utf-8")
            if suf in (".html", ".htm", ".xml"):
                text = html.unescape(re.sub(r"<[^>]+>", " ", text))
            return text
        if suf == ".pdf":
            return _read_pdf(path)
    except Exception:  # noqa: BLE001  (an unreadable file is reported, never fatal)
        return None
    return None


def marker_for(records: list[dict]) -> str:
    return "{" + "; ".join(f"{r['first_author']}, {r['year']} #{r['recnum']}"
                           for r in records) + "}"


def _sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# --------------------------------------------------------------------------- #
# the pool
# --------------------------------------------------------------------------- #
class Pool:
    """The citation pool of a run. `Pool.empty()` is a run with no pool: nothing is citable."""

    def __init__(self, data: dict | None, base: Path | None, path: Path | None = None):
        self.path = path
        self.base = base
        self.exists = data is not None
        data = data or {"schema": SCHEMA, "records": []}
        if not isinstance(data, dict) or not isinstance(data.get("records"), list):
            raise Blind("citation pool has no records list")
        roots = data.get("store_roots") or []
        if not isinstance(roots, list):
            raise Blind("citation pool: store_roots must be a list")
        self.roots = [Path(str(r)).expanduser() for r in roots]
        self.records: list[dict] = []
        self.problems: list[str] = []
        self.by_key: dict[str, dict] = {}
        self.by_recnum: dict[int, dict] = {}
        bad: set[int] = set()
        for i, r in enumerate(data["records"]):
            if not isinstance(r, dict):
                self.problems.append(f"record {i + 1} is not an object")
                continue
            key = str(r.get("key") or "")
            if not KEY_RE.fullmatch(key):
                self.problems.append(f"record {i + 1}: key {key!r} is not a pool key")
                continue
            if key in self.by_key:
                self.problems.append(f"{key}: duplicate key")
                bad.add(id(self.by_key[key]))
                bad.add(id(r))
                continue
            rec = r.get("recnum")
            if rec is not None and (isinstance(rec, bool) or not isinstance(rec, int)):
                self.problems.append(f"{key}: recnum must be an integer or null")
                rec = None
                bad.add(id(r))
            if rec is not None:
                if rec in self.by_recnum:
                    self.problems.append(f"{key}: RecNum {rec} also belongs to "
                                         f"{self.by_recnum[rec]['key']}")
                    bad.add(id(self.by_recnum[rec]))
                    bad.add(id(r))
                else:
                    self.by_recnum[rec] = r
            for j, s in enumerate(r.get("supports") or []):
                if not isinstance(s, dict) or not s.get("hole"):
                    self.problems.append(f"{key}: support {j + 1} names no hole")
            self.by_key[key] = r
            self.records.append(r)
        self._bad = bad
        self._stored_cache: dict[str, dict] = {}

    @classmethod
    def empty(cls) -> "Pool":
        return cls(None, None)

    # ---- stored sources ----
    def citable(self, rec: dict) -> bool:
        return id(rec) not in self._bad and rec.get("recnum") is not None \
            and bool(rec.get("first_author")) and bool(rec.get("year"))

    def _resolve_path(self, rel: str) -> tuple[Path | None, str]:
        p = Path(rel).expanduser()
        if not p.is_absolute():
            p = (self.base or Path(".")) / p
        p = Path(os.path.normpath(str(p)))
        for root in [self.base] + self.roots:
            if root is None:
                continue
            try:
                p.relative_to(Path(os.path.normpath(str(root))))
                return p, ""
            except ValueError:
                continue
        return None, "outside the citations folder and every store_roots entry"

    def stored(self, rec: dict) -> dict:
        """{state: stored|candidate|missing|outside|unreadable, sha256, text, why}."""
        key = rec["key"]
        if key in self._stored_cache:
            return self._stored_cache[key]
        rel = rec.get("stored")
        out = {"state": "candidate", "sha256": None, "text": "", "why": "no stored source"}
        if rel:
            p, why = self._resolve_path(str(rel))
            if p is None:
                out = {"state": "outside", "sha256": None, "text": "", "why": why}
            elif not p.is_file():
                out = {"state": "missing", "sha256": None, "text": "",
                       "why": f"stored source not on disk: {rel}"}
            else:
                text = read_stored(p)
                if text is None or not text.strip():
                    out = {"state": "unreadable", "sha256": None, "text": "",
                           "why": f"stored source cannot be read as text: {rel}"}
                else:
                    out = {"state": "stored", "sha256": _sha_bytes(p.read_bytes()),
                           "text": norm(text), "why": ""}
        self._stored_cache[key] = out
        return out

    def support(self, rec: dict, hole: str) -> tuple[bool, str, dict | None]:
        """(ok, why, support entry) for one record and one hole id."""
        entries = [s for s in rec.get("supports") or []
                   if isinstance(s, dict) and str(s.get("hole")) == hole]
        if not entries:
            return False, f"{rec['key']} carries no quote for {hole}", None
        st = self.stored(rec)
        if st["state"] != "stored":
            return False, f"{rec['key']}: {st['why']}", entries[0]
        why = ""
        for s in entries:
            q = str(s.get("quote") or "")
            if len(q.split()) < MIN_QUOTE_WORDS:
                why = f"{rec['key']}: the quote for {hole} has fewer than {MIN_QUOTE_WORDS} words"
            elif not str(s.get("loc") or "").strip():
                why = f"{rec['key']}: the quote for {hole} has no location"
            elif norm(q) not in st["text"]:
                why = f"{rec['key']}: the quote for {hole} is not found in the stored source"
            else:
                return True, "", s
        return False, why, entries[0]

    def closers(self, hole: str) -> list[dict]:
        """Records that close a hole: citable, stored, and supporting it with a found quote."""
        out = [r for r in self.records if self.citable(r) and self.support(r, hole)[0]]
        return sorted(out, key=lambda r: (str(r.get("year")), r["key"]))

    def open_reason(self, hole: str) -> str:
        """Why no record closes the hole (for the hole list and the needs request)."""
        named = [r for r in self.records if any(
            isinstance(s, dict) and str(s.get("hole")) == hole for s in r.get("supports") or [])]
        if not self.exists:
            return "no citation pool in this run (dictate_cite.py init, then supply candidates)"
        if not named:
            return "no candidate in the pool"
        whys = []
        for r in named:
            ok, why, _ = self.support(r, hole)
            if ok and not self.citable(r):
                why = (f"{r['key']}: no EndNote RecNum yet" if r.get("recnum") is None
                       else f"{r['key']}: not citable (duplicate or incomplete record)")
            whys.append(why)
        return "; ".join(whys)

    # ---- the ledger fact ----
    def effective(self, item: dict) -> dict | None:
        """The citation an item carries NOW: its ledger `cites` that still close it."""
        keys = item.get("cites") or []
        if isinstance(keys, str):
            keys = [keys]
        recs = [self.by_key[k] for k in keys if k in self.by_key
                and self.by_key[k] in self.closers(str(item.get("id")))]
        if not recs:
            return None
        recs = sorted(recs, key=lambda r: (str(r.get("year")), r["key"]))
        quotes = []
        for r in recs:
            _, _, s = self.support(r, str(item.get("id")))
            quotes.append({"key": r["key"], "quote": s.get("quote", ""), "loc": s.get("loc", "")})
        return {"keys": [r["key"] for r in recs], "marker": marker_for(recs),
                "sha256": [self.stored(r)["sha256"] for r in recs], "quotes": quotes}

    # ---- the gate on markers ----
    def marker_findings(self, text: str, ids: list[str]) -> list[dict]:
        """One finding per marker part in `text` that the pool cannot back for `ids`."""
        out = []
        for m in dg.CITE_RE.finditer(text):
            tok = m.group(0)
            if tok.startswith("["):
                out.append({"code": "CITE-UNPOOLED", "token": tok,
                            "why": "a numeric marker; a drafted slice cites {Author, Year "
                                   "#RecNum} from the citation pool"})
                continue
            for part in tok[1:-1].split(";"):
                pm = PART_RE.match(part)
                if not pm:
                    out.append({"code": "CITE-UNPOOLED", "token": tok,
                                "why": f"{part.strip()!r} is not 'Author, Year #RecNum'"})
                    continue
                rec = self.by_recnum.get(int(pm["rec"]))
                if rec is None:
                    out.append({"code": "CITE-UNPOOLED", "token": tok,
                                "why": f"no record of the citation pool has RecNum {pm['rec']}"
                                       + ("" if self.exists else " (the run has no pool)")})
                    continue
                if pm["author"].strip().casefold() != str(rec.get("first_author", "")).casefold() \
                        or pm["year"] != str(rec.get("year")):
                    out.append({"code": "CITE-MISMATCH", "token": tok,
                                "why": f"RecNum {pm['rec']} is {rec.get('first_author')}, "
                                       f"{rec.get('year')} in the pool ({rec['key']})"})
                    continue
                st = self.stored(rec)
                if st["state"] != "stored" or not self.citable(rec):
                    out.append({"code": "CITE-UNSTORED", "token": tok,
                                "why": f"{rec['key']} is a candidate, not a citation: "
                                       + (st["why"] or "not citable")})
                    continue
                if not any(self.support(rec, i)[0] for i in ids):
                    out.append({"code": "CITE-UNSUPPORTED", "token": tok,
                                "why": f"no quote of {rec['key']} found in its stored source "
                                       f"supports an item of this paragraph ({', '.join(ids) or 'no ids'})"})
        return out

    def marker_deps(self, text: str) -> list:
        """State of every pool record a text cites, for the dependency fingerprint."""
        out = []
        for m in dg.CITE_RE.finditer(text):
            for part in m.group(0)[1:-1].split(";"):
                pm = PART_RE.match(part)
                rec = self.by_recnum.get(int(pm["rec"])) if pm else None
                if rec is not None:
                    st = self.stored(rec)
                    out.append(["marker", rec["key"], st["state"], st["sha256"],
                                json.dumps(rec.get("supports") or [], sort_keys=True,
                                           ensure_ascii=False)])
        return out

    def fingerprint(self) -> str | None:
        """Fingerprint of every record's stored-source state (None: the run has no pool)."""
        if not self.exists:
            return None
        rows = [[r["key"], self.stored(r)["state"], self.stored(r)["sha256"]]
                for r in sorted(self.records, key=lambda x: x["key"])]
        return _sha_bytes(json.dumps(rows).encode("utf-8"))


def load_pool_file(path: Path) -> Pool:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Blind(f"citation pool unreadable ({type(exc).__name__}: {exc})") from exc
    if not isinstance(data, dict):
        raise Blind("citation pool is not an object")
    return Pool(data, path.parent, path)


def load_run_pool(run_dir: Path, missing_ok: bool = True) -> Pool:
    """The pool of a run; an empty pool when there is none (missing_ok) or Blind."""
    p = run_dir / POOL_REL
    if not p.is_file():
        if missing_ok:
            return Pool.empty()
        raise Blind(f"no citation pool: {p} (dictate_cite.py init {run_dir})")
    return load_pool_file(p)


def pool_sha(run_dir: Path) -> str | None:
    p = run_dir / POOL_REL
    return _sha_bytes(p.read_bytes()) if p.is_file() else None


# --------------------------------------------------------------------------- #
# the run: holes, ref numbers, resolve
# --------------------------------------------------------------------------- #
def _load_ledger(run_dir: Path) -> dict:
    if not run_dir.is_dir():
        raise Blind(f"run directory not found: {run_dir}")
    p = run_dir / "ledger.json"
    if not p.is_file():
        raise Blind(f"ledger not found: {p}")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Blind(f"ledger unreadable ({type(exc).__name__}: {exc})") from exc
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise Blind("ledger.json has no items list")
    return data


def _live_items(ledger_data: dict) -> list[dict]:
    led = dg.Ledger(ledger_data)
    return [it for it in led.items.values() if it["id"] not in led.superseded_items]


def cite_items(ledger_data: dict) -> list[dict]:
    """The live items whose statement needs a source (kind cite_wish)."""
    return [it for it in _live_items(ledger_data) if it.get("kind") == "cite_wish"]


def _slice_cite_holes(run_dir: Path) -> dict[str, list[str]]:
    """Canonical cite hole id -> the slices that carry it."""
    out: dict[str, list[str]] = {}
    root = run_dir / "sections"
    if not root.is_dir():
        return out
    for f in sorted(root.glob("*/p*.md")):
        try:
            lines = f.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        rel = f.relative_to(run_dir).as_posix()
        for h in hole_check.scan_text(lines, rel)[0]:
            if h.get("dialect") == "canonical" and h["kind"] == "cite":
                out.setdefault(h["id"], []).append(rel)
    return out


def _want(item: dict, pool: Pool) -> list[str]:
    return [r["key"] for r in pool.closers(str(item["id"]))]


def _have(item: dict) -> list[str]:
    keys = item.get("cites") or []
    return [keys] if isinstance(keys, str) else list(keys)


def cite_board(run_dir: Path, ledger_data: dict | None = None, pool: Pool | None = None) -> dict:
    """Every cite hole of the run once, with its state. Raises Blind."""
    ledger_data = _load_ledger(run_dir) if ledger_data is None else ledger_data
    pool = load_run_pool(run_dir) if pool is None else pool
    in_slices = _slice_cite_holes(run_dir)
    rows = []
    for it in cite_items(ledger_data):
        iid = str(it["id"])
        want, have = _want(it, pool), _have(it)
        eff = pool.effective(it)
        if eff and want == have:
            state, why = "CLOSED", eff["marker"]
        elif want and set(want) - set(have):
            state, why = "CLOSE-PENDING", f"the pool closes it with {', '.join(want)}: " \
                                          "run resolve --apply"
        elif have and not eff:
            state, why = "REOPENED", f"ledger cites {', '.join(have)}, which no longer close it: " \
                                     + pool.open_reason(iid)
        elif have != want:
            state, why = "CLOSE-PENDING", f"ledger cites {', '.join(have)}, pool closes it with " \
                                          f"{', '.join(want)}: run resolve --apply"
        else:
            state, why = "OPEN", pool.open_reason(iid)
        rows.append({"hole": iid, "state": state, "why": why, "slot": it.get("slot", ""),
                     "statement": it.get("en", ""), "hedged": bool(it.get("hedged")),
                     "want": want, "have": have, "slices": in_slices.get(iid, [])})
    known = {r["hole"] for r in rows}
    for hid, rels in sorted(in_slices.items()):
        if hid not in known:
            rows.append({"hole": hid, "state": "OPEN", "slot": "", "statement": "",
                         "hedged": False, "want": [], "have": [], "slices": rels,
                         "why": "a cite hole in the prose with no cite_wish item in the ledger: "
                                "the loop cannot close it (give it an item)"})
    refs = []
    for it in _live_items(ledger_data):
        for n in it.get("numbers") or []:
            m = REF_RE.match(str((n or {}).get("source") or ""))
            if not m:
                continue
            rec = pool.by_recnum.get(int(m["rec"]))
            if rec is None:
                state, why = "REF-UNPOOLED", f"RecNum {m['rec']} is not in the citation pool"
            elif pool.stored(rec)["state"] != "stored":
                state, why = "REF-UNSTORED", f"{rec['key']}: {pool.stored(rec)['why']}"
            elif norm(str(n.get("quote") or "")) not in pool.stored(rec)["text"] \
                    or not str(n.get("quote") or "").strip():
                state, why = "REF-QUOTE", f"the number's quote is not found in {rec['key']}"
            else:
                state, why = "REF-STORED", f"{rec['key']} {marker_for([rec])}"
            refs.append({"nid": n.get("nid"), "item": it["id"], "source": n.get("source"),
                         "state": state, "why": why})
    records = [{"key": r["key"], "recnum": r.get("recnum"),
                "state": pool.stored(r)["state"], "citable": pool.citable(r),
                "holes": sorted({str(s.get("hole")) for s in r.get("supports") or []
                                 if isinstance(s, dict)})} for r in pool.records]
    return {"pool": pool.exists, "pool_problems": list(pool.problems), "holes": rows,
            "refs": refs, "records": records,
            "pending_close": [r["hole"] for r in rows if r["state"] == "CLOSE-PENDING"],
            "pending_reopen": [r["hole"] for r in rows if r["state"] == "REOPENED"]}


def resolve(ledger_data: dict, pool: Pool) -> list[dict]:
    """Changes resolve --apply would make: [{item, have, want}]."""
    out = []
    for it in cite_items(ledger_data):
        want, have = _want(it, pool), _have(it)
        if want != have:
            out.append({"item": it["id"], "have": have, "want": want})
    return out


def apply_resolve(run_dir: Path, ledger_data: dict, changes: list[dict]) -> None:
    """Write the `cites` of each changed item into ledger.json (temp file, os.replace)."""
    by = {c["item"]: c["want"] for c in changes}
    for it in ledger_data["items"]:
        if isinstance(it, dict) and it.get("id") in by:
            if by[it["id"]]:
                it["cites"] = by[it["id"]]
            else:
                it.pop("cites", None)
    _write_json(run_dir / "ledger.json", ledger_data)


def _write_json(path: Path, data: dict) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".cite_", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.write("\n")
        json.loads(Path(tmp).read_text(encoding="utf-8"))  # read back before it replaces
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


# --------------------------------------------------------------------------- #
# supply seam: needs and ingest
# --------------------------------------------------------------------------- #
def needs(board: dict) -> list[dict]:
    """Holes a search step must find candidates for: open or reopened, statement attached."""
    return [{"hole": r["hole"], "statement": r["statement"], "slot": r["slot"],
             "hedged": r["hedged"], "why_open": r["why"],
             "write_into": "citations/candidates.json (then: dictate_cite.py ingest)"}
            for r in board["holes"] if r["state"] in ("OPEN", "REOPENED") and r["statement"]]


def ingest(pool_data: dict, cand: dict) -> tuple[int, int, list[str]]:
    """Merge candidate records into pool data in place: (added, updated, refused)."""
    if not isinstance(cand, dict) or not isinstance(cand.get("records"), list):
        raise Blind("candidates file has no records list")
    recs = pool_data.setdefault("records", [])
    added = updated = 0
    refused: list[str] = []
    for i, c in enumerate(cand["records"]):
        if not isinstance(c, dict):
            refused.append(f"candidate {i + 1}: not an object")
            continue
        doi = str(c.get("doi") or "").strip().lower()
        hit = next((r for r in recs if doi and str(r.get("doi") or "").strip().lower() == doi),
                   None) or next((r for r in recs if c.get("key") and r.get("key") == c["key"]),
                                 None)
        if hit is None:
            key = str(c.get("key") or "")
            if not KEY_RE.fullmatch(key):
                n = len(recs) + 1
                while f"C{n}" in {r.get("key") for r in recs}:
                    n += 1
                key = f"C{n}"
            new = dict(c, key=key)
            new.setdefault("supports", [])
            recs.append(new)
            added += 1
            continue
        changed = False
        for k, v in c.items():
            if k in ("key", "supports"):
                continue
            if v not in (None, "", []) and hit.get(k) in (None, "", []):
                hit[k] = v
                changed = True
            elif v not in (None, "", []) and hit.get(k) != v and not (
                    k == "doi" and str(v).strip().lower() == doi):
                refused.append(f"{hit['key']}: candidate field {k!r} differs from the pool "
                               "(the pool keeps its value)")
        have = {(str(s.get("hole")), str(s.get("quote"))) for s in hit.get("supports") or []
                if isinstance(s, dict)}
        for s in c.get("supports") or []:
            if isinstance(s, dict) and (str(s.get("hole")), str(s.get("quote"))) not in have:
                hit.setdefault("supports", []).append(s)
                changed = True
        updated += changed
    return added, updated, refused


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _print_board(b: dict) -> None:
    for r in b["holes"]:
        print(f"{r['state']:<13} cite {r['hole']:<10} {r['why']}")
        if r["statement"]:
            print(f"{'':<14}statement: {r['statement']}")
        if r["slices"]:
            print(f"{'':<14}in: {', '.join(r['slices'])}")
    for x in b["refs"]:
        print(f"{x['state']:<13} num  {x['nid']:<10} {x['source']}  {x['why']}")
    for p in b["pool_problems"]:
        print(f"POOL          {p}")
    n_open = sum(r["state"] != "CLOSED" for r in b["holes"])
    print(f"dictate_cite: {len(b['holes'])} cite hole(s), {n_open} not closed; "
          f"{len(b['records'])} pool record(s), "
          f"{sum(r['state'] == 'stored' for r in b['records'])} stored"
          + ("" if b["pool"] else " (no pool in this run)"))


def cmd_init(run: Path) -> int:
    _load_ledger(run)
    (run / SOURCES_REL).mkdir(parents=True, exist_ok=True)
    p = run / POOL_REL
    if p.is_file():
        load_pool_file(p)
        print(f"pool exists, kept: {p}")
        return 0
    _write_json(p, {"schema": SCHEMA, "store_roots": [], "records": []})
    print(f"pool created: {p}")
    return 0


def cmd_holes(run: Path, json_out: str | None) -> int:
    b = cite_board(run)
    _print_board(b)
    if json_out:
        Path(json_out).write_text(json.dumps(b, ensure_ascii=False, indent=1), encoding="utf-8")
    bad = any(r["state"] != "CLOSED" for r in b["holes"]) or b["pool_problems"] \
        or any(x["state"] != "REF-STORED" for x in b["refs"])
    print("RESULT: " + ("FAIL (holes or sources pending)" if bad else "PASS (every cite hole closed)"))
    return 1 if bad else 0


def cmd_needs(run: Path, out: str | None) -> int:
    b = cite_board(run)
    req = {"schema": SCHEMA, "run": run.resolve().as_posix(), "needs": needs(b),
           "candidate_format": "{\"schema\": 1, \"from\": \"<search>\", \"records\": [{\"key\", "
                               "\"recnum\", \"first_author\", \"year\", \"title\", \"journal\", "
                               "\"doi\", \"stored\", \"supports\": [{\"hole\", \"quote\", \"loc\"}]}]}"}
    text = json.dumps(req, ensure_ascii=False, indent=1)
    if out:
        Path(out).write_text(text + "\n", encoding="utf-8")
        print(f"needs: {len(req['needs'])} hole(s) -> {out}")
    else:
        print(text)
    return 1 if req["needs"] else 0


def cmd_ingest(run: Path, cand_path: str) -> int:
    _load_ledger(run)
    p = run / POOL_REL
    if not p.is_file():
        raise Blind(f"no citation pool: {p} (dictate_cite.py init {run})")
    try:
        pool_data = json.loads(p.read_text(encoding="utf-8"))
        cand = json.loads(Path(cand_path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Blind(f"pool or candidates unreadable ({type(exc).__name__}: {exc})") from exc
    added, updated, refused = ingest(pool_data, cand)
    Pool(pool_data, p.parent, p)  # the merged pool must still load
    _write_json(p, pool_data)
    for r in refused:
        print(f"REFUSED  {r}")
    print(f"ingest: {added} added, {updated} updated, {len(refused)} refused -> {p}")
    return 1 if refused else 0


def cmd_resolve(run: Path, apply: bool) -> int:
    ledger_data = _load_ledger(run)
    pool = load_run_pool(run, missing_ok=False)
    changes = resolve(ledger_data, pool)
    for c in changes:
        verb = "close" if set(c["want"]) - set(c["have"]) else "reopen"
        print(f"{verb.upper():<7} {c['item']}  cites {c['have'] or '-'} -> {c['want'] or '-'}")
    for p in pool.problems:
        print(f"POOL    {p}")
    if apply and changes:
        apply_resolve(run, ledger_data, changes)
        print(f"resolve: {len(changes)} item(s) written to {run / 'ledger.json'}")
        return 1 if pool.problems else 0
    print(f"resolve: {len(changes)} change(s) pending" if changes
          else "resolve: the ledger agrees with the pool")
    return 1 if changes or pool.problems else 0


# --------------------------------------------------------------------------- #
# self-test
# --------------------------------------------------------------------------- #
def _run_self_test() -> int:
    n_fail = 0

    def check(name: str, cond: bool) -> None:
        nonlocal n_fail
        n_fail += not cond
        print(f"  [{'PASS' if cond else 'FAIL'}] {name}")

    fx = HERE / "tests" / "fixtures" / "dictate_cascade"
    golden = json.loads((fx / "golden" / "ledger.json").read_text(encoding="utf-8"))
    fx_pool = json.loads((fx / "citations" / "pool.json").read_text(encoding="utf-8"))

    def make(root: Path, pool: dict | None = fx_pool, sources: bool = True) -> Path:
        run = root / "run"
        run.mkdir()
        (run / "ledger.json").write_text(json.dumps(golden, ensure_ascii=False), encoding="utf-8")
        if pool is not None:
            (run / "citations" / "sources").mkdir(parents=True)
            (run / POOL_REL).write_text(json.dumps(pool, ensure_ascii=False), encoding="utf-8")
            if sources:
                for f in (fx / "citations" / "sources").iterdir():
                    (run / SOURCES_REL / f.name).write_bytes(f.read_bytes())
        return run

    def cli(*argv: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(list(argv))
        return rc, buf.getvalue()

    def led(run: Path) -> dict:
        return {it["id"]: it for it in json.loads((run / "ledger.json").read_text(
            encoding="utf-8"))["items"]}

    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t), pool=None)
        b = cite_board(run)
        check("baseline: no pool -> all four Introduction cite holes OPEN",
              [(r["hole"], r["state"]) for r in b["holes"]]
              == [(i, "OPEN") for i in ("I13", "I24", "I25", "I26")] and not b["pool"])
        check("baseline: holes exits 1, needs lists four statements",
              cli("holes", str(run))[0] == 1 and len(needs(b)) == 4
              and needs(b)[1]["statement"].startswith("Cofactors such as NADH"))
        check("resolve with no pool is BLIND (exit 2)", cli("resolve", str(run))[0] == 2)
        check("init creates an empty pool and the sources folder (exit 0), twice is a no-op",
              cli("init", str(run))[0] == 0 and (run / POOL_REL).is_file()
              and (run / SOURCES_REL).is_dir() and cli("init", str(run))[0] == 0)
        check("an empty pool closes nothing: resolve exit 0, no change",
              cli("resolve", str(run)) == (0, "resolve: the ledger agrees with the pool\n"))

    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t))
        pool = load_run_pool(run)
        check("fixture pool: R1 stored and citable, R2 a candidate with no stored source",
              pool.stored(pool.by_key["R1"])["state"] == "stored"
              and pool.stored(pool.by_key["R2"])["state"] == "candidate")
        check("closers: R1 closes I25 (stored, quote found, RecNum); R2 closes nothing",
              [r["key"] for r in pool.closers("I25")] == ["R1"] and pool.closers("I24") == [])
        b = cite_board(run)
        st = {r["hole"]: r["state"] for r in b["holes"]}
        check("before resolve: I25 CLOSE-PENDING, I24 OPEN (candidate only), I13 OPEN",
              st == {"I13": "OPEN", "I24": "OPEN", "I25": "CLOSE-PENDING", "I26": "OPEN"})
        check("the open reason names the candidate's missing source",
              "R2: no stored source" in next(r["why"] for r in b["holes"] if r["hole"] == "I24"))
        rc, out = cli("resolve", str(run))
        check("resolve dry run: one CLOSE, exit 1, ledger untouched",
              rc == 1 and "CLOSE   I25" in out and "cites" not in led(run)["I25"])
        rc, out = cli("resolve", str(run), "--apply")
        check("resolve --apply writes cites [R1] on I25 only (exit 0)",
              rc == 0 and led(run)["I25"]["cites"] == ["R1"]
              and all("cites" not in it for i, it in led(run).items() if i != "I25"))
        check("then resolve says settled (exit 0) and I25 is CLOSED with the marker",
              cli("resolve", str(run))[0] == 0
              and next(r for r in cite_board(run)["holes"] if r["hole"] == "I25")["why"]
              == "{Aster, 2019 #9001}")
        eff = load_run_pool(run).effective(led(run)["I25"])
        check("effective citation: marker, key, quote and location",
              eff["marker"] == "{Aster, 2019 #9001}" and eff["keys"] == ["R1"]
              and eff["quotes"][0]["loc"] and len(eff["quotes"][0]["quote"].split()) >= 5)
        # absent source reopens the hole
        (run / SOURCES_REL / "R1_aster_2019.txt").rename(run / "R1.moved")
        p2 = load_run_pool(run)
        check("stored source removed: effective() is None at once (no resolve needed)",
              p2.effective(led(run)["I25"]) is None)
        b = cite_board(run)
        check("the hole list says REOPENED and why",
              next(r for r in b["holes"] if r["hole"] == "I25")["state"] == "REOPENED"
              and "not on disk" in next(r for r in b["holes"] if r["hole"] == "I25")["why"])
        rc, out = cli("resolve", str(run), "--apply")
        check("resolve --apply then removes cites from I25 (reopen is bookkeeping)",
              rc == 0 and "REOPEN  I25" in out and "cites" not in led(run)["I25"])
        (run / "R1.moved").rename(run / SOURCES_REL / "R1_aster_2019.txt")
        # quote edited away from the stored text
        txt = (run / SOURCES_REL / "R1_aster_2019.txt").read_text(encoding="utf-8")
        (run / SOURCES_REL / "R1_aster_2019.txt").write_text(txt.replace("reused", "kept"),
                                                             encoding="utf-8")
        check("a stored text that no longer holds the quote closes nothing",
              load_run_pool(run).closers("I25") == [])
        (run / SOURCES_REL / "R1_aster_2019.txt").write_text(txt, encoding="utf-8")

    # markers: the gate
    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t))
        pool = load_run_pool(run)

        def codes(text, ids=("I25",)):
            return [f["code"] for f in pool.marker_findings(text, list(ids))]
        check("a pool marker on a paragraph of its item -> no finding",
              codes("Coupled {Aster, 2019 #9001}.") == [])
        check("several records in one marker are read part by part",
              codes("X {Aster, 2019 #9001; Bram, 2021 #9002}.") == ["CITE-UNSTORED"])
        check("an invented RecNum -> CITE-UNPOOLED",
              codes("X {Aster, 2019 #4242}.") == ["CITE-UNPOOLED"])
        check("a numeric marker -> CITE-UNPOOLED", codes("X [12].") == ["CITE-UNPOOLED"])
        check("right RecNum, wrong author or year -> CITE-MISMATCH",
              codes("X {Aster, 2018 #9001}.") == ["CITE-MISMATCH"]
              and codes("X {Brook, 2019 #9001}.") == ["CITE-MISMATCH"])
        check("a candidate with no stored source -> CITE-UNSTORED",
              codes("X {Bram, 2021 #9002}.", ("I24",)) == ["CITE-UNSTORED"])
        check("a stored record on a paragraph it holds no quote for -> CITE-UNSUPPORTED",
              codes("X {Aster, 2019 #9001}.", ("I24",)) == ["CITE-UNSUPPORTED"])
        check("with no pool at all every marker is CITE-UNPOOLED",
              [f["code"] for f in Pool.empty().marker_findings("X {Aster, 2019 #9001}.",
                                                                ["I25"])] == ["CITE-UNPOOLED"])
        check("dependency state of a marker carries the stored sha",
              pool.marker_deps("{Aster, 2019 #9001}")[0][2:4]
              == ["stored", pool.stored(pool.by_key["R1"])["sha256"]])

    # pool problems and the quote rules
    def rec(**kw):
        base = {"key": "K1", "recnum": 1, "first_author": "Aster", "year": 2019,
                "stored": "sources/k.txt",
                "supports": [{"hole": "H1", "quote": "the cofactor is reused many times over",
                              "loc": "p. 1"}]}
        base.update(kw)
        return base

    with tempfile.TemporaryDirectory() as t:
        base = Path(t)
        (base / "sources").mkdir()
        (base / "sources" / "k.txt").write_text("Here “the  Cofactor is\nreused many times "
                                                "over”, as shown.", encoding="utf-8")

        def pool_of(*records, **top):
            return Pool({"schema": 1, "records": list(records), **top}, base)
        check("quote found across a line break, case and typographic quotes",
              pool_of(rec()).support(rec(), "H1")[0] is True)
        p = pool_of(rec(supports=[{"hole": "H1", "quote": "reused many times", "loc": "p. 1"}]))
        check("a quote of fewer than five words does not count",
              p.closers("H1") == [] and "fewer than" in p.open_reason("H1"))
        p = pool_of(rec(supports=[{"hole": "H1", "quote": "the cofactor is reused many times "
                                                          "over", "loc": ""}]))
        check("a quote with no location does not count", p.closers("H1") == [])
        p = pool_of(rec(recnum=None))
        check("a stored, quoted record with no RecNum is not citable (hole stays open)",
              p.closers("H1") == [] and "no EndNote RecNum" in p.open_reason("H1"))
        p = pool_of(rec(), rec(key="K2"))
        check("two records with one RecNum: a problem, neither is citable",
              p.problems and p.closers("H1") == [])
        p = pool_of(rec(), rec())
        check("a duplicate key is a problem", any("duplicate key" in x for x in p.problems))
        p = pool_of(rec(stored="../outside.txt"))
        check("a stored path outside the citations folder is not read",
              p.stored(p.by_key["K1"])["state"] == "outside")
        ext = Path(tempfile.mkdtemp())
        (ext / "k.txt").write_text("so the cofactor is reused many times over.", encoding="utf-8")
        p = pool_of(rec(stored=str(ext / "k.txt")), store_roots=[str(ext)])
        check("a path under an explicit store_roots entry is read (read-only)",
              p.stored(p.by_key["K1"])["state"] == "stored" and p.closers("H1"))
        try:
            Pool({"records": "x"}, base)
            check("a pool with no records list is BLIND", False)
        except Blind:
            check("a pool with no records list is BLIND", True)

    # supply seam
    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t))
        cand = {"schema": 1, "from": "synthetic search", "records": [
            {"key": "X9", "doi": "10.0000/SYNTH.0002", "title": "changed title",
             "supports": [{"hole": "I24", "quote": "supplying the cofactor afresh for every "
                                                   "batch is costly", "loc": "s1"}]},
            {"doi": "10.0000/synth.0099", "first_author": "Cove", "year": 2022,
             "supports": [{"hole": "I26", "quote": "q", "loc": "p. 1"}]}]}
        cp = Path(t) / "cand.json"
        cp.write_text(json.dumps(cand), encoding="utf-8")
        rc, out = cli("ingest", str(run), str(cp))
        pd = json.loads((run / POOL_REL).read_text(encoding="utf-8"))
        keys = [r["key"] for r in pd["records"]]
        check("ingest: matched by DOI, new support added, differing title kept and reported",
              rc == 1 and "1 added, 1 updated, 1 refused" in out
              and len(next(r for r in pd["records"] if r["key"] == "R2")["supports"]) == 2
              and next(r for r in pd["records"] if r["key"] == "R2")["title"] != "changed title")
        check("ingest: a new record gets a fresh key and stays a candidate",
              keys[-1] == "C3" and "stored" not in pd["records"][-1])
        rc, out = cli("needs", str(run))
        req = json.loads(out)
        check("needs: the open holes with their statements, I25 not among them (exit 1)",
              rc == 1 and [n["hole"] for n in req["needs"]] == ["I13", "I24", "I26"])
        bad = Path(t) / "bad.json"
        bad.write_text("{x", encoding="utf-8")
        check("ingest of an unreadable candidates file is BLIND (exit 2)",
              cli("ingest", str(run), str(bad))[0] == 2)

    # ref: numbers share the pool record
    with tempfile.TemporaryDirectory() as t:
        run = make(Path(t))
        g = json.loads(json.dumps(golden))
        g["items"].append({"id": "I90", "kind": "observation", "src": ["T09.S001"],
                           "slot": "results.review", "en": "A cascade reached 85%.",
                           "numbers": [{"nid": "N90a", "value": 85, "unit": "%",
                                        "status": "match", "source": "ref:9001#p. 3",
                                        "quote": "the product yield reached 85% after 24 h"}]})
        (run / "ledger.json").write_text(json.dumps(g), encoding="utf-8")
        b = cite_board(run)
        check("a ref: number whose quote is in the stored source of its record is REF-STORED",
              b["refs"][0]["state"] == "REF-STORED" and "#9001" in b["refs"][0]["why"])
        g["items"][-1]["numbers"][0]["source"] = "ref:9002#p. 1"
        (run / "ledger.json").write_text(json.dumps(g), encoding="utf-8")
        check("a ref: number on a candidate record is REF-UNSTORED",
              cite_board(run)["refs"][0]["state"] == "REF-UNSTORED")

    with tempfile.TemporaryDirectory() as t:
        check("a missing run is BLIND (exit 2)", cli("holes", str(Path(t) / "none"))[0] == 2)
        run = make(Path(t))
        (run / POOL_REL).write_text("{broken", encoding="utf-8")
        check("an unreadable pool is BLIND (exit 2)", cli("holes", str(run))[0] == 2)

    print(f"self-test: {'ALL PASSED' if not n_fail else f'{n_fail} FAILED'}")
    return 1 if n_fail else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    for name in ("init", "holes", "needs", "ingest", "resolve"):
        p = sub.add_parser(name)
        p.add_argument("run_dir")
        if name == "holes":
            p.add_argument("--json")
        if name == "needs":
            p.add_argument("--out")
        if name == "ingest":
            p.add_argument("candidates")
        if name == "resolve":
            p.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return _run_self_test()
    if not args.cmd:
        ap.error("a command is required: init, holes, needs, ingest or resolve")
    run = Path(args.run_dir)
    try:
        if args.cmd == "init":
            return cmd_init(run)
        if args.cmd == "holes":
            return cmd_holes(run, args.json)
        if args.cmd == "needs":
            return cmd_needs(run, args.out)
        if args.cmd == "ingest":
            return cmd_ingest(run, args.candidates)
        return cmd_resolve(run, args.apply)
    except Blind as exc:
        print(f"dictate_cite: BLIND: {exc}")
        print("RESULT: BLIND (not a pass: something is missing)")
        return 2


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
