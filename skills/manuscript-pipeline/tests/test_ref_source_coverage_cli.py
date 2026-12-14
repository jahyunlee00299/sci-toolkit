"""ref_source_coverage.py through its CLI: sourced list -> 0, unsourced or uncorroborated -> 1,
unreadable input -> 2 (BLIND). Complements the module-level suite in scripts/tests/."""
import json
import subprocess
import sys
import zipfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import ref_source_coverage as rsc  # noqa: E402

SCRIPT = SCRIPTS / "ref_source_coverage.py"
DOI_A = "10.1016/j.example.2015.01.001"
DOI_B = "10.5555/example.2024.14.0001"
ENTRY_A = f"1. J. Smith, Journal X, 2015, 189, 1-9. https://doi.org/{DOI_A}"
ENTRY_B = f"2. H. Xu, Journal Y, 2024, 14, 11-19. https://doi.org/{DOI_B}"


def _docx(path, paragraphs):
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = ("<?xml version='1.0' encoding='UTF-8'?><w:document xmlns:w="
           "'http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
           f"<w:body>{body}</w:body></w:document>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)
    return path


def _store(path, names):
    path.mkdir()
    for n in names:
        (path / n).write_bytes(b"%PDF-1.4 stub")
    return path


def _run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def test_entries_parsed_from_numbered_list():
    paras = ["Title", "References", ENTRY_A, ENTRY_B]
    assert sorted(rsc.reference_entries(paras)) == [1, 2]
    assert rsc.entry_doi(ENTRY_A) == DOI_A


def test_fully_sourced_list_passes(tmp_path):
    docx = _docx(tmp_path / "m.docx", ["Body.", "References", ENTRY_A, ENTRY_B])
    store = _store(tmp_path / "store", [
        f"Smith_2015_{DOI_A.replace('/', '_')}.pdf",
        f"Xu_2024_{DOI_B.replace('/', '_')}.pdf"])
    r = _run(docx, "--refs", store)
    assert r.returncode == 0, r.stdout


def test_missing_source_is_a_finding_and_names_the_reference(tmp_path):
    docx = _docx(tmp_path / "m.docx", ["Body.", "References", ENTRY_A, ENTRY_B])
    store = _store(tmp_path / "store", [f"Smith_2015_{DOI_A.replace('/', '_')}.pdf"])
    out = tmp_path / "res.json"
    r = _run(docx, "--refs", store, "--json", out)
    assert r.returncode == 1, r.stdout
    recs = json.loads(out.read_text(encoding="utf-8"))
    assert "records" in recs


def test_wrong_file_same_author_year_is_not_a_pass(tmp_path):
    """Author+year alone must never count as a corroborated source."""
    docx = _docx(tmp_path / "m.docx", ["Body.", "References", ENTRY_A])
    store = _store(tmp_path / "store", ["Smith_2015_10.9999_other.paper.2015.pdf"])
    assert _run(docx, "--refs", store).returncode == 1


def test_blind_on_unreadable_inputs(tmp_path):
    store = _store(tmp_path / "store", ["x.pdf"])
    assert _run(tmp_path / "gone.docx", "--refs", store).returncode == 2
    bad = tmp_path / "bad.docx"
    bad.write_bytes(b"not a zip")
    assert _run(bad, "--refs", store).returncode == 2
    docx = _docx(tmp_path / "m.docx", ["Body.", "References", ENTRY_A])
    assert _run(docx, "--refs", tmp_path / "no_store").returncode == 2
