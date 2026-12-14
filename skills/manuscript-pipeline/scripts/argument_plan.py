#!/usr/bin/env python3
"""Whole-paper argument plan: sections, claims, length and display items (read-only on the docx).

Companion to references/argument_plan.md. The paragraph and sentence checks of this skill
(cohesion_lint.py, sentence_opening_check.py) start INSIDE a section. This tool holds the level
above them: which claims the paper makes (taken from its Abstract and Conclusions), which section
owns each claim, how many words each section gets for its importance, which table, figure or
scheme carries which claim, and one style sheet for the whole text. The plan is a YAML file in
the paper folder (profile key `argument_plan`, default ARGUMENT_PLAN.yaml).

Commands
  init   --from-ledger LEDGER --out PLAN [--decisions DECISIONS.md] [--force]
         Dictate mode, no manuscript yet: a plan with `status: provisional`, claims carrying
         their ledger ids, and the pending decisions. `check --plan PLAN --ledger LEDGER` and
         `brief --plan PLAN --plan-only [SECTION]` read it without a docx
         (argument_plan_ledger.py). A provisional plan reports PLAN-UNCONFIRMED as
         "decisions pending", not as a finding.
  init   <docx> [--paper ID] [--out PLAN] [--depth 2] [--force]
         Refuses a placeholder skeleton (half or more of the Abstract and Conclusions
         paragraphs are holes): exit 2, nothing written.
         Draft a plan FROM the manuscript: section table with current words, Abstract and
         Conclusions sentences with candidate owner sections, a census of priority claims
         (first / only / no ... has been reported), every table, figure and scheme with a
         recommended owner. Every value it writes is a recommendation to be edited.
  budget [<docx>] (--plan PLAN | --paper ID) [--total N]
         Recommend words per section from importance (A=3, B=2, C=1 per owned claim, +0.5 per
         owned display item) next to the current words. Prints only; the author confirms.
  check  [<docx>] (--plan PLAN | --paper ID) [--baseline DOCX] [--section S] [--json]
         Compare the manuscript with the plan. Finding codes:
           PLAN-UNCONFIRMED  a section or claim the author has not confirmed, or without a target
           SECTION-MISSING / SECTION-UNPLANNED / JOB-MISSING
           BUDGET            section words away from the confirmed target
           LENGTH-DRIFT      section or body words moved against --baseline (the canonical)
           INVERSION         a less important sibling section is longer than a more important one
           ORDER             a section needs a later one; a term is used before its section
           CLAIM-OWNER       a claim's owner section is missing
           NOT-STATED        a planned place never states the claim (gap -> answer, promise -> pay-off)
           SCOPE             the claim is stated without its planned scope phrase
           RESTATED          the claim is stated outside its planned places (A34 at paper scale)
           PROMISE-UNPAID    a promised term never returns in the pay-off section
           CLAIM-UNTRACED    no claim carries a marker, so no claim was read
           CLAIM-NO-DISPLAY / CLAIM-BUDGET
           DISPLAY-UNPLANNED / DISPLAY-MISSING / DISPLAY-NO-CLAIM / DISPLAY-OWNER-UNCITED /
           DISPLAY-ELSEWHERE / DISPLAY-COUNT
           DISPLAY-UNANCHORED  a run of Results paragraphs that cite no table, figure or scheme
           GA-NO-CLAIM / GA-NOT-IN-ABSTRACT  the graphical abstract against the Abstract
           CONCLUSION-CITES  a citation inside the Conclusions (A37)
           ONE-NAME / PERSON style-sheet exceptions, listed with context (A19)
         The per-section style table is a reading prompt and never changes the exit code (A62).
  anchoring <docx> | --paper ID  [--run N] [--json]
         No plan needed. Per Results-type section: paragraphs, how many cite a display item, every
         run of N (default 3) or more that cites none. exit 1 when such a run exists.
  brief  [<docx>] (--plan PLAN | --paper ID) [SECTION]
         What to hold in view while writing SECTION: its job, words left, claims with scope and
         terms, display items, what earlier sections hand over, linked Abstract and Conclusions
         sentences, the style sheet. Without SECTION: the claim ledger of the whole paper.

Word counts are this tool's own axis: accept-view prose, whitespace tokens, superscript
citations and unformatted EndNote markers dropped, captions, table cells, headings and the
reference list excluded. Compare them only with each other. A journal limit is counted in Word.

exit 0 = no finding, 1 = findings, 2 = BLIND (plan or manuscript unreadable, 0 sections parsed,
no planned section found in the manuscript).
"""
from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import cohesion_lint as cl  # noqa: E402
import argument_plan_ledger as apl  # noqa: E402
import sentence_opening_check as soc  # noqa: E402

ADMIN = {
    "highlights", "keywords", "acknowledgements", "acknowledgments", "funding", "data availability",
    "author contributions", "credit authorship contribution statement",
    "declaration of competing interest", "supplementary material", "supplementary data", "appendix",
    "graphical abstract", "abbreviations",
}
ENDNOTE_MARKER_RE = re.compile(r"\{[^{}]*#\d+[^{}]*\}")
CAPTION_RE = re.compile(r"^(?P<kind>Fig(?:ure)?\.?|Table|Scheme|Chart)\s*(?P<num>S?\d+)(?P<panel>[a-z])?"
                        r"(?P<rest>.*)$", re.S)
CAPTION_TAIL_RE = re.compile(r"^(?:\(?[a-h]\)[\s.:]|[a-z*†‡§]\s|(?:Values|Data|Error bars|Abbreviations"
                             r"|Symbols|Notes?|Sources?|Adapted|Reproduced|Reprinted)\b)")
CITE_RE = re.compile(r"\b(Fig(?:ure)?s?\.?|Tables?|Schemes?|Charts?)\s*"
                     r"(S?\d+[a-z]?(?:\s*(?:,\s*and|,|and|&|–|-|to)\s*S?\d+[a-z]?)*)", re.I)
PRIORITY_RE = re.compile(r"\b(?:first|for the first time|novel|unprecedented|the only|to (?:our|the best of our)"
                         r" knowledge|no\b[^.;]{0,60}\b(?:has|have)(?: yet| so far)? (?:been )?\w+(?:ed|wn)"
                         r"|(?:has|have) not (?:yet )?been|remains? (?:unexplored|unknown|unreported|untested))\b",
                         re.I)
CITATION_RES = [
    ENDNOTE_MARKER_RE,
    re.compile(r"\[\d+(?:\s*[,–-]\s*\d+)*\]"),
    re.compile(r"\([A-Z][A-Za-z'-]+(?: et al\.?| and [A-Z][A-Za-z'-]+| & [A-Z][A-Za-z'-]+)?,? \d{4}[a-z]?"
               r"(?:; [^()]{0,80})?\)"),
]
FIRST_PERSON_RE = re.compile(r"\b(?:[Ww]e|[Oo]ur|us)\b")
FRAME_RE = re.compile(r"introduction|background|conclu|outlook|summary|perspective", re.I)
RESULTS_RE = re.compile(r"\bresults?\b", re.I)
ANCHOR_MIN_WORDS = 25      # shorter lines are legends, list items or equations, not paragraphs
ANCHOR_RUN = 3             # chosen so that ordinary papers never trigger it
IMP = {"A": 3.0, "B": 2.0, "C": 1.0}
DISPLAY_WEIGHT = 0.5
FIX = {
    "PLAN-UNCONFIRMED": "show the author the recommendation (budget table, claims) as one numbered list",
    "SECTION-MISSING": "correct the id in the plan, or the section has not been written",
    "SECTION-MOVED": "the manuscript was renumbered: update the ids in the plan",
    "SECTION-UNPLANNED": "add the section to the plan with its job, or merge it into its neighbour",
    "JOB-MISSING": "write the section's job in one phrase; a section with no job is a cut candidate",
    "BUDGET": "options: trim to the target / move material to the owner section / raise the target (author)",
    "LENGTH-DRIFT": "name what was added since the canonical; keep it only if the plan's target moves with it",
    "INVERSION": "options: shorten the minor section / deepen the major one / change the importance (author)",
    "ORDER": "options: move the definition up / reorder the sections (author) / fix the plan",
    "CLAIM-OWNER": "give the claim an owner section that exists",
    "NOT-STATED": "state the claim there in one sentence, or remove that place from stated_in",
    "SCOPE": "use the planned scope phrase in every statement, or change the scope everywhere at once",
    "RESTATED": "delete or demote the copy (A34, A61), or add the section to stated_in",
    "PROMISE-UNPAID": "pay the term off in the owner section, or rewrite the promise without it",
    "CLAIM-UNTRACED": "write a marker (regex) for at least the A claims",
    "CLAIM-NO-DISPLAY": "name the table, figure or scheme that carries it, or set display: none",
    "CLAIM-BUDGET": "lower the claim allotments or raise the section target",
    "DISPLAY-UNPLANNED": "add the item to the plan: what it shows, owner section, claims",
    "DISPLAY-MISSING": "the planned item has no caption in the manuscript yet",
    "DISPLAY-NO-CLAIM": "link it to a claim, set role: overview/method, or cut it (author)",
    "DISPLAY-OWNER-UNCITED": "cite it from the sentence it supports in the owner section",
    "DISPLAY-ELSEWHERE": "cite the item where the claim is argued, or move the claim's owner",
    "DISPLAY-COUNT": "the journal's display-item limit is exceeded (author decision)",
    "DISPLAY-UNANCHORED": "options: cite the item each paragraph describes / what they describe has no item "
                          "yet: add one (author) / set display_anchored: false on a section that is text by design",
    "GA-NO-CLAIM": "list under graphical_abstract.claims the claim(s) the picture carries",
    "GA-NOT-IN-ABSTRACT": "the graphical abstract may show only what the Abstract states: state the claim "
                          "there, give it a marker, or take it out of the picture (author)",
    "CONCLUSION-CITES": "Conclusions restate what the body established; move the sourced point to the body",
    "ONE-NAME": "replace by the planned name (A19); a quoted title or a definition may stay",
    "PERSON": "recast without the first person, or change the style sheet (author)",
}


