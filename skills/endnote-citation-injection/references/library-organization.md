# Library organization

Decisions that held up when a working library was measured, for a lab that cites the same
records from several manuscripts.

| question | answer | why |
| --- | --- | --- |
| one library or one per manuscript? | **one master** | the same record is cited by several papers; a Word citation stores a RecNum *and the library's db-id*, so a manuscript written from a second library cannot be resolved by number in the master |
| how is a record tied to a manuscript? | the `label` field, manuscript ids separated by `; ` | `label` is outside the `refs_ord` sort key, so `safe_refs_update.py` can write it safely; a Smart Group "Label contains <id>" then lists one manuscript's references |
| where does the live library live? | **local**, never inside a synced folder | sync clients reorder or half-write the `.enl` + `.Data` pair; university guides document corrupted libraries |
| backup | a dated ZIP of the closed `.enl` + `.Data` pair, a few generations kept | a closed single file is safe to sync; an open library is not |
| per-manuscript version | at submission, export the manuscript's group (File > Export, or Compressed Library with "Selected references") and file the `.enlx` next to the manuscript | a frozen copy of exactly the records cited then |
| where do PDFs live? | in the manuscript folder, named `Author_Year_<DOI slug>.pdf`; EndNote keeps the DOI/URL | the manuscript folder is shared with co-authors; keep a year letter (`2015a`) the manuscript uses, since the DOI makes names unique and the letter ties the file to the citation |

## Sharing

- Co-authors with EndNote 2025 under a site licence: File > Share on the master, read-only or
  read-and-write per person (the library must be synced to EndNote online first; EndNote 20 and
  older cannot join).
- Anyone else: the per-manuscript `.enlx` snapshot, or an RIS export of the manuscript's group for
  Zotero/Mendeley users.

## Measured traps

- The `.enl` next to the `.Data` folder is a stale snapshot for reading: query
  `<library>.Data/sdb/sdb.eni` (a copy, `mode=ro`).
- `PRAGMA integrity_check` needs the EndNote collations registered (`en_make_sort_key.register`).
- Custom groups are stored as `groups.members = 00 00 00 02 | uint32le count | uint32le ids`;
  group sets live in `misc` code 17 (XML listing group UUIDs), and `misc` code 18 lists the sets
  the left pane shows (a set missing there floats its groups to the top as if they had no set).
  The library db-id is `misc` code 14. Neither table carries an EndNote collation, so writing
  them touches no sort index. No script for this ships here: back up `sdb.eni`, close EndNote
  and rehearse on a copy first.
- Reference attachments imported from Google Scholar are sometimes 200-400 byte `.enw` export
  stubs, not PDFs; check size before trusting a `file_res` row.
