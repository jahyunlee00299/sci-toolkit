"""Check that a prose edit changed no code, link, inline code, table row or digit token.

usage: python preserve_check.py BEFORE AFTER [BEFORE AFTER ...]
BEFORE is the unedited copy (e.g. `git show HEAD:FILE > FILE.before`), AFTER the edited file.
Exit 1 on any difference. Also checks that every '#anchor' link in AFTER still matches a heading slug.
"""
import re
import sys
from collections import Counter
from pathlib import Path


def slug(h):
    h = re.sub(r"[`*_\[\]()!:.,/&?'\"+<>=%]", "", h.strip().lower())
    return re.sub(r"\s", "-", h)


def parts(text):
    fences = re.findall(r"```.*?```", text, flags=re.S)
    no_fence = re.sub(r"```.*?```", " ", text, flags=re.S)
    return {
        "code fences": Counter(fences),
        "inline code": Counter(re.findall(r"`[^`\n]+`", no_fence)),
        "link targets": Counter(re.findall(r"\]\(([^)]+)\)", no_fence)),
        "bare urls": Counter(re.findall(r"https?://[^\s)>\]]+", no_fence)),
        "table rows": Counter(ln.strip() for ln in no_fence.splitlines() if ln.lstrip().startswith("|")),
        "digit tokens": Counter(re.findall(r"\d+(?:\.\d+)?", no_fence)),
    }


def main(args):
    if not args or len(args) % 2:
        sys.exit("usage: preserve_check.py BEFORE AFTER [BEFORE AFTER ...]")
    bad = 0
    for before, f in zip(args[::2], args[1::2]):
        old = Path(before).read_text(encoding="utf-8", errors="replace")
        new = Path(f).read_text(encoding="utf-8")
        po, pn = parts(old), parts(new)
        for k in po:
            if po[k] != pn[k]:
                lost, gained = po[k] - pn[k], pn[k] - po[k]
                print(f"DIFF {f} [{k}] lost={dict(list(lost.items())[:4])} gained={dict(list(gained.items())[:4])}")
                bad += 1
        heads = {slug(m) for m in re.findall(r"^#+\s+(.*)$", new, flags=re.M)}
        for a in re.findall(r"\]\(#([^)]+)\)", new):
            if a not in heads:
                print(f"ANCHOR {f}: #{a} matches no heading")
                bad += 1
        print(f"{'OK  ' if not bad else 'CHECK'} {f}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
