"""figure_ai_tell_audit.py on tiny images rendered in the test (Agg): a template-palette figure vs a plain one."""
import json
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("PIL")
matplotlib = pytest.importorskip("matplotlib")
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import figure_ai_tell_audit as A  # noqa: E402

OKABE = ["#E69F00", "#0072B2", "#009E73"]


def _bars(path, colors, facecolor="white"):
    fig, ax = plt.subplots(figsize=(4, 3), dpi=100, facecolor=facecolor)
    ax.set_facecolor(facecolor)
    for i, c in enumerate(colors):
        ax.bar(i, 3 + i, color=c)
    ax.set_xlabel("time (h)")
    ax.set_ylabel("malate (mM)")
    fig.tight_layout(pad=0.2)
    fig.savefig(path, facecolor=facecolor)
    plt.close(fig)
    return path


def _rules(result):
    return {f["rule"]: f["sev"] for f in result["findings"]}


def test_template_palette_is_flagged_high(tmp_path):
    p = _bars(tmp_path / "tab10.png", [f"C{i}" for i in range(4)])     # untouched matplotlib tab10
    r = A.audit_png(p)
    assert _rules(r).get("default_palette") == "HIGH"
    assert A.main([str(p)]) == 1


def test_plain_figure_is_clean(tmp_path):
    p = _bars(tmp_path / "plain.png", OKABE)                           # deliberate Okabe-Ito colours
    r = A.audit_png(p)
    assert r["findings"] == []
    assert A.main([str(p)]) == 0


def test_tell_and_plain_are_distinguishable_in_one_call(tmp_path, capsys):
    bad = _bars(tmp_path / "bad.png", [f"C{i}" for i in range(4)])
    good = _bars(tmp_path / "good.png", OKABE)
    assert A.main([str(good), str(bad), "--json"]) == 1
    res = json.loads(capsys.readouterr().out)
    by_name = {Path(x["file"]).name: x for x in res}
    assert by_name["good.png"]["findings"] == []
    assert any(f["rule"] == "default_palette" for f in by_name["bad.png"]["findings"])


def test_pastel_tinted_canvas_is_flagged(tmp_path):
    fig, ax = plt.subplots(figsize=(4, 3), dpi=100, facecolor="#f2f6fc")
    ax.set_facecolor("#f2f6fc")
    ax.plot([0, 1], [0, 1], color="black")
    p = tmp_path / "tint.png"
    fig.savefig(p, facecolor=fig.get_facecolor())
    plt.close(fig)
    assert _rules(A.audit_png(p)).get("tinted_background") == "HIGH"


def test_duplicate_panels_with_grid(tmp_path):
    def two_panel(path, second_color):
        fig, axs = plt.subplots(1, 2, figsize=(6, 3), dpi=100)
        axs[0].bar([0, 1, 2], [1, 2, 3], color=OKABE[1])
        if second_color is None:
            axs[1].bar([0, 1, 2], [1, 2, 3], color=OKABE[1])
        else:
            axs[1].scatter(np.arange(30), np.sin(np.arange(30)), color=second_color)
        fig.tight_layout(pad=0.2)
        fig.savefig(path)
        plt.close(fig)
        return path
    dup = two_panel(tmp_path / "dup.png", None)
    diff = two_panel(tmp_path / "diff.png", OKABE[0])
    assert _rules(A.audit_png(dup, grid=(1, 2))).get("duplicate_panels") == "HIGH"
    assert "duplicate_panels" not in _rules(A.audit_png(diff, grid=(1, 2)))


def test_missing_and_non_image_report_not_crash(tmp_path, capsys):
    junk = tmp_path / "junk.png"
    junk.write_text("not an image", encoding="utf-8")
    assert A.main([str(tmp_path / "nope.png"), str(junk), "--json"]) == 0
    res = json.loads(capsys.readouterr().out)
    assert all("nothing to audit" in r["error"] for r in res)


def test_color_helpers():
    lab = A._rgb_to_lab(A._hex_to_rgb("#ffffff"))
    assert lab[0] == pytest.approx(100, abs=0.5)
    a = A._rgb_to_lab(A._hex_to_rgb("#1f77b4"))
    assert A._de2000(a, a) == pytest.approx(0, abs=1e-6)
    assert A._de2000(a, A._rgb_to_lab(A._hex_to_rgb("#d62728"))) > 20


def _write(tmp_path, body):
    s = tmp_path / "render_fig.py"
    s.write_text(body, encoding="utf-8")
    return s


def test_render_mode_flags_overlapping_text_and_not_clean(tmp_path):
    bad = _write(tmp_path, (
        "import matplotlib\nmatplotlib.use('Agg')\nimport matplotlib.pyplot as plt\n"
        "fig, ax = plt.subplots(figsize=(4, 3), dpi=100)\n"
        "ax.plot([0, 1], [0, 1])\n"
        "ax.text(0.5, 0.5, 'malate dehydrogenase', transform=ax.transAxes)\n"
        "ax.text(0.5, 0.5, 'malate dehydrogenase', transform=ax.transAxes)\n"
        "fig.savefig('out.png')\n"))
    r = A.audit_render(bad)
    assert r["saves"] == 1
    assert any(f["rule"] == "text_overlap" and f["sev"] == "HIGH" for f in r["findings"])
    assert not (tmp_path / "out.png").exists() and not Path("out.png").exists()   # savefig suppressed
    assert A.main(["--render", str(bad)]) == 1

    good = _write(tmp_path, (
        "import matplotlib\nmatplotlib.use('Agg')\nimport matplotlib.pyplot as plt\n"
        "fig, ax = plt.subplots(figsize=(4, 3), dpi=100)\n"
        "ax.plot([0, 1], [0, 1], color='k')\n"
        "ax.set_xlabel('time (h)'); ax.set_ylabel('malate (mM)')\n"
        "fig.tight_layout()\nfig.savefig('out.png')\n"))
    r = A.audit_render(good)
    assert r["saves"] == 1
    assert not [f for f in r["findings"] if f["sev"] == "HIGH"]
