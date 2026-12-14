# Manuscript ledger schema (dictate mode)

A superset of the source-coverage ledger checked by `scripts/restructure_ledger.py`. Every field below is optional
unless marked; a plain `{items[{id,kind,src}], dropped[{src,why}]}` ledger stays valid.
Gates: `restructure_ledger.py check` (coverage, prefixed multi-turn ids via `--units`)
and `check-facts` (per-unit number placement).

```json
{"items": [{
   "id": "I12", "kind": "observation", "src": ["T01.S003"],
   "slot": "results.yield", "display": "Fig. 2a", "en": "The yield reached 78%.",
   "importance": "main", "author_stated": true, "supersedes": null,
   "numbers": [{"nid": "N12a", "said": "칠십팔 퍼센트", "value": 78, "unit": "%",
                "n": 3, "sd": 2.1,
                "source": "raw:data/run4.xlsx#yield@sample=B2",
                "status": "match"}]}],
 "dropped": [{"src": "T01.S004", "why": "filler"}]}
```

## Item fields

| field | meaning |
|---|---|
| `id` (req) | unique item id |
| `kind` (req) | `method`, `observation`, `interpretation`, `claim`, `cite_wish`, `answer`, `correction`, `decision` (plan-restructure kinds such as `todo` stay valid) |
| `src` (req) | unit ids this item rests on; prefixed ids (`T01.S003`) when the units come from several turns |
| `slot` | where it belongs in the paper, e.g. `results.yield`, `methods.cultivation`. The prefix picks the section packet (`results.`, `discussion.`, `introduction.`, `methods.`, `conclusions.`, `abstract.`, `highlights.`, `cover_letter.`; `front.` for journal and title). Conventions the packets read: `introduction.context` / `.prior_work` / `.gap` / `.aim` (the four moves; every item but the aim is a `cite_wish`), `methods.system` (the system as a whole, drawn into the Abstract and the cover letter), `<slot>.display` (what a figure shows: a note, never a sentence), `front.journal` (a pending journal decision becomes the cover letter's `decision` hole) |
| `display` | the figure or table it is shown in, if any |
| `en` | the English rendering, written only from this item and its numbers |
| `importance` | `main`, `support`, `minor` |
| `author_stated` | true when the author said it; false for an interpretation the model proposes (goes to the decision list) |
| `hedged` | true when the author hedged the statement ("~인 것 같아", "아마", "확실하진 않아"; `references/dictate_rendering_ko_en.md` section 1). The packet marks the item hedged and `dictate_packet.py --check` reports HEDGE-DROPPED when its paragraph carries no hedge word. An `author_stated` interpretation is hedged by kind |
| `cites` | (cite_wish only; written by `dictate_cite.py resolve --apply`, never by hand or by a lane) the pool record keys that close the item's cite hole; see "Citations" |
| `supersedes` | one item id or a list of ids this item replaces (a correction); the replaced items, their numbers and any paragraph using them become stale |
| `numbers` | list of number records, below |

## Number record

| field | meaning |
|---|---|
| `nid` | unique number id; prose refers to it as a token, never as a bare number |
| `said` | the surface form in the unit, exactly as spoken or typed |
| `value` | normalised value; `check-facts` matches on this (Korean via `knum.py`) |
| `unit` | canonical unit (`%`, `mM`, `degC`, `h`, `min`, `fold`, `pH`, ...) |
| `approx` | true when the speaker hedged ("약", "정도", "쯤", "가량"); the reconcile step uses a wider tolerance for approx values |
| `n`, `sd` | replicate count and spread, when stated |
| `source` | where the number is grounded, or `null` |
| `status` | see below |

`source` forms (exactly one, or `null`):

- `raw:<path>#<column>@<key>=<v>`: a rawdata cell, found by column and key value.
  Aggregate form `raw:<path>#<column>@<key>=<v>|agg=mean`: `agg` is `mean`, `sd`, `n`, `min`
  or `max` over the rows the key selects (`<v>` = `all` selects every row). `n` is how a
  replicate count is sourced (`raw:r.csv#replicate@replicate=all|agg=n`).
- `prot:<PROT-id>@v<N>#<field>`: a protocol field at a pinned version; for settings
  (temperature, pH, time) that have no rawdata.
- `ref:<RecNum>#<page or section>`: a cited reference; the record must also carry
  `quote`, the verbatim source text the number was read from.
- `null`: nothing found yet.

`status`:

- `spoken`: only said, not yet compared with a source.
- `match`: equals the source within the stated precision.
- `rounding`: equals the source after rounding; the paper uses the sourced value.
- `conflict`: differs from the source; goes to the end decision list, never silently fixed.
- `no-source`: a source was required and none exists (a `num` hole).
- `derived`: computed from other ledger numbers (give the nids in `from`).

## Reconcile (`scripts/dictate_reconcile.py`)

Intake leaves a number as `spoken` with `source: null`. The reconcile step sets both; nothing
else may move a number to a printable status.

- A number that has a pointer is read at that pointer and compared.
- A number with no pointer gets candidates by rule: the item's `display` selects the table
  (`Fig. 1` -> a file named `fig1...`), the unit selects the column by name suffix
  (`yield_pct`, `titer_mM`, `time_h`), the first column of a table is its key, and a measure
  is read at the key cell a sibling number of the same item named (one row = the cell,
  several rows = their mean, no key = all rows). A method number looks at protocol fields
  first. A candidate found through the display or a sibling key is adopted whatever the
  verdict; otherwise only the single candidate that agrees with the spoken value is adopted.
  Several candidates and none singled out = `unassigned`: the number stays `spoken` until a
  pointer is written into the ledger by hand.
- Tolerance: a plain value agrees when the source rounds to it at the stated decimals
  (78 vs 77.97; 7 vs 7.5 does not). With `approx: true` the window is the larger of half a
  unit of the last significant digit (about 60 = 55 to 65) and 5 % of the value.
- Equal = `match`, inside the window = `rounding`, outside = `conflict`. A conflict becomes
  one `[spoken vs source]` line in `DECISIONS.md` and a `num` hole in the text.
- Not compared: numbers of a superseded item, the old value repeated inside its correction,
  `derived` numbers, and plain counts with no candidate (they stay `spoken`).
- Rawdata is read from `raw/`, `data/` or `rawdata/` (`.csv`, `.tsv`) and protocols from
  `protocol/` or `protocols/` (`PROT-NNN_vN.md`) under the run directory or `--root`.

## Number tokens in drafted prose

Prose never holds a bare number; it holds one of three tokens (`draft_ground.py` checks them):

- `{{N:nid}}`: renders as value plus unit (`78%`, `37 °C`, `12.5 mM`, bare count if no unit).
- `{{N:nid|word}}`: renders as the word (`two`); the word must equal the ledger value.
  This is the only way to write a ledger count in words; a spelled-out quantity with no
  token (`seventy-eight percent`, `three replicates`) is a SPELLED-NUMBER finding.
- `{{N:= expr | explanation}}`: a derived value. `expr` uses nids, numbers, `+ - * /`,
  parentheses, `round(x[, nd])` (half up) and `mean(a, b, ...)`; nids in it avoid `-`.
  Every nid must be printable; the explanation is required.

Printable statuses: `match`, `rounding`, `derived`. A token to `spoken`, `conflict`,
`no-source`, an unknown nid, or a number of a superseded item fails.

## Citations (`scripts/dictate_cite.py`)

A `cite_wish` item is a cite hole until the run's citation pool closes it. The loop runs
once per document, before the Introduction is drafted (`dictate_state.py next` says
`cite-loop` while there are cite holes and no pool), and again whenever the pool changes.

**Marker.** EndNote's temporary citation `{First author, Year #RecNum}`; several records
in one marker are `{Aster, 2019 #9001; Bram, 2021 #9002}`. It passes through
a `--prose` docx renderer as plain literal text, EndNote's
"Update Citations and Bibliography" converts it into a field, `draft_ground.py` reads it as
a citation (it clears `PRIOR-WORK`), `hole_check.py` does not count it as a hole (a `#?`
RecNum is a legacy hole), and the numbers inside it are not bare numbers. A marker is
written only from the packet; a lane never composes one.

**Pool.** `<run>/citations/pool.json`:

```json
{"schema": 1, "store_roots": [],
 "records": [{"key": "R1", "recnum": 9001, "first_author": "Aster", "year": 2019,
              "authors": ["..."], "title": "...", "journal": "...", "doi": "10.0000/synth.0001",
              "stored": "sources/R1_aster_2019.txt",
              "supports": [{"hole": "I25", "quote": "a second enzyme is coupled ...", "loc": "p. 2"}]}]}
```

- `stored` is relative to `citations/` (text, Markdown or PDF; PDF needs `pypdf` or
  `fitz`). A path outside it is read only under a root listed in `store_roots`, read-only;
  an external reference store is reached that way only, and that path is untested.
- A record **closes** hole `H` when it has a RecNum, its stored file is on disk and
  readable, and one `supports` entry for `H` has a location and a quote of at least 5 words
  that occurs in the stored text (compared after NFKC, typographic quotes and dashes,
  whitespace and case are normalised). A record without a stored file is a **candidate**.
- `dictate_cite.py resolve --apply` writes the closing keys into the item's `cites` (temp
  file, read back, `os.replace`) and removes keys that no longer close it. The packet does
  not trust `cites` alone: every build re-checks the pool, so an item whose source vanished
  is a cite hole again at once (`holes` says REOPENED until `resolve --apply` runs).
