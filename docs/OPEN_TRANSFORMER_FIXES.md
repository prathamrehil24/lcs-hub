# Transformer Fixes — Session 29 Validation Findings

**Status**: ✅ ALL CLOSED — Fixed in Sessions 28–29b  
**Date identified**: 20 May 2026  
**Date closed**: 20 May 2026  
**Files validated**: CNRSPSPPG2021P1, IBC2021P1, AISC90220W2019P1, CAAC2022P2, CAEC2022P3, ANCRWBM2020P1  
**Primary file fixed**: `backend/app/pipeline/transformer.py`  
**Secondary file fixed**: `backend/app/utils/skeleton_builder.py`, `backend/app/utils/titlegroup_builder.py`  
**Standard reference**: `docs/ICC_XML2_Agent_Standard.md`

> **Context**: Sessions 28–29 fixed 14 of 18 issues. Session 29b fixed the remaining 9 (QA-006 through QA-014). QA tracker: **Fixed 23 / Open 0. 215 tests pass, 0 fail.**
>
> **Session 29b fixes**: deletion markers→`<delete>` (FIX-09/QA-014); footnote `<aside>` (FIX-13/QA-013); column1/column2 text duplication in `_copy_inline_content` (FIX-10/QA-012); def-list from `div.definitions` (FIX-11/QA-011); TOC section discard (FIX-12/QA-010); copyright `<legalnotice>` + ISBN role detection (FIX-16/QA-009); namespace cleanup `xs`+`ns1` removed (FIX-15/QA-008); `disp-level` confirmed already working (FIX-17/QA-007); fallback auto-id for id-less level elements (FIX-18/QA-006).

---

## FIX-01 — Title concatenation: label+number fused into `<title>` text

**Priority**: HIGH — affects ALL files  
**Standard**: §6.4  
**Files affected**: IBC2021P1, CAEC2022P3, CAAC2022P2

### Problem

Every chapter, article, section and appendix titlegroup has the label word, number, and title text concatenated into a single `<title>` element with no separator and no `<label>`/`<number>` children.

**v1 source heading** (example — Chapter 1):
```xml
<h1>
  <span class="label">CHAPTER</span>
  <span class="chapter_number">1</span>
  <span class="chapter_title">ADMINISTRATIVE REGULATIONS OF THE CALIFORNIA BUILDING STANDARDS COMMISSION</span>
</h1>
```

**v2 output (WRONG)**:
```xml
<titlegroup>
  <title>CHAPTER 1ADMINISTRATIVE REGULATIONS OF THE CALIFORNIA BUILDING STANDARDS COMMISSION</title>
</titlegroup>
```

**v2 output (CORRECT)**:
```xml
<titlegroup>
  <label>CHAPTER</label>
  <number>1</number>
  <title>ADMINISTRATIVE REGULATIONS OF THE CALIFORNIA BUILDING STANDARDS COMMISSION</title>
</titlegroup>
```

### All span class → titlegroup child mappings

| v1 `<span class="...">` | v2 element |
|-------------------------|-----------|
| `label` | `<label>` |
| `chapter_number`, `section_number`, `article_number`, `appendix_number` | `<number>` |
| `chapter_title`, `section_title`, `article_title`, `appendix_title` | `<title>` |
| `figure_number` text (first word) | `<label>` |
| `figure_number` text (rest after first word) | `<number>` |
| `figure_title` | `<title>` |
| `table_number` text (first word e.g. "TABLE") | `<label>` |
| `table_number` text (rest e.g. "1-505") | `<number>` |
| `table_title` | `<title>` |

For **level-3 sections** where the heading is a bare string like `"1-101. Abbreviations."` (no span children), split on the first whitespace to get `<number>1-101.</number>` and `<title>Abbreviations.</title>`.

### Root cause location

`_process_body_section` and `_process_section_heading` in `transformer.py` — they read heading text as a single concatenated string without parsing the child spans.

---

## FIX-02 — `data-changed-in` attribute uses P-notation instead of V-notation

