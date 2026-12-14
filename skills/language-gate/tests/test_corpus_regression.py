# lang-gate: skip-file  (test data carries seeded errors on purpose)
"""Regression: precision/recall on the shipped hand-written corpora must not fall below the
numbers pinned here. The corpora are small (about 220 seeded and 60 held-out lines, see
fixtures/); references/tool_evaluation.md explains the larger run they were modeled on.
Scoring: a seed is found when a WARNING-or-higher finding of the language overlaps its span;
every other finding is a false positive. The held-out file was written after the rule tables
were frozen and keeps a few context errors (로써/로서, 결재, 낳다) that no rule can cover, so its
Korean recall is below 1.0 by design."""
import json
from pathlib import Path

import pytest

from langgate import Options, check_text

FIX = Path(__file__).resolve().parent / "fixtures"


def score(items, lang, opts):
    tp = fp = n = 0
    for it in items:
        if it["lang"] != lang:
            continue
        flags = [(f.col, f.end) for f in check_text(it["text"], "md", "", opts)
                 if f.severity != "INFO" and f.category.startswith(lang + "-")]
        if it["span"]:
            n += 1
            a, b = it["span"]
            on = [x for x in flags if x[0] < b and x[1] > a]
            tp += bool(on)
            fp += len(flags) - len(on)
        else:
            fp += len(flags)
    return tp / max(tp + fp, 1), tp / max(n, 1), tp, fp, n


def load(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))["items"]


def has_codespell():
    try:
        import codespell_lib  # noqa: F401
        return True
    except ImportError:
        return False


def test_korean_rule_table_seeded():
    p, r, tp, fp, n = score(load("corpus_seeded.json"), "ko", Options(checks=("ko",)))
    assert n == 64 and p >= 0.99 and r >= 0.95, (p, r, tp, fp)


def test_korean_rule_table_heldout():
    p, r, tp, fp, n = score(load("corpus_heldout.json"), "ko", Options(checks=("ko",)))
    # 3 of the 26 held-out seeds are context errors outside the rule table's reach
    assert n == 26 and p >= 0.99 and r >= 0.85, (p, r, tp, fp)


def test_english_seeded():
    opts = Options(checks=("en",), en_dictionary=False)
    p, r, tp, fp, n = score(load("corpus_seeded.json"), "en", opts)
    assert n == 47
    if has_codespell():
        assert p >= 0.99 and r >= 0.95, (p, r, tp, fp)
    else:
        assert p >= 0.95 and r >= 0.40, (p, r, tp, fp)


def test_english_heldout():
    opts = Options(checks=("en",), en_dictionary=False)
    p, r, tp, fp, n = score(load("corpus_heldout.json"), "en", opts)
    if not has_codespell():
        pytest.skip("codespell not installed")
    assert n == 14 and p >= 0.99 and r >= 0.85, (p, r, tp, fp)


def test_hard_negatives_stay_clean():
    for name in ("corpus_seeded.json", "corpus_heldout.json"):
        for it in load(name):
            if it["kind"] == "hardneg":
                fs = [f for f in check_text(it["text"], "md", "", Options())
                      if f.severity != "INFO"]
                assert fs == [], (it["text"], [(f.token, f.rule) for f in fs])
