"""ens_build: apply a journal's reference-template spec to a synthetic .ens (no EndNote install needed)."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent
ENCI = HERE.parents[2] / "endnote-citation-injection"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ENCI))
import ens_style as es  # noqa: E402
import ens_build as eb  # noqa: E402

# A two-type reference table, so the test never depends on an EndNote installation.
TYPES = {0: "Journal Article", 16: "Web Page"}
FIELDS = {0: {2: "Author", 3: "Year", 4: "Title", 6: "Journal"}, 16: {2: "Author", 4: "Title", 20: "URL"}}
FAKE_RT = SimpleNamespace(
    load=lambda: dict(TYPES), fields=lambda: {c: dict(f) for c, f in FIELDS.items()},
    code_for=lambda name, table: next(c for c, n in table.items() if n == name))


def synthetic_style(page_fmt=1, name="Probe Style"):
    """Smallest tree ens_build touches: about/name, bibliography templates, page format, two bit nodes."""
    old = Node_template(0, [{"field": 2, "suffix": " "}, {"field": 0, "prefix": "."}])
    bib = es.Node(0x1002, es.CONTAINER, children=[
        es.Node(0x1023, es.CONTAINER, children=[old]),
        es.Node(0x1041, es.CONTAINER, children=[es.Node(0x1090, es.INTEGER, 2), es.Node(0x1090, es.INTEGER, 2)])])
    top = es.Node(0x1000, es.CONTAINER, children=[
        es.Node(0x1001, es.CONTAINER, children=[es.Node(0x1010, es.STRING, name)]),
        bib, es.Node(0x1005, es.INTEGER, page_fmt)])
    return es.Node(-1, es.CONTAINER, value=es.MAGIC, children=[top])


def Node_template(code, elems):
    return es.Node(0x10A0, es.CONTAINER, children=[
        es.Node(0x10A1, es.INTEGER, code),
        es.Node(0x10A2, es.CONTAINER, children=[es.new_element(e["field"], e.get("prefix", ""), e.get("suffix", ""))
                                                for e in elems])])


GOOD_SPEC = {
    "templates": {"Journal Article": [{"field": 2, "suffix": ", "}, {"field": 4, "suffix": ", "},
                                      {"field": 6, "suffix": " ", "bits": 2}, {"field": 0, "prefix": "."}]},
    "page_numbers": {"tag": "1005", "value": 3},
}


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(eb, "_ens_modules", lambda: (es, FAKE_RT))
    src = tmp_path / "src.ens"
    es.save(synthetic_style(), src)
    return SimpleNamespace(tmp=tmp_path, src=src, out=tmp_path / "out.ens")


def run(env, spec, *extra, out=None):
    sp = env.tmp / "spec.json"
    sp.write_text(json.dumps(spec), encoding="utf-8")
    argv = ["ens_build.py", "--src", str(env.src), "--out", str(out or env.out), "--spec", str(sp), *extra]
    return argv


def call(monkeypatch, argv):
    monkeypatch.setattr(sys, "argv", argv)
    return eb.main()


def test_accepts_spec_and_reads_back_new_templates(env, monkeypatch, capsys):
    before = env.src.read_bytes()
    assert call(monkeypatch, run(env, GOOD_SPEC)) == 0
    back = es.load(env.out)
    temps = dict(es.bibliography_templates(back))
    assert [e["field"] for e in temps[0]] == [2, 4, 6, 0]
    assert temps[0][2]["bits"] == 2 and temps[0][1]["suffix"] == ", "
    assert back.find(0x1000, 0x1005).value == 3
    assert env.src.read_bytes() == before                      # the source stays the backup
    shown = capsys.readouterr().out
    assert "Author " in shown and "after" in shown and "*Journal*" in shown and "read-back: 1 template(s) as specified" in shown


def test_dry_run_prints_but_writes_nothing(env, monkeypatch, capsys):
    assert call(monkeypatch, run(env, GOOD_SPEC, "--dry-run")) == 0
    assert not env.out.exists() and "dry run" in capsys.readouterr().out


def test_refuses_field_that_is_not_a_field_of_the_type(env, monkeypatch, capsys):
    bad = {"templates": {"Journal Article": [{"field": 99, "suffix": "."}]}}
    assert call(monkeypatch, run(env, bad)) == 2
    assert "field 99 is not a Journal Article field" in capsys.readouterr().out and not env.out.exists()


def test_access_date_is_the_one_allowed_exception(env, monkeypatch):
    ok = {"templates": {"Web Page": [{"field": 2, "suffix": ", "}, {"field": es.ACCESS_DATE_ID, "prefix": "(accessed "}]}}
    assert call(monkeypatch, run(env, ok)) == 0
    assert [e["field"] for e in dict(es.bibliography_templates(es.load(env.out)))[16]] == [2, 51]


def test_refuses_output_equal_to_source_and_missing_input(env, monkeypatch, capsys):
    assert call(monkeypatch, run(env, GOOD_SPEC, out=env.src)) == 2
    assert "must differ" in capsys.readouterr().out
    env.src.unlink()
    assert call(monkeypatch, run(env, GOOD_SPEC)) == 2


def test_text_replacement_applies_and_wrong_style_is_refused(env, monkeypatch, capsys):
    spec = {"text_replacements": [{"path": "1001/1010", "was": "Probe Style", "text": "Probe Style B", "why": "t"}]}
    assert call(monkeypatch, run(env, spec)) == 0
    assert es.node_at(es.load(env.out), "1001/1010").text == "Probe Style B"
    capsys.readouterr()
    spec["text_replacements"][0]["was"] = "Some Other Style"
    spec["text_replacements"][0]["text"] = "X"
    assert call(monkeypatch, run(env, spec, out=env.tmp / "o2.ens")) == 2
    assert "not the one this spec was written for" in capsys.readouterr().out


def test_bit_clear_counts_must_match_the_style_it_was_written_for(env, monkeypatch, capsys):
    rule = {"under": "1002/1041", "tags": ["1090"], "bits": 2, "expect": 2}
    assert call(monkeypatch, run(env, {"bit_clears": [rule]})) == 0
    assert [n.value for n in es.node_at(es.load(env.out), "1002/1041").find_all(0x1090)] == [0, 0]
    capsys.readouterr()
    assert call(monkeypatch, run(env, {"bit_clears": [dict(rule, expect=3)]}, out=env.tmp / "o2.ens")) == 2
    assert "expected 3" in capsys.readouterr().out
