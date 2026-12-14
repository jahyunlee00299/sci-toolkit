"""Regression: concordance must FLAG(exit1) when Main says reversible+Haldane and
SI says irreversible+competitive inhibition (a reversible/irreversible mismatch), and pass
(exit0) when both agree. Builds minimal docx fixtures."""
import sys, os, subprocess, zipfile, tempfile
HERE=os.path.dirname(os.path.abspath(__file__))
CHK=os.path.join(HERE,"..","main_si_concordance.py")

def docx(tmp, body):
    ct='<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
    rels='<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'
    doc=f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>{body}</w:t></w:r></w:p></w:body></w:document>'
    with zipfile.ZipFile(tmp,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",ct); z.writestr("_rels/.rels",rels)
        z.writestr("word/document.xml",doc)

def run(m,s):
    p=subprocess.run([sys.executable,CHK,m,s],capture_output=True,text=True,
                     encoding="utf-8",errors="replace")
    return p.returncode

def test_concordance_flags_contradiction_and_passes_agreement():
    d=tempfile.mkdtemp()
    ok=True

    # case 1: contradiction (the typical bug shape)
    m1=os.path.join(d,"m1.docx"); s1=os.path.join(d,"s1.docx")
    docx(m1,"LDH was described by a reversible ordered Bi-Bi rate equation with a Haldane constraint.")
    docx(s1,"LDH follows an irreversible ordered Bi-Bi mechanism with competitive product inhibition.")
    rc1=run(m1,s1); print(f"  contradiction case exit={rc1} (expect 1)"); ok &= (rc1==1)

    # case 2: agreement
    m2=os.path.join(d,"m2.docx"); s2=os.path.join(d,"s2.docx")
    docx(m2,"LDH was described by a reversible ordered Bi-Bi rate equation with a Haldane constraint.")
    docx(s2,"LDH follows a reversible ordered Bi-Bi mechanism constrained by the Haldane relation.")
    rc2=run(m2,s2); print(f"  agreement case  exit={rc2} (expect 0)"); ok &= (rc2==0)

    print("REFUTE:", "PASS" if ok else "FAIL")
    assert ok