- Candidates arrive through `dictate_cite.py needs` (the open holes and their statements,
  JSON) and `dictate_cite.py ingest <candidates.json>` (`{"schema": 1, "from": "<search>",
  "records": [...]}` in the record form above; matched by DOI, then key; only empty fields
  are filled and supports are appended; a conflicting field is refused, not overwritten).
  Which search fills the candidates file is outside this script (`research-search`).

**Gate codes** (`draft_ground.py --pool <pool.json | none>`, run by the gate record):
`CITE-UNPOOLED` (a marker whose RecNum is not in the pool, or any marker with `--pool
none`), `CITE-MISMATCH` (author or year differ from the record), `CITE-UNSTORED` (the
record is a candidate or its file is gone), `CITE-UNSUPPORTED` (the record's quote supports
no item named in the paragraph). `dictate_packet.py --check` adds `MARKER-MISSING` (a
closed item's marker is in no slice naming the item) and `CITE-HOLE-CLOSED` (its cite hole
is still written). `dictate_gate.py` records `pool_sha256` and `pool_sources` (the stored
state of every record); any change gives `STALE-POOL`, so the renderer refuses the run.

**`ref:` numbers.** A number record's `source: "ref:<RecNum>#<loc>"` names the same pool
record by RecNum. When the run has a pool, `dictate_reconcile.py` requires that record to
be stored and its stored text to contain the number's `quote`; otherwise the number is
`no-source`. Without a pool the quote alone is compared, as before.

## Rules the gates enforce

1. Every unit is cited by an item or dropped with a reason (`check`).
2. Every number in a unit (ASCII or spoken Korean attached to a unit word) appears in
   `numbers[].value` of an item that cites THAT unit, or the unit is dropped
   (`check-facts`). A number elsewhere in the ledger does not count.
3. Two equal numbers in one unit need two records.
4. Exit codes: 0 pass, 1 problem found, 2 BLIND (input missing or unreadable).