# ------------------------------------------------------------------ reading ----

def nwords(text: str) -> int:
    return len(ENDNOTE_MARKER_RE.sub("", text).split())


def norm_display(label: str) -> str | None:
    m = re.match(r"\s*(Fig(?:ure)?s?\.?|Tables?|Schemes?|Charts?)\s*(S?\d+)", str(label), re.I)
    if not m:
        return None
    k = m.group(1).lower()
    kind = "Fig." if k.startswith("fig") else "Table" if k.startswith("table") else \
        "Scheme" if k.startswith("scheme") else "Chart"
    return "%s %s" % (kind, m.group(2).upper() if m.group(2)[0] in "sS" else m.group(2))


def caption_id(text: str) -> str | None:
    """Display id when the paragraph is a caption; None for a body sentence that merely opens
    with a label (`Table 5 ranks ...`)."""
    m = CAPTION_RE.match(text)
    if not m:
        return None
    rest = m.group("rest")
    r = rest.lstrip()
    if not r or rest[0] in ".:|" or r[0] in "–—-|(" or r[0].isupper():
        return norm_display(m.group("kind") + " " + m.group("num"))
    return None


def cited_displays(text: str) -> list[str]:
    out = []
    for m in CITE_RE.finditer(text):
        label, tail = m.group(1), m.group(2)
        toks = re.findall(r"(S?)(\d+)[a-z]?|(–|-|to)", tail)
        prev, rng = None, False
        for s, n, sep in toks:
            if sep:
                rng = True
                continue
            if not n:
                continue
            cur = int(n)
            if rng and prev is not None and prev[0] == s and cur - prev[1] in range(1, 30):
                for k in range(prev[1] + 1, cur):
                    out.append(norm_display("%s %s%d" % (label, s, k)))
            out.append(norm_display("%s %s%d" % (label, s, cur)))
            prev, rng = (s, cur), False
    return [d for d in out if d]


def read_items(path: Path) -> list[dict]:
    if path.suffix.lower() == ".docx":
        import docx_text
        return docx_text.body_items(str(path), drop_superscript=True)
    raw = path.read_text(encoding="utf-8", errors="replace")
    items = []
    for para in re.split(r"\n\s*\n", raw):
        lines = [ln for ln in para.strip().splitlines() if ln.strip()]
        if not lines:
            continue
        hm = re.match(r"^(#{1,6})\s+(.*)$", lines[0]) if len(lines) == 1 else None
        if hm:
            items.append({"text": hm.group(2).strip(), "in_table": False, "heading_depth": len(hm.group(1))})
        elif all(ln.lstrip().startswith("|") for ln in lines):
            items.append({"text": " ".join(lines), "in_table": True, "heading_depth": 0})
        else:
            items.append({"text": " ".join(ln.strip() for ln in lines), "in_table": False,
                          "heading_depth": 0})
    return items


class Doc:
    """Sections of one manuscript with prose, captions and table words kept apart."""

    def __init__(self, path: Path):
        self.path = path
        self.secs: list[dict] = []
        self.captions: dict[str, dict] = {}
        self._parse(read_items(path))

    def _new(self, title, num, depth, kind):
        parent = None
        for s in reversed(self.secs):
            if s["depth"] < depth:
                parent = s["i"]
                break
        if parent is not None and kind == "body":
            kind = self.secs[parent]["kind"]
        sec = {"i": len(self.secs), "num": num, "title": title, "depth": depth, "parent": parent,
               "kind": kind, "paras": [], "cap_words": 0, "table_words": 0, "captions": []}
        self.secs.append(sec)
        return sec

    def _parse(self, items):
        cur = self._new("(front matter)", "", 1, "front")
        in_caption = False
        for it in items:
            text = re.sub(r"\s+", " ", it["text"]).strip()
            if not text:
                continue
            if it["in_table"]:
                cur["table_words"] += nwords(text)
                continue
            if re.fullmatch(r"(?:References|REFERENCES|Bibliography|Literature Cited)\s*", text):
                break
            hd = it.get("heading_depth", 0)
            lvl = cl.heading_level(text, bool(hd))
            if lvl or hd:
                m = cl.NUMBERED_HEADING_RE.match(text)
                if m:
                    num = m.group(1)
                    title = text[len(num):].lstrip(". ").strip()
                    depth = num.count(".") + 1
                else:
                    num, title = "", text.rstrip(".:")
                    depth = hd or (1 if title.lower() in cl.KNOWN_HEADINGS else 2)
                low = title.lower()
                kind = "abstract" if low == "abstract" else "admin" if low in ADMIN else "body"
                cur = self._new(title, num, depth, kind)
                in_caption = False
                continue
            cid = caption_id(text)
            if cid:
                cur["captions"].append(cid)
                cur["cap_words"] += nwords(text)
                self.captions.setdefault(cid, {"sec": cur["i"], "text": text})
                in_caption = True
                continue
            if in_caption and CAPTION_TAIL_RE.match(text):
                cur["cap_words"] += nwords(text)
                continue
            in_caption = False
            cur["paras"].append(text)

    # -- lookups
    def label(self, i: int) -> str:
        s = self.secs[i]
        return ("%s %s" % (s["num"], s["title"])).strip()

    def find(self, ref) -> int | None:
        r = str(ref).strip().rstrip(".")
        if re.fullmatch(r"\d+(?:\.\d+)*", r):
            hits = [s["i"] for s in self.secs if s["num"] == r]
            return hits[0] if hits else None
        low = r.lower()
        exact = [s["i"] for s in self.secs if s["title"].lower() == low or self.label(s["i"]).lower() == low]
        if exact:
            return exact[0]
        stem = low.rstrip("s")          # `Conclusions` in the plan, `Conclusion` in the manuscript
        part = [s["i"] for s in self.secs if stem in s["title"].lower() and s["kind"] != "front"]
        return part[0] if len(part) == 1 else None

    def subtree(self, i: int) -> list[int]:
        out = [i]
        for s in self.secs[i + 1:]:
            if s["depth"] <= self.secs[i]["depth"]:
                break
            out.append(s["i"])
        return out

    def chain(self, i: int) -> list[int]:
        out = []
        while i is not None:
            out.append(i)
            i = self.secs[i]["parent"]
        return out

    def own_words(self, i: int) -> int:
        return sum(nwords(p) for p in self.secs[i]["paras"])

    def words(self, i: int) -> int:
        return sum(self.own_words(j) for j in self.subtree(i))

    def body_words(self) -> int:
        return sum(self.own_words(s["i"]) for s in self.secs if s["kind"] == "body")

    def text(self, i: int) -> str:
        return " ".join(p for j in self.subtree(i) for p in self.secs[j]["paras"])

    def sentences(self, kinds=("abstract", "body")) -> list[tuple[int, str]]:
        return [(s["i"], sent) for s in self.secs if s["kind"] in kinds
                for p in s["paras"] for sent in cl.split_sentences(p)]

    def cites(self, i: int) -> dict[str, int]:
        out: dict[str, int] = {}
        for j in self.subtree(i):
            for p in self.secs[j]["paras"]:
                for d in cited_displays(p):
                    out[d] = out.get(d, 0) + 1
        return out

    def tops(self, kind="body") -> list[int]:
        return [s["i"] for s in self.secs if s["parent"] is None and s["kind"] == kind]


# --------------------------------------------------------------------- plan ----

def rx(pattern) -> re.Pattern:
    try:
        return re.compile(str(pattern), re.I)
    except re.error:
        return re.compile(re.escape(str(pattern)), re.I)


def load_plan(path: Path) -> dict:
    import yaml
    plan = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(plan, dict):
        raise ValueError("the plan is not a mapping")
    for key in ("sections", "claims", "display"):
        val = plan.get(key) or []
        if not isinstance(val, list) or any(not isinstance(x, dict) for x in val):
            raise ValueError("`%s` must be a list of mappings" % key)
        plan[key] = val
    plan["style"] = plan.get("style") or {}
    ga = plan.get("graphical_abstract")
    if ga is not None and not isinstance(ga, dict):
        raise ValueError("`graphical_abstract` must be a mapping (shows, claims)")
    if ga is not None and not isinstance(ga.get("claims") or [], list):
        raise ValueError("graphical_abstract: `claims` must be a list of claim ids")
    plan["limits"] = plan.get("limits") or {}

    def regex(owner, field, value):
        try:
            re.compile(str(value))
        except re.error as e:
            raise ValueError("%s: `%s` is not a valid regular expression (%s); escape ( ) [ ] . + ?"
                             % (owner, field, e))

    for ps in plan["sections"]:
        name = "section %s" % ps.get("id")
        if "id" not in ps:
            raise ValueError("a section has no id")
        for key in ("words", "tol"):
            if ps.get(key) is not None and not isinstance(ps[key], (int, float)):
                raise ValueError("%s: `%s` must be a number" % (name, key))
        if ps.get("importance") is not None and str(ps["importance"]).strip().upper() not in IMP:
            raise ValueError("%s: importance must be A, B or C" % name)
        for term in ps.get("introduces") or []:
            regex(name, "introduces", term)
    for c in plan["claims"]:
        name = "claim %s" % c.get("id")
        if c.get("importance") is not None and str(c["importance"]).strip().upper() not in IMP:
            raise ValueError("%s: importance must be A, B or C" % name)
        if c.get("words") is not None and not isinstance(c["words"], (int, float)):
            raise ValueError("%s: `words` must be a number" % name)
        for field in ("marker", "scope"):
            if c.get(field):
                regex(name, field, c[field])
        for term in c.get("terms") or []:
            regex(name, "terms", term)
    for d in plan["display"]:
        d["id"] = norm_display(d.get("id", "")) or str(d.get("id", ""))
    for c in plan["claims"]:
        disp = c.get("display")
        c["_no_display"] = isinstance(disp, str) and disp.strip().lower() in ("none", "text-only", "text only")
        c["display"] = [] if isinstance(disp, str) or disp is None else \
            [norm_display(x) or str(x) for x in disp]
        c["stated_in"] = [str(x) for x in (c.get("stated_in") or [])]
        c["terms"] = [str(x) for x in (c.get("terms") or [])]
    return plan


