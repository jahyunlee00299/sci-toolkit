"""Tests for the bibliography wait in cwyw_guard (and its use by cwyw_update).

Regression for the earlier defect: CWYW returned while EndNote was still writing the reference
list, the document was saved 3 s later, and the file held formatted citations but no EN.REFLIST.
The wait must therefore (a) not return before the list exists AND the field count is stable,
(b) report a timeout instead of pretending, (c) tolerate a busy Word, (d) leave a document with
no citation alone, and the saved-file check must read the file on disk.

No Word, no EndNote: the document is a scripted fake and time is a counter.

Run:  python tests/test_cwyw_wait.py     or     python -m pytest tests/test_cwyw_wait.py
"""

import os
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import cwyw_guard as g  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


class _Code:
    def __init__(self, text):
        self.Text = text


class _Field:
    def __init__(self, code):
        self.Code = _Code(code)


class _Fields:
    def __init__(self, codes):
        self._f = [_Field(c) for c in codes]
        self.Count = len(self._f)

    def __iter__(self):
        return iter(self._f)


class FakeDoc:
    """script(t) -> list of field codes visible at fake time t, or an Exception to raise."""

    def __init__(self, clock, script):
        self.clock, self.script = clock, script
        self.polls = 0

    @property
    def Fields(self):
        self.polls += 1
        r = self.script(self.clock.t)
        if isinstance(r, Exception):
            raise r
        return _Fields(r)


CITE = " ADDIN EN.CITE "
LIST = " ADDIN EN.REFLIST "


def run(script, **kw):
    clock = Clock()
    doc = FakeDoc(clock, script)
    ok, n, waited = g.wait_for_bibliography(doc, sleep=clock.sleep, clock=clock.now, **kw)
    return ok, n, waited, doc, clock


def test_not_ready_while_the_list_is_still_being_written():
    # citations are there from t=0; the list appears at t=40 (a 3 s save would have lost it)
    ok, n, waited, doc, clock = run(lambda t: [CITE] * 90 + ([LIST] if t >= 40 else []),
                                    poll=3, stable_for=10)
    assert ok and n == 91
    assert waited >= 40 + 10, waited          # not before the list exists, not before it is stable
    assert waited < 40 + 10 + 6               # and not much longer than that


def test_waits_while_the_field_count_is_still_changing():
    # the list exists at once, but fields keep arriving until t=30
    ok, n, waited, _, _ = run(lambda t: [CITE] * (20 + int(min(t, 30))) + [LIST], poll=3, stable_for=10)
    assert ok and n == 20 + 30 + 1
    assert waited >= 30 + 10 - 3, waited


def test_times_out_instead_of_returning_ok():
    ok, _, waited, _, _ = run(lambda t: [CITE] * 50, timeout=60, poll=3)
    assert not ok and 60 <= waited < 66


def test_a_busy_word_is_retried():
    ok, n, _, doc, _ = run(lambda t: RuntimeError("busy") if t < 9 else [CITE, LIST], poll=3, stable_for=10)
    assert ok and n == 2


def test_document_without_citations_returns_at_once():
    ok, n, waited, doc, _ = run(lambda t: ["PAGE", "TOC"])
    assert ok and waited == 0 and doc.polls <= 2   # one census (it reads Fields twice)


def test_saved_file_is_read_from_disk():
    d = tempfile.mkdtemp()
    for name, xml, want in (("with.docx", "<w:instrText> ADDIN EN.REFLIST </w:instrText>", True),
                            ("without.docx", "<w:instrText> ADDIN EN.CITE </w:instrText>", False)):
        p = os.path.join(d, name)
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("word/document.xml", "<w:document>%s</w:document>" % xml)
        assert g.saved_has_reflist(p) is want, name


def test_cwyw_update_routes_through_the_wait():
    """The wait is not dead code: cwyw_update must call it and exit 5 when the file has no list."""
    src = open(os.path.join(os.path.dirname(HERE), "cwyw_update.py"), encoding="utf-8").read()
    assert "cwyw_guard.wait_for_bibliography(" in src
    assert "cwyw_guard.saved_has_reflist(" in src
    assert "verdict = 5" in src


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("  [PASS] %s" % name)
            except AssertionError as exc:
                fails += 1
                print("  [FAIL] %s  %r" % (name, exc))
    print("\n%d failure(s)" % fails)
    sys.exit(1 if fails else 0)
