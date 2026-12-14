"""Regression: nomenclature_lint.py's new EQ_unit_case / EQ_kcat_case rules
must FLAG a real docx whose <m:oMath> equation carries the two real defect
shapes caught only by manual <m:t> reading:
  1. capital 'S' where 's' (seconds) is meant, mt sequence
     ['(', 'S', '-1', '∙', 'mM', '-1'] (S=siemens vs required s=seconds).
  2. 'K_cat' (capital K, via m:sSub base='K' + subscript='cat') where
     lowercase k is required.
and must NOT flag a clean equation (k_cat / kcat, lowercase) as either.

Builds its own minimal docx fixtures via zipfile (same pattern as
test_main_si_concordance.py) -- no external files
needed. Plain-script shape: print() + `ok &= (...)` + sys.exit(0/1), run via
`python test_eq_nomenclature_rules.py`.

NOTE: the body runs at import time so `pytest` collects the single test_eq_nomenclature_rules()
below; running the file directly still exits 0/1.
"""
import sys, os, subprocess, zipfile, tempfile
sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__))
LINT = os.path.join(HERE, "..", "nomenclature_lint.py")

CT = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
RELS = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'


def build(tmp, oMath_inner):
    """oMath_inner: raw XML placed inside a single <m:oMathPara><m:oMath>...</m:oMath></m:oMathPara>
    in its own paragraph, with a plain-text paragraph before and after."""
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
           'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
           '<w:body>'
           '<w:p><w:r><w:t>Kinetic parameters were determined as follows.</w:t></w:r></w:p>'
           '<w:p><m:oMathPara><m:oMath>' + oMath_inner + '</m:oMath></m:oMathPara></w:p>'
           '<w:p><w:r><w:t>End of section.</w:t></w:r></w:p>'
           '</w:body></w:document>')
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CT)
        z.writestr("_rels/.rels", RELS)
        z.writestr("word/document.xml", doc)


