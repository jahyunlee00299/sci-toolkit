#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""magic_number_lint.py — flag hand-tuned coordinates in figure scripts.

WHY
---
A figure script's spacing should come from a RULE — derived from a measured
label width, a box height, a grid pitch. A number that exists only because
someone rendered, looked, nudged it, and rendered again is a different thing:
it is fitted to one specific string at one specific size, and it silently
breaks the moment that string changes. Comments in a figure repo are an audit
trail of exactly that, and the same defect classes recur.

The strongest evidence is that the code CONFESSES. Comments read "measured",
"rendered and looked", "tried X, reverted", "0.45 -> 0.75".
Those are honest, and they are also the signature of the anti-pattern: each one
marks a constant reached by trial rather than derivation.

So this linter does not try to judge whether a float is "magic" in the abstract
— that produces false positives on every legitimate ratio. It looks for the
three shapes that actually preceded a defect here:

  M1  a numeric literal on a line whose comment admits it was tuned
      ("measured", "rendered and looked", "tried", "->" between two numbers)
  M2  a REVISION TRAIL — a comment showing a constant being changed from one
      value to another ("0.45 -> 0.75", "2.05 -> 2.35"). One revision is
      information; three in one file is a constant that has never held still.
  M3  a bare offset added to or subtracted from a measured quantity
      (`theme.text_box(...)[1] + 0.28`, `y0 - 0.30`), which is the exact form
      that put labels on strokes repeatedly in figure scripts.

Every finding is ADVISORY and names what to do instead: derive the number, or
record why it cannot be derived. A finding is not automatically a bug — some
constants are genuinely design decisions (a 7 pt floor, a 190 mm width). The
point is to make the author say which it is.

    python magic_number_lint.py <file.py> [more.py ...]
    python magic_number_lint.py --repo <dir>      # every render_*.py under it
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# A comment that admits the number was reached by trial rather than derivation.
# Hangul entries are detection patterns for Korean-language comments (measured / eyeballed / adjusted).
TUNED_MARKERS = (
    '실측', '측정', 'rendered and looked', 'measured', 'tried', 'reverted',
    'eyeball', '눈으로', '조정', 'tune', 'tuned', 'nudge',
)

# "0.45 -> 0.75", "2.05 → 2.35", "20.4 -> 20.25"
REVISION_RE = re.compile(
    r'(?<![\w.])(\d+\.\d+|\d+)\s*(?:->|→|~>)\s*(\d+\.\d+|\d+)(?![\w.])')

# a bare literal added to / subtracted from something measured
MEASURED_OFFSET_RE = re.compile(
    r'(text_box|get_window_extent|get_size_inches|\bbbox\b|_bb\b)'
    r'[^\n]{0,80}?[-+]\s*(\d+\.\d+)')

# A literal used as a coordinate, offset, pad, span or fraction.
# 🔴 the identifier is matched LOOSELY on purpose. An over-anchored
# name pattern such as \b(?:x|y|pad|...)\w* misses prefixed or suffixed names
# (_PAD_X, label_pad, y_lab). A linter that cannot
# see the offenders reports "clean", which is worse than no linter: it is false
# confidence, the exact failure this whole exercise is about. Verified against
# real-style lines before use.
COORD_LITERAL_RE = re.compile(
    r'(?i)[\w.]*(?:x|y|pad|gap|off|depth|span|frac|dy|dx|rx|ry|clear|trim|'
    r'pitch|margin|inset|w|h)\w*\s*=\s*\(?\s*(-?\d+\.\d+)(?![\w.])')

# a literal multiplying / offsetting an already-computed quantity
DERIVED_TWEAK_RE = re.compile(
    r'=\s*[\w.\[\]()]+\s*[-+*]\s*(?:[\w.\[\]()]+\s*\*\s*)?(-?\d+\.\d+)(?![\w.])')

# numbers that are conventions, not tuning — never flag these
EXEMPT_VALUES = {
    '0.0', '1.0', '0.5', '2.0', '7.0',      # identity/half/the pt floor
    '190.0', '190', '140', '90',            # journal column widths (mm)
    '300', '600',                           # dpi
    '25.4', '72.0', '72',                   # unit conversions
}

EXEMPT_LINE_MARKERS = (
    'journal', 'Elsevier', 'ACS', 'dpi', 'mm', 'floor', 'spec',
    'FIG_W', 'DERIVED', 'derived from', 'measured width of',
)


