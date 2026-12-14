# Venue size registry (ASK ONCE for the current notice, otherwise the size is an ASSUMPTION)

Every preset has `page.confirmed: false` until a venue notice has been read; QC prints it as `Q01 INFO: ASSUMED size`.
Record the notice (URL or file, date) in the spec: `"page": {"source": "venue-notice", "source_ref": "..."}`.

| size | use | status |
|---|---|---|
| A0 84.1 x 118.9 cm portrait (ISO 216) | `a0_portrait` default | assumption |
| 36 x 48 in (91.44 x 121.92 cm) portrait | `us_36x48_portrait` | assumption |
| A0 118.9 x 84.1 cm landscape | `a0_landscape`, QC-only | assumption |
| 48 x 48 in (121.92 cm) square | `square_48in`, QC-only | assumption |
| A0 84.1 x 118.9 cm (3 mm bleed only if the printer asks) | `a0_portrait_proposal` default | assumption |
| A1 59.4 x 84.1 cm | `a1_portrait` | unconfirmed option |

Venues change board sizes between years: always read the current notice.
PowerPoint's maximum slide side is 56 in = 142.2 cm: every size above is native 1:1 (1 pt on the slide = 1 pt printed).

## Print rules (all venues)
- PDF at the exact page size (check with `poster_qc.py --pdf`, tolerance 0.1 cm), fonts embedded, RGB unless the print shop says
  CMYK, no bleed or crop marks unless the shop asks.
- Image effective dpi at placed size: >= 300 ideal, 150 accepted for wall viewing, data panels CRIT below 100 dpi, logos CRIT below
  72 dpi. Prefer vector logos.
- Keep absolute type floors when the board changes: re-flow with another preset and cut words, never scale type down.
- Printer rules differ: ask the shop for the file spec once and record it in the job notes.

## Type floors per preset (min_pt, enforced by Q02 for AP-named roles; foreign posters use `any` only)
a0_portrait / us_36x48_portrait: any 20, body 26, caption 20, reference 20. a0_landscape: any 20, body 24, caption 20.
square_48in: any 22, body 28. a0 proposal: any 18, body 24, caption 18, sim_label 20. a1: any 16, body 20.
