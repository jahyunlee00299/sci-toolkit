"""claim_gate.py, readout_gate.py, pdf_identity_check.py: each rule blocks its bad input and passes a clean one."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def _load(name):
    """Import a script by path. Importing must leave sys.stdout/sys.stderr the same objects (a script that
    re-wrapped .buffer used to close pytest's capture file on garbage collection)."""
    out, err = sys.stdout, sys.stderr
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert sys.stdout is out and sys.stderr is err
    return mod


claim_gate = _load("claim_gate")
readout_gate = _load("readout_gate")
pic = _load("pdf_identity_check")


def _run(script, *args, stdin=None):
    return subprocess.run([sys.executable, str(SCRIPTS / script), *args], input=stdin, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=60)


# ---------------- claim_gate ----------------

def _claim(**kw):
    base = dict(verdict="CONTRADICTED",
                repo_value=dict(measurand="titer", basis="w/v", scope="bench trial"),
                source_value=dict(measurand="titer", basis="w/v", scope="bench trial"),
                quote="the titer was 12 g/L", page="p.4")
    base.update(kw)
    return base


def test_claim_same_measurand_and_basis_passes():
    level, reasons = claim_gate.check_claim(_claim())
    assert level == "PASS" and reasons == ["all rules passed."]


def test_claim_measurand_mismatch_blocks_with_known_reason():
    c = _claim(source_value=dict(measurand="yield", basis="w/v", scope="bench trial"))
    level, reasons = claim_gate.check_claim(c)
    assert level == "BLOCK" and "R1" in reasons[0] and "titer (g/L) vs yield" in reasons[0]


def test_claim_missing_measurand_blocks():
    c = _claim(repo_value=dict(basis="w/v"))
    assert claim_gate.check_claim(c)[0] == "BLOCK"


def test_claim_basis_notation_difference_is_not_a_mismatch_but_real_one_is():
    ok = _claim(repo_value=dict(measurand="titer", basis="% w/v"), source_value=dict(measurand="titer", basis="w/v"))
    assert claim_gate.check_claim(ok)[0] == "PASS"
    bad = _claim(repo_value=dict(measurand="titer", basis="w/w"), source_value=dict(measurand="titer", basis="w/v"))
    level, reasons = claim_gate.check_claim(bad)
    assert level == "BLOCK" and reasons[0].startswith("R2")


def test_claim_scope_world_and_single_organism_block():
    comp_vs_proc = _claim(repo_value=dict(measurand="spec_activity", basis="w/v", scope="culture broth"),
                          source_value=dict(measurand="specific_activity", basis="w/v", scope="intact cells composition"))
    level, reasons = claim_gate.check_claim(comp_vs_proc)      # aliases spec_activity/specific_activity unify, worlds differ
    assert level == "BLOCK" and reasons[0].startswith("R1b")
    one_strain = _claim(source_value=dict(measurand="titer", basis="w/v", scope="E. coli strain K-12"),
                        repo_value=dict(measurand="titer", basis="w/v", scope="dehydrogenases"))
    level, reasons = claim_gate.check_claim(one_strain)
    assert level == "BLOCK" and reasons[0].startswith("R3")


def test_claim_absence_needs_two_places_searched():
    assert claim_gate.check_claim(dict(verdict="UNSUPPORTED", search_scope=["a.md"]))[0] == "CAUTION"
    assert claim_gate.check_claim(dict(verdict="UNSUPPORTED", search_scope=["a.md", "b.md"]))[0] == "PASS"


def test_claim_quote_locator_and_proximity():
    assert claim_gate.check_claim(_claim(quote=""))[0] == "BLOCK"
    assert claim_gate.check_claim(_claim(page=""))[0] == "CAUTION"
    sup = dict(verdict="SUPPORTED", quote="range 10-14 g/L", page="p.2", value_match=False)
    level, reasons = claim_gate.check_claim(sup)
    assert level == "BLOCK" and reasons[0].startswith("R6")
    assert claim_gate.check_claim(dict(sup, value_match=True))[0] == "PASS"


def test_claim_self_test_is_green_and_cli_exit_codes(tmp_path):
    assert claim_gate.self_test() == 0
    r = _run("claim_gate.py", "--self-test")
    assert r.returncode == 0 and "ALL 6 PASS" in r.stdout
    good = tmp_path / "good.json"
    good.write_text(json.dumps(_claim()), encoding="utf-8")
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([_claim(), _claim(quote="")]), encoding="utf-8")
    assert _run("claim_gate.py", "--check", str(good)).returncode == 0
    assert _run("claim_gate.py", "--check", str(bad)).returncode == 2        # worst verdict wins
    assert _run("claim_gate.py", "--check", str(tmp_path / "missing.json")).returncode == 2
    assert _run("claim_gate.py", stdin=json.dumps(_claim(quote=""))).returncode == 2   # stdin path


# ---------------- readout_gate ----------------

