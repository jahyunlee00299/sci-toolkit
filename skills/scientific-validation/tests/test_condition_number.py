"""Tests for sci_validate.check_condition_number (NONMEM-style corr-matrix condition number)."""
import json
import random
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import sci_validate as sv  # noqa: E402

np = pytest.importorskip("numpy")


def _corr_from_data(n_params, n_obs, seed, mix=None):
    rng = random.Random(seed)
    cols = [[rng.gauss(0, 1) for _ in range(n_obs)] for _ in range(n_params)]
    if mix:  # last column becomes a (noisy) linear combination of the others
        noise = 1e-4
        cols[-1] = [sum(w * cols[k][i] for k, w in enumerate(mix)) + rng.gauss(0, noise)
                    for i in range(n_obs)]
    c = np.corrcoef(np.array(cols))
    return c.tolist()


def test_identity_is_condition_one():
    v, msg, _ = sv.check_condition_number({"corr": [[1, 0], [0, 1]]})
    assert v == "PASS" and "1" in msg


def test_matches_numpy_on_random_matrices():
    for seed in range(20):
        c = _corr_from_data(5, 40, seed)
        ours = sorted(sv._sym_eigenvalues(c))
        ref = sorted(np.linalg.eigvalsh(np.array(c)).tolist())
        for a, b in zip(ours, ref):
            assert abs(a - b) < 1e-8, (seed, ours, ref)


def test_two_param_trade_off_flagged_caution():
    # eigenvalues of [[1,r],[r,1]] are 1+r and 1-r -> cond=(1+r)/(1-r); r=0.9995 -> ~4000
    v, _, _ = sv.check_condition_number({"corr": [[1, 0.9995], [0.9995, 1]]})
    assert v == "CAUTION"


def test_three_way_dependency_missed_by_pairwise_but_caught():
    # x3 = (x1 + x2)/sqrt2-ish: every pairwise |corr| stays well below 0.95 yet the set is collinear
    c = _corr_from_data(3, 400, seed=3, mix=[0.7071, 0.7071])
    pairwise_max = max(abs(c[i][j]) for i in range(3) for j in range(3) if i != j)
    assert pairwise_max < 0.95, pairwise_max
    names = ["a", "b", "c"]
    ident, _, _ = sv.check_identifiability({"params": {}, "stderr": {}, "corr": c, "corr_names": names})
    assert ident != "FAIL"  # the existing pairwise check does not see it
    v, _, _ = sv.check_condition_number({"corr": c, "corr_names": names})
    assert v in ("CAUTION", "FAIL")


def test_singular_matrix_fails():
    v, msg, _ = sv.check_condition_number({"corr": [[1, 1], [1, 1]]})
    assert v == "FAIL" and "singular" in msg


def test_nonfinite_entries_fail_not_pass():
    v, _, _ = sv.check_condition_number({"corr": [[1, float("nan")], [float("nan"), 1]]})
    assert v == "FAIL"


def test_missing_corr_is_caution_never_pass():
    for d in ({}, {"corr": None}, {"corr": []}):
        v, _, _ = sv.check_condition_number(d)
        assert v == "CAUTION"


def test_non_square_is_error_not_science_verdict():
    v, _, _ = sv.check_condition_number({"corr": [[1, 0.2, 0.1], [0.2, 1]]})
    assert v == "ERROR"


def test_single_parameter_passes():
    v, _, _ = sv.check_condition_number({"corr": [[1.0]]})
    assert v == "PASS"


def test_non_numeric_entry_fails_cleanly():
    v, _, _ = sv.check_condition_number({"corr": [[1, "x"], ["x", 1]]})
    assert v == "FAIL"


def _run_cli(payload):
    r = subprocess.run([sys.executable, str(SCRIPTS / "sci_validate.py"), "--emit-json"],
                       input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout


def test_cli_exit_codes_and_row_present():
    base = {"params": {"kcat_x": 10.0}, "corr_names": ["kcat_x", "km_x"]}
    rc, out = _run_cli({**base, "corr": [[1, 0.2], [0.2, 1]]})
    assert rc == 0 and "condition_number" in out
    rc, out = _run_cli({**base, "corr": [[1, 1], [1, 1]]})
    assert rc == 1, out  # singular -> real scientific FAIL blocks the gate
    rc, out = _run_cli({**base, "corr": [[1, 0.1, 0.1], [0.1, 1]]})
    assert rc == 3, out  # malformed input -> tool/input error, distinct from a science FAIL
