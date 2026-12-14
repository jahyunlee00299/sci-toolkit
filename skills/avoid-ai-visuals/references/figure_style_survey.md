# Figure style survey (2026-10-18)

Purpose: base the "avoid the AI-slop look" rules on what published figures actually look like,
across many fields and years, instead of one paper. Analysis only: images were read into a scratch
folder, measured, and not redistributed.

## Method

- Corpus: 1,296 CC-BY papers (Europe PMC search, `LICENSE:"cc by"`, figures from the PMC open-data
  S3 bucket), 360 journals, 24 fields (biocatalysis, kinetics, metabolic engineering, structure,
  microscopy, genomics, machine learning, neuroscience, ecology, epidemiology, clinical trials,
  food, nanomaterials, catalysis, process engineering, batteries, environment, plant science,
  optics, modeling, immunology, microbiome, cancer, pharmacology), years 2013, 2016, 2019, 2022 and
  2025. First 3 figures per paper: 3,366 images.
- Per image (360 px thumbnail): achromatic share, chromatic share, number of hue bins, mean
  saturation, pastel share, palette concentration (top 16 quantized colors), smooth-gradient share,
  edge share, share near Okabe-Ito, share near matplotlib tab10.
- Categories: k-means (k=8) on the standardized features; each category named by viewing its 12 most
  central images.
- Caveats: CC-BY only (skews to open-access journals); first three figures only (figure 1 is often a
  schematic); the features measure color and flatness, not quality; category names are the author's
  reading of montages.

## Categories (share of 3,366)

| cat | name | share | key measures |
|---|---|---|---|
| C1 | dense multi-panel composite (schematic plus data, 4+ hues) | 23% | achromatic .60, hues 4.3, pastel .17 |
| C2 | classic science plots (2-3 series, white ground, chemical structures) | 20% | achromatic .80, hues 2.4, palette concentration .82 |
| C3 | achromatic (gels, black-and-white plots, line art) | 16% | achromatic .99 |
| C4 | color fields (heatmaps, colormaps, micrographs) | 15% | chromatic .61, smooth .32 |
| C5 | pastel illustrated mechanism / graphical-abstract style (rounded boxes, icons) | 10% | pastel .59 |
| C6 | photographs, SEM, apparatus | 8% | achromatic .81, smooth .46 |
| C7 | default palette and template look (matplotlib tab10, PRISMA-style blue boxes) | 5% | tab10 .46, slop-risk 43% |
| C8 | designed palette (Okabe-Ito or viridis-like, 3 coherent hues) | 3% | Okabe .50 |

Viewed montages: C5 reads as the most template-like (soft pastel fills, rounded cards, stock icons);
C7 reads as software defaults; C8 and C2 read as deliberate color choices. The automatic slop-risk
rule (pastel plus 4 hues, tab10 share, smooth gradient) caught only 19% of C5, so color numbers
alone under-detect the pastel illustration style.

## Trend by year

Mean pastel share: 2013 .10, 2016 .11, 2019 .13, 2022 .15, 2025 .18 (rises every sampled year).
C5 share: 8% (2013), 5% (2016), 9% (2019), 9% (2022), 13% (2025). C8 share: 1% (2013, 2016), 3%
(2019), 5% (2022). Color-field figures (C4) fall from 32% (2013) to 8% (2022) in this sample.

## Use

- Targets for hand-drawn figures: the C2 and C8 palettes (2-3 coherent hues, flat fills, white
  ground), and C1 for composite layout. Use C4 only where the data is a matrix. Avoid C5-style
  pastel cards and C7 defaults.
- Compare candidate renders side by side before settling on one, and record any look the user
  rejects so it is not offered again.