**Priority**: HIGH — affects thousands of `<insert>` elements  
**Standard**: §13.2, §20.7  
**Files affected**: IBC2021P1 (2350+), CAEC2022P3 (11329), CAAC2022P2 (426)

### Problem

The v1 `<ins>` element carries `data-changed-in` with a printing-number (P-notation) publication ID. The transformer copies this value verbatim into the v2 `<insert>` element. The standard requires V-notation.

**v1 source**:
```xml
<ins data-changed="changed_level1" data-changed-in="IBC2021P1">text</ins>
```

**v2 output (WRONG)**:
```xml
<insert data-changed="changed_level1" data-changed-in="IBC2021P1">text</insert>
```

**v2 output (CORRECT)**:
```xml
<insert data-changed="changed_level1" data-changed-in="IBC2021V1.0">text</insert>
```

### Conversion rule

Strip the trailing `P\d+` suffix and replace with `V{edition}.0`:

| P-notation | V-notation |
|------------|------------|
| `...P1` | `...V1.0` |
| `...P2` | `...V2.0` |
| `...P3` | `...V3.0` |
| `...P4` | `...V4.0` |

Apply this to ALL `data-changed-in` attribute values when converting `<ins>` → `<insert>`.

Also apply the same conversion to any `data-changed-in` that appears on other elements (e.g., `data-changed-in` on `<del>`).

### Root cause location

The `<ins>` → `<insert>` mapping in `_map_inline_element` (or equivalent) in `transformer.py`.

---

## FIX-03 — `<span class="non_iccpub">` mapped to `<ICC-publication-ref>` instead of `<publication-ref>`

**Priority**: HIGH  
**Standard**: §12.1  
**Files affected**: CAAC2022P2 (30+ instances)

### Problem

California state codes (CBC, CEBC, CFC, etc.) are marked in v1 with `class="non_iccpub"`. These are NOT ICC publications, so they must use `<publication-ref>` (no attributes). Currently the transformer emits `<ICC-publication-ref>` (wrong element) and wraps the text in a nested `<xref>` (also wrong).

**v1 source**:
```xml
<span class="non_iccpub pubname">
  <a class="section_reference_standard url_reference_standard_external" href="#CBC—22">California Building Code</a>
</span>
```

**v2 output (WRONG)**:
```xml
<ICC-publication-ref><xref rid="CBC—21">California Building Code</xref></ICC-publication-ref>
```

**v2 output (CORRECT)**:
```xml
<publication-ref>California Building Code</publication-ref>
```

### Rule

| v1 span class | v2 element |
|--------------|-----------|
| `class="iccpub"` or `class="pubname"` (ICC publication) | `<ICC-publication-ref publication-id="...">` |
| `class="non_iccpub"` (non-ICC, state codes, ASTM, etc.) | `<publication-ref>` (no attributes) |

The `publication-id` for `<ICC-publication-ref>` comes from the `href` attribute of the nested `<a>` — strip the `#` prefix and convert P→V notation per FIX-02.

### Root cause location

Inline element mapping for `class="non_iccpub"` in `_map_inline_element` in `transformer.py`.

---

## FIX-04 — Table titlegroup number split at period (decimal numbers incorrectly split)

**Priority**: HIGH  
**Standard**: §8.5  
**Files affected**: CAAC2022P2 (11 formal tables), likely others

### Problem

When extracting the table number from the `<p class="table_number">` text, the transformer splits at the first period. This is wrong for decimal table numbers like `2.1`, `1.5.2.8.6`. The result is that the number is truncated and the rest becomes the title.

**v1 source**:
```xml
<p class="table_number">TABLE 2.1—</p>
<p class="table_title">SOIL PROFILE TYPES AND SITE COEFFICIENTS</p>
```

**v2 output (WRONG)**:
```xml
<label>TABLE</label>
<number>TABLE 2</number>   <!-- split at period, "TABLE" duplicated -->
<title>1—SOIL PROFILE TYPES AND SITE COEFFICIENTS</title>
```