def test_readout_comparison_both_directions():
    assert readout_gate.evaluate({"comparison": {"lhs": 5, "rhs": 3, "claim": "lhs_exceeds"}})[0] == "PASS"
    assert readout_gate.evaluate({"comparison": {"lhs": 3, "rhs": 5, "claim": "lhs_exceeds"}})[0] == "BLOCK"
    assert readout_gate.evaluate({"comparison": {"lhs": 3, "rhs": 5, "claim": "bogus"}})[0] == "CAUTION"
    assert readout_gate.evaluate({"comparison": {"lhs": 1.0, "rhs": 1.01, "claim": "equal", "tol": 0.05}})[0] == "PASS"


def test_readout_table_axis_range_and_overlap():
    cols = lambda v: {"table_readout": {"columns": [
        {"name": "pH", "values": v, "plausible_min": 0, "plausible_max": 14}]}}
    assert readout_gate.evaluate(cols([6.5, 7.5]))[0] == "PASS"
    assert readout_gate.evaluate(cols([6.5, 37.0]))[0] == "BLOCK"            # a temperature read as pH
    no_range = {"table_readout": {"columns": [{"name": "x", "values": [1]}]}}
    assert readout_gate.evaluate(no_range)[0] == "CAUTION"


def test_readout_conversion_round_trip():
    ok = {"conversion": {"source_value": 2.0, "converted_value": 20.0, "roundtrip_value": 2.0}}
    bad = {"conversion": {"source_value": 2.0, "converted_value": 20.0, "roundtrip_value": 0.2}}
    assert readout_gate.evaluate(ok)[0] == "PASS"
    assert readout_gate.evaluate(bad)[0] == "BLOCK"
    assert readout_gate.evaluate({"conversion": {"source_value": 2.0, "converted_value": 20.0}})[0] == "CAUTION"


def test_readout_display_rounding_tie_is_blocked():
    tie = {"precision": {"displayed_a": "7.4", "displayed_b": "7.4", "raw_a": 7.42, "raw_b": 7.48}}
    same = {"precision": {"displayed_a": "7.4", "displayed_b": "7.4", "raw_a": 7.4, "raw_b": 7.4}}
    assert readout_gate.evaluate(tie)[0] == "BLOCK"
    assert readout_gate.evaluate(same)[0] == "PASS"
    assert readout_gate.evaluate({"precision": {"displayed_a": "1", "displayed_b": "1"}})[0] == "BLOCK"


def test_readout_universal_claim_from_fixed_axes_blocks():
    bad = {"generalization": {"claim_scope": "never converges", "axes_varied": ["T"], "axes_fixed": ["pH"],
                              "n_samples": 5, "sample_choice_reason": "all time points"}}
    good = {"generalization": {"claim_scope": "stable under this setup", "axes_varied": ["T", "pH"],
                               "axes_fixed": [], "n_samples": 40, "sample_choice_reason": "all time points"}}
    assert readout_gate.evaluate(bad)[0] == "BLOCK"
    assert readout_gate.evaluate(good)[0] == "PASS"


def test_readout_empty_input_is_caution_not_pass():
    assert readout_gate.evaluate({})[0] == "CAUTION"


def test_readout_self_test_and_cli_exit_codes(tmp_path):
    assert readout_gate._self_test() == 0
    assert _run("readout_gate.py", "--self-test").returncode == 0
    ok = tmp_path / "ok.json"
    ok.write_text(json.dumps({"comparison": {"lhs": 5, "rhs": 3, "claim": "lhs_exceeds"}}), encoding="utf-8")
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([{"comparison": {"lhs": 5, "rhs": 3, "claim": "lhs_exceeds"}},
                               {"comparison": {"lhs": 3, "rhs": 5, "claim": "lhs_exceeds"}}]), encoding="utf-8")
    assert _run("readout_gate.py", "--check", str(ok)).returncode == 0
    r = _run("readout_gate.py", "--check", str(bad))
    assert r.returncode == 2 and "OVERALL: BLOCK" in r.stdout
    assert _run("readout_gate.py", "--check", str(tmp_path / "nope.json")).returncode == 2


# ---------------- pdf_identity_check ----------------

DOI = "10.1000/mdh.2015.1"
META = dict(title="Kinetic characterization of malate dehydrogenase from Escherichia coli",
            journal="Journal of Biological Chemistry", year=2015, first_author="Alvarez")
MATCH_TEXT = ("Kinetic characterization of malate dehydrogenase from Escherichia coli. Alvarez et al. "
              f"Journal of Biological Chemistry 2015. doi {DOI}. Abstract. Introduction. Results. " + "enzyme " * 40)
OTHER_TEXT = ("Notes on place names in medieval Italian poetry. Revista de Letras. 2003. "
              "Abstract. Introduction. Discussion. References. " + "verse " * 40)


