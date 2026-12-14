"""Regression tests for range/list references in renumber_figures.

Failure shape: a renumbering rewrote only the number carrying the prefix, so
"Equations S2-S4" became "Equations S16-S4" -- a broken label.

Run: python test_range_refs.py   (exit 0 = all pass)
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import renumber_figures as R


def _wt(s: str) -> str:
    return f'<w:p><w:r><w:t xml:space="preserve">{s}</w:t></w:r></w:p>'


CASES = [
    ("Equations S2-S4 describe the balance",
     {'Eq_S2': 'Eq_S16', 'Eq_S3': 'Eq_S17', 'Eq_S4': 'Eq_S18'},
     "Equations S16-S18"),
    ("as shown in Figures S3-S5 and Table S2",
     {'Fig_S3': 'Fig_S1', 'Fig_S4': 'Fig_S2', 'Fig_S5': 'Fig_S3'},
     "Figures S1-S3"),
    ("Tables S1, S2 and S3 list the parameters",
     {'Table_S1': 'Table_S4', 'Table_S2': 'Table_S5', 'Table_S3': 'Table_S6'},
     "Tables S4, S5 and S6"),
    # en dash, not hyphen
    ("see Figures S3\u2013S5",
     {'Fig_S3': 'Fig_S9', 'Fig_S4': 'Fig_S10', 'Fig_S5': 'Fig_S11'},
     "Figures S9\u2013S11"),
    # a single reference must not be touched by the range pass
    ("Fig. S7 alone stays put",
     {'Fig_S7': 'Fig_S4'},
     "Fig. S4"),
    # unmapped numbers inside a range stay as they are
    ("Figures S3-S5",
     {'Fig_S3': 'Fig_S1'},
     "Figures S1-S5"),
]


def main() -> int:
    failures = 0
    for text, mapping, expect in CASES:
        out, _ = R.apply_two_stage(_wt(text), mapping)
        got = re.search(r'<w:t[^>]*>(.*?)</w:t>', out).group(1)
        if expect not in got:
            print(f"FAIL {text!r}\n  got    {got!r}\n  expect {expect!r}")
            failures += 1
        else:
            print(f"PASS {text!r} -> {got!r}")
    print(f"\n{len(CASES) - failures}/{len(CASES)} passed")
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