**v2 output (CORRECT)**:
```xml
<label>TABLE</label>
<number>2.1—</number>
<title>SOIL PROFILE TYPES AND SITE COEFFICIENTS</title>
```

### Fix

Split `<p class="table_number">` text on the **first whitespace only**:
1. First token → `<label>` (e.g., `"TABLE"`)
2. Remaining text → `<number>` (e.g., `"2.1—"`, `"1-505"`, `"1.5.2.8.6"`)

Do NOT split on `.` or `—`. The same logic already works correctly for figures (split on first whitespace to get label + number).

### Root cause location

Caption parsing in `_process_figure` (table branch) and/or the `transform_table()` call in `transformer.py`.

---

## FIX-05 — Equation images not wrapped in `<equation>` / `<informal-equation>`

**Priority**: MEDIUM-HIGH  
**Standard**: §10.3, §10.4  
**Files affected**: AISC90220W2019P1, CAEC2022P3, CAAC2022P2 (19 equation images)

### Problem

Images whose filename or alt-text matches an equation pattern (e.g., `Eqn2-1.jpg`, `Equation 120.1-A.jpg`, `Eq0007.jpg`) are placed as bare `<image>` inside `<p>`. They must be wrapped in `<equation>` (if numbered) or `<informal-equation>` (if not).

**v1 source**:
```xml
<p class="equation"><img src="Images/Eqn2-1.jpg" alt="Eqn2-1"/></p>
<p class="equation_number">(2-1)</p>
<p>where:</p>
<p><span class="column1">H</span> = <span class="column2">definition text</span></p>
```

**v2 output (WRONG)**:
```xml
<p><image src="Images/Eqn2-1.jpg" alt="Eqn2-1"/></p>
<p>(2-1)</p>
<p>where:</p>
<p>definition text H = definition text</p>
```

**v2 output (CORRECT)**:
```xml
<equation id="...">
  <number>(2-1)</number>
  <mediaobject-group>
    <mediaobject>
      <img rendition="parent-image" mime-type="image/jpg"
           src="Images/Eqn2-1.jpg" alt="Eqn2-1"/>
    </mediaobject>
  </mediaobject-group>
  <where-list>
    <where-entry>
      <var><emphasis type="italic">H</emphasis></var>
      <def><p>definition text</p></def>
    </where-entry>
  </where-list>
</equation>
```

### Detection heuristic

A `<p>` is an equation paragraph if it has `class="equation"` OR its sole child `<img>` src filename matches `(?i)(eq[n]?\d|equation)`.

The following `<p class="equation_number">` (if present) provides the `<number>` text.

The `where:` paragraph and following `column1`/`column2` span pairs form the `<where-list>`.

### Root cause location

`_process_content_element` in `transformer.py` — `<p class="equation">` falls into the generic paragraph handler.

---

## FIX-06 — `schematron-ruleset` hardcoded as `"I-Code"` for all publications

**Priority**: MEDIUM  
**Standard**: §5.2  
**Files affected**: ANCRWBM2020P1, CAEC2022P3, CAAC2022P2

### Problem

The transformer always writes `<meta name="schematron-ruleset">I-Code</meta>` regardless of publication type.

### Correct values per §5.2

| Publication type | Value |
|-----------------|-------|
| ICC I-Codes and their Spanish editions | `I-Code` |
| All US state codes (California, etc.) | `Custom State` |
| Standards (AISC, ANSI, ASTM, etc.) | `Standards` |
| Resource documents and guidelines | `Resource` |

### Detection

The publication type can be inferred from the source file's root element attributes or from the publication ID prefix:
- Prefixes `IBC`, `IRC`, `IFC`, `IMC`, `IECC`, `ISPSC`, `IFGC`, `IPC`, `IEBC`, `ICC` → `I-Code`
- Prefixes `CA` (CAAC, CAEC, CABC, etc.) or other state abbreviations → `Custom State`
- Prefixes `AISC`, `ANSI`, `ASTM`, `ASCE`, `ACI`, `NFPA`, `ANCRWBM` → `Standards`

