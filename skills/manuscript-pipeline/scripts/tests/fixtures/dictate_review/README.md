# dictate_review: fixture for a REVIEW section

Synthetic: a review has no rawdata, so spoken numbers are grounded by a reference pointer
(`ref:<RecNum>#<section>`) and a verbatim quote. `refs/9001.txt` and `refs/9002.txt` are
invented sources (marked SYNTHETIC). Spoken 90 % contradicts source 9001 (85 %): expected
verdict `conflict`, a `num` hole, and a decision item. Spoken turnover 2000 matches 9002.
The unsourced scale-up claim must be a `cite` hole. Paragraph shape in `EXPECTED.json`
(`paragraph_shape`: claim, sources, what they show together) is data for the drafting unit;
the judge does not check it yet. Formats: see `../dictate_cascade/README.md`.
