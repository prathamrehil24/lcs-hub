# Session 28 Changes — Transformer: Figure, List, Table-Notes & Entity Fixes

**Date**: 20 May 2026  
**Status**: ✅ COMPLETE  
**QA Tracker**: [QA_BUG_TRACKER.md](QA_BUG_TRACKER.md)

---

## Overview

Four transformer correctness bugs fixed in a single session. All bugs were identified by comparing the live output against the ICC XML v1→v2 standard (RULE 5.2, 8.1, 8.2, 4.4) and the review reference files in `Review/`. No new features were added; all changes are pure bug-fixes to `backend/app/pipeline/transformer.py`.

**Tests**: 27 transformer unit tests pass, 0 regressions.

---

## Bugs Fixed

### QA-002 — Figure transformation missing `<titlegroup>` and wrong image wrapper

**File**: `backend/app/pipeline/transformer.py`  
**Method**: `XMLTransformer._process_figure`  
**Standard**: ICC_XML_V1_to_V2_Conversion.md RULE 5.2, RULE 5.3

**XML v1 input**:
```xml
<figure class="figure" id="IRCComm2024P1_Pt03_Ch03_SecR301.2_FigR301.2_1">
  <figcaption>
    <p class="figure_number">FIGURE R301.2(1)</p>
    <p class="figure_title">WEATHERING MAP</p>
  </figcaption>
  <img src="Images/FigR301.jpg" alt="FIGURE R301.2(1)"/>
</figure>
```

**XML v2 output before fix**:
```xml
<figure id="...">
  <image src="Images/FigR301.jpg" alt="FIGURE R301.2(1)"/>
</figure>
```
(No `<titlegroup>`, wrong element name `<image>` instead of `<img>`, missing `mime-type` and `rendition` attributes)

**XML v2 output after fix**:
```xml
<figure id="...">
  <titlegroup>
    <label>FIGURE</label>
    <number>R301.2(1)</number>
    <title>WEATHERING MAP</title>
  </titlegroup>
  <mediaobject>
    <img src="Images/FigR301.jpg" mime-type="image/jpg"
         rendition="parent-image" alt="FIGURE R301.2(1)"/>
  </mediaobject>
</figure>
```

**Root Cause**  
The `elif src_img is not None:` branch of `_process_figure` only created `<figure><image .../>` — it never read the `<figcaption>` content, never built a `<titlegroup>`, and used the wrong element name `image` instead of `img` inside `<mediaobject>`.

**Changes**:
- Parse `<p class="figure_number">` text → split on first whitespace into `label` + `number` (e.g. `"FIGURE R301.2(1)"` → `label="FIGURE"`, `number="R301.2(1)"`)
- Parse `<p class="figure_title">` → `title`
- Also handles already-structured v1 with existing `<titlegroup>` children (`<label>`, `<number>`, `<title>`)
- Build `<titlegroup>` via `TitlegroupBuilder.build_titlegroup()`
- Wrap `<img>` in `<mediaobject>`; set `mime-type` from extension (`.jpg`→`image/jpg`, `.png`→`image/png`, `.svg`→`image/svg+xml`); set `rendition="parent-image"`

---

### QA-003 — Ordered list `<li>` items missing `<label>` element

**File**: `backend/app/pipeline/transformer.py`  
**Methods**: `XMLTransformer._process_list` (rewritten), `XMLTransformer._copy_inline_content` (new param), `XMLTransformer._find_li_label` (new helper)  
**Standard**: ICC_XML_V1_to_V2_Conversion.md RULE 8.1, RULE 8.2

**XML v1 input**:
```xml
<ol class="no_mark">
  <li><p><span class="label">1.</span> First item content.</p></li>
  <li><p><span class="label">2.</span> Second item.</p></li>
  <li><p><span class="label">a.</span> Sub item.</p></li>
</ol>
```

