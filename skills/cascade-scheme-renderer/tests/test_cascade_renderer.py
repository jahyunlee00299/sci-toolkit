"""Tests for the cascade-scheme-renderer scripts.

Rendering tests need RDKit, matplotlib and Pillow; they skip with a reason if absent.
The length-check test needs only matplotlib (the example module imports it).
"""
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.dont_write_bytecode = True

pytest.importorskip("matplotlib", reason="matplotlib not installed")
pytest.importorskip("PIL", reason="Pillow not installed")
rdkit = pytest.importorskip("rdkit", reason="RDKit not installed")

import cascade_renderer as cr  # noqa: E402
import example_linear_cascade as ex  # noqa: E402


def test_draw_mol_returns_image():
    img = cr.draw_mol("OC[C@H](O)C=O")
    assert img.width > 50 and img.height > 50


def test_draw_mol_invalid_smiles_raises():
    with pytest.raises(ValueError):
        cr.draw_mol("not a smiles ((")


def test_length_check_rejects_mismatch():
    with pytest.raises(ValueError):
        ex.check_lengths(3, ["e1"], [None, None], [False, False], None)
    with pytest.raises(ValueError):
        ex.check_lengths(2, ["e1"], [None], [False], ["only one name"])
    ex.check_lengths(3, ["e1", "e2"], [None, None], [False, True], ["a", "b", "c"])


def test_linear_cascade_writes_png(tmp_path):
    out = ex.linear_cascade(
        [ex.S["malate"], ex.S["oxaloacetate"]], ["L-malate", "oxaloacetate"],
        ["MDH"], [("NAD$^{+}$", "NADH", "below")], "t", tmp_path / "m.png")
    assert out.exists() and out.stat().st_size > 1000
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