def confirmed(plan: dict, item: dict) -> bool:
    return bool(item.get("confirmed") or plan.get("confirmed"))


def imp_of(item: dict, default="C") -> str:
    v = str(item.get("importance") or default).strip().upper()[:1]
    return v if v in IMP else default


class View:
    """A plan resolved against one manuscript."""

    def __init__(self, plan: dict, doc: Doc):
        self.plan, self.doc = plan, doc
        self.sec_of: dict[int, dict] = {}          # doc section index -> plan section
        self.missing: list[dict] = []
        self.moved: list[tuple[dict, int]] = []
        self.by_id: dict[str, int] = {}
        for ps in plan["sections"]:
            ps.pop("_i", None)
            by_num = doc.find(ps.get("id", ""))
            i = by_num
            if ps.get("title"):
                by_title = doc.find(ps["title"])
                if by_title is not None and (by_num is None or
                                             doc.secs[by_num]["title"].lower() != str(ps["title"]).lower()):
                    i = by_title
                    if by_title != by_num:
                        self.moved.append((ps, by_title))
            if i is None or i in self.sec_of:
                self.missing.append(ps)
            else:
                ps["_i"] = i
                self.sec_of[i] = ps
                self.by_id[str(ps.get("id")).strip().rstrip(".").lower()] = i
        self.claim_owner: dict[str, int | None] = {}
        for c in plan["claims"]:
            self.claim_owner[str(c.get("id"))] = self.resolve(c.get("owner"))
        self.disp_owner: dict[str, int | None] = {}
        for d in plan["display"]:
            self.disp_owner[d["id"]] = self.resolve(d.get("owner"))

    def resolve(self, ref) -> int | None:
        """A section named in the plan: the plan's own id first (it follows a renumbering through
        the section's title), then the manuscript's numbers and titles."""
        if ref is None or str(ref).strip() == "":
            return None
        key = str(ref).strip().rstrip(".").lower()
        return self.by_id[key] if key in self.by_id else self.doc.find(ref)

    def planned_parent(self, i: int) -> int | None:
        for j in self.doc.chain(i)[1:]:
            if j in self.sec_of:
                return j
        return None

    def claims_in(self, i: int) -> list[dict]:
        sub = set(self.doc.subtree(i))
        return [c for c in self.plan["claims"] if self.claim_owner.get(str(c.get("id"))) in sub]

    def displays_in(self, i: int) -> list[dict]:
        sub = set(self.doc.subtree(i))
        return [d for d in self.plan["display"] if self.disp_owner.get(d["id"]) in sub]

    def claim_displays(self, c: dict) -> list[str]:
        cid = str(c.get("id"))
        out = list(c["display"])
        for d in self.plan["display"]:
            if cid in [str(x) for x in (d.get("claims") or [])] and d["id"] not in out:
                out.append(d["id"])
        return out

    def weight(self, i: int) -> tuple[float, str]:
        cs, ds = self.claims_in(i), self.displays_in(i)
        w = sum(IMP[imp_of(c, "B")] for c in cs) + DISPLAY_WEIGHT * len(ds)
        floor = IMP[imp_of(self.sec_of.get(i, {}), "C")]
        counts = {k: sum(1 for c in cs if imp_of(c, "B") == k) for k in "ABC"}
        why = " ".join("%s x%d" % (k, n) for k, n in counts.items() if n) or "no claim"
        if ds:
            why += " + %d item%s" % (len(ds), "" if len(ds) == 1 else "s")
        if floor > w:
            return floor, why + " (floor: section importance %s)" % imp_of(self.sec_of.get(i, {}), "C")
        return w, why

    def allowed(self, c: dict) -> set[int]:
        out: set[int] = set()
        for ref in [c.get("owner")] + c["stated_in"]:
            i = self.resolve(ref)
            if i is not None:
                out.update(self.doc.subtree(i))
        return out

    def claim_hits(self, c: dict) -> list[tuple[int, str]]:
        if not c.get("marker"):
            return []
        pat = rx(c["marker"])
        return [(i, s) for i, s in self.doc.sentences() if pat.search(s)]


def anchoring(doc: Doc, view: View | None = None, run_len: int = ANCHOR_RUN) -> dict:
    """Which Results paragraphs describe a display item. A section is read when its top-level title
    says Results, or when the plan sets `display_anchored` on it or on an ancestor (nearest wins).
    A run ends at a paragraph that cites an item, at a section that is not read and at a top-level
    heading."""
    def read(i: int) -> bool:
        chain = doc.chain(i)
        for j in chain:
            ps = view.sec_of.get(j) if view is not None else None
            if ps is not None and ps.get("display_anchored") is not None:
                return bool(ps["display_anchored"])
        return bool(RESULTS_RE.search(doc.secs[chain[-1]]["title"]))

    rows: dict[int, dict] = {}
    runs: list[dict] = []
    cur: list[tuple[int, str]] = []

    def close():
        if len(cur) >= run_len:
            runs.append({"secs": sorted({i for i, _ in cur}), "n": len(cur), "first": cur[0][1][:110],
                         "label": doc.label(cur[0][0])})
        else:
            for i, p in cur:
                rows[doc.chain(i)[-1]]["single"].append({"label": doc.label(i), "first": p[:90]})
        cur.clear()

    prev_top = None
    for s in doc.secs:
        top = doc.chain(s["i"])[-1]
        if top != prev_top:
            close()
            prev_top = top
        if s["kind"] != "body" or not read(s["i"]):
            close()
            continue
        row = rows.setdefault(top, {"i": top, "label": doc.label(top), "paras": 0, "citing": 0, "single": []})
        for p in s["paras"]:
            if nwords(p) < ANCHOR_MIN_WORDS:
                continue
            row["paras"] += 1
            if cited_displays(p):
                row["citing"] += 1
                close()
            else:
                cur.append((s["i"], p))
    close()
    return {"rows": [rows[k] for k in sorted(rows)], "runs": runs, "run_len": run_len}


def print_anchoring(anc: dict) -> None:
    print("\ndisplay anchoring (Results-type sections; paragraphs of %d words or more):" % ANCHOR_MIN_WORDS)
    if not anc["rows"]:
        print("  no section was read: no top-level title says Results and the plan sets "
              "display_anchored on none")
    for r in anc["rows"]:
        print("  %-44s %3d paragraphs, %3d cite a table, figure or scheme" % (r["label"][:44], r["paras"],
                                                                             r["citing"]))
        for one in r["single"]:
            print("    READ %s: \"%s\"" % (one["label"][:30], one["first"]))


def recommend(view: View, total: int | None = None) -> list[dict]:
    """Words per planned section from importance; a confirmed target is kept as it is."""
    doc, plan = view.doc, view.plan
    rows: dict[int, dict] = {}

    def split(group: list[int], budget: float):
        fixed = [i for i in group if confirmed(plan, view.sec_of[i]) and view.sec_of[i].get("words")]
        free = [i for i in group if i not in fixed]
        left = budget - sum(float(view.sec_of[i]["words"]) for i in fixed)
        wsum = sum(view.weight(i)[0] for i in free) or 1.0
        for i in group:
            w, why = view.weight(i)
            if i in fixed:
                rec, why = float(view.sec_of[i]["words"]), "confirmed target kept"
            else:
                rec = max(left, 0.0) * w / wsum
            rows[i] = {"i": i, "label": doc.label(i), "importance": imp_of(view.sec_of[i], "C"),
                       "weight": w, "why": why, "now": doc.words(i), "recommended": int(round(rec, -1)),
                       "fixed": i in fixed, "depth": doc.secs[i]["depth"]}
            kids = [j for j in view.sec_of if view.planned_parent(j) == i]
            if kids:
                unplanned = doc.words(i) - doc.own_words(i) - sum(doc.words(k) for k in kids)
                split(sorted(kids), max(rec - doc.own_words(i) - max(unplanned, 0), 0.0))

    roots = sorted(i for i in view.sec_of if view.planned_parent(i) is None
                   and doc.secs[i]["kind"] == "body")
    if roots:
        t = float(total or plan["limits"].get("total") or sum(doc.words(i) for i in roots))
        split(roots, t)
    return [rows[i] for i in sorted(rows)]


# ------------------------------------------------------------------- checks ----

def fisher_two_sided(a: int, b: int, c: int, d: int) -> float:
    """Exact two-sided p for the 2x2 table [[a, b], [c, d]]."""
    r1, r2, c1, n = a + b, c + d, a + c, a + b + c + d
    if min(r1, r2) == 0 or c1 in (0, n):
        return 1.0
    denom = math.comb(n, c1)

    def p(x):
        return math.comb(r1, x) * math.comb(r2, c1 - x) / denom

    p_obs = p(a)
    lo, hi = max(0, c1 - r2), min(r1, c1)
    return min(1.0, sum(p(x) for x in range(lo, hi + 1) if p(x) <= p_obs * (1 + 1e-9)))


STYLE_METRICS = ("the_open", "conn_open", "first_person", "hedged")