class Finding:
    def __init__(self, path, lineno, rule, text, hint):
        self.path, self.lineno = path, lineno
        self.rule, self.text, self.hint = rule, text.strip(), hint

    def __str__(self):
        return (f'{self.path}:{self.lineno}: {self.rule}\n'
                f'    {self.text[:100]}\n'
                f'    -> {self.hint}')


def lint_file(path: Path):
    out = []
    try:
        lines = path.read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError:
        return out

    revisions = []
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped or stripped.startswith('#!'):
            continue

        low = line.lower()
        exempt = any(m.lower() in low for m in EXEMPT_LINE_MARKERS)

        # M2 — a revision trail
        for m in REVISION_RE.finditer(line):
            revisions.append((i, m.group(0)))

        # M1 — a literal in the CODE that a nearby comment admits was tuned.
        # 🔴 the comment is usually on its OWN line above the constant, not
        # trailing it — that is how this codebase writes ("0.45 -> 0.75 ..." then
        # the number two lines down). Looking only at trailing comments found
        # zero of the offenders the audit had already named by hand, so the
        # window looks back over the preceding comment block.
        code, _, trailing = line.partition('#')
        if not code.strip():
            continue                      # comment-only line: not the constant
        lit = COORD_LITERAL_RE.search(code) or DERIVED_TWEAK_RE.search(code)
        if lit and lit.group(1) not in EXEMPT_VALUES and not exempt:
            window = [trailing]
            j = i - 2                     # walk back over the comment block
            while j >= 0 and len(window) < 12:
                prev = lines[j].strip()
                if prev.startswith('#'):
                    window.append(prev)
                    j -= 1
                    continue
                break
            if any(mk in ' '.join(window) for mk in TUNED_MARKERS):
                out.append(Finding(
                    path, i, 'M1 tuned-literal', line,
                    'a comment on or above this line says it was reached by '
                    'looking. Derive it from the thing it must clear (a '
                    'measured width, a box height, a grid pitch), or record '
                    'why it cannot be derived.'))

        # M3 — a bare offset bolted onto a measured quantity
        m3 = MEASURED_OFFSET_RE.search(line)
        if m3 and m3.group(2) not in EXEMPT_VALUES and not exempt:
            out.append(Finding(
                path, i, 'M3 offset-on-measurement', line,
                f'{m3.group(2)} is added to a measured value. That is the exact '
                'shape that put labels on strokes repeatedly: the measurement '
                'moves, the constant does not. Express the clearance in the '
                "same terms as the thing it clears (the label's own height, "
                'the arc it must miss).'))

    # M2 is reported per file, because one revision is information and several
    # mean the constant has never held still.
    if len(revisions) >= 3:
        first = revisions[0]
        out.append(Finding(
            path, first[0], f'M2 revision-trail ({len(revisions)} rewrites)',
            '  '.join(r[1] for r in revisions[:6]),
            'these constants have been changed repeatedly. A number that needs '
            'a fourth revision is not a number, it is a missing rule — find '
            'what it is really a function of.'))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('files', nargs='*', type=Path)
    ap.add_argument('--repo', type=Path, help='lint every render_*.py under it')
    ap.add_argument('--quiet', action='store_true')
    args = ap.parse_args()

    targets = list(args.files)
    if args.repo:
        targets += sorted(args.repo.rglob('render_*.py'))
        targets += sorted(args.repo.rglob('schemelib/*.py'))
    if not targets:
        ap.error('give files or --repo')

    all_found = []
    for t in targets:
        all_found += lint_file(t)

    if not all_found:
        if not args.quiet:
            print(f'magic_number_lint: clean ({len(targets)} file(s))')
        return 0

    by_rule = {}
    for f in all_found:
        by_rule.setdefault(f.rule.split()[0], []).append(f)

    print(f'magic_number_lint: {len(all_found)} advisory finding(s) '
          f'in {len(targets)} file(s)\n')
    for rule in sorted(by_rule):
        print(f'── {rule} ' + '─' * (60 - len(rule)))
        for f in by_rule[rule]:
            print(f)
            print()
    print('ADVISORY. A finding is not automatically a bug — a 7 pt floor and a '
          '190 mm width are\ndesign decisions. The point is to make the author '
          'say which each one is.')
    return 0        # advisory: never fails a build


if __name__ == '__main__':
    sys.exit(main())