def _pdf(path, text):
    """One-page PDF with Helvetica text, xref computed by hand; pypdf reads it back."""
    lines = [text[i:i + 80] for i in range(0, len(text), 80)]
    stream = "BT /F1 9 Tf 20 780 Td 11 TL " + " ".join(f"({ln.replace('(', '[').replace(')', ']')}) '" for ln in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 800] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
            f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out = b"%PDF-1.4\n"
    offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for o in offs:
        out += f"{o:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(out)
    return path


def test_pdf_score_match_vs_mismatch_vs_year_only():
    pts, hits, _ = pic.score(MATCH_TEXT, META, DOI)
    assert pts >= 5 and pic.verdict(pts, MATCH_TEXT) == "MATCH" and any(h.startswith("DOI") for h in hits)
    pts, _, _ = pic.score(OTHER_TEXT, META, DOI)
    assert pic.verdict(pts, OTHER_TEXT) == "MISMATCH"
    year_only = "A paper about polymers published 2015. " + "z " * 120
    pts, _, _ = pic.score(year_only, META, DOI)
    assert pic.verdict(pts, year_only) == "MISMATCH"                          # a weak signal alone never passes


def test_pdf_verdict_special_cases():
    assert pic.verdict(9, "   ") == "NO_TEXT"
    assert pic.verdict(9, "__READ_ERROR__ ValueError") == "UNREADABLE"
    assert pic.verdict(4, "t " * 150) == "SUSPECT"


def test_pdf_self_test_green():
    assert pic.self_test() == 0


def test_pdf_check_one_on_real_pdf_with_stubbed_crossref(tmp_path, monkeypatch):
    pytest.importorskip("pypdf")
    monkeypatch.setattr(pic, "crossref", lambda doi: dict(META))             # no network
    good = _pdf(tmp_path / "good.pdf", MATCH_TEXT)
    bad = _pdf(tmp_path / "bad.pdf", OTHER_TEXT)
    assert pic.check_one(good, DOI)["verdict"] == "MATCH"
    assert pic.check_one(bad, DOI)["verdict"] == "MISMATCH"
    garbage = tmp_path / "junk.pdf"
    garbage.write_bytes(b"not a pdf at all")
    assert pic.check_one(garbage, DOI)["verdict"] == "UNREADABLE"


def test_pdf_cli_pdf_mode_exit_codes(tmp_path, monkeypatch):
    pytest.importorskip("pypdf")
    monkeypatch.setattr(pic, "crossref", lambda doi: dict(META))
    good = _pdf(tmp_path / "good.pdf", MATCH_TEXT)
    bad = _pdf(tmp_path / "bad.pdf", OTHER_TEXT)
    monkeypatch.setattr(sys, "argv", ["x", "--pdf", str(good), "--doi", DOI])
    assert pic.main() == 0
    monkeypatch.setattr(sys, "argv", ["x", "--pdf", str(bad), "--doi", DOI])
    assert pic.main() == 2


def test_pdf_manifest_and_sweep(tmp_path, monkeypatch, capsys):
    pytest.importorskip("pypdf")
    monkeypatch.setattr(pic, "crossref", lambda doi: dict(META))
    _pdf(tmp_path / "a.pdf", MATCH_TEXT)
    _pdf(tmp_path / "b.pdf", OTHER_TEXT)
    man = tmp_path / "_download_summary.json"
    man.write_text(json.dumps({"success": [{"file": "a.pdf", "doi": DOI}, {"file": "gone.pdf", "doi": DOI}]}),
                   encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["x", "--manifest", str(man), "--dir", str(tmp_path)])
    assert pic.main() == 1                                                    # one MATCH, one FILE_MISSING -> not clean
    assert "FILE_MISSING" in capsys.readouterr().out
    out_json = tmp_path / "rows.json"
    monkeypatch.setattr(sys, "argv", ["x", "--sweep", str(tmp_path), "--json", str(out_json)])
    rc = pic.main()                                                           # b.pdf has no DOI on record, name != text
    rows = {r["file"]: r["verdict"] for r in json.loads(out_json.read_text(encoding="utf-8"))}
    assert rows["a.pdf"] == "MATCH" and rows["b.pdf"] == "NAME_MISMATCH" and rc == 2


def test_pdf_reverse_identify_name_ok_and_not_article(tmp_path):
    pytest.importorskip("pypdf")
    ok = _pdf(tmp_path / "7_malate_dehydrogenase_kinetics.pdf",
              "doi 10.1000/abc.1 Malate dehydrogenase kinetics in E. coli. Abstract. Introduction. Methods. "
              + "kinetics " * 40)
    r = pic.reverse_identify(ok)
    assert r["verdict"] == "NAME_OK" and r["found_doi"] == "10.1000/abc.1"
    errata = _pdf(tmp_path / "e.pdf", "Erratum: correction to a published article. " + "text " * 60)
    assert pic.reverse_identify(errata)["verdict"] == "NOT_ARTICLE"
