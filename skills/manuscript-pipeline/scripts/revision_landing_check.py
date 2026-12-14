#!/usr/bin/env python
"""
Revision-landing check — did every edit the response letter PROMISED actually
land in the manuscript?

Why: a response letter states, for
each reviewer comment, what was changed ("[Revision: Section 2.4] We now ...").
Nothing verified that those sentences are really in the revised Main/SI. Reviewers
check exactly this, and a promise that silently failed to apply -- a find-replace
that reported hits but changed nothing (docx MUST 3-a), an edit made to the wrong
copy, a paragraph lost to a later accept-revisions -- reads as bad faith.

This is a DIFFERENT axis from linemap_ops.py sync-check:
  sync-check          : the quoted passage's line numbers + character formatting
                        still match the manuscript (are the CITATIONS current?)
  revision_landing    : the promised NEW text is present at all (did the EDIT happen?)
Run both; neither substitutes for the other.

READ-ONLY. zipfile + regex, no python-docx: paragraph.text silently drops
<w:ins> content, which would make a landed edit look missing. Tracked
changes are resolved here by taking the post-accept view (<w:del> removed,
<w:ins> kept), matching "what the reviewer will read".

Usage:
  python revision_landing_check.py <response.docx> <main.docx> [si.docx] [--json out.json]
  python revision_landing_check.py --self-test

  --marker RX   regex for the revision-block label (default matches
                "**[Revision: ...]**" and "[Revision: ...]")
  --min-sent N  ignore fragments shorter than N chars when a block is split into
                sentences (default 25) -- short clauses match by accident.

Exit codes:
  0 = every revision block found verbatim in the manuscript(s)
  1 = at least one block is missing or only partially present
  2 = error
"""
import sys, re, os, json, zipfile, argparse, unicodedata

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

W_T = re.compile(r"<w:t[^>]*>(.*?)</w:t>", re.S)
W_P = re.compile(r"<w:p[ >].*?</w:p>", re.S)
W_DEL = re.compile(r"<w:del\b.*?</w:del>", re.S)

DEFAULT_MARKER = r"^\*{0,2}\\?\[Revision:\s*(?P<label>.+?)\\?\]\*{0,2}(?P<body>.*)$"


def _unescape(s):
    return (s.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
             .replace("&quot;", '"').replace("&apos;", "'"))


# Extraction is delegated to docx_text.py — the single reader for this package.
# It was split out because copy-pasted docx_paragraphs() readers leaked raw
# markup into the analyzed text: `<w:t[^>]*>` also matches <w:tbl>, <w:tc>,
# <w:top>, so many paragraphs of a real document came back containing literal
# `<w:...>` strings. The local copy here had that bug and the &amp;-decoded-first
# bug; both are fixed centrally.
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import docx_text  # noqa: E402


def docx_paragraphs(path, **kw):
    """Paragraph plain-text in document order.

    Transparent pass-through to docx_text.paragraphs — kwargs are forwarded so a
    caller can select the superscript-stripped or equation-marked view without
    importing docx_text itself.
    """
    return docx_text.paragraphs(path, **kw)
def norm(s):
    """Fold away everything that differs between a letter and a manuscript
    without changing meaning: markup, smart quotes, dash flavors, spacing."""
    s = unicodedata.normalize("NFKC", s)
    for ch in (" ", " ", "​", "﻿"):
        s = s.replace(ch, "")
    s = s.replace(" ", " ")
    s = re.sub(r"\*+", "", s)          # markdown bold/italic from pandoc
    s = s.replace("\\", "")            # pandoc backslash escapes
    s = re.sub(r"\^([^^]*)\^", r"\1", s)   # superscript markup
    s = re.sub(r"~([^~]*)~", r"\1", s)     # subscript markup
    s = re.sub(r"[–—−‐‑]", "-", s)
    s = re.sub(r"[‘’ʼ]", "'", s)
    s = re.sub(r"[“”]", '"', s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def split_sentences(text, min_len):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text)
            if len(s.strip()) >= min_len]


# In a typical revision the only non-match among the
# blocks can be a letter writing "ordinary differential equation (ODE) integration"
# where the manuscript, having defined the abbreviation earlier, writes "ODE
# integration". Same edit, different surface. A response letter routinely expands
# an abbreviation on first use in its own document, so exact matching reports it
# as a failure and the real signal drowns in it.
#
# Fold "long form (ABBR)" down to "ABBR" on BOTH sides before comparing. Only the
# explicit "expansion + parenthesised abbreviation" shape is folded -- a bare
# differing word is still a genuine mismatch and must stay one.
#
# The expansion must actually SPELL the abbreviation: consume only as many
# preceding words as the abbreviation has letters, and require their initials to
# match. A plain `{1,6}` quantifier is far too greedy -- in practice it turned
# "function evaluated by ordinary differential equation (ODE)" into
# "function ODE", eating three real words and breaking the comparison.
ABBREV_DEF_RX = re.compile(r"((?:[A-Za-z][A-Za-z0-9'-]*\s+){1,10}?)\(([A-Z][A-Za-z0-9-]{1,9})\)")


