"""Offline tests for novelty_search / kci_search (no network, no key)."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kci_search  # noqa: E402
import novelty_search  # noqa: E402


def test_self_test_passes(capsys):
    novelty_search._self_test()
    assert "self-test OK" in capsys.readouterr().out


def test_kci_blind_without_key(monkeypatch):
    monkeypatch.delenv("KCI_API_KEY", raising=False)
    rep = kci_search.run([("A", "lactate dehydrogenase")])
    assert rep["blind"] is True
    assert "BLIND" in kci_search.render(rep)


def test_leak_warning():
    r = novelty_search.run([("B", "lactate cascade")], ["lactate"], {"B"}, None, 5, None,
                           lambda url: {"meta": {"count": 0}, "results": []})
    assert r["warnings"] and "target term" in r["warnings"][0]


def test_all_failed_is_blind():
    def boom(url):
        raise RuntimeError("down")
    r = novelty_search.run([("A", "x")], [], set(), None, 5, None, boom)
    assert r["failed"] == r["queries"] == 1