def run(path):
    p = subprocess.run([sys.executable, LINT, path, "--json"], capture_output=True,
                        text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout, p.stderr


ok = True
d = tempfile.mkdtemp()

# --- Case 1: real defect shape -- capital 'S' unit exponent + 'K_cat' capital K,
#     combined in one equation like a real kcat/KM-with-units expression.
defect_omath = (
    '<m:sSub><m:e><m:r><m:t>K</m:t></m:r></m:e><m:sub><m:r><m:t>cat</m:t></m:r></m:sub></m:sSub>'
    '<m:r><m:t> (</m:t></m:r><m:r><m:t>S</m:t></m:r><m:r><m:t>-1</m:t></m:r>'
    '<m:r><m:t>&#8729;</m:t></m:r><m:r><m:t>mM</m:t></m:r><m:r><m:t>-1</m:t></m:r><m:r><m:t>)</m:t></m:r>'
)
p_defect = os.path.join(d, "defect.docx")
build(p_defect, defect_omath)
rc, out, err = run(p_defect)
print(f"  [defect] nomenclature_lint.py exit={rc}")
print(f"  [defect] stdout={out}")
if err.strip():
    print(f"  [defect] stderr={err}")
has_unit_case = '"EQ_unit_case"' in out and out.count('"detail"') >= 1
# Parse JSON properly instead of substring-only checks.
import json as _json
report = _json.loads(out)
eq_unit_hits = report["findings"]["EQ_unit_case"]
eq_kcat_hits = report["findings"]["EQ_kcat_case"]
print(f"  [defect] EQ_unit_case hits={len(eq_unit_hits)} EQ_kcat_case hits={len(eq_kcat_hits)}")
ok &= (len(eq_unit_hits) >= 1)
ok &= (len(eq_kcat_hits) >= 1)
# paragraph attribution: both should land on para index 1 (the equation's own paragraph)
if eq_unit_hits:
    ok &= (eq_unit_hits[0]["para"] == 1)
if eq_kcat_hits:
    ok &= (eq_kcat_hits[0]["para"] == 1)

# --- Case 2: clean equation (kcat lowercase k, seconds already lowercase s) --
#     must NOT fire either rule.
clean_omath = (
    '<m:sSub><m:e><m:r><m:t>k</m:t></m:r></m:e><m:sub><m:r><m:t>cat</m:t></m:r></m:sub></m:sSub>'
    '<m:r><m:t> (</m:t></m:r><m:r><m:t>s</m:t></m:r><m:r><m:t>-1</m:t></m:r>'
    '<m:r><m:t>&#8729;</m:t></m:r><m:r><m:t>mM</m:t></m:r><m:r><m:t>-1</m:t></m:r><m:r><m:t>)</m:t></m:r>'
)
p_clean = os.path.join(d, "clean.docx")
build(p_clean, clean_omath)
rc2, out2, err2 = run(p_clean)
print(f"  [clean]  nomenclature_lint.py exit={rc2}")
report2 = _json.loads(out2)
eq_unit_hits2 = report2["findings"]["EQ_unit_case"]
eq_kcat_hits2 = report2["findings"]["EQ_kcat_case"]
print(f"  [clean]  EQ_unit_case hits={len(eq_unit_hits2)} EQ_kcat_case hits={len(eq_kcat_hits2)}")
ok &= (len(eq_unit_hits2) == 0)
ok &= (len(eq_kcat_hits2) == 0)

# --- Case 3: false-positive regression -- an SI-style equation whose
#     ONLY capital-S-digit token is its own numbering label "#(S<N>)" (e.g.
#     "#(S4)#" or "#(S19),") must NOT fire EQ_unit_case. An
#     unfixed rule would fire on every numbered equation of this shape,
#     none of which is a real defect --
#     the fallback flattened-text regex could not tell an equation's own
#     "#(S4)" label apart from a genuine "S-1" unit exponent.
label_only_omath = (
    '<m:r><m:t>k</m:t></m:r><m:r><m:t>=</m:t></m:r><m:r><m:t>1</m:t></m:r>'
    '<m:r><m:t>#(S4)#</m:t></m:r>'
)
p_label = os.path.join(d, "label_only.docx")
build(p_label, label_only_omath)
rc3, out3, err3 = run(p_label)
print(f"  [label]  nomenclature_lint.py exit={rc3}")
report3 = _json.loads(out3)
eq_unit_hits3 = report3["findings"]["EQ_unit_case"]
print(f"  [label]  EQ_unit_case hits={len(eq_unit_hits3)} (expect 0 -- '#(S4)#' is a label, not a unit)")
ok &= (len(eq_unit_hits3) == 0)

# A REAL "S-1" unit-exponent defect that happens to sit in the SAME equation
# as a numbering label must still fire -- the label exclusion must not blind
# the rule to a genuine adjacent defect.
label_plus_defect_omath = (
    '<m:r><m:t>(</m:t></m:r><m:r><m:t>S</m:t></m:r><m:r><m:t>-1</m:t></m:r>'
    '<m:r><m:t>)</m:t></m:r><m:r><m:t>#(S4)#</m:t></m:r>'
)
p_both = os.path.join(d, "label_plus_defect.docx")
build(p_both, label_plus_defect_omath)
rc4, out4, err4 = run(p_both)
print(f"  [label+defect] nomenclature_lint.py exit={rc4}")
report4 = _json.loads(out4)
eq_unit_hits4 = report4["findings"]["EQ_unit_case"]
print(f"  [label+defect] EQ_unit_case hits={len(eq_unit_hits4)} (expect >=1 -- real 'S-1' defect must still fire)")
ok &= (len(eq_unit_hits4) >= 1)

print("REFUTE:", "PASS" if ok else "FAIL")


def test_eq_nomenclature_rules():
    assert ok


if __name__ == "__main__":
    sys.exit(0 if ok else 1)