def style_table(doc: Doc, min_sentences: int = 20) -> dict:
    """Per top-level section counts, and which section differs from the rest of the document."""
    rows = []
    for i in doc.tops("abstract") + doc.tops("body"):
        if cl.METHODS_RE.search(doc.secs[i]["title"]):
            continue   # a Methods section has its own form (A38) and would differ from any pool
        sents = [s for j in doc.subtree(i) for p in doc.secs[j]["paras"] for s in cl.split_sentences(p)]
        if not sents:
            continue
        forms = [soc.opening(s)[0] for s in sents]
        rows.append({
            "i": i, "label": doc.label(i), "sentences": len(sents),
            "median_words": int(statistics.median(len(s.split()) for s in sents)),
            "the_open": forms.count("DEF"), "conn_open": forms.count("CONN"),
            "first_person": sum(1 for s in sents if FIRST_PERSON_RE.search(s)),
            "hedged": sum(1 for s in sents if cl.HEDGE_RE.search(s)),
        })
    tested = [r for r in rows if r["sentences"] >= min_sentences]
    ntests = max(1, len(tested) * len(STYLE_METRICS))
    prompts = []
    for m in STYLE_METRICS:
        pool = list(rows)          # a flagged section leaves the pool, so one outlier is named once
        while True:
            best = None
            for r in [x for x in tested if x in pool]:
                rest_n = sum(x["sentences"] for x in pool if x is not r)
                rest_k = sum(x[m] for x in pool if x is not r)
                if rest_n < min_sentences:
                    continue
                p = fisher_two_sided(r[m], r["sentences"] - r[m], rest_k, rest_n - rest_k)
                if best is None or p < best[0]:
                    best = (p, r, rest_k, rest_n)
            if best is None or best[0] * ntests >= 0.05:
                break
            p, r, rest_k, rest_n = best
            prompts.append({"label": r["label"], "metric": m, "here": "%d/%d" % (r[m], r["sentences"]),
                            "rest": "%d/%d" % (rest_k, rest_n), "p_corrected": round(p * ntests, 4)})
            pool.remove(r)
    return {"rows": rows, "prompts": prompts, "tests": ntests, "min_sentences": min_sentences}


def run_check(plan: dict, doc: Doc, base: Doc | None, opts: dict) -> dict:
    view = View(plan, doc)
    F: list[dict] = []

    def add(code, where, msg, secs=()):
        F.append({"code": code, "where": where, "msg": msg, "secs": sorted(set(secs))})

    if not view.sec_of:
        return {"blind": "no planned section was found in the manuscript"}

    # -- plan state
    todo = [str(ps.get("id")) for ps in plan["sections"] if not confirmed(plan, ps)
            or (not ps.get("words") and "_i" in ps and doc.secs[ps["_i"]]["kind"] == "body")]
    todo_c = [str(c.get("id")) for c in plan["claims"] if not confirmed(plan, c)]
    if todo or todo_c:
        add("PLAN-UNCONFIRMED", "plan",
            "not confirmed by the author or without a target: sections [%s]; claims [%s]"
            % (", ".join(todo) or "-", ", ".join(todo_c) or "-"),
            [ps["_i"] for ps in plan["sections"] if "_i" in ps and str(ps.get("id")) in todo])
    for ps in view.missing:
        add("SECTION-MISSING", str(ps.get("id")), "planned section not found in the manuscript")
    for ps, i in view.moved:
        add("SECTION-MOVED", str(ps.get("id")), "`%s` is now %s in the manuscript"
            % (ps.get("title"), doc.label(i)), [i])
    for i in doc.tops("body"):
        if i not in view.sec_of:
            add("SECTION-UNPLANNED", doc.label(i), "%d words of body text in a section the plan does not list"
                % doc.words(i), [i])
    jobless = [i for i, ps in sorted(view.sec_of.items()) if not str(ps.get("job") or "").strip()]
    if jobless:
        add("JOB-MISSING", "plan", "no job written for: %s" % ", ".join(doc.label(i) for i in jobless), jobless)

    # -- length
    tol = float(opts.get("tol_pct", 15))
    for i, ps in view.sec_of.items():
        if not ps.get("words") or not confirmed(plan, ps):
            continue
        target, now = float(ps["words"]), doc.words(i)
        t = float(ps.get("tol", tol))
        if abs(now - target) > max(target * t / 100.0, float(opts.get("tol_words", 50))):
            add("BUDGET", doc.label(i), "%d words against a target of %d (%+d, %+.0f%%; tolerance %.0f%%)"
                % (now, target, now - target, 100.0 * (now - target) / target, t), [i])
    lim = plan["limits"].get("abstract") or opts.get("abstract_limit")
    for i in doc.tops("abstract"):
        if isinstance(lim, (int, float)) and doc.words(i) > lim:
            add("BUDGET", "Abstract", "%d words against a limit of %d (recount in Word before acting)"
                % (doc.words(i), lim), [i])
    if base is not None:
        gp, gw = float(opts.get("growth_pct", 10)), float(opts.get("growth_words", 100))
        pairs = [("body", base.body_words(), doc.body_words(), [])]
        for i in sorted(set(view.sec_of) | set(doc.tops("body"))):
            j = base.find(doc.secs[i]["num"]) if doc.secs[i]["num"] else None
            if j is None or base.secs[j]["title"].lower() != doc.secs[i]["title"].lower():
                j = base.find(doc.secs[i]["title"])
            if j is None:
                add("LENGTH-DRIFT", doc.label(i), "section is not in the baseline (%d words here)"
                    % doc.words(i), [i])
                continue
            pairs.append((doc.label(i), base.words(j), doc.words(i), [i]))
        for label, b, n, secs in pairs:
            if b and abs(n - b) >= gw and abs(n - b) * 100.0 / b >= gp:
                add("LENGTH-DRIFT", label, "%d -> %d words against the baseline (%+d, %+.0f%%)"
                    % (b, n, n - b, 100.0 * (n - b) / b), secs)
    planned = sorted(view.sec_of)
    for a in planned:
        for b in planned:
            pa, pb = view.sec_of[a], view.sec_of[b]
            if a == b or doc.secs[a]["parent"] != doc.secs[b]["parent"] or doc.secs[a]["kind"] != "body":
                continue
            if not (pa.get("importance") and pb.get("importance")
                    and confirmed(plan, pa) and confirmed(plan, pb)):
                continue   # a drafted importance is a recommendation; `budget` flags it for review
            if FRAME_RE.search(doc.secs[a]["title"]) or FRAME_RE.search(doc.secs[b]["title"]):
                continue   # an Introduction or a Conclusions section is not sized by its claims
            if IMP[imp_of(pa)] > IMP[imp_of(pb)] and doc.words(b) > 1.25 * doc.words(a):
                if pa.get("words") and pb.get("words") and float(pb["words"]) > float(pa["words"]):
                    continue   # the author confirmed targets that carry this order
                add("INVERSION", doc.label(b), "importance %s at %d words, longer than %s (importance %s) at %d"
                    % (imp_of(pb), doc.words(b), doc.label(a), imp_of(pa), doc.words(a)), [a, b])

    # -- order
    body_sents = doc.sentences(kinds=("body",))
    for i, ps in view.sec_of.items():
        for ref in ps.get("needs") or []:
            j = view.resolve(ref)
            if j is None:
                add("ORDER", doc.label(i), "needs `%s`, which is not in the manuscript" % ref, [i])
            elif j > i:
                add("ORDER", doc.label(i), "needs %s, which comes later" % doc.label(j), [i, j])
        sub = set(doc.subtree(i))
        for term in ps.get("introduces") or []:
            pat = rx(term)
            first = next(((k, s) for k, s in body_sents if pat.search(s)), None)
            if first is None:
                add("ORDER", doc.label(i), "planned to introduce `%s`, which the body never uses" % term, [i])
            elif first[0] not in sub and first[0] < i:
                add("ORDER", doc.label(first[0]), "`%s` is used here before %s introduces it: \"%s\""
                    % (term, doc.label(i), first[1][:110]), [i, first[0]])

    # -- claims
    display_ids = {d["id"] for d in plan["display"]}
    traced = 0
    for c in plan["claims"]:
        cid = str(c.get("id"))
        owner = view.claim_owner.get(cid)
        if owner is None:
            add("CLAIM-OWNER", cid, "owner `%s` is not a section of the manuscript" % c.get("owner"))
            continue
        allowed = view.allowed(c)
        if c.get("marker"):
            traced += 1
            hits = view.claim_hits(c)
            for ref in [c.get("owner")] + c["stated_in"]:
                j = view.resolve(ref)
                if j is None:
                    add("NOT-STATED", cid, "planned place `%s` is not a section of the manuscript" % ref, [owner])
                elif not any(k in set(doc.subtree(j)) for k, _ in hits):
                    add("NOT-STATED", cid, "%s never states this claim (marker `%s`: 0 sentences)"
                        % (doc.label(j), c["marker"]), [j, owner])
            scope = rx(c["scope"]) if c.get("scope") else None
            for k, s in hits:
                if k not in allowed:
                    add("RESTATED", cid, "stated in %s, outside its planned places: \"%s\""
                        % (doc.label(k), s[:130]), [k, owner])
                elif scope and not scope.search(s):
                    add("SCOPE", cid, "%s states it without `%s`: \"%s\""
                        % (doc.label(k), c["scope"], s[:130]), [k, owner])
        places = [view.resolve(r) for r in (c.get("terms_in") or [c.get("owner")])]
        for j in [p for p in places if p is not None]:
            text = doc.text(j)
            for term in c["terms"]:
                if not rx(term).search(text):
                    add("PROMISE-UNPAID", cid, "`%s` never appears in %s" % (term, doc.label(j)), [j, owner])
        disp = view.claim_displays(c)
        if imp_of(c, "B") == "A" and not disp and not c["_no_display"]:
            add("CLAIM-NO-DISPLAY", cid, "an A claim with no table, figure or scheme "
                "(write `display: none` when the text alone carries it)", [owner])
        owner_cites = doc.cites(owner)
        for d in disp:
            if d not in display_ids:
                add("DISPLAY-UNPLANNED", d, "claim %s names it, the plan's display list does not" % cid, [owner])
            if d in doc.captions and d not in owner_cites:
                add("DISPLAY-ELSEWHERE", cid, "%s carries this claim but %s never cites it"
                    % (d, doc.label(owner)), [owner])
    if plan["claims"] and not traced:
        add("CLAIM-UNTRACED", "plan", "no claim carries a marker: 0 of %d claims were read in the text"
            % len(plan["claims"]))
    for i, ps in view.sec_of.items():
        if ps.get("words"):
            alloc = sum(float(c.get("words") or 0) for c in view.claims_in(i))
            if alloc > float(ps["words"]):
                add("CLAIM-BUDGET", doc.label(i), "its claims are allotted %d words, the section %d"
                    % (alloc, ps["words"]), [i])

    # -- display items
    for d in plan["display"]:
        did = d["id"]
        owner = view.disp_owner.get(did)
        role = str(d.get("role") or "evidence").lower()
        linked = [str(x) for x in (d.get("claims") or [])] + \
            [str(c.get("id")) for c in plan["claims"] if did in c["display"]]
        if did not in doc.captions:
            add("DISPLAY-MISSING", did, "planned, but the manuscript has no such caption",
                [owner] if owner is not None else [])
            continue
        if role == "evidence" and not linked:
            add("DISPLAY-NO-CLAIM", did, "no claim uses it (role: evidence)", [owner] if owner is not None else [])
        if owner is None:
            add("DISPLAY-OWNER-UNCITED", did, "owner `%s` is not a section of the manuscript" % d.get("owner"))
        elif did not in doc.cites(owner):
            add("DISPLAY-OWNER-UNCITED", did, "its owner %s never cites it" % doc.label(owner), [owner])
    for did, cap in doc.captions.items():
        if did not in display_ids and not re.search(r" S\d", did):
            add("DISPLAY-UNPLANNED", did, "in the manuscript (%s), not in the plan: \"%s\""
                % (doc.label(cap["sec"]), cap["text"][:90]), [cap["sec"]])
    dlim = plan["limits"].get("display_items")
    main_items = [d for d in doc.captions if not re.search(r" S\d", d)]
    if isinstance(dlim, int) and len(main_items) > dlim:
        add("DISPLAY-COUNT", "manuscript", "%d display items against a limit of %d" % (len(main_items), dlim))
    anc = anchoring(doc, view, int(opts.get("anchor_run") or ANCHOR_RUN))
    for r in anc["runs"]:
        add("DISPLAY-UNANCHORED", r["label"], "%d consecutive paragraphs cite no table, figure or scheme, "
            "from \"%s\"" % (r["n"], r["first"]), r["secs"])
    ga = plan.get("graphical_abstract")
    abstract = set(j for i in doc.tops("abstract") for j in doc.subtree(i))
    if ga is None:
        if plan["limits"].get("graphical_abstract"):
            add("GA-NO-CLAIM", "plan", "the journal asks for a graphical abstract and the plan has none",
                sorted(abstract))
    else:
        by_id = {str(c.get("id")): c for c in plan["claims"]}
        listed = [str(x) for x in (ga.get("claims") or [])]
        if not listed:
            add("GA-NO-CLAIM", "graphical abstract", "no claim is listed for it", sorted(abstract))
        for cid in listed:
            c = by_id.get(cid)
            if c is None:
                add("GA-NO-CLAIM", "graphical abstract", "claim `%s` is not in the plan" % cid, sorted(abstract))
            elif not c.get("marker"):
                add("GA-NOT-IN-ABSTRACT", cid, "the claim has no marker, so the Abstract was not read for it",
                    sorted(abstract))
            elif not any(k in abstract for k, _ in view.claim_hits(c)):
                add("GA-NOT-IN-ABSTRACT", cid, "the graphical abstract carries it, the Abstract never states it "
                    "(marker `%s`: 0 sentences)" % c["marker"], sorted(abstract))

    # -- conclusions and style sheet
    for s in doc.secs:
        if s["kind"] == "body" and re.search(r"conclu", s["title"], re.I):
            for p in s["paras"]:
                for pat in CITATION_RES:
                    m = pat.search(p)
                    if m:
                        add("CONCLUSION-CITES", doc.label(s["i"]), "carries a citation `%s`" % m.group(0)[:60],
                            [s["i"]])
                        break
    style = plan["style"]
    for entry in style.get("one_name") or []:
        for variant in entry.get("not") or []:
            pat = rx(r"(?<![\w-])%s(?![\w-])" % re.escape(str(variant)))
            per, first = {}, None
            for i, s in doc.sentences():
                n = len(pat.findall(s))
                if n:
                    per[i] = per.get(i, 0) + n
                    first = first or s
            if per:
                add("ONE-NAME", str(entry.get("use")), "`%s` appears %d time(s) (%s): \"%s\""
                    % (variant, sum(per.values()),
                       ", ".join("%s x%d" % (doc.label(i), n) for i, n in sorted(per.items())),
                       first[:110]), list(per))
    if str(style.get("person") or "").lower() in ("no-we", "no we", "impersonal"):
        per, first = {}, None
        for i, s in doc.sentences():
            if FIRST_PERSON_RE.search(s):
                per[i] = per.get(i, 0) + 1
                first = first or s
        if per:
            add("PERSON", "style", "first person in %d sentence(s) (%s): \"%s\""
                % (sum(per.values()), ", ".join("%s x%d" % (doc.label(i), n) for i, n in sorted(per.items())),
                   first[:110]), list(per))

    scope_sec = opts.get("section")
    if scope_sec:
        k = view.resolve(scope_sec)
        if k is None:
            return {"blind": "--section `%s` is not a section of the manuscript" % scope_sec}
        keep = set(doc.subtree(k))
        F = [f for f in F if keep & set(f["secs"])]
    return {"findings": F, "view": view, "claims_traced": traced, "claims": len(plan["claims"]),
            "anchoring": anc, "style": style_table(doc, int(opts.get("style_min_sentences", 20)))}


