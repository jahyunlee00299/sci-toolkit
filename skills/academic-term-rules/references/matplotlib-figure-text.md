## 20. matplotlib Figure Text Implementation Rules [Auto-detectable]

### Enzyme/gene names — a single mathtext SSOT helper (one mathtext block, no split blocks)

`enz_label` below is a pattern to copy into your own theme module; it does not ship in this package.

```python
# CORRECT — single block, suffix in plain roman
enz_label('EcMdh')    # -> '$\it{Ec}\mathrm{Mdh}$'
enz_label('BsLdh')    # -> '$\it{Bs}\mathrm{Ldh}$'

# Compound label
MDH_LDH = enz_label('EcMdh') + ':' + enz_label('BsLdh')

# WRONG — bold suffix
r'$\it{Ec}\mathbf{Mdh}$'   # bold suffix is forbidden
# WRONG — split blocks
r'$\it{Ec}$$\mathrm{Mdh}$'  # the second block's prefix renders as roman, breaking the italic
```

### Plasmid names — §9 roman (not italic), plain weight

Plasmids are roman with a lowercase `p`; only genes are italic (§9). An older version of this
page showed italic plasmid names: prefer §9, and fix a finished figure only when it is next
edited.

```python
# CORRECT
ax.text(x, y, r'pETDuet-1 (Amp$^r$)', fontweight='normal')

# WRONG — fontweight='bold' also bolds the suffix
ax.text(x, y, r'pETDuet-1', fontweight='bold')
```

### Font-style summary

| Element | italic | bold | Implementation |
|---|---|---|---|
| Enzyme origin prefix (*Ec*, *Bs*) | yes | no | `$\it{Xx}` (inside a single block) |
| Rest of the enzyme name (Mdh, Ldh) | no | no | `\mathrm{...}$` (plain roman) |
| Plasmid name (pETDuet-1) | no | no | plain text (§9) |
| Plasmid suffix (Amp^r) | no | no | plain, `fontweight='normal'` |
| Strain name (BL21(DE3)) | no | yes | `fontweight='bold'` |

### Legend — a single `smart_legend()`-style SSOT helper

Use one legend helper (`aesthetic_helpers.smart_legend(ax)`) called after `tight_layout()` and right before
`savefig()`. Never hardcode `loc`.

```python
# CORRECT
fig.tight_layout()
aesthetic_helpers.smart_legend(ax)   # auto-selects a corner (upper-right -> lower-right -> lower-left ->
                          # upper-left, verified against the actual bbox)
fig.savefig(...)

# WRONG
ax.legend(loc='upper left')   # hardcoded loc — can overlap the data
aesthetic_helpers.smart_legend(ax)        # called before tight_layout() — overlap is misjudged
fig.tight_layout()
```

For `fig.legend` (a shared legend, e.g. for a donut/pie-chart panel), the smart-legend helper does
not apply — adjust `bbox_to_anchor` + `rect` manually instead.


### The nomenclature defect can live in the renderer, not in the rawdata

A render script may hold a display-name map applied at draw time:

```python
NAME_TXT = {"ethanol": "Ethanol", "D-fructose": "D-Fructose"}   # WRONG for the prefixed name
ax.text(x, y, NAME_TXT.get(lbl, lbl), ...)
```

The rawdata SSOT can already be correct (`D-fructose`), and grepping it finds nothing wrong, while
the PRINTED figure carries the capital. Judge a figure's typography from the RENDERED image, then
find where the string is produced; a grep of the data file is not the check. A D-/L- prefix does
not capitalize the stem (§2), while a name with no prefix (`Ethanol`) keeps an ordinary
label-initial capital, so one map is almost always the wrong shape for both cases: drop the
prefixed entries and let the lookup fall through to the id.

### A node's printed label may also be its structure-lookup key

In a cascade renderer the species name is often both what the picture prints and the key into the
structure table. Renaming the label then kills the render with an RDKit `SMILES Parse Error` or
`'NoneType' object has no attribute 'GetAtoms'`. The fix is to ADD the new label against the same
key, never to rename the key:

```python
STRUCT = {"D-fructose": "D-Fru", "D-Fructose": "D-Fru", ...}   # label -> structure key
```

Keep the old label until every figure that still prints it has been migrated, and say so in a
comment with the date.