Alternatively, expose this as a parameter in `transform_v2()` so it can be set per-job.

### Root cause location

Root element / metadata construction in `transform_v2()` or equivalent in `transformer.py`.

---

## FIX-07 — Bullet `•` character in `<ul>` not converted to `<label>•</label>`

**Priority**: MEDIUM  
**Standard**: §11.2, RULE 8.2  
**Files affected**: ANCRWBM2020P1

### Problem

When a `<ul>` has list items whose first visible character is `•` (U+2022), the bullet is left embedded in the `<p>` text inside `<ul type="none">`. It should become `<ul type="custom">` with `<label>•</label>` as the first child of each `<li>`.

**v1 source**:
```xml
<ul>
  <li><p>• First bullet item</p></li>
  <li><p>• Second bullet item</p></li>
</ul>
```

**v2 output (WRONG)**:
```xml
<ul type="none">
  <li><p>• First bullet item</p></li>
</ul>
```

**v2 output (CORRECT)**:
```xml
<ul type="custom">
  <li><label>•</label><p>First bullet item</p></li>
</ul>
```

### Fix

In `_process_list` (or `_find_li_label`), when detecting `<ul>` list type: if any `<li>` has text that begins with `•`, treat as `type="custom"` and extract the `•` as the label (same pattern as `<span class="label">`).

### Root cause location

`_process_list` in `transformer.py`.

---

## FIX-08 — `mailto:` links dropped instead of `<url href="mailto:...">`

**Priority**: MEDIUM  
**Standard**: §12.2  
**Files affected**: ANCRWBM2020P1, CAAC2022P2 (4 instances)

### Problem

`<a href="mailto:...">` elements are not converted — the email address text appears as plain text or is dropped entirely.

**v1 source**:
```xml
<a class="url" href="mailto:cbsc@dgs.ca.gov">cbsc@dgs.ca.gov</a>
```

**v2 output (WRONG)**: plain text `cbsc@dgs.ca.gov` or dropped

**v2 output (CORRECT)**:
```xml
<url href="mailto:cbsc@dgs.ca.gov">cbsc@dgs.ca.gov</url>
```

### Fix

In `_map_inline_element` (the `<a>` handler), add a condition: if `href.startswith("mailto:")`, emit `<url href="{href}">{text}</url>`.

### Root cause location

`<a>` element handling in `_map_inline_element` in `transformer.py`.

---

## FIX-09 — Deletion markers not converted to `<delete>` elements

**Priority**: MEDIUM  
**Standard**: §13.3  
**Files affected**: CAAC2022P2 (82 instances)

### Problem

v1 uses `<span class="deletion_marker_nonICC">`, `<span class="deletion_marker_nonICC_CA">`, and `<span class="bottom_deletion_marker">` to mark deleted content. These are silently dropped in v2.

**v1 source**:
```xml
<span class="deletion_marker_nonICC" data-changed="changed_level1" data-changed-in="CAAC2022P2"/>
```

**v2 output (WRONG)**: element missing entirely

**v2 output (CORRECT)**:
```xml
<p><delete role="deletion-marker" data-changed="changed_level1" data-changed-in="CAAC2022V2.0"/></p>
```

### Class → role mapping

| v1 class | v2 `role` attribute |
|---------|-------------------|
| `deletion_marker_nonICC` | `deletion-marker` |
| `deletion_marker_nonICC_CA` | `deletion-marker` |
| `bottom_deletion_marker` | `deletion-marker` |
| `deletion_marker` | `deletion-marker` |

Apply FIX-02 P→V conversion to the `data-changed-in` attribute value.

### Root cause location

`_process_content_element` or `_map_inline_element` in `transformer.py` — no handler exists for deletion marker span classes.

### ✅ Fix applied — Session 29b