# ------------------------------------------------------------------ reports ----

def section_rows(doc: Doc, depth: int) -> list[dict]:
    total = doc.body_words() or 1
    return [{"i": s["i"], "label": doc.label(s["i"]), "depth": s["depth"], "kind": s["kind"],
             "words": doc.words(s["i"]), "own": doc.own_words(s["i"]),
             "share": 100.0 * doc.words(s["i"]) / total, "cap_words": s["cap_words"],
             "table_words": s["table_words"], "captions": s["captions"]}
            for s in doc.secs if s["depth"] <= depth and s["kind"] != "front"]


def print_check(res: dict, doc: Doc, as_json: bool) -> None:
    F = res["findings"]
    if as_json:
        print(json.dumps({"findings": F, "claims_traced": res["claims_traced"], "claims": res["claims"],
                          "anchoring": res["anchoring"], "style": res["style"]}, ensure_ascii=False, indent=1))
        return
    print("sections (prose words; captions, tables and headings excluded):")
    view = res["view"]
    for r in section_rows(doc, 9):
        ps = view.sec_of.get(r["i"])
        if ps is None and r["depth"] > 1:
            continue
        target = (" target %s%s" % (ps.get("words"), "" if confirmed(view.plan, ps) else " (unconfirmed)")
                  if ps and ps.get("words") else "")
        print("  %s%-44s %6d w%s%s" % ("  " * (r["depth"] - 1), r["label"][:44], r["words"], target,
                                        "  [%s]" % imp_of(ps) if ps and ps.get("importance") else ""))
    print("claims read in the text: %d of %d (a claim without a marker is not read)"
          % (res["claims_traced"], res["claims"]))
    st = res["style"]
    print("\nstyle by section (reading prompts only; no cut is justified by a rate, A62):")
    print("  %-34s %5s %6s %8s %9s %6s %6s" % ("section", "sent", "median", "The-open", "conn-open", "we/our", "hedged"))
    for r in st["rows"]:
        print("  %-34s %5d %6d %8d %9d %6d %6d" % (r["label"][:34], r["sentences"], r["median_words"],
                                                 r["the_open"], r["conn_open"], r["first_person"], r["hedged"]))
    for p in st["prompts"]:
        print("  READ %s: %s %s here against %s elsewhere (exact test, corrected p = %s over %d tests)"
              % (p["label"], p["metric"], p["here"], p["rest"], p["p_corrected"], st["tests"]))
    if not st["prompts"]:
        print("  no section differs from the rest (%d tested; sections under %d sentences and Methods "
              "are not)" % (sum(1 for r in st["rows"] if r["sentences"] >= st["min_sentences"]),
                            st["min_sentences"]))
    print_anchoring(res["anchoring"])
    print()
    for f in sorted(F, key=lambda f: (f["code"], f["where"])):
        print("%-22s %s: %s" % (f["code"], f["where"], f["msg"]))
        print("%-22s -> %s" % ("", FIX.get(f["code"], "")))
    print("\nRESULT: %s (%d finding%s)" % ("FINDINGS" if F else "PASS", len(F), "" if len(F) == 1 else "s"))


def print_budget(view: View, rows: list[dict]) -> None:
    doc = view.doc
    print("recommended words by section (A=3, B=2, C=1 per owned claim, +%.1f per owned display item;"
          % DISPLAY_WEIGHT)
    print("a starting point for the author to confirm, not a target yet)")
    print("  %-40s %3s %6s %6s %6s %6s  %s" % ("section", "imp", "weight", "now", "recom", "delta", "basis"))
    for r in rows:
        flag = "  <- review" if (not r["fixed"] and r["now"]
                                 and abs(r["recommended"] - r["now"]) > 0.25 * r["now"]) else ""
        print("  %-40s %3s %6.1f %6d %6d %+6d  %s%s"
              % (("  " * (r["depth"] - 1) + r["label"])[:40], r["importance"], r["weight"], r["now"],
                 r["recommended"], r["recommended"] - r["now"], r["why"], flag))
    print("\nclaims (allotment = the section's recommendation split by claim weight):")
    rec = {r["i"]: r for r in rows}
    for c in view.plan["claims"]:
        owner = view.claim_owner.get(str(c.get("id")))
        if owner is None:
            continue
        host = next((j for j in doc.chain(owner) if j in rec), None)
        if host is None:
            continue
        share = IMP[imp_of(c, "B")] / (view.weight(host)[0] or 1.0)
        touch = ""
        pats = [rx(t) for t in ([c["marker"]] if c.get("marker") else []) + c["terms"]]
        if pats:
            paras = [p for j in doc.subtree(owner) for p in doc.secs[j]["paras"] if any(x.search(p) for x in pats)]
            touch = "; now ~%d w in %d paragraph(s) with a marker or term hit (estimate)" \
                % (sum(nwords(p) for p in paras), len(paras))
        print("  %-5s [%s] owner %-22s ~%d w%s" % (c.get("id"), imp_of(c, "B"), doc.label(owner)[:22],
                                                 round(rec[host]["recommended"] * share, -1), touch))