**XML v2 output before fix**:
```xml
<ol type="custom">
  <li><p>1. First item content.</p></li>
  <li><p>2. Second item.</p></li>
  <li><p>a. Sub item.</p></li>
</ol>
```
(`<label>` missing; label text duplicated inside `<p>`)

**XML v2 output after fix**:
```xml
<ol type="custom">
  <li><label>1.</label><p>First item content.</p></li>
  <li><label>2.</label><p>Second item.</p></li>
  <li><label>a.</label><p>Sub item.</p></li>
</ol>
```

**Root Cause**  
`_process_list` never extracted `<span class="label">` from `<li>` content; it also used a static `type="none"` for all `<ul>` regardless of child content.

**Changes**:

*New helper* `_find_li_label(li_elem)` — scans the first `<p>` child of `<li>` for `<span class="label">` and returns its text.

*Rewritten* `_process_list`:
- `<ol>` → always `type="custom"`; always emits `<label>` per `<li>`
- `<ul>` — inspects all `<li>` children: if any has `<span class="label">` → `type="custom"` with `<label>`; if `where` class → `type="where"`; otherwise → `type="none"`
- After emitting `<label>`, the first `<p>` is copied with `skip_label_span=True` so the label text does not appear twice in the output

*Modified* `_copy_inline_content` — added `skip_label_span: bool = False` parameter; when `True`, the first `<span class="label">` encountered is silently dropped and its trailing tail text is preserved as paragraph content.

---

### QA-004 — Table notes (`<div class="table_notes">`) completely missing from v2 output

**File**: `backend/app/pipeline/transformer.py`  
**Methods**: `XMLTransformer._build_table_notes` (new), `XMLTransformer._collect_note_content` (new), `XMLTransformer._process_figure` (updated), `XMLTransformer._process_content_element` (updated)  
**Standard**: ICC_XML_V1_to_V2_Conversion.md RULE 4.4, RULE 8.3

**XML v1 input** (inside `<figure>` wrapping a table):
```xml
<div class="table_notes">
  <div class="figure_note" epub:type="rearnote">
    <p class="figure_note_SI"><span class="run_in">For SI:</span> 1 inch = 25.4 mm</p>
    <div class="list">
      <ol class="no_mark">
        <li><p class="note"><span class="label">a.</span> Note text A.</p></li>
        <li><p class="note"><span class="label">b.</span> Note text B.</p></li>
      </ol>
    </div>
  </div>
</div>
```

**XML v2 output before fix**: `<div class="table_notes">` content was entirely lost — the transformer located only the `<table>` element and discarded everything else in the figure.

**XML v2 output after fix**:
```xml
<table-notes>
  <table-note>
    <p>For SI: 1 inch = 25.4 mm</p>
    <ol type="custom">
      <li><label>a.</label><p>Note text A.</p></li>
      <li><label>b.</label><p>Note text B.</p></li>
    </ol>
  </table-note>
</table-notes>
```
(Appended inside `<table>` after `</tgroup>`, per v2 schema)

**Root Cause**  
`_process_figure`'s table branch called `table_transformer.transform_table()` which only handled the `<table>` element. The `<div class="table_notes">` sibling inside the figure was never processed. Additionally, standalone `<div class="table_notes">` (not inside a figure) fell into the generic div-flatten path in `_process_content_element`.

**Changes**:

*New* `_build_table_notes(notes_div, v2_table)` — creates `<table-notes><table-note>` on the v2 table element. Enforces RULE 4.4: only ONE `<table-note>` regardless of the number of `<div class="figure_note">` wrappers in the source.

*New* `_collect_note_content(src_elem, v2_note)` — recursively walks transparent v1 div wrappers (`table_notes`, `figure_note`, `list`) and deposits all `<p>` and `<ol>`/`<ul>` directly into the single `<table-note>`. Lists delegate to `_process_list` (so QA-003 labels work inside notes too).

