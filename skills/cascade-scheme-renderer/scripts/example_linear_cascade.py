# -*- coding: utf-8 -*-
"""Example: linear N-step cascade rows built on cascade_renderer primitives.

Two textbook cascades are rendered:
  1. glucose -> glucose 6-phosphate -> fructose 6-phosphate (ATP/ADP, isomerase step reversible)
  2. L-malate -> oxaloacetate with NAD+/NADH (single step, malate dehydrogenase)

`linear_cascade()` lives HERE, not in cascade_renderer: copy it into your own script.
Run:  python example_linear_cascade.py [output_dir]
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from cascade_renderer import (
    _draw_species, reaction_arrow, cofactor_arc, add_label,
    FS_ENZYME, FS_TITLE, FONT_FAMILY,
)

# Open-chain SMILES chosen for legibility (no stereo needed for the demo).
S = {
    "glucose":   "O=C[C@H](O)[C@@H](O)[C@H](O)[C@H](O)CO",
    "fructose":  "OC[C@@H](O)[C@@H](O)[C@H](O)C(=O)CO",
    "malate":    "O=C(O)[C@@H](O)CC(=O)O",
    "oxaloacetate": "O=C(O)C(=O)CC(=O)O",
}
# Phosphates and other shorthand intermediates are text-only species.
T = {
    "G6P": ("text", "G6P"),
    "F6P": ("text", "F6P"),
}


def check_lengths(n_species, enzymes, cof_pairs, reversible, names, label="cascade"):
    """Raise ValueError unless every per-step list has N-1 entries and names has N."""
    n_steps = n_species - 1
    for key, seq in (("enzymes", enzymes), ("cof_pairs", cof_pairs),
                     ("reversible", reversible)):
        if len(seq) != n_steps:
            raise ValueError(f"{label}: '{key}' has {len(seq)} entries but the "
                             f"cascade has {n_steps} steps ({n_species} species).")
    if names is not None and len(names) != n_species:
        raise ValueError(f"{label}: 'names' has {len(names)} entries but "
                         f"{n_species} species.")


def linear_cascade(species_list, names, enzymes, cof_pairs, title, out_path,
                   reversible=None, figsize_per_step=(4.4, 4.5),
                   arrow_len=2.4, spacing=7.2, target_data_width=3.0):
    """Draw species_list[0] -> ... -> species_list[-1] in one row.

    species_list : SMILES str or ("text", label) per compound (N entries)
    names        : compound names (N entries) or None
    enzymes      : N-1 enzyme labels, drawn opposite the cofactor arc
    cof_pairs    : N-1 entries, (cof_in, cof_out, "above"|"below") or None
    reversible   : N-1 bools; True draws equilibrium harpoons (isomerase, epimerase)
    Returns the saved Path.
    """
    n = len(species_list)
    if reversible is None:
        reversible = [False] * (n - 1)
    check_lengths(n, enzymes, cof_pairs, reversible, names, label=str(out_path))

    fig, ax = plt.subplots(figsize=(figsize_per_step[0] * (n - 1) + 1.5,
                                    figsize_per_step[1]), dpi=300)
    xs = [i * spacing + 2.0 for i in range(n)]
    ax.set_xlim(-0.5, xs[-1] + 2.5)
    ax.set_ylim(-3.0, 3.0)
    ax.set_aspect("equal")
    ax.axis("off")
    fig.text(0.04, 0.95, title, fontsize=FS_TITLE, family=FONT_FAMILY,
             weight="bold")

    for i, spec in enumerate(species_list):
        _draw_species(ax, spec, xs[i], 0.0, target_data_width=target_data_width,
                      name=names[i] if names else None)

    for i in range(n - 1):
        mid = (xs[i] + xs[i + 1]) / 2
        x0, x1 = mid - arrow_len / 2, mid + arrow_len / 2
        reaction_arrow(ax, x0, x1, 0.0, equilibrium=bool(reversible[i]), gap=0.16)
        cof = cof_pairs[i]
        side = cof[2] if cof else "above"
        if cof:
            pad = (x1 - x0) * 0.05
            y_lab = cofactor_arc(ax, x0 + pad, x1 - pad, 0.0,
                                 arc_height=0.6, side=side)
            va = "bottom" if side == "above" else "top"
            off = 0.08 if side == "above" else -0.08
            add_label(ax, x0 + pad, y_lab + off, cof[0], va=va)
            add_label(ax, x1 - pad, y_lab + off, cof[1], va=va)
        enz_y = -0.45 if side == "above" else 0.45
        ax.text(mid, enz_y, enzymes[i], ha="center",
                va="top" if side == "above" else "bottom",
                fontsize=FS_ENZYME, family=FONT_FAMILY, weight="bold", zorder=5)

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fig.savefig(out_path, dpi=300, bbox_inches="tight", facecolor="white")
    finally:
        plt.close(fig)
    return out_path


def main(out_dir):
    out_dir = Path(out_dir)
    linear_cascade(
        [S["glucose"], T["G6P"], T["F6P"]],
        ["glucose", "glucose 6-phosphate", "fructose 6-phosphate"],
        ["hexokinase", "PGI"],
        [("ATP", "ADP", "above"), None],
        "Glycolysis, first two steps", out_dir / "glycolysis_2step.png",
        reversible=[False, True])
    linear_cascade(
        [S["malate"], S["oxaloacetate"]],
        ["L-malate", "oxaloacetate"],
        ["MDH"],
        [("NAD$^{+}$", "NADH", "below")],
        "Malate oxidation", out_dir / "malate_mdh.png")
    print("OK", out_dir)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "out")
