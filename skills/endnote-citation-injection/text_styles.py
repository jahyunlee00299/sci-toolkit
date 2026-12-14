"""
text_styles.py - build and validate EndNote's per-record character formatting (refs.text_styles).

The library keeps italics, superscripts and the like outside the field text, in one XML value:

    <record><field id="4"><run start="0" /><run face="italic" start="23" /><run start="46" /></field></record>

* field id 4 = title (ids seen in the live library: 2 author, 4 title, 15 keywords, 18 abstract, 20 url)
* `start` = 0-based character offset into the field text, counted in UTF-16 code units (EndNote is
  a Windows/UTF-16 program; the two agree for every BMP character)
* a run lasts until the next run starts; a run carries at most one `face` and/or a `charset`
* faces this tool writes: italic, bold, superscript, subscript, underline

The field TEXT is never touched here: a span is located in the stored text and the run list is
rebuilt around it, merging with the runs already stored (other fields are left as they are).

Span spec (one dict per styled stretch):
    {"text": "Bacillus subtilis", "face": "italic"}               # the text must occur exactly once
    {"within": "NAD+", "text": "+", "face": "superscript"}       # `within` must occur once; `text` is
                                                                  # searched inside it (first hit)
    optional: "field": 4 (default title), "nth": 2 (1-based occurrence), "all": true
"""

import re
import xml.etree.ElementTree as ET

FACES = ("italic", "bold", "superscript", "subscript", "underline")
RUN_ATTRS = {"start", "face", "charset"}

# field id -> refs column. Only ids verified against the live library are listed; anything else is
# refused rather than guessed (extend after checking a record that carries the id).
FIELD_COLUMNS = {2: "author", 4: "title", 15: "keywords", 18: "abstract", 20: "url"}
COLUMN_FIELDS = {v: k for k, v in FIELD_COLUMNS.items()}


class StyleError(ValueError):
    pass


# ---------------------------------------------------------------- UTF-16 helpers
def u16len(s):
    return len((s or "").encode("utf-16-le")) // 2


def u16offset(s, idx):
    """UTF-16 unit offset of the character index `idx` of the Python string `s`."""
    return u16len(s[:idx])


# ---------------------------------------------------------------- parse / serialise
def _parse(xml):
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise StyleError("text_styles is not well-formed XML: %s" % exc)
    if root.tag != "record":
        raise StyleError("text_styles root must be <record>, got <%s>" % root.tag)
    return root


def _dump(root):
    return ET.tostring(root, encoding="unicode")


def roundtrip(xml):
    """Parse and serialise again; equals the input for every value EndNote itself wrote."""
    return _dump(_parse(xml))


def _run_element(attrs, start):
    el = ET.Element("run")
    for k in ("face", "charset"):          # attribute order as EndNote writes it
        if attrs.get(k) is not None:
            el.set(k, attrs[k])
    el.set("start", str(start))
    return el


# ---------------------------------------------------------------- validation
def validate_text_styles(xml, texts):
    """Return a list of problems (empty = valid). `texts` maps column name -> the field text the
    runs refer to (the text AS IT WILL BE STORED). Empty / None `xml` is valid (no formatting)."""
    if xml is None or xml == "":
        return []
    problems = []
    try:
        root = _parse(xml)
    except StyleError as exc:
        return [str(exc)]
    seen = set()
    for child in root:
        if child.tag != "field":
            problems.append("unexpected element <%s> under <record>" % child.tag)
            continue
        try:
            fid = int(child.get("id", ""))
        except ValueError:
            problems.append("field id %r is not an integer" % child.get("id"))
            continue
        if fid in seen:
            problems.append("field id %d appears twice" % fid)
        seen.add(fid)
        col = FIELD_COLUMNS.get(fid)
        if col is None:
            problems.append("field id %d is not a known field (known: %s)" % (fid, sorted(FIELD_COLUMNS)))
            continue
        text = texts.get(col)
        if text is None:
            problems.append("field id %d (%s): the record has no such text to format" % (fid, col))
            continue
        n = u16len(text)
        prev = -1
        runs = list(child)
        if not runs:
            problems.append("field id %d has no runs" % fid)
        for i, run in enumerate(runs):
            if run.tag != "run":
                problems.append("field %d: unexpected element <%s>" % (fid, run.tag))
                continue
            extra = set(run.attrib) - RUN_ATTRS
            if extra:
                problems.append("field %d: unknown run attribute(s) %s" % (fid, sorted(extra)))
            try:
                start = int(run.get("start", ""))
            except ValueError:
                problems.append("field %d: run start %r is not an integer" % (fid, run.get("start")))
                continue
            if start < 0:
                problems.append("field %d: negative run start %d" % (fid, start))
            if i == 0 and start != 0:
                problems.append("field %d: the first run must start at 0, not %d" % (fid, start))
            if start <= prev:
                problems.append("field %d: run starts must ascend strictly (%d after %d)" % (fid, start, prev))
            if start >= n and not (start == 0 and n == 0):
                problems.append("field %d: run start %d is outside the text (%d characters)" % (fid, start, n))
            face = run.get("face")
            if face is not None and face not in FACES:
                problems.append("field %d: face %r not allowed (use %s)" % (fid, face, "/".join(FACES)))
            prev = start
    return problems