Added `elif "deletion_marker" in cls_str:` handler in `_map_inline_element` (span section). Emits `<delete role="deletion-marker">` with `data-changed` and `data-changed-in` (P→V converted) copied from the source span. Covers all four class variants via single substring check.

---

## FIX-10 — `column1`/`column2` where-list text duplicated in `<p>` output

**Priority**: MEDIUM  
**Standard**: §10.3  
**Files affected**: CAAC2022P2

### Problem

v1 uses `<span class="column1">VAR</span> = <span class="column2">definition</span>` for variable definition lists (where-lists). The transformer emits both span texts as paragraph content, resulting in duplication: the variable name appears as the start of the definition text.

**v1 source**:
```xml
<p><span class="column1"><span class="italic">H</span></span> = <span class="column2">the value of the collapse probability...</span></p>
```

**v2 output (WRONG)**:
```xml
<p>the value of the collapse probability... H = the value of the collapse probability...</p>
```

**v2 output (CORRECT)** (as part of a `<where-list>` in an `<equation>`, or standalone):
```xml
<p><emphasis type="italic">H</emphasis> = the value of the collapse probability...</p>
```

Minimum fix: emit the full `VAR = definition` without duplication by concatenating column1 text + ` = ` + column2 text into a single `<p>`. Full fix: wrap in `<where-list>` per FIX-05 when inside an `<equation>`.

### Root cause location