def _initials_match(words, abbr):
    letters = [c for c in abbr if c.isalpha()]
    if len(words) != len(letters):
        return False
    return all(w[:1].lower() == c.lower() for w, c in zip(words, letters))


def fold_abbrev_defs(s):
    """Collapse "long form (ABBR)" -> "ABBR", but only where the words really
    are the expansion (initials line up); otherwise leave the text alone."""
    def repl(m):
        words = m.group(1).split()
        abbr = m.group(2)
        n = len([c for c in abbr if c.isalpha()])
        if n and len(words) >= n and _initials_match(words[-n:], abbr):
            return " ".join(words[:-n] + [abbr]) + (" " if words[:-n] else "")
        return m.group(0)
    return ABBREV_DEF_RX.sub(repl, s)


def relaxed(s):
    """Normalized form with abbreviation definitions collapsed."""
    return re.sub(r"\s+", " ", fold_abbrev_defs(s)).strip()


def extract_blocks(paragraphs, marker_rx):
    rx = re.compile(marker_rx, re.I)
    blocks = []
    for i, para in enumerate(paragraphs):
        m = rx.match(para.strip())
        if m:
            blocks.append({
                "index": len(blocks) + 1,
                "paragraph": i + 1,
                "label": m.group("label").strip(),
                "body": (m.groupdict().get("body") or "").strip(),
            })
    return blocks


def probe(body_norm, haystacks, min_len):
    """FULL if the whole body appears in one document; otherwise per-sentence.

    A sentence that matches only after abbreviation-definition folding is
    reported as FULL_RELAXED, not FULL -- the edit landed, but the letter and
    the manuscript word it differently, which a human may still want to see.
    """
    for name, hay in haystacks:
        if body_norm and body_norm in hay:
            return {"status": "FULL", "where": name, "missing": []}
    sents = split_sentences(body_norm, min_len)
    if not sents:
        return {"status": "EMPTY", "where": None, "missing": []}
    best = None
    for name, hay in haystacks:
        missing = [s for s in sents if s not in hay]
        if not missing:
            return {"status": "FULL", "where": name,
                    "found": len(sents), "total": len(sents), "missing": []}
        # second pass: abbreviation definitions folded on both sides
        hay_r = relaxed(hay)
        relaxed_hits = [s for s in missing if relaxed(s) in hay_r]
        still = [s for s in missing if s not in relaxed_hits]
        cand = {"status": "FULL_RELAXED" if not still else "PARTIAL",
                "where": name,
                "found": len(sents) - len(still),
                "total": len(sents),
                "missing": still,
                "relaxed_matches": relaxed_hits}
        if not still:
            return cand
        if best is None or len(still) < len(best["missing"]):
            best = cand
    if best and best["found"] == 0:
        best["status"] = "MISSING"
    return best


def run(response, targets, marker_rx, min_len):
    resp_paras = docx_paragraphs(response)
    blocks = extract_blocks(resp_paras, marker_rx)

    haystacks = []
    for path in targets:
        joined = norm(" ".join(docx_paragraphs(path)))
        haystacks.append((os.path.basename(path), joined))

    results = []
    for b in blocks:
        r = probe(norm(b["body"]), haystacks, min_len)
        b.update(r)
        results.append(b)
    return results


# ---------------------------------------------------------------- self-test
def _mkdocx(path, paragraphs):
    """Minimal but real .docx (the checker only reads word/document.xml)."""
    body = "".join(
        "<w:p><w:r><w:t xml:space='preserve'>%s</w:t></w:r></w:p>" %
        p.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        for p in paragraphs)
    doc = ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
           "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
           "<w:body>%s</w:body></w:document>" % body)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml",
                   "<?xml version='1.0'?><Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'/>")
        z.writestr("word/document.xml", doc)


