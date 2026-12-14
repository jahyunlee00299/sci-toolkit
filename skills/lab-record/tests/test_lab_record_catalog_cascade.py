"""Tests: cascade kind (steps / roles / regeneration), RULE12 extension, listing."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from test_lab_record import lint  # noqa: F401

from lab_record_lib.cli import main  # noqa: E402


@pytest.fixture(autouse=True)
def _no_env(monkeypatch):
    monkeypatch.delenv("LAB_RECORD_ROOT", raising=False)


def make(tmp_path: Path, data) -> Path:
    root = tmp_path / "lab-records"
    root.mkdir(exist_ok=True)
    (root / "catalog.json").write_text(json.dumps(data), encoding="utf-8")
    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps({"root": str(root), "people": {"p": "P"}}), encoding="utf-8")
    return cfg


def run_lint(cfg, capsys):
    code = main(["lint", "--config", str(cfg)])
    cap = capsys.readouterr()
    return code, cap.out, cap.err


def rx(sub, prod, cof=()):
    d = {"substrates": [{"name": n} for n in sub], "products": [{"name": n} for n in prod]}
    if cof:
        d["cofactors"] = [{"name": a, "to": b} for a, b in cof]
    return d


# Substrate S -> intermediate I (order 1); I -> P1 and I -> P2 (order 2, parallel); a regenerator.
BASE = {
    "compound": {n: {} for n in ("S", "I", "P1", "P2", "Ox", "Red", "F", "G")},
    "reaction": {
        "R1": rx(["S"], ["I"], [("Red", "Ox")]),
        "R2a": rx(["I"], ["P1"], [("Ox", "Red")]),
        "R2b": rx(["I"], ["P2"], [("Ox", "Red")]),
        "Regen": rx(["F"], ["G"], [("Ox", "Red")]),
    },
    "cascade": {"C1": {
        "steps": [{"reaction": "R1", "order": 1}, {"reaction": "R2a", "order": 2}, {"reaction": "R2b", "order": 2}],
        "roles": [{"compound": "S", "role": "substrate"}, {"compound": "I", "role": "intermediate"},
                  {"compound": "P1", "role": "product"}, {"compound": "P2", "role": "product"},
                  {"compound": "F", "role": "cosubstrate"}, {"compound": "G", "role": "byproduct"},
                  {"compound": "Ox", "role": "cofactor"}, {"compound": "Red", "role": "cofactor"}],
        "regeneration": [{"reaction": "Regen", "regenerates": "Red"}],
        "note": "toy"}},
}


def variant(**edits):
    d = copy.deepcopy(BASE)
    c = d["cascade"]["C1"]
    for k, v in edits.items():
        c[k] = v
    return d


def test_valid_cascade_with_parallel_branches(tmp_path, capsys):
    code, out, err = run_lint(make(tmp_path, BASE), capsys)
    assert code == 0 and out == ""  # BLIND (no toy SMILES) is expected on stderr


def test_dangling_reaction(tmp_path, capsys):
    steps = BASE["cascade"]["C1"]["steps"] + [{"reaction": "Nope", "order": 3}]
    code, out, _ = run_lint(make(tmp_path, variant(steps=steps)), capsys)
    assert code == 1 and "RULE12" in out and "'Nope'" in out


def test_role_compound_absent_from_steps(tmp_path, capsys):
    d = variant(roles=BASE["cascade"]["C1"]["roles"] + [{"compound": "Lonely", "role": "product"}])
    d["compound"]["Lonely"] = {}
    code, out, _ = run_lint(make(tmp_path, d), capsys)
    assert code == 1 and "RULE12" in out and "'Lonely'" in out and "not a participant" in out


def test_intermediate_never_consumed(tmp_path, capsys):
    steps = [{"reaction": "R1", "order": 1}]  # I is produced, nothing consumes it
    code, out, _ = run_lint(make(tmp_path, variant(steps=steps)), capsys)
    assert code == 1 and "intermediate 'I'" in out


def test_intermediate_consumed_in_same_order_is_not_enough(tmp_path, capsys):
    steps = [{"reaction": "R1", "order": 1}, {"reaction": "R2a", "order": 1}, {"reaction": "R2b", "order": 1}]
    code, out, _ = run_lint(make(tmp_path, variant(steps=steps)), capsys)
    assert code == 1 and "intermediate 'I'" in out


def test_regeneration_that_does_not_produce_its_compound(tmp_path, capsys):
    regen = [{"reaction": "Regen", "regenerates": "Ox"}]  # Regen makes Red from Ox, not Ox
    code, out, _ = run_lint(make(tmp_path, variant(regeneration=regen)), capsys)
    assert code == 1 and "does not produce 'Ox'" in out


def test_regeneration_unresolved_names(tmp_path, capsys):
    regen = [{"reaction": "Gone", "regenerates": "Missing"}]
    code, out, _ = run_lint(make(tmp_path, variant(regeneration=regen)), capsys)
    assert code == 1 and "'Gone'" in out and "'Missing'" in out


@pytest.mark.parametrize("edit", [
    {"steps": [{"reaction": "R1"}]},
    {"steps": [{"reaction": "R1", "order": "1"}]},
    {"roles": [{"compound": "S", "role": "star"}]},
    {"regeneration": [{"reaction": "Regen"}]},
    {"steps": "R1"},
])
def test_malformed_cascade_is_exit_2(tmp_path, edit):
    assert main(["lint", "--config", str(make(tmp_path, variant(**edit)))]) == 2


def test_catalog_lists_cascade_and_uses_finds_it(tmp_path, capsys):
    cfg = make(tmp_path, BASE)
    assert main(["catalog", "--kind", "cascade", "--config", str(cfg)]) == 0
    assert "cascade\tC1" in capsys.readouterr().out
    assert main(["uses", "C1", "--config", str(cfg)]) == 0
    assert "uses cascade:C1" in capsys.readouterr().out
