import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from figure_lint import lint_script  # noqa: E402

BASE = '''
import matplotlib.pyplot as plt
fig, axes = plt.subplots(2, 2, constrained_layout=True{share})
for ax in axes.flat:
    ax.plot([0.25, 1, 6], [1, 2, 3])
    {xlim}
    {tick}
axes[1, 0].set_xlabel("Time (h)")
fig.savefig("out.png", dpi=300, bbox_inches="tight")
'''


def _lint(tmp_path, share=", sharex=True", xlim="ax.set_xlim(left=0)", tick="ax.tick_params(labelbottom=True)"):
    p = tmp_path / "fig.py"
    p.write_text(BASE.format(share=share, xlim=xlim, tick=tick), encoding="utf-8")
    r = lint_script(p)
    return [f["kind"] for f in r["findings"]["time_axis"]], r


def test_clean_time_course(tmp_path):
    kinds, r = _lint(tmp_path)
    assert kinds == [] and r["high_severity"] == 0


def test_sharex_without_labels_is_flagged(tmp_path):
    kinds, _ = _lint(tmp_path, tick="pass")
    assert kinds == ["sharex_unlabelled"]


def test_axis_not_from_zero_is_flagged(tmp_path):
    kinds, r = _lint(tmp_path, xlim="ax.set_xlim(-0.2, 6.4)")
    assert kinds == ["time_axis_not_from_zero"]
    assert r["high_severity"] == 0 and r["med_severity"] >= 1      # warning, never blocking


def test_non_time_figure_untouched(tmp_path):
    p = tmp_path / "bars.py"
    p.write_text(BASE.format(share=", sharex=True", xlim="pass", tick="pass").replace("Time (h)", "Buffer"),
                 encoding="utf-8")
    assert lint_script(p)["findings"]["time_axis"] == []
