"""qc_text.py - text rules of poster_qc: claim lexicon (Q08), terms/typos (Q08t), privacy (Q09), placeholders (Q12)."""
from __future__ import annotations

import json
import re
from pathlib import Path

LEX_PATH = Path(__file__).resolve().parents[1] / "presets" / "lexicon.json"
# Korean mobile, also the international form that drops the leading 0 (+82-10-...). Lab landlines (+82-2-...) stay clean.
MOBILE_RE = re.compile(r"(?<![\d])(?:\+?82[-. ]?)?0?1[016789][-. ]?\d{3,4}[-. ]?\d{4}(?!\d)")
PERSONAL_MAIL_RE = re.compile(r"[\w.+-]+@(?:gmail\.com|naver\.com|daum\.net|hanmail\.net|kakao\.com|outlook\.com|hotmail\.com|yahoo\.\w+)", re.I)
PLACEHOLDER_RE = re.compile(r"\bTODO\b:?|\bLorem\b|\bipsum\b|\bXX+\b|\?\?|\[citation\]|\[insert[^\]]*\]|\bTBD\b|\bFIXME\b", re.I)
PATENT_RE = re.compile(r"\b(?:US|EP|WO|KR)\s?\d{6,}")
DISCLAIMER_MARKERS = ("not a legal opinion", "법적 의견이 아", "법률 자문이 아", "법률 의견이 아")
SENT_SPLIT = re.compile(r"(?<=[.!?。])\s+|\n+")

_LEX = None


def lexicon() -> dict:
    global _LEX
    if _LEX is None:
        _LEX = json.loads(LEX_PATH.read_text(encoding="utf-8"))
    return _LEX


def sentences(text: str) -> list[str]:
    return [s for s in SENT_SPLIT.split(text) if s.strip()]


def lexicon_findings(text: str, lexicons) -> list[dict]:
    """Claim/style lexicon with anchoring and a negation guard (guarded CRIT entries downgrade to INFO when negated)."""
    lex = lexicon()
    neg = re.compile(lex["negation_pattern"])
    win = int(lex.get("negation_window_chars", 12))
    out = []
    for ent in lex["entries"]:
        if ent["lexicon"] not in lexicons:
            continue
        pat = re.compile(ent["pattern"])
        unl = re.compile(ent["unless"]) if ent.get("unless") else None
        for s in sentences(text):
            for m in pat.finditer(s):
                if unl and unl.search(s):
                    continue
                sev = ent["severity"]
                if ent.get("guard") and neg.search(s[max(0, m.start() - win): m.end() + win].replace(m.group(0), "", 1)):
                    sev = "INFO"
                out.append({"rule": ent["id"], "sev": sev, "match": m.group(0), "suggest": ent["suggest"], "ctx": s.strip()[:90]})
    return out


def _lev1(a: str, b: str) -> bool:
    """True when the edit distance of a and b is exactly 1."""
    if abs(len(a) - len(b)) > 1 or a == b:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    s, l = (a, b) if len(a) < len(b) else (b, a)
    i = 0
    while i < len(s) and s[i] == l[i]:
        i += 1
    return s[i:] == l[i + 1:]


def term_findings(text: str) -> list[dict]:
    """Domain-term typos (edit distance 1 to a known genus/term, e.g. Escherchia, hydrolyss) and truncated tokens
    ('ferma.' left behind by a merge). Inflections of a known term are not typos."""
    lex = lexicon()
    terms = lex["known_terms"]
    ok = set(t.lower() for t in lex.get("known_ok", []))
    abbr = set(lex["abbrev_ok"])
    out, seen = [], set()
    for tok in re.findall(r"[A-Za-z]{8,}", text):
        low = tok.lower()
        if low in seen or low in ok:
            continue
        seen.add(low)
        for term in terms:
            tl = term.lower()
            if low == tl or low.startswith(tl) or tl.startswith(low) or low[0] != tl[0]:
                continue
            if _lev1(low, tl):
                out.append({"rule": "Q08t:typo", "sev": "WARN", "match": tok, "suggest": f"did you mean '{term}'?", "ctx": tok})
                break
    for m in re.finditer(r"\b([A-Za-z]{4,})\.(?=\s|$)", text):
        tok = m.group(1).lower()
        if tok in abbr:
            continue
        if len(tok) >= 5 and any(len(t) >= len(tok) + 3 and (t.lower().startswith(tok) or _lev1(tok, t.lower()[:len(tok)])) for t in terms):
            out.append({"rule": "Q08t:truncated", "sev": "WARN", "match": m.group(0),
                        "suggest": "sentence ends in a truncated word (merge residue after tracked changes?)", "ctx": text[max(0, m.start() - 30): m.end() + 10].replace("\n", " ")})
    return out


def privacy_findings(text: str, redact=()) -> list[dict]:
    out = []
    for m in MOBILE_RE.finditer(text):
        out.append({"rule": "Q09:mobile", "sev": "CRIT", "match": m.group(0), "suggest": "use the lab phone, never a personal mobile"})
    for m in PERSONAL_MAIL_RE.finditer(text):
        out.append({"rule": "Q09:personal-mail", "sev": "WARN", "match": m.group(0), "suggest": "use the lab address"})
    for name in redact:
        if name and re.search(re.escape(name), text, re.I):
            out.append({"rule": "Q09:redact", "sev": "WARN", "match": name, "suggest": "a name passed with --redact appears on the poster"})
    return out


def placeholder_findings(text: str) -> list[dict]:
    return [{"rule": "Q12", "sev": "CRIT", "match": m.group(0), "suggest": "fill or remove before export"} for m in PLACEHOLDER_RE.finditer(text)]
