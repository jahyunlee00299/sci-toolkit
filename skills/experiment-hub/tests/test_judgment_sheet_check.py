"""judgment_sheet_check.py: a COUNTIF over a cell that evaluates to blank is flagged (exit 1);
a workbook with no cached values is BLIND (exit 2), never a pass.

openpyxl cannot write cached formula results, so the fixture patches `<v>` into the saved sheet XML."""
import re
import sys
import zipfile
from pathlib import Path

import openpyxl

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import judgment_sheet_check as jc  # noqa: E402


def _build(path, cached):
    """B1 = value, B2 = blank-guarded delta, B3 = guarded delta of a read cell, A1 counts B1:B3."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "T0"
    ws["A5"] = 0.8          # read well
    ws["B1"] = '=IF(A4="","",A4-0.1)'      # unread well: blank guard over an empty precedent
    ws["B2"] = '=IF(A5="","",A5-0.1)'      # read well
    ws["C1"] = '=COUNTIF(B1:B2,">=0.5")'
    wb.save(path)
    if not cached:
        return
    tmp = Path(str(path) + ".tmp")
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                x = data.decode("utf-8")
                for ref, val, kind in (("B1", "", "str"), ("B2", "0.7", "n"), ("C1", "1", "n")):
                    pat = re.compile(r'(<c r="%s"[^>]*?)( t="[^"]*")?(>)(<f>.*?</f>)<v\s*/>|(<c r="%s"[^>]*?)( t="[^"]*")?(>)(<f>.*?</f>)<v></v>' % (ref, ref))
                    x, n = pat.subn(lambda m: '%s t="%s">%s<v>%s</v>' % (
                        m.group(1) or m.group(5), kind, m.group(4) or m.group(8), val), x)
                    assert n == 1, (ref, x)
                data = x.encode("utf-8")
            zout.writestr(item, data)
    tmp.replace(path)


def test_blank_guard_counted_cell_is_flagged(tmp_path):
    p = tmp_path / "w.xlsx"
    _build(p, cached=True)
    findings, stats = jc.scan(p)
    assert [(f["counted"], f["kind"]) for f in findings] == [("T0!B1", "resolves_blank")]
    assert "T0!A4" in findings[0]["blank_precedents"]
    assert jc.main([str(p)]) == 1


def test_workbook_without_cached_values_is_blind(tmp_path, capsys):
    p = tmp_path / "w.xlsx"
    _build(p, cached=False)
    assert jc.main([str(p)]) == 2
    assert "BLIND" in capsys.readouterr().out


def test_missing_file_is_blind(tmp_path):
    assert jc.main([str(tmp_path / "nope.xlsx")]) == 2


def test_range_and_argument_helpers():
    inner = jc._balanced('=COUNTIF(A1:A3,">="&B1)', 8)
    assert jc._split_args(inner) == ["A1:A3", '">="&B1']
    assert jc._range_positions("COUNTIFS", 4) == [0, 2]
    assert jc._range_positions("SUMIFS", 5) == [1, 3]