def print_brief(view: View, section: str | None) -> int:
    doc, plan = view.doc, view.plan
    if not section:
        print("central claim: %s\n" % (plan.get("central_claim") or "(not written)"))
        for c in plan["claims"]:
            owner = view.claim_owner.get(str(c.get("id")))
            print("%s [%s] %s" % (c.get("id"), imp_of(c, "B"), c.get("text", "")))
            print("    owner %s | stated in %s | display %s | scope `%s`"
                  % (doc.label(owner) if owner is not None else "?", ", ".join(c["stated_in"]) or "-",
                     ", ".join(view.claim_displays(c)) or ("none" if c["_no_display"] else "-"),
                     c.get("scope") or "-"))
            for k, s in view.claim_hits(c):
                print("    %-24s \"%s\"" % (doc.label(k)[:24], s[:150]))
        return 0
    i = view.resolve(section)
    if i is None:
        print("BLIND: `%s` is not a section of the manuscript" % section)
        return 2
    host = next((j for j in doc.chain(i) if j in view.sec_of), None)
    ps = view.sec_of.get(i, {})
    print("== %s ==" % doc.label(i))
    if i not in view.sec_of:
        print("not in the plan%s" % (" (rolls up into %s)" % doc.label(host) if host is not None else ""))
    print("job: %s" % (ps.get("job") or "(none written)"))
    now = doc.words(i)
    if ps.get("words"):
        print("length: %d words now, target %s%s, %+d to go | importance %s"
              % (now, ps["words"], "" if confirmed(plan, ps) else " (unconfirmed)",
                 int(float(ps["words"]) - now), imp_of(ps)))
    else:
        print("length: %d words now, no target (run `budget`)" % now)
    kids = [j for j in sorted(view.sec_of) if view.planned_parent(j) == i]
    for j in kids:
        kp = view.sec_of[j]
        print("  sub %-32s %5d w now, target %s | %s" % (doc.label(j)[:32], doc.words(j),
                                                         kp.get("words", "-"), kp.get("job") or "(no job)"))
    before = [view.sec_of[j] for j in sorted(view.sec_of) if j < i and j not in doc.chain(i)]
    needs = [str(x) for x in ps.get("needs") or []]
    print("\nthe reader arrives with:")
    for b in before:
        mark = "*" if str(b.get("id")) in needs else " "
        intro = (" | introduces " + ", ".join(str(t) for t in b["introduces"])) if b.get("introduces") else ""
        print(" %s %-28s %s%s" % (mark, doc.label(b["_i"])[:28], b.get("job") or "(no job)", intro))
    if not before:
        print("   (nothing: this is the first planned section)")
    sub = set(doc.subtree(i))
    print("\nclaims argued here (the evidence lives in this section):")
    own = view.claims_in(i)
    for c in own:
        print("  %s [%s] %s" % (c.get("id"), imp_of(c, "B"), c.get("text", "")))
        print("      scope `%s` | terms %s | display %s%s"
              % (c.get("scope") or "-", ", ".join(c["terms"]) or "-",
                 ", ".join(view.claim_displays(c)) or ("none" if c["_no_display"] else "-"),
                 " | ~%s w" % c["words"] if c.get("words") else ""))
        for k, s in view.claim_hits(c):
            if k not in sub:
                print("      %-22s \"%s\"" % (doc.label(k)[:22], s[:140]))
    if not own:
        print("  (none)")
    guests = [c for c in plan["claims"] if c not in own and
              any(view.resolve(r) in sub for r in c["stated_in"])]
    if guests:
        print("\nclaims only stated here, one sentence each (their evidence is elsewhere, A34):")
        for c in guests:
            o = view.claim_owner.get(str(c.get("id")))
            print("  %s [%s] %s (owner %s; scope `%s`)" % (c.get("id"), imp_of(c, "B"), c.get("text", ""),
                                                          doc.label(o) if o is not None else "?",
                                                          c.get("scope") or "-"))
    cites = doc.cites(i)
    print("\ndisplay items:")
    mine = view.displays_in(i)
    for d in mine:
        state = "no caption yet" if d["id"] not in doc.captions else \
            "cited x%d here" % cites[d["id"]] if d["id"] in cites else "NOT cited here yet"
        print("  %-9s %s | claims %s | %s" % (d["id"], d.get("shows") or "(what it shows: not written)",
                                             ", ".join(str(x) for x in d.get("claims") or []) or "-", state))
    others = sorted(set(cites) - {d["id"] for d in mine})
    if others:
        print("  cited here, owned elsewhere: %s" % ", ".join(others))
    if not mine and not others:
        print("  (none)")
    after = [view.sec_of[j] for j in sorted(view.sec_of) if j > max(sub)]
    if after:
        print("\nhands over to: %s - %s" % (doc.label(after[0]["_i"]), after[0].get("job") or "(no job)"))
    st = plan["style"]
    if st:
        print("\nstyle sheet:")
        for k in ("person", "tense", "voice", "numbers"):
            if st.get(k):
                print("  %s: %s" % (k, st[k]))
        for e in st.get("one_name") or []:
            print("  write `%s`, not %s" % (e.get("use"), ", ".join("`%s`" % v for v in e.get("not") or [])))
        for n in st.get("notes") or []:
            print("  - %s" % n)
    print("\nwhen the subsection is closed: argument_plan.py check ... --section \"%s\"" % section)
    return 0


# --------------------------------------------------------------------- init ----

def _overlap(a: str, b: str, common: set[str]) -> float:
    la = set(cl.content_lemmas(a)) - common
    lb = set(cl.content_lemmas(b)) - common
    nums = set(re.findall(r"\d+(?:\.\d+)?", a)) & set(re.findall(r"\d+(?:\.\d+)?", b))
    return len(la & lb) + 3.0 * len(nums)


class _Index:
    """tf-idf vectors of candidate sections; score() is the cosine with one sentence. A raw count
    of shared words sends every sentence to the longest section."""

    def __init__(self, texts: dict[int, str]):
        self.tf = {}
        for i, t in texts.items():
            v: dict[str, int] = {}
            for lem in cl.content_lemmas(t) + ["#" + n for n in re.findall(r"\d+(?:\.\d+)?", t)]:
                v[lem] = v.get(lem, 0) + 1
            self.tf[i] = v
        n = max(len(texts), 1)
        df: dict[str, int] = {}
        for v in self.tf.values():
            for lem in v:
                df[lem] = df.get(lem, 0) + 1
        self.idf = {lem: math.log((1 + n) / (1 + d)) + 1.0 for lem, d in df.items()}
        self.vec = {i: {lem: (1 + math.log(c)) * self.idf[lem] for lem, c in v.items()}
                    for i, v in self.tf.items()}
        self.norm = {i: math.sqrt(sum(w * w for w in v.values())) or 1.0 for i, v in self.vec.items()}

    def score(self, sentence: str) -> list[tuple[float, int]]:
        q = set(cl.content_lemmas(sentence)) | {"#" + n for n in re.findall(r"\d+(?:\.\d+)?", sentence)}
        qn = math.sqrt(sum(self.idf.get(lem, 1.0) ** 2 for lem in q)) or 1.0
        out = []
        for i, v in self.vec.items():
            dot = sum(v[lem] * self.idf[lem] for lem in q if lem in v)
            if dot:
                out.append((dot / (self.norm[i] * qn), i))
        return sorted(out, reverse=True)