# ---------------------------------------------------------------- span location
def _find_all(hay, needle):
    out, i = [], hay.find(needle)
    while i != -1:
        out.append(i)
        i = hay.find(needle, i + 1)
    return out


def locate(text, span):
    """Return [(start, end)] as PYTHON string indexes for one span spec; raises StyleError when the
    expected word is absent or ambiguous."""
    want = span.get("text")
    if not isinstance(want, str) or want == "":
        raise StyleError("span needs a non-empty 'text'")
    within = span.get("within")
    nth = span.get("nth")
    if within:
        w_hits = _find_all(text, within)
        if len(w_hits) != 1 and nth is None and not span.get("all"):
            raise StyleError("'within' %r occurs %d times in %r" % (within, len(w_hits), text))
        bases = w_hits
        hits = []
        for b in bases:
            j = within.find(want)
            if j == -1:
                raise StyleError("%r not found inside %r" % (want, within))
            hits.append(b + j)
    else:
        hits = _find_all(text, want)
    if not hits:
        raise StyleError("%r not found in %r" % (want, text))
    if span.get("all"):
        chosen = hits
    elif nth is not None:
        if not (1 <= int(nth) <= len(hits)):
            raise StyleError("nth=%s but %r occurs %d time(s)" % (nth, want, len(hits)))
        chosen = [hits[int(nth) - 1]]
    elif len(hits) == 1:
        chosen = hits
    else:
        raise StyleError("%r occurs %d times in %r; give 'nth' or 'all'" % (want, len(hits), text))
    out = []
    for h in chosen:
        if text[h:h + len(want)] != want:      # defensive: the slice must read the expected word
            raise StyleError("offset check failed for %r" % want)
        out.append((h, h + len(want)))
    return out


# ---------------------------------------------------------------- merge
def _field_state(root, fid, n):
    """Per-UTF-16-unit attribute list for field `fid` (plain when the field is absent)."""
    state = [dict() for _ in range(n)]
    for child in root:
        if child.tag == "field" and child.get("id") == str(fid):
            runs = [(int(r.get("start")), {k: r.get(k) for k in ("face", "charset") if r.get(k) is not None})
                    for r in child]
            for i, (start, attrs) in enumerate(runs):
                end = runs[i + 1][0] if i + 1 < len(runs) else n
                for p in range(start, min(end, n)):
                    state[p] = dict(attrs)
    return state


def _runs_from_state(state):
    runs, prev = [], None
    for p, attrs in enumerate(state):
        if p == 0 or attrs != prev:
            runs.append((p, attrs))
        prev = attrs
    return runs or [(0, {})]


def build_text_styles(existing_xml, texts, spans):
    """Return the new text_styles XML: `existing_xml` (may be empty) merged with `spans`.

    texts: column -> field text as stored AFTER the update (titles are not modified here).
    Raises StyleError on an absent/ambiguous word, a bad face, or a clash with a face already on
    the same characters. The result is validated before it is returned."""
    root = _parse(existing_xml) if existing_xml else ET.Element("record")
    by_field = {}
    for span in spans:
        if span.get("face") not in FACES:
            raise StyleError("face %r not allowed (use %s)" % (span.get("face"), "/".join(FACES)))
        fid = int(span.get("field", 4))
        col = FIELD_COLUMNS.get(fid)
        if col is None or texts.get(col) is None:
            raise StyleError("field %s has no text to format" % fid)
        by_field.setdefault(fid, []).append(span)

    for fid, fspans in by_field.items():
        text = texts[FIELD_COLUMNS[fid]]
        n = u16len(text)
        state = _field_state(root, fid, n)
        for span in fspans:
            for (a, b) in locate(text, span):
                ua, ub = u16offset(text, a), u16offset(text, b)
                for p in range(ua, ub):
                    cur = state[p].get("face")
                    if cur not in (None, span["face"]):
                        raise StyleError("%r overlaps an existing %s run at offset %d"
                                         % (span["text"], cur, p))
                    state[p]["face"] = span["face"]
        runs = _runs_from_state(state)
        field_el = None
        for child in root:
            if child.tag == "field" and child.get("id") == str(fid):
                field_el = child
        if field_el is None:
            field_el = ET.Element("field")
            field_el.set("id", str(fid))
            # keep fields in ascending id order, as EndNote writes them
            idx = len(list(root))
            for i, child in enumerate(root):
                if child.tag == "field" and int(child.get("id")) > fid:
                    idx = i
                    break
            root.insert(idx, field_el)
        for old in list(field_el):
            field_el.remove(old)
        for start, attrs in runs:
            field_el.append(_run_element(attrs, start))

    out = _dump(root)
    problems = validate_text_styles(out, texts)
    if problems:
        raise StyleError("; ".join(problems))
    return out


def spans_of(xml, text, fid=4):
    """Human-readable [(face_or_charset, substring)] of the non-plain runs of one field."""
    if not xml:
        return []
    root = _parse(xml)
    out = []
    for child in root:
        if child.tag == "field" and child.get("id") == str(fid):
            runs = list(child)
            u = text.encode("utf-16-le")
            for i, r in enumerate(runs):
                a = int(r.get("start"))
                b = int(runs[i + 1].get("start")) if i + 1 < len(runs) else u16len(text)
                tag = r.get("face") or ("charset=" + r.get("charset") if r.get("charset") else None)
                if tag:
                    out.append((tag, u[a * 2:b * 2].decode("utf-16-le")))
    return out