*Updated* `_process_figure` (table branch) — after `v2_parent.append(tbl)`, scans direct children of the figure for `<div class="table_notes">` and calls `_build_table_notes`.

*Updated* `_process_content_element` — new case for `tag == "div" and "table_notes" in class`: intercepts before the generic div-flatten path; checks if the last child of `v2_parent` is a `<table>` or `<informal-table>` and attaches notes to it (standalone table case).

---

### QA-005 — Numeric XML entities (`&#x2032;`, `&#x2033;`) serialised as bare Unicode characters

**File**: `backend/app/pipeline/transformer.py`  
**Methods**: `XMLTransformer._restore_entities` (new classmethod), `to_xml_string`, `to_xml_bytes`, `save_to_file`

**v1 source text**: `(scale: 1&#x2033;=20&#x2032;-0&#x2033;)`  
**v2 output before fix**: `(scale: 1″=20′-0″)`  
**v2 output after fix**: `(scale: 1&#x2033;=20&#x2032;-0&#x2033;)`

**Root Cause**  
lxml's XML parser converts all `&#xNNNN;` numeric character references into their Unicode code-points during parsing. On serialisation it emits the bare Unicode characters (valid UTF-8) rather than the original entity form. ICC documents require the entity form for typography correctness.

**Changes**:

*New class attribute* `_ENTITY_RESTORE: Dict[str, str]` — maps Unicode characters to the entity references that must appear in the output:

| Unicode | Entity | Symbol |
|---------|--------|--------|
| U+2032 | `&#x2032;` | ′ PRIME (feet) |
| U+2033 | `&#x2033;` | ″ DOUBLE PRIME (inches) |
| U+00A0 | `&#x00A0;` | non-breaking space |
| U+2013 | `&#x2013;` | – EN DASH |
| U+2014 | `&#x2014;` | — EM DASH |

*New classmethod* `_restore_entities(xml_text: str) → str` — iterates `_ENTITY_RESTORE` and replaces each Unicode character with its entity form.

Applied in all three output paths: `to_xml_string`, `to_xml_bytes`, `save_to_file`.

---

## New Methods / Helpers Added

| Method | Purpose |
|--------|---------|
| `_find_li_label(li_elem)` | Extract `<span class="label">` text from first `<p>` of `<li>` |
| `_build_table_notes(notes_div, v2_table)` | Build `<table-notes><table-note>` on a v2 table element |
| `_collect_note_content(src_elem, v2_note)` | Recursively collect `<p>` / `<ol>` from nested note divs |
| `_restore_entities(xml_text)` | Post-serialisation: replace Unicode chars with XML entity refs |

---

## Modified Files

| File | Change |
|------|--------|
| `backend/app/pipeline/transformer.py` | All four bug fixes (see above) |
| `docs/QA_BUG_TRACKER.md` | QA-002 through QA-005 added |
| `docs/SESSION_28_CHANGES.md` | This file |
| `PROGRESS.md` | Session 28 entry added |
| `docs/README.md` | Session 28 registered in documentation status table |

---

## Standard References

| Rule | Standard location | What it governs |
|------|-------------------|-----------------|
| RULE 5.2 | ICC_XML_V1_to_V2_Conversion.md | Figure conversion: titlegroup + mediaobject/img |
| RULE 5.3 | ICC_XML_V1_to_V2_Conversion.md | Image file rules: mime-type, rendition="parent-image" |
| RULE 4.4 | ICC_XML_V1_to_V2_Conversion.md | Table notes: single `<table-note>` under `<table-notes>` |
| RULE 8.1 | ICC_XML_V1_to_V2_Conversion.md | Ordered lists: `type="custom"`, `<label>` in every `<li>` |
| RULE 8.2 | ICC_XML_V1_to_V2_Conversion.md | Unordered lists: type determined by child `<span class="label">` |
| RULE 8.3 | ICC_XML_V1_to_V2_Conversion.md | Lists inside table notes: one `<table-note>`, no split |