def draft_plan(doc: Doc, depth: int, paper: str | None) -> str:
    q = json.dumps
    tops = doc.tops("body")
    texts = {i: doc.text(i) for i in tops}
    common = cl.common_lemmas(list(texts.values()), 0.75) if len(texts) > 2 else set()
    concl = [i for i in tops if re.search(r"conclu", doc.secs[i]["title"], re.I)]
    intro = [i for i in tops if re.search(r"introduction|background", doc.secs[i]["title"], re.I)]
    owners = [i for i in tops if i not in concl and i not in intro]
    abs_sents = [s for i in doc.tops("abstract") for p in doc.secs[i]["paras"] for s in cl.split_sentences(p)]
    con_sents = [s for i in concl for p in doc.secs[i]["paras"] for s in cl.split_sentences(p)]

    index = _Index({j: " ".join(doc.secs[j]["paras"]) for i in owners for j in doc.subtree(i)
                    if doc.secs[j]["depth"] <= depth and doc.secs[j]["paras"]})

    def best_owner(sent):
        return [(sc, j) for sc, j in index.score(sent)[:2] if sc >= 0.05]

    drafted, notes = [], []
    for tag, sents in (("Abstract", abs_sents), ("Conclusions", con_sents)):
        for n, s in enumerate(sents, 1):
            cand = best_owner(s)
            notes.append("#   %s S%d -> %s | %s" % (tag, n, ", ".join("%s (%.2f)" % (doc.label(j), sc)
                                                                      for sc, j in cand) or "no section", s[:150]))
            if tag == "Abstract" and cand:
                pair = max(con_sents, key=lambda c: _overlap(s, c, common), default=None)
                both = pair is not None and _overlap(s, pair, common) >= 3
                if both or re.search(r"\d", s) or PRIORITY_RE.search(s):
                    cites = doc.cites(cand[0][1])
                    disp = [d for d in cites if d in doc.captions
                            and _overlap(s, doc.captions[d]["text"], common) >= 2]
                    drafted.append({"id": "C%d" % (len(drafted) + 1), "text": s, "owner": cand[0][1],
                                    "both": both, "display": disp})

    def sec_importance(i):
        own = [c for c in drafted if c["owner"] in doc.subtree(i)]
        if any(c["both"] for c in own):
            return "A", "owns a claim stated in both the Abstract and the Conclusions"
        if own:
            return "B", "owns a claim stated in the Abstract only"
        return "C", "owns no drafted claim (frame or context)"

    L = ["# Argument plan drafted by argument_plan.py init. EVERY value below is a recommendation:",
         "# rewrite the claims as claims, set importance, then run `budget` and show the author the",
         "# result as one numbered list. Add `confirmed: <yymmdd>` to what the author agrees to.",
         "# Format and procedure: manuscript-pipeline/references/argument_plan.md"]
    if paper:
        L.append("paper: %s" % paper)
    L += ["status: draft", 'central_claim: ""   # one sentence: what the reader should believe at the end',
          "limits: {}   # total: <body words>, abstract: <words>, display_items: <n>", "", "sections:"]
    for r in section_rows(doc, depth):
        if r["kind"] in ("admin",):
            continue
        sid = doc.secs[r["i"]]["num"] or doc.secs[r["i"]]["title"]
        share = " (%.0f%% of the body)" % r["share"] if r["kind"] == "body" else ""
        L.append("  - id: %s   # %s | %d words now%s%s"
                 % (q(sid), r["label"], r["words"], share,
                    " | holds %s" % ", ".join(r["captions"]) if r["captions"] else ""))
        L.append("    title: %s" % q(doc.secs[r["i"]]["title"]))
        L.append('    job: ""')
        if r["kind"] == "body":
            L.append("    importance: %s   # recommended: %s" % sec_importance(r["i"]))
    L += ["", "# Abstract and Conclusions sentences, with the body section that shares most with each:"]
    L += notes
    L += ["", "# Priority claims in the text (each needs ONE scope phrase used at every site):"]
    for i, s in doc.sentences():
        if PRIORITY_RE.search(s):
            L.append("#   %-24s %s" % (doc.label(i)[:24], s[:150]))
    L += ["", "claims:"]
    for c in drafted:
        L += ["  - id: %s" % c["id"], "    text: %s" % q(c["text"]),
              "    importance: %s   # recommended: %s" % ("A" if c["both"] else "B",
                                                          "stated in the Abstract and the Conclusions"
                                                          if c["both"] else "stated in the Abstract only"),
              "    owner: %s" % q(doc.secs[c["owner"]]["num"] or doc.secs[c["owner"]]["title"]),
              "    stated_in: [%s]" % ", ".join(["Abstract"] + (["Conclusions"] if c["both"] else [])),
              '    marker: ""   # regex that finds every sentence stating this claim',
              '    scope: ""    # phrase that must stand in each of those sentences',
              "    terms: []    # words promised earlier that the owner section must return to",
              "    display: [%s]" % ", ".join(q(d) for d in c["display"])]
    if not drafted:
        L.append("  []   # no Abstract sentence could be paired with a body section: write them by hand")
    L += ["", "display:"]
    for did, cap in doc.captions.items():
        counts = {i: doc.cites(i).get(did, 0) for i in tops}
        best = max(counts, key=lambda i: counts[i]) if counts and max(counts.values()) else None
        deep = best
        if best is not None:
            sub = {j: sum(cited_displays(p).count(did) for p in doc.secs[j]["paras"])
                   for j in doc.subtree(best) if doc.secs[j]["depth"] <= depth}
            deep = max(sub, key=lambda j: sub[j]) if sub and max(sub.values()) else best
        cited = ", ".join("%s x%d" % (doc.label(i), n) for i, n in counts.items() if n) or "never cited"
        owner = deep if deep is not None else cap["sec"]
        L += ["  - id: %s   # caption sits in %s | cited: %s" % (q(did), doc.label(cap["sec"]), cited),
              '    shows: ""   # what the reader takes from it, one phrase; caption: %s' % cap["text"][:80],
              "    owner: %s" % q(doc.secs[owner]["num"] or doc.secs[owner]["title"]),
              "    claims: [%s]" % ", ".join(c["id"] for c in drafted if did in c["display"]),
              "    role: evidence   # or overview / method (those need no claim)"]
    if not doc.captions:
        L.append("  []")
    fp = sum(1 for _, s in doc.sentences() if FIRST_PERSON_RE.search(s))
    L += ["", "style:", "  person: %s   # measured: %d of %d sentences carry we / our / us"
          % ("we" if fp > 2 else "no-we", fp, len(doc.sentences())), '  tense: ""       # e.g. "past for reported results, present for what the review concludes"',
          "  one_name: []    # - {use: \"the one name\", not: [\"variant\", \"other variant\"]}", "  notes: []", ""]
    return "\n".join(L)


# ---------------------------------------------------------------------- CLI ----

def resolve(a) -> tuple[Path | None, Path | None, Path | None, dict]:
    """(plan, docx, baseline, profile limits) from explicit paths or the paper profile."""
    plan = Path(a.plan) if getattr(a, "plan", None) else None
    docx = Path(a.docx) if getattr(a, "docx", None) else None
    base = Path(a.baseline) if getattr(a, "baseline", None) else None
    limits: dict = {}
    if getattr(a, "paper", None):
        import paper_profile as pp
        prof = pp.load(a.paper)
        folder = pp.resolve_folder(prof)
        if isinstance(prof.get("limits"), dict):
            limits = prof["limits"]
        if folder is not None:
            plan = plan or folder / str(prof.get("argument_plan") or "ARGUMENT_PLAN.yaml")
            vdir = pp.resolve_sub(prof, "version_dir") or folder
            main = pp.current(prof).get("main")
            if main:
                if docx is None:
                    docx = vdir / main
                elif base is None and docx.resolve() != (vdir / main).resolve() and hasattr(a, "baseline"):
                    base = vdir / main
    return plan, docx, base, limits


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--self-test", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("init")
    p.add_argument("docx", nargs="?")
    p.add_argument("--from-ledger", help="dictate ledger.json: draft a provisional plan with no manuscript")
    p.add_argument("--decisions", help="with --from-ledger: write the pending items into this DECISIONS.md")
    p.add_argument("--paper")
    p.add_argument("--out")
    p.add_argument("--depth", type=int, default=2)
    p.add_argument("--force", action="store_true")
    for name in ("budget", "check", "brief"):
        p = sub.add_parser(name)
        p.add_argument("docx", nargs="?")
        p.add_argument("--plan")
        p.add_argument("--paper")
        if name == "budget":
            p.add_argument("--total", type=int)
        if name == "brief":
            p.add_argument("section", nargs="?")
            p.add_argument("--plan-only", action="store_true",
                           help="no manuscript yet: brief from the plan alone")
        if name == "check":
            p.add_argument("--baseline")
            p.add_argument("--ledger", help="no manuscript yet: check the plan against its dictate ledger")
            p.add_argument("--decisions", help="with --ledger: the DECISIONS.md that must hold the pending items")
            p.add_argument("--section")
            p.add_argument("--tol-pct", type=float, default=15)
            p.add_argument("--tol-words", type=float, default=50)
            p.add_argument("--growth-pct", type=float, default=10)
            p.add_argument("--growth-words", type=float, default=100)
            p.add_argument("--style-min-sentences", type=int, default=20)
            p.add_argument("--json", action="store_true")
    p = sub.add_parser("anchoring")
    p.add_argument("docx", nargs="?")
    p.add_argument("--paper")
    p.add_argument("--run", type=int, default=ANCHOR_RUN)
    p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return 0 if _run_self_test() else 1
    if not a.cmd:
        ap.print_help()
        return 2

    # plan-only paths (dictate mode: the plan exists before any text) -- argument_plan_ledger.py
    if a.cmd == "init" and a.from_ledger:
        return apl.cmd_init(a)
    if a.cmd == "check" and a.ledger:
        return apl.cmd_check(a, load_plan)
    if a.cmd == "brief" and a.plan_only:
        return apl.cmd_brief(a, load_plan)
    if a.cmd == "init" and not a.docx:
        print("BLIND: init needs a manuscript (<docx>) or --from-ledger <ledger.json>")
        return 2

    if a.cmd == "brief" and a.docx and not a.section and not Path(a.docx).exists():
        a.section, a.docx = a.docx, None      # `brief --paper ID 3.2`
    try:
        plan_path, docx, base, limits = resolve(a)
    except Exception as e:  # unknown profile, PyYAML missing
        print("BLIND: %s" % e)
        return 2
    if docx is None or not docx.exists():
        print("BLIND: manuscript not found (%s)" % docx)
        return 2
    try:
        doc = Doc(docx)
    except Exception as e:
        print("BLIND: cannot read %s (%s)" % (docx.name, e))
        return 2
    if len(doc.secs) < 2:
        print("BLIND: 0 sections parsed in %s (headings need a number, a known name or a heading style)"
              % docx.name)
        return 2

    if a.cmd == "anchoring":
        anc = anchoring(doc, None, a.run)
        if not anc["rows"]:
            print("BLIND: no top-level section of %s is titled Results; a review or a paper with other "
                  "headings is read through its plan (`display_anchored: true`, then `check`)" % docx.name)
            return 2
        if a.json:
            print(json.dumps(anc, ensure_ascii=False, indent=1))
        else:
            print("[docx] %s" % docx)
            print_anchoring(anc)
            for r in anc["runs"]:
                print("DISPLAY-UNANCHORED     %s: %d consecutive paragraphs cite no table, figure or scheme, "
                      "from \"%s\"" % (r["label"], r["n"], r["first"]))
            print("\nRESULT: %s (%d run%s of %d or more)" % ("FINDINGS" if anc["runs"] else "PASS",
                                                            len(anc["runs"]), "" if len(anc["runs"]) == 1 else "s",
                                                            anc["run_len"]))
        return 1 if anc["runs"] else 0

    if a.cmd == "init":
        out = Path(a.out) if a.out else (plan_path or docx.with_name("ARGUMENT_PLAN.yaml"))
        why = apl.placeholder_refusal(doc)
        if why:
            print("BLIND: refused, nothing written. %s" % why)
            return 2
        if out.exists() and not a.force:
            print("refused: %s exists (--force to overwrite a plan; confirmed values would be lost)" % out)
            return 1
        out.write_text(draft_plan(doc, a.depth, a.paper), encoding="utf-8")
        print("[docx] %s\n[plan] %s written as a DRAFT: %d sections, %d display items"
              % (docx, out, len(section_rows(doc, a.depth)), len(doc.captions)))
        return 0

    if plan_path is None or not plan_path.exists():
        print("BLIND: no plan (%s); draft one with `argument_plan.py init`" % plan_path)
        return 2
    try:
        plan = load_plan(plan_path)
    except Exception as e:
        print("BLIND: cannot read the plan %s (%s)" % (plan_path, e))
        return 2
    quiet = a.cmd == "check" and a.json
    if not quiet:
        print("[plan] %s (%s)\n[docx] %s" % (plan_path, "confirmed" if plan.get("confirmed") else
                                             plan.get("status") or "draft", docx))
    if a.cmd == "budget":
        view = View(plan, doc)
        rows = recommend(view, a.total)
        if not rows:
            print("BLIND: no planned body section was found in the manuscript")
            return 2
        print_budget(view, rows)
        return 0
    if a.cmd == "brief":
        return print_brief(View(plan, doc), a.section)

    base_doc = None
    if base is not None:
        if not base.exists():
            print("BLIND: baseline not found (%s)" % base)
            return 2
        base_doc = Doc(base)
        if not quiet:
            print("[baseline] %s" % base)
    elif not quiet:
        print("[baseline] none: LENGTH-DRIFT was not checked")
    opts = {"tol_pct": a.tol_pct, "tol_words": a.tol_words, "growth_pct": a.growth_pct,
            "growth_words": a.growth_words, "section": a.section,
            "style_min_sentences": a.style_min_sentences,
            "abstract_limit": limits.get("abstract") if isinstance(limits.get("abstract"), int) else None}
    res = run_check(plan, doc, base_doc, opts)
    if res.get("blind"):
        print("BLIND: %s" % res["blind"])
        return 2
    held = []
    if apl.provisional(plan):   # the author confirms once, at the end: not a finding until then
        held = [f for f in res["findings"] if f["code"] == "PLAN-UNCONFIRMED"]
        res["findings"] = [f for f in res["findings"] if f["code"] != "PLAN-UNCONFIRMED"]
    print_check(res, doc, a.json)
    if held and not a.json:
        print("decisions pending: provisional plan, %s" % held[0]["msg"])
    return 1 if res["findings"] else 0