def _run_self_test():
    import tempfile
    td = tempfile.mkdtemp()
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        print("  %s  %s%s" % ("PASS" if cond else "FAIL", name,
                              "" if cond else "   <- " + detail))
        if not cond:
            ok = False

    resp = os.path.join(td, "resp.docx")
    main = os.path.join(td, "main.docx")

    _mkdocx(resp, [
        "Reviewer 1, Comment 1",
        "**[Revision: Section 2.4]** We have added a control experiment at 30 mM.",
        "Reviewer 1, Comment 2",
        "**[Revision: Abstract]** The cascade achieves an E-factor of 3.00 g/g.",
        "**[Revision: Section 3.1]** This sentence was promised but never applied.",
    ])
    _mkdocx(main, [
        "Introduction text.",
        "We have added a control experiment at 30 mM.",
        # note: smart quotes / en-dash / superscript markup differences on purpose
        "The cascade achieves an E–factor of 3.00 g/g.",
        "Unrelated closing paragraph.",
    ])

    res = run(resp, [main], DEFAULT_MARKER, 25)
    check("3 revision blocks parsed", len(res) == 3, "got %d" % len(res))
    by = {r["label"]: r for r in res}
    check("landed block -> FULL",
          by.get("Section 2.4", {}).get("status") == "FULL",
          str(by.get("Section 2.4")))
    check("dash/typography normalized -> FULL",
          by.get("Abstract", {}).get("status") == "FULL",
          str(by.get("Abstract")))
    check("unapplied promise -> MISSING",
          by.get("Section 3.1", {}).get("status") == "MISSING",
          str(by.get("Section 3.1")))

    # a partially-applied block must not read as FULL
    resp2 = os.path.join(td, "resp2.docx")
    _mkdocx(resp2, [
        "**[Revision: Section 4]** First sentence definitely landed here. "
        "Second sentence was quietly dropped during editing.",
    ])
    _mkdocx(os.path.join(td, "main2.docx"),
            ["First sentence definitely landed here."])
    res2 = run(resp2, [os.path.join(td, "main2.docx")], DEFAULT_MARKER, 25)
    check("partial application -> PARTIAL",
          res2[0]["status"] == "PARTIAL" and res2[0]["found"] == 1,
          str(res2[0]))

    # abbreviation expansion must NOT read as a failure, but must stay visible.
    # Regression for a false positive on an
    # abbreviation expansion (letter "ordinary differential equation (ODE)
    # integration" vs manuscript "ODE integration").
    resp3 = os.path.join(td, "resp3.docx")
    main3 = os.path.join(td, "main3.docx")
    _mkdocx(resp3, [
        "**[Revision: Section 2.6]** The optimum was located by sequential "
        "least-squares programming because it is robust to noise in an objective "
        "function evaluated by ordinary differential equation (ODE) integration.",
    ])
    _mkdocx(main3, [
        "The optimum was located by sequential least-squares programming because "
        "it is robust to noise in an objective function evaluated by ODE integration.",
    ])
    res3 = run(resp3, [main3], DEFAULT_MARKER, 25)
    check("abbrev expansion -> FULL_RELAXED, not PARTIAL",
          res3[0]["status"] == "FULL_RELAXED", str(res3[0]["status"]))
    check("relaxed match is reported, not hidden",
          len(res3[0].get("relaxed_matches", [])) == 1, str(res3[0]))

    # a genuinely different word must still fail even with folding on
    main4 = os.path.join(td, "main4.docx")
    _mkdocx(main4, ["The optimum was located by a genetic algorithm because it "
                    "is robust to noise in an objective function evaluated by "
                    "ODE integration."])
    res4 = run(resp3, [main4], DEFAULT_MARKER, 25)
    check("folding does not mask a real difference",
          res4[0]["status"] in ("PARTIAL", "MISSING"), str(res4[0]["status"]))

    # exit code contract
    check("exit 1 when something is missing",
          any(r["status"] in ("MISSING", "PARTIAL") for r in res))
    check("exit 0 when all landed",
          all(r["status"] == "FULL"
              for r in run(resp, [main], DEFAULT_MARKER, 25)
              if r["label"] != "Section 3.1"))

    print("\n%s" % ("ALL PASS" if ok else "SELF-TEST FAILED"))
    return ok


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Verify each response-letter [Revision:] promise landed in the manuscript.")
    ap.add_argument("response", nargs="?", help="response letter .docx")
    ap.add_argument("targets", nargs="*", help="manuscript .docx (main, then SI)")
    ap.add_argument("--marker", default=DEFAULT_MARKER)
    ap.add_argument("--min-sent", type=int, default=25)
    ap.add_argument("--json")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)

    if args.self_test:
        return 0 if _run_self_test() else 1
    if not args.response or not args.targets:
        ap.print_help()
        return 2
    for p in [args.response] + args.targets:
        if not os.path.isfile(p):
            print("ERROR: not found: %s" % p, file=sys.stderr)
            return 2

    res = run(args.response, args.targets, args.marker, args.min_sent)

    print("Response : %s" % os.path.abspath(args.response))
    print("Targets  : %s" % ", ".join(os.path.basename(t) for t in args.targets))
    print("Revision blocks found: %d\n" % len(res))

    bad = 0
    for r in res:
        if r["status"] == "FULL":
            print("  [OK      ] #%-2d %-28s -> %s" % (r["index"], r["label"][:28], r["where"]))
        elif r["status"] == "FULL_RELAXED":
            print("  [OK~     ] #%-2d %-28s -> %s  (abbrev wording differs)"
                  % (r["index"], r["label"][:28], r["where"]))
            for s in r.get("relaxed_matches", [])[:2]:
                print("             LETTER: %s" % s[:130])
        elif r["status"] == "EMPTY":
            print("  [EMPTY   ] #%-2d %-28s (no body text after the label)"
                  % (r["index"], r["label"][:28]))
        else:
            bad += 1
            print("  [%-8s] #%-2d %-28s  %s/%s sentences present"
                  % (r["status"], r["index"], r["label"][:28],
                     r.get("found", 0), r.get("total", "?")))
            for s in r["missing"][:3]:
                print("             MISSING: %s" % s[:150])

    print("\nRESULT: %s (%d block(s) not fully landed)"
          % ("FAIL" if bad else "PASS", bad))

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"response": os.path.abspath(args.response),
                       "targets": [os.path.abspath(t) for t in args.targets],
                       "blocks": res}, fh, ensure_ascii=False, indent=2)

    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
