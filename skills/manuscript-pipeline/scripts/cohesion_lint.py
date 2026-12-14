#!/usr/bin/env python3
"""Cohesion and flow lint for manuscript prose (read-only).

Companion to references/cohesion_and_flow.md. It ranks PARAGRAPHS by how likely a reader is to
find them "plain, unlinked or vague", so the sentence-connection pass (narrative_pass_workflow.md
tier 3) starts at the worst ones. It decides nothing: every hit is a candidate for a reader.

Per paragraph it reports
  CONN-OVER   pooled connectives above a budget (a ceiling only; zero is never flagged, B6)
  BARE-DEM    sentence opens with a bare This/These/Those/That/Such/It/They (no noun)   A35
  MULTI-DEM   more than one demonstrative in one sentence                                A43
  PRONOUN     its/their/they/them, when the paper profile bans back-referencing pronouns
  VAGUE       vague-expression hits (cohesion_and_flow.md section 3, A53)
  UNLINKED    >= N consecutive sentences, each sharing no content lemma with the sentence
              before it and opened by no connective, subordinator or demonstrative+noun

Across paragraphs (cohesion_and_flow.md sections 7 and 8; switch off with --no-structure)
  BOUNDARY    the paragraph's first sentence takes up nothing from the paragraph before it:
              no linker, and no content lemma shared with that paragraph's first sentence or
              its last two sentences (lemmas common to the whole document do not count)   A59
  DRIFT       the first sentence names a topic most later sentences never return to       A58
  THIN        a body paragraph of one or two sentences (not counted in Methods)           A58
  --outline   reverse outline: per section, the first sentence of every paragraph with its
              boundary mark, so the order of the argument can be read on its own          A60

usage:
    python cohesion_lint.py <file.docx|.txt|.md> [--paper ID] [--top 15] [--min-score 3]
                            [--connective-rate 0.30] [--connective-min 2] [--run-min 3]
                            [--min-words 30] [--json] [--self-test]
                            [--outline [--outline-last]] [--no-structure]

exit 0 = no paragraph reaches --min-score, 1 = at least one does, 2 = BLIND (0 paragraphs parsed).
Thresholds are starting points calibrated on one paper's accepted text (see the calibration
table in cohesion_and_flow.md); re-measure on another paper before trusting the flag rate.
A docx is read in its accepted-revision view through docx_text.py; resolve tracked changes first.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

# ---------------------------------------------------------------- lexicon ----
CONN_INITIAL = (
    r"However|In contrast|By contrast|Therefore|Thus|Hence|Consequently|Accordingly|As a result"
    r"|Similarly|Likewise|In addition|Moreover|Furthermore|Additionally|Nevertheless|Conversely"
    r"|Meanwhile|Instead|Taken together|In particular|Specifically|Indeed|Also|Then|Next|Finally"
    r"|Subsequently|Overall|In summary|In conclusion|For example|For instance|Notably"
)
SUBORD_INITIAL = (
    r"Because|Although|Though|While|Whereas|Since|Given|With|Without|Once|When|Whereas|If|Unless"
    r"|To\b[^,.]{0,60},|After|Before|Despite|Following|Upon|Owing to|Due to|Based on|As"
)
CONN_INITIAL_RE = re.compile(r"^(?:%s)\b" % CONN_INITIAL)
SUBORD_INITIAL_RE = re.compile(r"^(?:%s)\b" % SUBORD_INITIAL)

# pooled markers counted against the paragraph budget (A27 pool; `, so that` is a purpose clause)
POOL_RE = re.compile(
    r"\b(?:however|therefore|thus|hence|consequently|accordingly|whereas|because|although"
    r"|in addition|moreover|furthermore|additionally|by contrast|in contrast|as a result"
    r"|nevertheless|similarly|likewise)\b|,\s+so\s+(?!that\b)",
    re.I,
)

DEM_WORDS = {"this", "these", "those", "that", "such"}
BARE_VERBISH = {
    "is", "are", "was", "were", "be", "been", "has", "have", "had", "also", "may", "might", "can",
    "could", "will", "would", "should", "must", "does", "did", "suggests", "indicates", "shows",
    "means", "implies", "explains", "allows", "reflects", "leads", "results", "supports", "confirms",
    "demonstrates", "raises", "makes", "gives", "reveals", "provides", "then", "thus", "therefore",
    "however", "alone", "too", "further", "instead", "difference", "indicate", "suggest", "show",
}
BARE_PRONOUN_OPEN = {"it", "they", "them"}
# `Its` / `Their` + noun is a possessive with a head noun, not a bare pronoun (A57 leaves `their`
# to the author). Flagging them tempts a mechanical `The + noun` fix, which pushes the
# `The`-opening rate over the A42 threshold.
POSSESSIVE_OPEN = {"its", "their"}
THAT_NOT_DEM = {
    "the", "a", "an", "is", "are", "was", "were", "we", "it", "they", "this", "these", "has", "have",
    "had", "can", "may", "could", "would", "will", "does", "did", "no", "all", "both", "our", "each",
    "at", "in", "to", "for", "with", "by", "on", "not", "only", "any", "some", "most", "more",
    "less", "which", "there", "he", "she", "one", "two", "three", "high", "low", "when", "if",
}

VAGUE = [  # (id, regex, replacement strategy)
    ("various", r"\bvarious\b", "name the set (list members) or give its size"),
    ("several", r"\bseveral\b", "give the count, or name the set"),
    ("a-number-of", r"\ba (?:number|variety|range|series) of\b|\bnumerous\b|\ba variety of\b",
     "give the count or name the members"),
    ("relatively", r"\b(?:relatively|comparatively|fairly|rather(?! than)|somewhat|quite)\b",
     "name the comparator and give the number (x vs y) or delete"),
    ("significant", None, "report the test and p/CI in the same sentence, else use 'larger/smaller' + number"),
    ("possible-that", r"\bit (?:is|was|seems|appears) (?:possible|likely|probable|plausible|conceivable)"
     r" that\b", "state the mechanism as a claim with evidence, or one hedge verb (A7)"),
    ("in-some-cases", r"\bin (?:some|certain|several|many|a few) (?:cases|instances|conditions)\b",
     "state which cases (named set) or the fraction"),
    ("effectively", r"\b(?:effectively|efficiently|efficient|effective)\b",
     "replace by the measured quantity (yield, rate, % conversion)"),
    ("and-so-on", r"\b(?:etc\.?|and so on|and the like|and others)\b", "complete the list or name its type"),
    ("some-of", r"\bsome of (?:the|these|those)\b|\bsome (?:studies|reports|works|authors)\b",
     "count them or cite them"),
    # A35: a generic source noun or a headless count is a pointer into another sentence.
    # `this study` / `this work` (the manuscript itself) and a noun defined by a clause are not matched.
    ("bare-source", r"\b(?:the|that) (?:same |cited |original |latter |former )?"
                    r"(?:study|report|paper|authors)\b(?! (?:that|which|of|by|in which|from|on|where)\b)",
     "name the source (Author et al., year) with its citation"),
    ("bare-count", r"\bthe (?:other |remaining |same )?(?:two|three|four|five|six|seven|eight|nine|ten)\b"
                   r"(?! ?[A-Za-z(-])",
     "add the noun and where the set is defined (the four cascades in Scheme 3)"),
    # A69: a reported design told as a classification hides who did it and why.
    ("step-is-label", r"\b(?:step|stage|reaction) (?:of [^.,;]{0,60}? )?(?:is|was) an? "
                      r"(?:[a-z+-]+ ){0,2}(?:reduction|oxidation|isomerization|epimerization|"
                      r"phosphorylation|dephosphorylation|hydrolysis)\b",
     "name the study and state the choice as an action (Author et al. placed the reduction after ...)"),
]
SIG_RE = re.compile(r"\bsignificant(?:ly)?\b", re.I)
TEST_CUE_RE = re.compile(r"\b(?:p\s*[<=>]|P\s*[<=>]|t-test|ANOVA|Tukey|Student|Welch|CI\b|confidence|"
                         r"Mann|Wilcoxon|chi-square|F\(|n\s*=)", re.I)
HEDGE_RE = re.compile(r"\b(?:may|might|could|possibly|potentially|perhaps|probably|presumably|"
                      r"likely|appears? to|seems? to|suggests? that)\b", re.I)
RESP_RE = re.compile(r"\brespectively\b", re.I)
NUM_RE = re.compile(r"\d+(?:\.\d+)?")
HILO_RE = re.compile(r"\b(?:high|low|higher|lower|large|larger|small|smaller|good|better|poor)\b", re.I)
COMPARATOR_RE = re.compile(r"\b(?:than|versus|vs\.?|relative to|compared (?:with|to)|against|from)\b"
                           r"|\d", re.I)

STOP = set("""a an the and or but nor of in on at to for from by with without within into onto over
under between among across through during after before as is are was were be been being has have had
do does did can could may might will would should must shall this that these those such it its they
their them there here which who whom whose what when where while whereas because although though
since than then thus therefore however also not no only more most less least very both each any all
some other another same one two three first second third we our us i he she his her you your if
unless once per via about above below up down out off again further so too just still yet either
neither whether""".split())

# ------------------------------------------------------------- text utils ----


def split_sentences(text: str) -> list[str]:
    t = re.sub(r"\bet al\.", "et al", text)
    t = re.sub(r"\b(Fig|Figs|Eq|Eqs|No|vs|ca|approx|i\.e|e\.g|Table|Tables|Scheme|Suppl|Ref|Refs)\.",
               r"\1", t)
    t = re.sub(r"\b([A-Z][a-z]+ [A-Z])\.(?= [A-Z][a-z])", r"\1", t)  # initials: "Doe J. Smith"
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z(\[\"])", t)
    return [s.strip() for s in parts if len(s.split()) >= 4]


def stem(w: str) -> str:
    w = w.lower()
    for suf in ("ations", "ation", "ments", "ment", "ings", "ing", "ies", "ied", "ed", "es", "ly", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            w = w[: -len(suf)] + ("y" if suf in ("ies", "ied") else "")
            break
    return w[:-1] if w.endswith("e") and len(w) > 4 else w


def content_lemmas(sentence: str, limit: int | None = None) -> list[str]:
    toks = re.findall(r"[A-Za-z][A-Za-z0-9'\-]*", sentence)
    out: list[str] = []
    for tok in toks:
        parts = [tok] + (tok.split("-") if "-" in tok else [])
        for p in parts:
            if p.lower() in STOP or len(p) < 3:
                continue
            out.append(stem(p))
        if limit and len(out) >= limit:
            break
    return out


def opener_links_back(sent: str) -> bool:
    """A connective, subordinator or demonstrative+noun at the start counts as a stated link."""
    if CONN_INITIAL_RE.match(sent) or SUBORD_INITIAL_RE.match(sent):
        return True
    m = re.match(r"(This|These|Those|That|Such|Both|Each|The (?:latter|former|same|latter two))\s+(\w+)",
                 sent)
    if m and m.group(2).lower() not in BARE_VERBISH:
        return True
    return False


def bare_pronoun_open(sent: str) -> str | None:
    m = re.match(r"([A-Za-z]+)\b[,]?\s*([A-Za-z]*)", sent)
    if not m:
        return None
    w1, w2 = m.group(1).lower(), m.group(2).lower()
    if w1 in BARE_PRONOUN_OPEN:
        return m.group(1)
    if w1 in POSSESSIVE_OPEN and (w2 == "" or w2 in BARE_VERBISH):
        return m.group(1)
    if w1 in DEM_WORDS and w1 != "such":
        if sent.split()[0].endswith(",") or w2 == "" or w2 in BARE_VERBISH or w2 in STOP:
            return m.group(1)
    return None


def count_demonstratives(sent: str) -> int:
    n = 0
    toks = re.findall(r"[A-Za-z]+", sent)
    for i, t in enumerate(toks):
        lo = t.lower()
        nxt = toks[i + 1].lower() if i + 1 < len(toks) else ""
        if lo in ("this", "these", "those"):
            n += 1
        elif lo == "such" and nxt != "as":
            n += 1
        elif lo == "that" and nxt not in THAT_NOT_DEM and i > 0:
            n += 1
    return n


def vague_hits(sent: str) -> list[tuple[str, str]]:
    hits: list[tuple[str, str]] = []
    for vid, rx, fix in VAGUE:
        if vid == "significant":
            if SIG_RE.search(sent) and not TEST_CUE_RE.search(sent):
                hits.append((vid, fix))
        elif re.search(rx, sent, re.I):
            hits.append((vid, fix))
    if len(HEDGE_RE.findall(sent)) >= 2:
        hits.append(("hedge-stack", "one hedge per claim (A7); name the competing cause instead"))
    if RESP_RE.search(sent) and len(NUM_RE.findall(sent)) >= 4:
        hits.append(("respectively-chain", "split into two sentences or a table; at most two paired items"))
    for m in HILO_RE.finditer(sent):
        # anchored when a comparator or number appears in the same sentence
        if not COMPARATOR_RE.search(sent):
            hits.append(("unanchored-" + m.group(0).lower(), "name the comparator and give the number"))
            break
    return hits


# ------------------------------------------------------------- sections ----
KNOWN_HEADINGS = {
    "abstract", "introduction", "background", "materials and methods", "methods",
    "experimental", "experimental section", "results", "discussion", "results and discussion",
    "conclusion", "conclusions", "concluding remarks", "outlook", "perspectives",
    "future perspectives", "summary", "highlights", "keywords", "acknowledgements",
    "acknowledgments", "funding", "data availability", "author contributions",
    "credit authorship contribution statement", "declaration of competing interest",
    "supplementary material", "supplementary data", "appendix",
}
NUMBERED_HEADING_RE = re.compile(r"^(\d{1,2}(?:\.\d{1,2})*)\.?\s+[A-Z]")
QUANTITY_LINE_RE = re.compile(r"^\d+(?:\.\d+)?\s*(?:%|mM|M|g|mg|mL|L|h|min|U|rpm|°C)\b")
METHODS_RE = re.compile(r"method|experimental|materials", re.I)
HEADING_STYLE_RE = re.compile(r'<w:pStyle\s[^>]*w:val="(?:Heading|heading|Title|Subtitle)[^"]*"'
                              r"|<w:outlineLvl\s")


def heading_level(text: str, styled: bool = False) -> int:
    """0 = not a heading, 1 = top-level section, 2 = subsection."""
    t = text.strip()
    words = t.split()
    if not words or len(words) > 14:
        return 0
    m = NUMBERED_HEADING_RE.match(t)
    if (m and not re.search(r"[.!?:;,]$", t) and re.search(r"[A-Za-z]{3}", t)
            and not QUANTITY_LINE_RE.match(t)):
        return 1 if "." not in m.group(1) else 2
    if t.rstrip(".:").lower() in KNOWN_HEADINGS:
        return 1
    if styled and not re.search(r"[.!?]$", t):
        return 2
    return 0


def to_blocks(items: list[tuple[str, bool]], min_words: int) -> list[dict]:
    """items = [(paragraph text, has heading style)] -> prose blocks with their section.

    A block: {text, section, top, pos}; pos is the 0-based position inside the innermost
    heading block (0 = the paragraph that opens it). Captions are skipped without resetting
    pos; the reference list ends the scan."""
    out: list[dict] = []
    top = section = ""
    pos = 0
    for text, styled in items:
        para = re.sub(r"\s+", " ", text).strip()
        if not para:
            continue
        if re.fullmatch(r"(?:References|REFERENCES|Bibliography|Literature Cited)\s*", para):
            break
        lvl = heading_level(para, styled)
        if lvl:
            if lvl == 1:
                top = para
            section, pos = para, 0
            continue
        if re.match(r"(?:Fig|Figure|Table|Scheme|Supplementary)\b", para):
            continue
        if len(para.split()) >= min_words:
            out.append({"text": para, "section": section, "top": top, "pos": pos})
            pos += 1
    return out


def boundary_link(prev_text: str, text: str, common: set[str]) -> tuple[bool, str]:
    """Does the first sentence of `text` take up the paragraph before it? (A59)"""
    cur = split_sentences(text)
    prv = split_sentences(prev_text)
    if not cur or not prv:
        return True, "unparsed"
    s1 = cur[0]
    if opener_links_back(s1) or bare_pronoun_open(s1):
        return True, "linker"
    head = set(content_lemmas(s1)) - common
    ends: set[str] = set()
    for sent in prv[-2:]:
        ends.update(content_lemmas(sent))
    if head & (ends - common):
        return True, "takes up the close"
    if head & (set(content_lemmas(prv[0])) - common):
        return True, "takes up the topic"
    return False, "none"


def topic_return(text: str, common: set[str]) -> tuple[int, int]:
    """(later sentences sharing a content lemma with the first sentence, later sentences)."""
    sents = split_sentences(text)
    if len(sents) < 2:
        return 0, 0
    topic = set(content_lemmas(sents[0])) - common
    hit = sum(1 for sent in sents[1:] if topic & set(content_lemmas(sent)))
    return hit, len(sents) - 1


def common_lemmas(texts: list[str], share: float) -> set[str]:
    """Lemmas found in more than `share` of the paragraphs: the paper's own subject words.
    They tie every paragraph to every other one, so they cannot show a boundary link."""
    if len(texts) < 8:
        return set()
    df: dict[str, int] = {}
    for t in texts:
        for lem in set(content_lemmas(t)):
            df[lem] = df.get(lem, 0) + 1
    return {lem for lem, n in df.items() if n / len(texts) > share}


# ------------------------------------------------------------ paragraph ----


def analyse_paragraph(text: str, opts: dict) -> dict | None:
    sents = split_sentences(text)
    n = len(sents)
    if n < (1 if opts.get("structure") else 2):
        return None
    pool = len(POOL_RE.findall(text))
    budget = max(opts["connective_min"], math.ceil(opts["connective_rate"] * n))
    conn_over = max(0, pool - budget)

    bare = []
    multi = []
    pron = []
    vague: list[tuple[int, str, str]] = []
    for i, s in enumerate(sents):
        b = bare_pronoun_open(s)
        if b:
            bare.append((i, b))
        if count_demonstratives(s) >= 2:
            multi.append(i)
        if opts["pronouns"] and re.search(r"\b(?:its|their|they|them)\b", s, re.I):
            pron.append(i)
        for vid, fix in vague_hits(s):
            vague.append((i, vid, fix))

    # unlinked run
    unlinked_flags = [False] * n
    for k in range(1, n):
        prev = set(content_lemmas(sents[k - 1]))
        head = content_lemmas(sents[k], limit=8)
        shared = bool(prev.intersection(head))
        linked = shared or opener_links_back(sents[k]) or bool(bare_pronoun_open(sents[k]))
        unlinked_flags[k] = not linked
    runs = []
    cur = 0
    for k in range(1, n):
        if unlinked_flags[k]:
            cur += 1
        else:
            if cur >= opts["run_min"]:
                runs.append((k - cur, cur))
            cur = 0
    if cur >= opts["run_min"]:
        runs.append((n - cur, cur))

    score = (2 * len(bare) + 2 * len(multi) + len(pron) + len(vague) + 2 * conn_over
             + sum(3 + (ln - opts["run_min"]) for _, ln in runs))
    return {
        "sentences": n,
        "words": len(text.split()),
        "pool_connectives": pool,
        "budget": budget,
        "conn_over": conn_over,
        "bare_openers": [{"sentence": i + 1, "word": w} for i, w in bare],
        "multi_demonstrative": [i + 1 for i in multi],
        "pronoun_sentences": [i + 1 for i in pron],
        "vague": [{"sentence": i + 1, "id": v, "fix": f} for i, v, f in vague],
        "unlinked_runs": [{"first_sentence": a + 1, "length": ln} for a, ln in runs],
        "score": score,
        "text": text,
    }


# ------------------------------------------------------------------ I/O ----


def read_blocks(path: Path, min_words: int) -> list[dict]:
    if path.suffix.lower() == ".docx":
        import docx_text
        texts = docx_text.paragraphs(str(path), drop_superscript=True, keep_empty=True)
        xmls = docx_text._W_P.findall(docx_text.document_xml(str(path)))
        styled = ([bool(HEADING_STYLE_RE.search(x)) for x in xmls] if len(xmls) == len(texts)
                  else [False] * len(texts))
        items = list(zip(texts, styled))
    else:
        raw = path.read_text(encoding="utf-8", errors="replace")
        items = [(para, False) for para in re.split(r"\n\s*\n", raw)]
    return to_blocks(items, min_words)


def read_paragraphs(path: Path, min_words: int) -> list[str]:
    return [b["text"] for b in read_blocks(path, min_words)]


def load_profile(pid: str | None) -> tuple[list[str], dict]:
    if not pid:
        return [], {"pronouns": False}
    import paper_profile
    prof = paper_profile.load(pid)
    banned = [str(b) for b in prof.get("banned_constructions", []) or []]
    return banned, {"pronouns": any(re.search(r"pronoun|\bits\b|\btheir\b", b, re.I) for b in banned)}


def run(paras: list, opts: dict) -> dict:
    """paras = paragraph texts, or blocks from read_blocks() (needed for the structure pass)."""
    blocks = [b if isinstance(b, dict) else {"text": b, "section": "", "top": "", "pos": i}
              for i, b in enumerate(paras)]
    structure = bool(opts.get("structure"))
    common = (common_lemmas([b["text"] for b in blocks], opts.get("common_share", 0.25))
              if structure else set())
    rows = []
    for i, b in enumerate(blocks):
        r = analyse_paragraph(b["text"], opts)
        if not r:
            continue
        r["index"] = i + 1
        r["section"] = b["section"]
        r["boundary"] = "first" if b["pos"] == 0 else "n/a"
        r["drift"] = None
        r["thin"] = False
        if structure:
            # Methods paragraphs are separate procedures: none of the three applies there.
            # Each adds 1, so one paragraph-level candidate alone never reaches --min-score;
            # the candidate list at the end of the report shows every one of them.
            methods = bool(METHODS_RE.search(b["top"] or b["section"]))
            if b["pos"] > 0 and i > 0 and not methods:
                ok, how = boundary_link(blocks[i - 1]["text"], b["text"], common)
                r["boundary"] = how if ok else "BOUNDARY"
                if not ok:
                    r["score"] += 1
            hit, later = topic_return(b["text"], set())
            if (not methods and later >= opts.get("drift_min_later", 3)
                    and hit / later <= opts.get("drift_share", 0.25)):
                r["drift"] = {"returning": hit, "later": later}
                r["score"] += 1
            if r["sentences"] <= 2 and not methods:
                r["thin"] = True
                r["score"] += 1
        rows.append(r)
    outline = []
    for r in rows:
        sents = split_sentences(r["text"]) or [r["text"]]
        outline.append({"index": r["index"], "section": r["section"], "boundary": r["boundary"],
                        "sentences": r["sentences"], "words": r["words"],
                        "first": sents[0], "last": sents[-1]})
    rows.sort(key=lambda r: (-r["score"], r["index"]))
    flagged = [r for r in rows if r["score"] >= opts["min_score"]]
    scores = sorted(r["score"] for r in rows)

    def pct(q):
        return scores[min(len(scores) - 1, int(q * len(scores)))] if scores else 0

    return {
        "paragraphs": len(rows),
        "flagged": len(flagged),
        "flagged_pct": round(100 * len(flagged) / len(rows), 1) if rows else 0.0,
        "score_p50": pct(0.50), "score_p75": pct(0.75), "score_p90": pct(0.90), "score_max": scores[-1] if scores else 0,
        "boundaries": sum(1 for r in rows if r["boundary"] == "BOUNDARY"),
        "boundary_tested": sum(1 for r in rows if r["boundary"] not in ("first", "n/a")),
        "drifts": sum(1 for r in rows if r["drift"]),
        "thin": sum(1 for r in rows if r["thin"]),
        "rows": rows,
        "outline": outline,
    }


def print_outline(res: dict, with_last: bool) -> None:
    """Reverse outline (A60): read the first sentences alone; they should state the argument."""
    mark = {"first": "^", "BOUNDARY": "x", "n/a": " "}
    sec = None
    for o in res["outline"]:
        if o["section"] != sec:
            sec = o["section"]
            print("\n## " + (sec or "(no heading)"))
        print("  [%s] para %d (%d sentences, %d words)" % (mark.get(o["boundary"], "="), o["index"],
                                                           o["sentences"], o["words"]))
        print("      " + o["first"][:220])
        if with_last and o["sentences"] > 1:
            print("      ... " + o["last"][:220])
    print("\n^ opens its section   = takes up the paragraph before   x BOUNDARY: takes up nothing")
    print("outline: %d paragraphs, %d of %d tested boundaries unlinked"
          % (len(res["outline"]), res["boundaries"], res["boundary_tested"]))


def report(res: dict, banned: list[str], top: int, as_json: bool) -> None:
    if as_json:
        slim = dict(res)
        slim["rows"] = [{k: v for k, v in r.items() if k != "text"} for r in res["rows"]]
        slim["banned_constructions"] = banned
        print(json.dumps(slim, ensure_ascii=False, indent=1))
        return
    print("cohesion_lint: %d paragraphs parsed, %d flagged (%.1f%%); score p50 %s p75 %s p90 %s max %s"
          % (res["paragraphs"], res["flagged"], res["flagged_pct"], res["score_p50"],
             res["score_p75"], res["score_p90"], res["score_max"]))
    print("paragraph level: %d of %d tested boundaries unlinked, %d drifting, %d thin"
          % (res["boundaries"], res["boundary_tested"], res["drifts"], res["thin"]))
    if banned:
        print("profile banned constructions: " + " | ".join(banned))
    for r in res["rows"][:top]:
        if r["score"] == 0:
            break
        print("\n[para %d] score %d | %d sentences, %d words | connectives %d/%d%s"
              % (r["index"], r["score"], r["sentences"], r["words"], r["pool_connectives"], r["budget"],
                 " OVER" if r["conn_over"] else ""))
        print("  " + r["text"][:140].replace("\n", " ") + ("..." if len(r["text"]) > 140 else ""))
        for b in r["bare_openers"]:
            print("  BARE-DEM  s%d opens with bare '%s' (A35: write the noun)" % (b["sentence"], b["word"]))
        for s in r["multi_demonstrative"]:
            print("  MULTI-DEM s%d carries more than one demonstrative (A43)" % s)
        for s in r["pronoun_sentences"]:
            print("  PRONOUN   s%d its/their/they/them (profile bans back-referencing pronouns)" % s)
        for v in r["vague"]:
            print("  VAGUE     s%d [%s] -> %s" % (v["sentence"], v["id"], v["fix"]))
        for u in r["unlinked_runs"]:
            print("  UNLINKED  from s%d, %d consecutive sentences with no shared lemma and no linker"
                  % (u["first_sentence"], u["length"]))
        if r["boundary"] == "BOUNDARY":
            print("  BOUNDARY  s1 takes up nothing from the paragraph before it (A59: its close, its"
                  " limit, or a frame naming the new topic)")
        if r["drift"]:
            print("  DRIFT     %d of %d later sentences return to what s1 names (A58: is s1 the claim?)"
                  % (r["drift"]["returning"], r["drift"]["later"]))
        if r["thin"]:
            print("  THIN      %d sentence(s): does the paragraph finish the job its place assigns? (A58)"
                  % r["sentences"])
    cands = sorted((r for r in res["rows"] if r["boundary"] == "BOUNDARY" or r["drift"] or r["thin"]),
                   key=lambda r: r["index"])
    if cands:
        print("\nparagraph-level candidates (all of them, whatever the score; read with --outline):")
        for r in cands:
            tags = [t for t, on in (("BOUNDARY", r["boundary"] == "BOUNDARY"), ("DRIFT", r["drift"]),
                                    ("THIN", r["thin"])) if on]
            print("  para %-3d %-19s %s | %s" % (r["index"], "+".join(tags), (r["section"] or "-")[:32],
                                               r["text"][:70]))
    print("\nRESULT: %s (%d flagged of %d)" % ("FINDINGS" if res["flagged"] else "PASS",
                                              res["flagged"], res["paragraphs"]))


# ------------------------------------------------------------ self-test ----

def _run_self_test() -> bool:
    ok = True

    def check(name: str, cond: bool) -> None:
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + name)
        ok = ok and cond

    check("bare This verb", bare_pronoun_open("This indicates that the rate falls.") == "This")
    check("This + noun is not bare", bare_pronoun_open("This process lowers the rate.") is None)
    check("bare It", bare_pronoun_open("It also lowers the rate of the reaction.") == "It")
    check("bare They", bare_pronoun_open("They differ in rate and in yield here.") == "They")
    check("Their + noun is not bare",
          bare_pronoun_open("Their required productivities are 100 kg per kg.") is None)
    check("two demonstratives", count_demonstratives("These titers matched those of the control.") == 2)
    check("such as is not a demonstrative", count_demonstratives("Sugars such as glucose rose.") == 0)
    check("relative that is not a demonstrative",
          count_demonstratives("We found that the yield rose.") == 0)
    check("vague various", any(v == "various" for v, _ in vague_hits("Various enzymes were tested.")))
    check("bare source", any(v == "bare-source" for v, _ in
                             vague_hits("For glucose, the study suggested that the cells used maltose.")))
    check("defined source is clean", not any(v == "bare-source" for v, _ in vague_hits(
        "Maltose did not inhibit sucrase in the study that established this activity.")))
    check("this study is clean", not any(v == "bare-source" for v, _ in
                                         vague_hits("In this study the yield was 40%.")))
    check("bare count", any(v == "bare-count" for v, _ in vague_hits("Yields stay low across the four.")))
    check("count with noun is clean", not any(v == "bare-count" for v, _ in
                                              vague_hits("Of the four cascades, one was isolated.")))
    check("step is label", any(v == "step-is-label" for v, _ in vague_hits(
        "The final step of the lactate cascade is a reduction, and regeneration pulls it.")))
    check("action form is clean", not any(v == "step-is-label" for v, _ in vague_hits(
        "Author et al. placed the reduction of pyruvate after the isomerization step.")))
    check("significant without test", any(v == "significant" for v, _ in
                                          vague_hits("The increase was significant.")))
    check("significant with test is clean", not any(v == "significant" for v, _ in
                                                    vague_hits("The increase was significant (p < 0.01).")))
    check("hedge stack", any(v == "hedge-stack" for v, _ in
                             vague_hits("This may possibly reflect a lower uptake.")))
    check("unanchored high", any(v.startswith("unanchored") for v, _ in
                                 vague_hits("The titer was high in the reactor.")))
    check("anchored high is clean", not any(v.startswith("unanchored") for v, _ in
                                            vague_hits("The titer was higher than the control, 12 vs 9 mM.")))
    check("respectively chain", any(v == "respectively-chain" for v, _ in vague_hits(
        "Yields were 10, 20, 30 and 40% at 1, 2, 3 and 4 h, respectively.")))
    check("comma-so counted, so-that not",
          len(POOL_RE.findall("The pH fell, so growth stopped, so that we added base.")) == 1)
    check("connective opener links", opener_links_back("However, the rate fell sharply here."))
    check("stem merges plural", stem("enzymes") == stem("enzyme"))

    opts = {"connective_rate": 0.3, "connective_min": 2, "run_min": 3, "pronouns": False,
            "min_score": 3}
    plain = ("The reactor held 5 L. Cells were grown at 30 C. Glucose was fed at 2 g/L. "
             "Samples were taken hourly. Titers were measured by HPLC.")
    r = analyse_paragraph(plain, opts)
    check("plain sequencing is an UNLINKED run", r is not None and len(r["unlinked_runs"]) == 1)
    linked = ("The reactor held 5 L of culture. Because the culture was fed glucose, the cells grew "
              "quickly. Growth of the cells raised the oxygen demand. This demand was met by agitation.")
    r2 = analyse_paragraph(linked, opts)
    check("linked paragraph has no unlinked run", r2 is not None and not r2["unlinked_runs"])
    over = ("The yield fell, however, and the titer fell, therefore the cost rose. Thus the margin "
            "shrank. Moreover the volume rose. Consequently the price rose. Hence demand fell.")
    r3 = analyse_paragraph(over, opts)
    check("connective budget exceeded", r3 is not None and r3["conn_over"] >= 1)
    check("profile pronoun switch",
          bool(analyse_paragraph("The cell grew. Its titer rose in the tank. The tank held 5 L.",
                                 dict(opts, pronouns=True))["pronoun_sentences"]))
    check("short paragraph skipped", analyse_paragraph("Only one sentence here today.", opts) is None)

    check("numbered heading", heading_level("3.2 Effect of pH on the cascade") == 2)
    check("top-level heading", heading_level("2. Materials and methods") == 1)
    check("known heading", heading_level("Conclusions") == 1)
    check("sentence is not a heading", heading_level("The yield rose to 80% at pH 7.") == 0)
    check("quantity line is not a heading", heading_level("50 mM phosphate buffer") == 0)
    items = [("1. Introduction", False),
             ("Ethanol is released in large amounts by yeast fermentation of the "
              "feedstock. The fermentation broth carries acetate and glycerol beside the ethanol.", False),
             ("Fig. 1. A caption that must be skipped by the reader of blocks.", False),
             ("Acetate and glycerol in the broth inhibit the dehydrogenase that follows. "
              "Distillation removes both. The treated broth supports full "
              "conversion of ethanol.", False),
             ("Membrane reactors retain cofactors behind a charged film. Retention above 99% was "
              "reported for NADH at neutral pH. Loss per residence time stays below 1%.", False),
             ("2. Methods", False),
             ("Cells were grown at 30 C in a 5 L vessel. Samples were taken hourly.", False),
             ("References", False),
             ("Smith J. A long reference entry that must never be parsed as a paragraph of prose "
              "because the scan has ended at the heading above it.", False)]
    blocks = to_blocks(items, 10)
    check("blocks: captions and references dropped", len(blocks) == 4)
    check("blocks: position inside a section", [b["pos"] for b in blocks] == [0, 1, 2, 0])
    sopts = dict(opts, structure=True)
    by = {r["index"]: r for r in run(blocks, sopts)["rows"]}
    check("boundary: paragraph taking up the close is linked", by[2]["boundary"] != "BOUNDARY")
    check("boundary: unrelated paragraph is flagged", by[3]["boundary"] == "BOUNDARY")
    check("boundary: section opener is never tested", by[4]["boundary"] == "first")
    check("thin: two-sentence body paragraph", by[1]["thin"])
    check("thin: not counted in Methods", not by[4]["thin"])
    drift = ("Enzyme stability limits the process. Glucose was fed at 2 g/L. Samples were taken "
             "hourly. Titers were measured by HPLC. Agitation was held at 300 rpm.")
    check("drift: s1 topic never returns", run([drift], sopts)["rows"][0]["drift"] is not None)
    held = ("Enzyme stability limits the process. The enzyme lost half its activity in 2 h. "
            "Stability rose when glycerol was added. The stabilized enzyme ran for 10 h.")
    check("drift: s1 topic carried", run([held], sopts)["rows"][0]["drift"] is None)
    check("structure off keeps the sentence-level score",
          all(r["score"] == analyse_paragraph(r["text"], opts)["score"]
              for r in run(blocks, dict(opts))["rows"]))
    check("BLIND on empty input", run([], dict(opts))["paragraphs"] == 0)
    return ok


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", nargs="?", type=Path)
    ap.add_argument("--paper", help="paper profile id (banned_constructions switch extra checks)")
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument("--min-score", type=int, default=3)
    ap.add_argument("--connective-rate", type=float, default=0.30,
                    help="pooled connectives allowed per sentence (B6 published 0.18-0.20; A41 allows more)")
    ap.add_argument("--connective-min", type=int, default=2)
    ap.add_argument("--run-min", type=int, default=3, help="consecutive unlinked sentences to flag")
    ap.add_argument("--min-words", type=int, default=30)
    ap.add_argument("--outline", action="store_true",
                    help="reverse outline: first sentence of every paragraph, by section (A60)")
    ap.add_argument("--outline-last", action="store_true", help="with --outline, add each last sentence")
    ap.add_argument("--no-structure", action="store_true",
                    help="sentence-level checks only (no BOUNDARY / DRIFT / THIN)")
    ap.add_argument("--common-share", type=float, default=0.25,
                    help="a lemma in more than this share of paragraphs cannot show a boundary link")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)

    if a.self_test:
        return 0 if _run_self_test() else 1
    if not a.file or not a.file.exists():
        print("BLIND: input file missing", file=sys.stderr)
        return 2
    banned, extra = load_profile(a.paper)
    opts = {"connective_rate": a.connective_rate, "connective_min": a.connective_min,
            "run_min": a.run_min, "min_score": a.min_score, "structure": not a.no_structure,
            "common_share": a.common_share, **extra}
    paras = read_blocks(a.file, a.min_words)
    res = run(paras, opts)
    if res["paragraphs"] == 0:
        print("RESULT: BLIND (0 paragraphs parsed)")
        return 2
    if a.outline and not a.json:
        print_outline(res, a.outline_last)
        return 1 if res["boundaries"] else 0
    report(res, banned, a.top, a.json)
    return 1 if res["flagged"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