# ---------------------------------------------------------------- self-test ----

_T_DOC = """Abstract

Rooftop harvesting is assessed for a dry city. This review gives the first cost comparison per cubic metre across four system types. Supply-side sizing reaches 90% reliability with a 4 m3 tank.

1. Introduction

Cities with dry summers store roof runoff for later use. No review has compared the systems on one basis, and this review gives the first cost comparison per cubic metre.

2. Storage sizing

Supply-side sizing reaches 90% reliability with a 4 m3 tank (Fig. 1). The methods are listed in Table 1 for the four system types.

Fig. 1. Reliability against tank volume for the two sizing methods.

(a) Demand-side sizing for a household of four people.

Table 1. Sizing methods and the data each one needs.

3. Cost

The first cost comparison per cubic metre ranks the four system types (Table 2). Capital cost falls with tank volume and operating cost rises with pump hours.

Table 2. Cost per cubic metre by system type.

4. Conclusions

Supply-side sizing reaches 90% reliability with a 4 m3 tank. The first cost comparison per cubic metre shows which system type is cheapest.

References

Smith J. A reference entry that the scan must never read as a paragraph of body text here.
"""
_T_PLAN = """confirmed: "240101"
sections:
  - {id: "1", job: "gap: no common cost basis", importance: C, words: 30}
  - {id: "2", job: "which sizing method needs the smaller tank", importance: A, words: 30}
  - {id: "3", job: "cost on one basis", importance: A, words: 30}
  - {id: "4", job: "close", importance: C, words: 30}
claims:
  - {id: C1, text: "first per-m3 cost comparison", importance: A, owner: "3",
     stated_in: [Abstract, "1", "4"], marker: "first cost comparison", scope: "per cubic metre",
     terms: ["capital cost", "operating cost"], display: ["Table 2"]}
  - {id: C2, text: "supply-side sizing needs the smaller tank", importance: A, owner: "2",
     stated_in: [Abstract, "4"], marker: "90% reliability", display: ["Fig. 1"]}
display:
  - {id: "Fig. 1", shows: "reliability against volume", owner: "2", claims: [C2]}
  - {id: "Table 1", shows: "methods", owner: "2", role: overview}
  - {id: "Table 2", shows: "cost by system", owner: "3", claims: [C1]}
style: {person: no-we, one_name: [{use: "tank", not: ["cistern"]}]}
"""


def _run_self_test() -> bool:
    import yaml  # noqa: F401
    ok = True

    def check(name: str, cond: bool, detail="") -> None:
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else "   <- %s" % (detail,)))
        ok = ok and bool(cond)

    td = Path(tempfile.mkdtemp())

    def codes(doc_text, plan_text, base_text=None, **opts):
        (td / "m.md").write_text(doc_text, encoding="utf-8")
        (td / "p.yaml").write_text(plan_text, encoding="utf-8")
        base = None
        if base_text is not None:
            (td / "b.md").write_text(base_text, encoding="utf-8")
            base = Doc(td / "b.md")
        o = {"tol_words": 25, "growth_words": 20}
        o.update(opts)
        res = run_check(load_plan(td / "p.yaml"), Doc(td / "m.md"), base, o)
        return sorted({f["code"] for f in res.get("findings", [])}), res

    check("caption: label + period is a caption", caption_id("Fig. 2. Yield against time.") == "Fig. 2")
    check("caption: `Table 5 ranks ...` is a body sentence", caption_id("Table 5 ranks the routes.") is None)
    check("citations: a range is expanded", cited_displays("see Tables 1-3 and Fig. 2a") ==
          ["Table 1", "Table 2", "Table 3", "Fig. 2"], cited_displays("see Tables 1-3 and Fig. 2a"))
    check("EndNote markers are not words", nwords("rose to 40% {Doe, 2024 #12} at pH 7") == 6)
    check("exact test: equal rates give p = 1", fisher_two_sided(5, 15, 10, 30) == 1.0)
    check("exact test: 10/20 against 0/200 is small", fisher_two_sided(10, 10, 0, 200) < 1e-6)

    (td / "m.md").write_text(_T_DOC, encoding="utf-8")
    doc = Doc(td / "m.md")
    check("sections parsed, references dropped", [s["num"] for s in doc.secs] == ["", "", "1", "2", "3", "4"],
          [s["num"] for s in doc.secs])
    check("captions and their panel lines are not prose", doc.words(doc.find("2")) == 24, doc.words(doc.find("2")))
    check("display items found", sorted(doc.captions) == ["Fig. 1", "Table 1", "Table 2"], sorted(doc.captions))

    got, _ = codes(_T_DOC, _T_PLAN)
    check("clean manuscript against its plan: no finding", got == [], got)
    got, _ = codes(_T_DOC.replace("and this review gives the first cost comparison per cubic metre",
                                  "and this review gives the first cost comparison of harvesting"), _T_PLAN)
    check("SCOPE: the Introduction states the claim with another scope", got == ["SCOPE"], got)
    got, _ = codes(_T_DOC.replace("and operating cost rises", "and energy use rises"), _T_PLAN)
    check("PROMISE-UNPAID: a promised term never returns", got == ["PROMISE-UNPAID"], got)
    got, _ = codes(_T_DOC, _T_PLAN.replace('"1", "4"]', '"4"]'))
    check("RESTATED: the claim is stated outside its planned places", got == ["RESTATED"], got)
    got, _ = codes(_T_DOC.replace(" The first cost comparison per cubic metre shows which system type is "
                                  "cheapest.", " Tank volume sets most of the cost in every system type."),
                   _T_PLAN)
    check("NOT-STATED: the Conclusions never return to a planned claim", got == ["NOT-STATED"], got)
    got, _ = codes(_T_DOC.replace("ranks the four system types (Table 2)", "ranks the four system types"),
                   _T_PLAN)
    check("DISPLAY: the owner section stopped citing its table",
          got == ["DISPLAY-ELSEWHERE", "DISPLAY-OWNER-UNCITED"], got)
    grown = _T_DOC.replace("The methods are listed in Table 1", "The tank volume is found by simulation of "
                           "daily supply and demand over ten years of rainfall records, month by month. "
                           "The methods are listed in Table 1")
    got, _ = codes(grown, _T_PLAN, base_text=_T_DOC, tol_words=60)
    check("LENGTH-DRIFT against the baseline, silent against itself", got == ["LENGTH-DRIFT"], got)
    got, _ = codes(_T_DOC, _T_PLAN.replace('confirmed: "240101"\n', ""))
    check("an unconfirmed plan is a finding", got == ["PLAN-UNCONFIRMED"], got)
    got, _ = codes(_T_DOC.replace("with a 4 m3 tank (Fig. 1)", "with a 4 m3 cistern (Fig. 1)"), _T_PLAN)
    check("ONE-NAME: a second name for one thing", got == ["ONE-NAME"], got)
    _, res = codes("No headings here at all, only one paragraph of text.", _T_PLAN)
    check("BLIND when no planned section is found", bool(res.get("blind")))
    rows = recommend(View(load_plan(td / "p.yaml"), doc), total=400)
    rec = {r["label"].split()[0]: r["recommended"] for r in rows}
    check("budget keeps confirmed targets", rec == {"1": 30, "2": 30, "3": 30, "4": 30}, rec)
    (td / "p2.yaml").write_text(_T_PLAN.replace('confirmed: "240101"\n', ""), encoding="utf-8")
    rows = recommend(View(load_plan(td / "p2.yaml"), doc), total=400)
    rec = {r["label"].split()[0]: r["recommended"] for r in rows}
    check("budget follows importance", rec["2"] > rec["1"] and rec["3"] > rec["4"]
          and abs(sum(rec.values()) - 400) <= 20, rec)
    draft = draft_plan(doc, 2, None)
    plan = yaml.safe_load(draft)
    check("init: the draft is valid YAML with every section and display item",
          len(plan["sections"]) == 5 and len(plan["display"]) == 3, draft[:300])
    check("init: a display item is given the section that cites it",
          {d["id"]: d["owner"] for d in plan["display"]}["Table 2"] == "3")
    return ok


if __name__ == "__main__":
    raise SystemExit(main())
