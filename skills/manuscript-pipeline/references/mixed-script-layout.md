# Mixed-script fonts and rendered line height

For documents that mix scripts (for example Korean and Latin text): font fallback, character
spacing and uneven leading are separate defects from "the formatting was preserved".

## Preservation is not a rendering certificate

Byte-identical styles, paragraph properties and font names prove preserved settings, not good
appearance. The original can already contain fallback-font and line-height defects. Keep source
preservation and rendered typography as separate verdicts. An author request to fix appearance
authorizes scoped formatting changes in a new copy; log the deviations from the source instead of
claiming exact original-format identity.

## Inspect the effective settings and actual output

- Resolve run, character/paragraph style, basedOn chain, document defaults and theme fonts. Inspect
  ascii/hAnsi/eastAsia/cs independently; a Latin family named in eastAsia may lack Korean glyphs and
  be substituted. Check size and script-specific size, bold/italic, language, character spacing,
  width scale, kerning, baseline position, superscript/subscript and document grid behavior. Do not
  infer normal spacing merely from absent direct run attributes.
- Export the exact selected DOCX through Word and inspect actual PDF font spans for each script.
  Record font families and sizes actually used, including fallback, and inspect representative
  mixed-script lines at readable scale. A font-name inventory or XML equality alone is not
  completion.
- Compare consecutive baseline distances in the same paragraph: Latin-only lines, lines entering or
  leaving a second-script span, and successive mixed lines. Map the evidence to paragraph/page
  locations. PDF geometry across adjacent blocks is a candidate signal, not proof that the lines
  share a paragraph. Include exact glyph crops or Word layout evidence when diagnosing uneven
  leading.

## Correct only the demonstrated defect

Preserve approved wording, punctuation, literal quotations, citations, headings, numbering, author
styling and reference identities. Prefer an explicit, supported language-specific font pairing and
measured paragraph leading when required; the goal is stable readable layout, not the same family
name for scripts the font cannot render. Keep intentional type hierarchy and emphasis.

Fixed/exact leading is one task-specific option, not a default rule. Choose a value from measured
output and the governing template, then check each script, accented characters, capitals,
superscripts/subscripts and equations for clipping or collisions. Do not globally force a font
family, size, character spacing, grid setting or fixed point value from a single case. Font-only
changes can still change pagination.

## Revalidate the final saved and outgoing copies

Open the new clean and tracked files in Word without a repair prompt; preserve their intended
revision behavior. Reopen the saved file and render the exact outgoing copy. Check mixed-line
leading and glyph clipping, character spacing/scale, heading hierarchy and spacing,
widows/orphans and keep-with-next, list indents, table widths/row splitting/repeated headers,
caption/note placement, margins/section breaks and footers. Recalculate actual heading pages and
TOC numbers after pagination changes. Confirm text, protected content and numbers independently of
appearance.

Record source and final hashes, actual rendered fonts, sampled paragraph/page locations,
before/after baseline measurements, visual evidence and PASS/FAIL/NOT_RUN limits. A reduced page
count or a successful Word-open check alone does not prove uniform typography.