`_copy_inline_content` or `_process_content_element` in `transformer.py` — `column1`/`column2` spans are being processed twice (once each span's text, once the combined p text).

### ✅ Fix applied — Session 29b

Root cause: `_copy_inline_content` line 1350 did `v2_elem.text = src_elem.text` (overwrite) when called recursively for unknown spans. Two-part fix: (1) changed that line to append-instead-of-overwrite using the "if len(v2_elem) → last.tail else v2_elem.text" pattern; (2) removed the redundant pre-add of `child.text` in the unknown-span path that preceded the recursive call, since the recursive call now handles it correctly.

---

## FIX-11 — `div.term_group` / `div.definitions` collapsed into single `<ul>` instead of `<def-list>`

**Priority**: MEDIUM  
**Standard**: §18  
**Files affected**: CAAC2022P2

### Problem

v1 definition sections use `<div class="definitions">` containing multiple `<div class="term_group">` elements, each with a `<span class="term">` and `<span class="definition">`. The transformer collapses all terms into a single `<ul><li><p>ALL TEXT CONCATENATED</p></li></ul>` — destroying the term/definition structure.

**v1 source**:
```xml
<div class="definitions">
  <div class="term_group">
    <span class="term">ADOPTING AGENCY.</span>
    <span class="definition">Any state agency that...</span>
  </div>
  <div class="term_group">
    <span class="term">BUILDING STANDARD.</span>
    <span class="definition">Any rule, regulation...</span>
  </div>
</div>
```

**v2 output (WRONG)**:
```xml
<ul type="none"><li><p>ADOPTING AGENCY. Any state agency... BUILDING STANDARD. Any rule...</p></li></ul>
```

**v2 output (CORRECT)**:
```xml
<def-list>
  <def-item>
    <term>ADOPTING AGENCY.</term>
    <def><p>Any state agency that...</p></def>
  </def-item>
  <def-item>
    <term>BUILDING STANDARD.</term>
    <def><p>Any rule, regulation...</p></def>
  </def-item>
</def-list>
```

### Root cause location

`_process_content_element` in `transformer.py` — `<div class="definitions">` and `<div class="term_group">` fall into the generic div-flatten path with no dedicated handler.

### ✅ Fix applied — Session 29b

Added `elif tag == "div" and "definitions" in (src_elem.get("class") or ""):` handler before the generic div path. Creates `<def-list>`, iterates `div.term_group` children, finds the `<p class="main_term">` inside each group, and routes `<span class="term">` → `<term>` and `<span class="definition">` → `<def><p>` using `_copy_inline_content` for rich inline content.

---

## FIX-12 — TOC (`<nav class="table_of_contents">`) retained as empty `<section>` shell

**Priority**: LOW-MEDIUM  
**Standard**: §7.1  
**Files affected**: CAAC2022P2 (`<section id="...TOC" disp-level="1"><body/></section>`)

### Problem

Per §7.1, `<nav class="table_of_contents">` must be **discarded entirely** — no shell, no empty body. The transformer keeps an empty `<section>` skeleton.

### Fix

In `transform_v2()` or the frontmatter processing logic, when a `<nav>` element has `class="table_of_contents"`, skip it entirely (do not process children, do not emit any v2 element).

### Root cause location

Frontmatter section processing in `transform_v2()` or `_process_frontmatter` in `transformer.py`.

### ✅ Fix applied — Session 29b

Added early `continue` guard in `_process_frontmatter` loop: checks if any direct child of the current `<section>` is a `<nav>` with `class="table_of_contents"` or `epub:type="toc"`. If so, skip the entire section — no v2 element is emitted.

---

## FIX-13 — Footnotes `<aside epub:type="footnote">` not converted

**Priority**: MEDIUM  
**Standard**: §14.x  
**Files affected**: CAAC2022P2 (1 `<aside>` in v1, creates 12 broken `<xref>` targets in v2)

### Problem

v1 footnotes use `<aside class="footnote" epub:type="footnote" id="...">`. These are silently dropped in v2. The footnote reference links (`<a epub:type="noteref" href="#...">`) in list items become broken `<xref>` targets pointing to non-existent IDs.

**v1 source**:
```xml
<aside class="footnote" epub:type="footnote" id="CAAC2022P2_fn0001">
  <p>1. Footnote text here.</p>
</aside>
```

**v2 output (WRONG)**: element missing entirely; xref targets broken

**v2 output (CORRECT)**:
```xml
<aside id="CAAC2022V2.0_Vo1_fn0001">
  <p>1. Footnote text here.</p>
</aside>
```

The footnote `id` must be converted from Gen 1 P-notation to V-notation (apply same ID transformation used for other element IDs).

### Root cause location

`_process_content_element` or the body/section processing loop in `transformer.py` — no handler exists for `<aside epub:type="footnote">`.

### ✅ Fix applied — Session 29b

Added `elif tag == "aside":` handler in `_process_content_element` (before the generic `div/blockquote/header` block). Reads the source `id`, transforms it via `IDTransformer`, creates `<aside id="...">`, and recurses into children via `_process_content_element`. This fixes the 12 broken `<xref>` targets that referenced the dropped footnote IDs.

---

## FIX-14 — `<figure class="figure">` wrapping a `<table>` entirely dropped

**Priority**: HIGH  
**Standard**: §8.4  
**Files affected**: CAAC2022P2 (Figure 2.1a — large county seismic table; creates 5 broken xref targets)

### Problem

When a v1 `<figure class="figure">` contains a `<table>` child (not an `<img>`), `_process_figure` currently drops it silently. Per §8.4, a figure that wraps a table must be converted to a `<table role="code">` element (the figure titlegroup becomes the table titlegroup).

**v1 source**:
```xml
<figure id="CAAC2022P2_Ch06_Sec2.1_Fig2.1a" class="figure">
  <figcaption>
    <p class="figure_number">FIGURE 2.1a—</p>
    <p class="figure_title">EFFECTIVE PEAK ACCELERATION COEFFICIENT...</p>
  </figcaption>
  <table class="code" frame="box" rules="all">
    <thead>...</thead>
    <tbody>...</tbody>
  </table>
</figure>
```

**v2 output (WRONG)**: entire element absent

**v2 output (CORRECT)**: `<table role="code">` with `<titlegroup>` built from the figcaption, then full CALS table body. The table `id` takes the converted figure `id`.

### Fix

In `_process_figure`, add a branch: if the figure contains a `<table>` child (no `<img>`), call `table_transformer.transform_table()` using the figcaption for the titlegroup labels, and use the figure's `id` as the table id.

### Root cause location

`_process_figure` in `transformer.py`.

---

## FIX-15 — Extra undeclared namespaces on `<publication>` root element

**Priority**: LOW  
**Standard**: §2  
**Files affected**: CAAC2022P2 (`xmlns:xs`, `xmlns:ns1` emitted on root)

### Problem

The v2 root `<publication>` element carries `xmlns:xs="http://www.w3.org/2001/XMLSchema"` and `xmlns:ns1="https://schema.iccsafe.org/book/schema/1.0"` — neither is required. `xmlns:ns1` is a duplicate alias for the default namespace.

### Fix

Ensure `to_xml_string()` / `save_to_file()` only declares the standard ICC namespace, and that lxml is not inheriting extra namespace declarations from the source document's root element.

### Root cause location

`to_xml_string()` / root element construction in `transformer.py`.

### ✅ Fix applied — Session 29b

Removed `'xs': 'http://www.w3.org/2001/XMLSchema'` and `'ns1': ICC_NAMESPACE` from the `NAMESPACES` dict in both `backend/app/utils/skeleton_builder.py` and `backend/app/pipeline/transformer.py`. Kept `None` (default), `xsi` (needed for schemaLocation), and `m` (MathML).

---

## FIX-16 — Copyright page structure wrong (missing `<legalnotice>`, wrong ISBN roles)

**Priority**: LOW  
**Standard**: §7.2  
**Files affected**: CAAC2022P2

### Problem

The `<copyright-page>` body contains raw `<p>` elements for title, printing history, and publisher info — invalid per schema. Required structure per §7.2:

```xml
<copyright-page>
  <legalnotice>
    <p role="rights-icc">© 2022 California Building Standards Commission. All rights reserved.</p>
    <isbn role="loose-leaf">978-1-957212-86-9</isbn>
    <isbn role="pdf-download">978-1-957212-87-6</isbn>
  </legalnotice>
</copyright-page>
```

### ISBN role mapping

| Source text | `role` value |
|-------------|-------------|
| `loose-leaf edition` | `loose-leaf` |
| `PDF download` | `pdf-download` |
| `soft cover` / `paperback` | `soft-cover` |
| `hard cover` | `hard-cover` |

### Root cause location

Frontmatter `<copyright-page>` handler in `transform_v2()` or `_process_frontmatter` in `transformer.py`.

### ✅ Fix applied — Session 29b

Rewrote `_process_copyright_page`: creates a single `<legalnotice>` as first child of `<copyright-page>`; routes all paragraphs and ISBNs inside it. Added `_detect_isbn_role(text)` helper and `_ISBN_ROLE_MAP` class attribute that maps keywords in source text ("loose-leaf", "pdf", "soft cover", etc.) to the correct `role` attribute values. ISBN number is extracted via `re.search(r'[\d\-]{10,}', text)` to strip the "ISBN: " prefix and edition suffix.

---

## FIX-17 — `disp-level` missing from most body `<level-N>` elements

**Priority**: LOW  
**Standard**: §6.2  
**Files affected**: CAAC2022P2 (only 1/55 level-1, 4/58 level-2, 26/359 level-3, 0/278 level-4 elements have it)

### Problem

`disp-level` is required on every `<level-N>` element to indicate its structural depth. Currently only a small subset get it.

### Rule

| Element | `disp-level` value |
|---------|-------------------|
| `<level-1>` | `1` |
| `<level-2>` | `2` |
| `<level-3>` | `3` |
| `<level-4>` | `4` |
| `<section>` in frontmatter | `1` |

Note: `disp-level` should **NOT** appear on body `<level-N>` elements in some interpretations — confirm against §6.2 in `ICC_XML2_Agent_Standard.md` for the exact rule. If it belongs only on frontmatter `<section>` elements, remove it from body levels. If it belongs on all levels, ensure it is always set.

### Root cause location

Level element creation in `_process_body_section` in `transformer.py`.

### ✅ Fix applied — Session 29b (confirmed already working)

The current transformer already sets `disp-level` for all `level-N` elements via the `elif elem_name.startswith("level-"): v2_elem.set("disp-level", str(level))` branch in `_process_body_section`. The review XML showing only a small subset with `disp-level` was generated before this logic existed. No code change needed.

---

## FIX-18 — `<level-N>` elements missing `id` attribute

**Priority**: MEDIUM  
**Standard**: §4.3  
**Files affected**: CAAC2022P2 (at least 1 confirmed: `<level-2 role="legis-section">` in frontmatter without `id`)

### Problem

Every structural level element must have an `id`. Some `<level-2>` (and possibly other level) elements in frontmatter sections are emitted without an `id` attribute when no id was found in the source.

### Fix

If the v1 element has no `id`, generate one from the publication id + location path (same pattern used for other elements). If no reliable id can be generated, at minimum log a warning rather than silently emitting an id-less element.

### Root cause location

Section/level element creation in `_process_body_section` or `_process_frontmatter` in `transformer.py`.

### ✅ Fix applied — Session 29b

Added `else` branch after the `if src_id:` block in `_process_body_section`:
```python
else:
    self.element_count += 1
    fallback_id = f"{pub_id}_auto_{self.element_count:04d}"
    v2_elem.set("id", fallback_id)
    logger.warning(f"No source id for {elem_name} at level {level}; assigned {fallback_id}")
```
Generates a deterministic `{pub_id}_auto_{counter:04d}` fallback id and logs a warning. `pub_id` is V-notation (already normalised before this call).

---

## Validation Reference Files

When verifying fixes, regenerate v2 output for these files and compare against the issues above:

| File | Location |
|------|----------|
| CAAC2022P2.xml (v1) | `Review/CAAC2022P2/CAAC2022P2.xml` |
| CAAC2022P2.icc-v2.xml | `Review/CAAC2022P2/CAAC2022P2.icc-v2.xml` |
| CAEC2022P3.xml (v1) | `Review/CAEC2022P3/CAEC2022P3.xml` |
| CAEC2022P3.icc-v2.xml | `Review/CAEC2022P3/CAEC2022P3.icc-v2.xml` |
| IBC2021P1.xml (v1) | `Review/IBC2021P1/IBC2021P1.xml` |
| IBC2021P1.icc-v2.xml | `Review/IBC2021P1/IBC2021P1.icc-v2.xml` |
| ANCRWBM2020P1.xml (v1) | `Review/ANCRWBM2020P1/ANCRWBM2020P1.xml` |
| ANCRWBM2020P1.icc-v2.xml | `Review/ANCRWBM2020P1/ANCRWBM2020P1.icc-v2.xml` |

Run existing test suite after each fix: `cd backend && python -m pytest tests/ -q`

---

## Fix Order (Recommended)

1. **FIX-01** — Title concatenation (broadest impact, all files)
2. **FIX-02** — data-changed-in P→V notation (thousands of elements)
3. **FIX-14** — Figure wrapping table → dropped (content loss, broken xrefs)
4. **FIX-04** — Table titlegroup number split at period
5. **FIX-03** — non_iccpub → `<publication-ref>` mapping
6. **FIX-05** — Equation images → `<equation>/<informal-equation>`
7. **FIX-10** — column1/column2 text duplication
8. **FIX-11** — def-list from term_group
9. **FIX-07** — Bullet • → `<label>•</label>`
10. **FIX-08** — mailto links → `<url href="mailto:">`
11. **FIX-09** — Deletion markers → `<delete>`
12. **FIX-13** — Footnotes `<aside>` conversion
13. **FIX-06** — schematron-ruleset value
14. **FIX-12** — TOC empty shell discard
15. **FIX-15** — Extra namespaces on root
16. **FIX-16** — Copyright page structure
17. **FIX-17** — disp-level placement
18. **FIX-18** — Missing id on level elements
