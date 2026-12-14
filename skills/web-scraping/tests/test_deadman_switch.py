"""Tests for deadman_switch.py.

Offline by design: only touches tmp_path, no network, no subprocess.
"""

import json
import time

from deadman_switch import check, main


def _touch(path, age_seconds=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x", encoding="utf-8")
    if age_seconds:
        old = time.time() - age_seconds
        import os
        os.utime(path, (old, old))


# --------------------------------------------------------------------------
# check()
# --------------------------------------------------------------------------

def test_missing_directory_is_an_alert(tmp_path):
    ok, detail = check([str(tmp_path / "does-not-exist")], max_age_hours=6)
    assert ok is False
    assert detail["status"] == "ALERT"
    assert detail["missing_dirs"]


def test_empty_directory_is_an_alert(tmp_path):
    d = tmp_path / "out"
    d.mkdir()
    ok, detail = check([str(d)], max_age_hours=6)
    assert ok is False
    assert "no output files" in detail["reason"]


def test_recent_file_is_ok(tmp_path):
    d = tmp_path / "out"
    _touch(d / "result.json", age_seconds=60)
    ok, detail = check([str(d)], max_age_hours=6)
    assert ok is True
    assert detail["status"] == "OK"


def test_stale_file_is_an_alert(tmp_path):
    d = tmp_path / "out"
    _touch(d / "result.json", age_seconds=7 * 3600)
    ok, detail = check([str(d)], max_age_hours=6)
    assert ok is False
    assert "threshold" in detail["reason"]


def test_newest_file_wins_across_multiple_dirs(tmp_path):
    old_dir = tmp_path / "old"
    fresh_dir = tmp_path / "fresh"
    _touch(old_dir / "a.json", age_seconds=10 * 3600)
    _touch(fresh_dir / "b.json", age_seconds=60)
    ok, detail = check([str(old_dir), str(fresh_dir)], max_age_hours=6)
    assert ok is True  # the fresh one is enough to clear the switch


def test_glob_pattern_restricts_matches(tmp_path):
    d = tmp_path / "out"
    _touch(d / "note.txt", age_seconds=60)          # recent but wrong extension
    _touch(d / "result.json", age_seconds=7 * 3600)  # old but right extension
    ok, detail = check([str(d)], max_age_hours=6, pattern="*.json")
    assert ok is False  # only the stale .json counts


def test_recursive_glob_finds_nested_output(tmp_path):
    d = tmp_path / "out"
    _touch(d / "nested" / "deep" / "result.json", age_seconds=60)
    ok, detail = check([str(d)], max_age_hours=6)
    assert ok is True


# --------------------------------------------------------------------------
# CLI (main)
# --------------------------------------------------------------------------

def test_cli_exit_code_ok(tmp_path, capsys):
    d = tmp_path / "out"
    _touch(d / "r.json", age_seconds=60)
    code = main(["--watch", str(d), "--max-age-hours", "6"])
    assert code == 0
    assert "OK" in capsys.readouterr().out


def test_cli_exit_code_alert_stale(tmp_path):
    d = tmp_path / "out"
    _touch(d / "r.json", age_seconds=7 * 3600)
    code = main(["--watch", str(d), "--max-age-hours", "6"])
    assert code == 1


def test_cli_exit_code_alert_missing_dir(tmp_path):
    code = main(["--watch", str(tmp_path / "nope"), "--max-age-hours", "6"])
    assert code == 2


def test_cli_writes_state_file(tmp_path):
    d = tmp_path / "out"
    _touch(d / "r.json", age_seconds=60)
    state = tmp_path / "state.json"
    main(["--watch", str(d), "--max-age-hours", "6", "--state-file", str(state), "--quiet"])
    data = json.loads(state.read_text(encoding="utf-8"))
    assert data["status"] == "OK"


def test_cli_quiet_suppresses_stdout(tmp_path, capsys):
    d = tmp_path / "out"
    _touch(d / "r.json", age_seconds=60)
    main(["--watch", str(d), "--max-age-hours", "6", "--quiet"])
    assert capsys.readouterr().out == ""
