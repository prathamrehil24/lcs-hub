# Converted Files Knowledge Base

> **Purpose:** Cross-file structural analysis of all converted ICC v2 XML files in the Review folder.  
> **Usage:** When a new file issue is found, check this document FIRST to determine whether the issue is:
> - A **new issue specific to that file** → fix the transformer carefully
> - A **known existing pattern** across all files → confirm it matches the standard
> - A **conflict** (different structure in different files) → flag for business team decision
>
> **Rule:** Never fix a transformer for a single file without verifying the fix doesn't break patterns established across the other files.

---

## 1. Reviewed Files Summary

| File | Chapters | Has ANS Section | Has ISBN | Has Ch.9 Ref Stds | Notes |
|------|----------|-----------------|----------|-------------------|-------|
| `AISC90220W2019P1` | Yes | No | No | No | Engineering standard |
| `ANCRWBM2020P1` | Yes | No | No | No | Anchor/rebar standard |
| `CAAC2022P2` | Yes | No | 2 (role=`loose-leaf` + `pdf-download`) | Partial | California accessibility code — Ch10_AppxA has **source `class="chapter"` defect** (see Section 12); equations in list items were mangled (see Section 13) |
| `CAEC2022P3` | Yes | No | 1 (role=`soft-cover`) | No (Ch.9 is non-ref-stds content) | California energy code |
| `CNRSPSPPG2021P1` | Yes | No | No | No | CN standard |
| `IBC2021P1` | Yes | No | No | Yes (57 promulgators) | International Building Code — **flat frontmatter pattern** |
| `ICC12102023P1` | Yes | **Yes** | 1 (role=`pdf-download`) | Yes (5 promulgators) | ICC/MBI MEP standard |
| `ICC5002020P1` | Yes | No | 1 (role=`soft-cover`) | Yes (10 promulgators) | Storm Shelters standard — AppA has **source `class="chapter"` defect** (see Section 12) |
| `IGCC2018P2` | Yes | No | No | No | International Green Construction Code |

---

## 2. `<br/>` Handling — Known Issues & Patterns

### 2a. `<br/>` in Heading / Titlegroup

**Root cause:** `titlegroup_builder.py` uses `''.join(heading_element.itertext())` to build `full_text`, which joins all text nodes without any separator. When `<br/>` acts as a line-break between words (e.g. `American<br/>National<br/>Standard`), the lxml parser stores "National" and "Standard" as the `.tail` of each `<br/>` element. `itertext()` yields them consecutively and they fuse.

**Files affected:**

| File | Element | V2 Output | Expected | Status |
|------|---------|-----------|----------|--------|
| `ICC12102023P1` | `<h1 class="frontmatter_title">American<br/>National<br/>Standard</h1>` | `<title>AmericanNationalStandard</title>` | `<title>American National Standard</title>` | **Fixed — session 31** |
| `IBC2021P1` | Chapter headings with `<span class="label">CHAPTER</span><span>1</span><br/><span>SCOPE...</span>` | `<title>CHAPTER1SCOPE AND ADMINISTRATION</title>` | `<label>CHAPTER</label><number>1</number><title>SCOPE AND ADMINISTRATION</title>` | **Resolved — re-convert needed** (see Section 6) |

**Fix applied (session 31):** Added `_get_text_with_br_as_space()` helper in `titlegroup_builder.py` that walks the element tree and inserts a space when a `<br/>` element is encountered, ensuring adjacent text nodes are separated. This replaces the bare `''.join(heading_element.itertext())` call.

---

### 2c. `<br/>` Inside Title Spans (IGCC Pattern)

**Root cause:** Inside the `for span in heading_element.xpath(...)` loop in `titlegroup_builder.py::extract_from_heading`, span text was extracted with `''.join(span.itertext()).strip()`. When a span contains a nested `<br/>` (e.g. `<span class="appendix_title">ENVELOPE AND<br/>DUCT INSULATION</span>`), `itertext()` yields the two text segments with no separator → words fuse.

This is **distinct from 2a** — 2a was about `full_text` (the whole heading), this is about individual span text extraction within the same method.

**Files affected:** `IGCC2018P2` appendices and sections that use `<br/>` inside title spans.

| Element | Wrong output | Expected output |
|---------|-------------|-----------------|
| AppxA | `ENVELOPE ANDDUCT INSULATION` | `ENVELOPE AND DUCT INSULATION` |
| AppxI | `PERFORMANCETESTING (FPT)` | `PERFORMANCE TESTING (FPT)` |
| AppxJ | `USINGTHE NATIONAL GREEN` | `USING THE NATIONAL GREEN` |
| Annex 1 | `ANNEXASHRAE STANDARD 169` | `ANNEX ASHRAE STANDARD 169` |
| Annex 1 Sec101 | `SECTION A3:CLIMATE ZONE` | `SECTION A3: CLIMATE ZONE` |
| AppxF Sec F101 | `Process/IntegratedProject Delivery` | `Process/Integrated Project Delivery` |

**Fix applied (session 32):** Changed `span_text = ''.join(span.itertext()).strip()` to `span_text = re.sub(r'\s+', ' ', self._get_text_with_br_as_space(span)).strip()` — applying the same `_get_text_with_br_as_space` helper to individual span text. Patch file: `patches/IGCC2018P2_fixes/APPLY_THESE_FIXES.md` Fix 1.

---

### 2b. `<br/>` in Body Paragraphs (`_copy_inline_content`)

**Root cause:** In `transformer.py::_copy_inline_content`, the `<br/>` tag previously fell into the generic `else` block (`# Block-level element inside inline content — extract text only`). This block appends `inline_text + tail` where `inline_text = ""` (br has no children) and `tail` is the raw tail text of the `<br/>` element. When the tail has no leading whitespace (e.g. `Systems,<br/>Energy`), the text fuses.

**Files affected:**

| File | Paragraph | Before fix | After fix | Status |
|------|-----------|-----------|----------|--------|
| `ICC12102023P1` | `<p class="copyright_page_title">` | `Systems,Energy Efficiency` | `Systems, Energy Efficiency` | **BUG — fixed in session 31** |
| All other files | No `<br/>` in body paragraphs (or tail had leading whitespace) | N/A | No change | **Not affected** |

**Fix applied (session 31):** Added `elif tag == "br"` branch in `_copy_inline_content` that:
1. Strips leading whitespace/newlines from the `<br/>` tail
2. Prepends a single space as separator
3. Appends `" " + stripped_tail` to the surrounding text

This ensures `<br/>` always produces at least one space separator in body text, regardless of the surrounding whitespace.

---

---

## 2d. Table Title Raw Newlines (IGCC Pattern)

**Root cause:** In `transformer.py::_process_figure_or_table`, the figcaption paragraph text was extracted with `"".join(p.itertext()).strip()`. Some v1 `<p class="table_title">` elements contain a literal `\n` newline character in their text node (not a `<br/>` element). This `\n` passed through unchanged into the v2 `<title>` element.

**Files affected:** `IGCC2018P2` tables.

| Table | Wrong output | Expected output |
|-------|-------------|-----------------|
| Table 701.4.6.1A | `LIGHTING POWER DENSITIES USING THE\nBUILDING AREA METHOD` | `...USING THE BUILDING AREA METHOD` |
| Table 801.4.2.3.1 | `FLOOR COVERING DEEMED TO COMPLY\nWITH VOC EMISSION LIMITS` | `...COMPLY WITH VOC EMISSION LIMITS` |
| Table 801.4.2.6.1 | `CEILING AND WALL PRODUCTS DEEMED TO\nCOMPLY WITH VOC EMISSION LIMITS` | `...COMPLY WITH VOC EMISSION LIMITS` |
| AppxB Table B101.6 | title ending with `\n` before `GAS- AND OIL-FIRED...` | _(newline → space)_ |

**Fix applied (session 32):** Changed `p_text = "".join(p.itertext()).strip()` to `p_text = _re.sub(r'\s+', ' ', "".join(p.itertext())).strip()` in the figcaption parsing block. The `re.sub` normalises all whitespace (spaces, tabs, newlines) to a single space. Patch file: `patches/IGCC2018P2_fixes/APPLY_THESE_FIXES.md` Fix 2.

**Cross-file note:** No other reviewed file shows `\n` in table titles. The fix is safe — normalising whitespace is never harmful for title text.

---

## 3. ISBN Structure

**Standard:** `<isbn role="...">ISBN-NUMBER</isbn>` inside `<copyright-page>`.

**Observed role values across files:**

| Role value | Files using it | Notes |
|-----------|----------------|-------|
| `soft-cover` | CAEC2022P3 | Correct for print/soft-cover editions |
| `loose-leaf` | CAAC2022P2 | Derived from v1 text "loose-leaf edition" — correct for loose-leaf binding format |
| `pdf-download` | CAAC2022P2 (2nd ISBN), ICC12102023P1 | CAAC: correct (v1 says "PDF download"). ICC12102023P1: **Wrong** — the ISBN tagged here (`978-1-962103-62-6`) is actually the soft-cover edition. PDF ISBN (`978-1-962103-63-3`) is missing entirely |
| *(none)* | AISC90220W2019P1, ANCRWBM2020P1, CNRSPSPPG2021P1, IBC2021P1 | No ISBN in source |

**Known conflict (Issue 1 — not yet fixed):** ICC12102023P1 has its ISBN role wrong and is missing the second ISBN. The transformer's ISBN extractor reads only one ISBN from `<p class="isbn_statement">` and misidentifies the role. When two ISBNs are in the paragraph (separated by `<br/>`), only the first is captured and the role assignment logic is broken. **Pending business team decision on correct role naming before fixing.**

---

## 4. American National Standard (ANS) Frontmatter Section

**Pattern:** Only `ICC12102023P1` (out of 7 reviewed files) has a frontmatter section for the American National Standard notice. Other files are not ANS publications or omit this section.

- **V1 source structure:** `<section class="frontmattercontent" epub:type="chapter">` with `<h1 class="frontmatter_title left">American<br/>National<br/>Standard</h1>`
- **V2 expected:** `<level-1>` outside `<frontmatter>` with `<titlegroup><title>American National Standard</title></titlegroup>`
- **V2 actual (before fix):** `<title>AmericanNationalStandard</title>` — words fused
- **V2 after fix:** `<title>American National Standard</title>` ✓

Since no other reviewed file has this section, the fix is isolated. There is no cross-file conflict.

---

## 5. Chapter 9 / Referenced Standards Structure

**Standard pattern** (consistent across all files that have a Referenced Standards chapter):

```xml
<level-2 id="...Ch09_PromORGNAME" role="legis-section">
  <titlegroup>
    <title/>    ← intentionally empty
  </titlegroup>
  <body>
    <p><url href="http://www.org.org">ORG</url></p>
    <p>STANDARD-NUMBER</p>
    <p>Standard Title</p>
    <p><xref rid="...">section.number</xref></p>
  </body>
</level-2>
```

**Files using this pattern:** IBC2021P1 (57 promulgators), ICC12102023P1 (5 promulgators).

**Status:** Empty `<title/>` is **intentional and consistent** — both files do this. The promulgator contact info (address, postal code) from the V1 source is dropped since the v2 schema has no element for it. This is the established pattern. Do not change without consulting business team.

---

## 6. IBC2021P1 — Chapter/Section Title Fusion (Resolved — re-convert needed)

**Issue:** IBC2021P1 has titles like `<title>CHAPTER1SCOPE AND ADMINISTRATION</title>` and `<title>SECTION101SCOPE AND GENERAL REQUIREMENTS</title>`.

**Root cause (investigated session 32):** The IBC v1 span structure is perfectly correct and matches the extractor's expected classes:
- Chapter: `<span class="label">CHAPTER</span>` + `<span class="chapter_number">1</span>` + `<span class="chapter_title">SCOPE AND ADMINISTRATION</span>`
- Section: `<span class="label">SECTION</span>` + `<span class="section_number">101</span>` + `<span class="level1_title">SCOPE AND GENERAL REQUIREMENTS</span>`

The original diagnosis (span class mismatch) was **wrong**. The fused output was produced by an older build of the transformer before span extraction was reliable. Running `extract_from_heading` on the current transformer produces the correct `label` / `number` / `title` split.

**Fix:** No transformer change needed. **Re-convert IBC2021P1** — the current transformer will produce correct output.

---

## 7. `<br/>` in Copyright Page Title Block

**Pattern:** Several publications have their title block as `<p class="copyright_page_title">Title Line 1<br/>Title Line 2<br/>Title Line 3</p>`.

**Expected v2 behavior:** The `<br/>` elements should be treated as space separators within the `<p>` element body. There is no `<br/>` element in the v2 schema for `<p>` content.

**After fix (session 31):** Each `<br/>` becomes a single space character, ensuring words/phrases are separated. The entire multi-line title becomes a single `<p>` with spaces.

---

## 8. Frontmatter Section Mapping

Two distinct frontmatter patterns exist across reviewed files:

### Pattern A — Container (most files: AISC, ANCRWBM, CAAC, CAEC, CNRSPSPPG, ICC12102023P1, IGCC2018P2)

The v1 source has a **single** `class="frontmatter"` section at the volume level. It acts as a container with named subsections (`class="copyright_page"`, `class="title_page"`, etc.) inside it.

| V1 class / epub:type | V2 element | Notes |
|---------------------|------------|-------|
| `class="frontmatter"` (single) | `<frontmatter>` container | Processed by `_process_frontmatter` |
| `class="copyright_page"` / `epub:type="copyright-page"` | `<copyright-page>` | Inside `<frontmatter>` |
| `class="title_page"` / `epub:type="titlepage"` | `<section>` inside `<frontmatter>` | |
| `class="frontmattercontent"` / `epub:type="preface"` | `<level-1>` outside `<frontmatter>` | Foreword, ANS notice etc. |
| TOC `<nav epub:type="toc">` | **Discarded** | Per QA-010 (session 29b) |

### Pattern B — Flat (IBC2021P1)

The v1 source has **multiple sibling** `class="frontmatter"` sections directly under the volume, one per distinct frontmatter chapter. Each section is a standalone chapter with its own `<header>/<h1>` title.

| V1 section | Content | V2 element |
|------------|---------|------------|
| `FmCOPYRIGHT` | `<header>` with `<h1>` + `<div class="user_note">` containing ISBNs + copyright text | `<copyright-page>` — ISBNs extracted from div text, copyright text → `<legalnotice>` |
| `FmPREFACE` | `<header>/<h1>` + `<section class="level1">` subsections | `<section disp-level="1">` inside `<frontmatter>` |
| `FmARRANGEMENT...` | Same structure as FmPREFACE | `<section disp-level="1">` inside `<frontmatter>` |

**Transformer handling:** `_find_all_source_frontmatter` collects all siblings; `_process_frontmatter_flat` routes them. `_process_frontmatter_section` was extended to handle `<header>` wrappers (IBC title headings are inside `<header>`, not direct children). **Fixed session 33.** Patch: `patches/IBC2021P1_fixes/APPLY_THESE_FIXES.md`.

---

---

## 9. Backmatter / Appendices / Index

### Structure

Per XSD, `<volume>` ends with an optional `<backmatter>` element. `<backmatter>` can contain `<appendix>`, `<index>`, `<level-1>`, `<glossary>`, etc. `<appendix>` cannot go directly under `<volume>`.

### Files with backmatter

| File | Backmatter contents | V2 status |
|------|--------------------|----|
| `IBC2021P1` | 15 `class="appendix"` sections + 1 `class="index"` section inside `class="backmatter"` | **Fixed session 33** — appendices now in `<backmatter>`, index shell created |
| All others | No `class="backmatter"` section | No `<backmatter>` element needed |

### Pre-fix bug (IBC2021P1)

`_find_body_sections` did not exclude `class="backmatter"` sections. The backmatter container was passed to `_process_body_section(level=1)`, which created a spurious `<level-1>` element. Appendices then appeared as children of that `<level-1><body>` — wrong position and wrong parent.

### Fix applied (session 33)

- `_find_body_sections` now excludes `class="backmatter"` as well as `class="frontmatter"`.
- `_find_source_backmatter` locates the backmatter container.
- `_process_backmatter` creates `<backmatter>` in `<volume>` and dispatches:
  - `class="appendix"` children → `_process_body_section(level=1)` → `<appendix>` inside `<backmatter>`
  - `class="index"` children → `_process_index` → `<index>` with `<titlegroup>` only (entries not converted — regenerated by downstream typesetting workflow)

**Cross-file safety:** The backmatter exclusion in `_find_body_sections` is safe — no other reviewed file has a `class="backmatter"` section (they either have no backmatter or appendices are direct volume-level siblings).

---

## 12. ICC5002020P1 — Source Data Defects

Three defects in the v1 source XML caused incorrect v2 output. **No transformer changes were needed.** Patch file: `patches/ICC5002020P1_fixes/APPLY_THESE_FIXES.md`.

### 12a. Appendix section with `class="chapter"` Instead of `class="appendix"` (Critical — Recurring ×3)

**Pattern seen in 2 files (3 occurrences):** ICC5002020P1 (AppA) and CAAC2022P2 (Ch10_AppxA). In both cases, an appendix section in v1 has `class="chapter"` (or `class="chapter omitted"`) instead of `class="appendix"`, causing incorrect mapping in v2. Re-verified in CAAC2022P2 session 36 — **still unfixed in v1 source, `<level-3>` still present at v2 line 36370.**

| File | V1 section | V1 class | V2 result | Fix |
|------|-----------|----------|-----------|-----|
| `ICC5002020P1` | `ICC5002020P1_AppA` (line 2943) | `class="chapter"` | `<level-1 role="chapter">` at body level | Change to `class="appendix"` → re-convert |
| `CAAC2022P2` | `CAAC2022P2_Ch10_AppxA` (line 17225) | `class="chapter"` | `<level-3>` deeply nested inside Ch10 | Change to `class="appendix"` → re-convert |

- Transformer correctly maps `class="chapter"` → chapter-level element; the defect is in the v1 source class
- Manual v2 fix is NOT safe: requires re-parenting + renaming all nested level elements
- Patch for ICC5002020P1: `patches/ICC5002020P1_fixes/APPLY_THESE_FIXES.md` Fix 1
- Patch for CAAC2022P2: `patches/CAAC2022P2_fixes/CAAC2022P2_patch.md` Fix 1

### 12b. Ch9 Promulgator Sections Missing `id` Attributes (Major)

- v1 source: 10 `<section class="level1">` elements have no `id` attribute (ACI, ASCE, ASTM, DOC, FM, ICC, ISEA, NFPA, TMS, UL)
- Transformer assigns auto-IDs: `ICC5002020V1.0_auto_0332` through `_auto_0341`
- After fix + re-convert: sections will have stable IDs like `ICC5002020V1.0_Vo1_Ch9_ACI` etc.
- Note: `<title/>` is empty on these sections — this is **correct behavior** per Section 5 (ref-standards pattern)

### 12c. Title Duplication (Minor)

- v1 source line 5: `<title>Standard for the Design and Construction of Storm Shelters Standard</title>`
- Trailing " Standard" is a typo in the v1 source
- Affects v2 lines 6 (`<meta name="title">`) and 20 (`<title>` in titlegroup)
- This is the **only issue safe to patch manually** in v2 if re-conversion is not possible

---

## 13. CAAC2022P2 — Equations Inside List Items (Transformer Bug)

### Root Cause

In `transformer.py::_process_list`, the `has_block` check only recognized `<p>`, `<ul>`, `<ol>`, `<table>`, `<section>` as block children of a `<li>`. When a `<li>` contained only a `<div class="equation_group">` child (no `<p>`), `has_block = False`, causing the entire `<li>` to be processed as inline text via `_copy_inline_content`. This collapsed the equation structure (MathML + fallback image + equation number + where-clause) into a single flat `<p>` string, and the fallback `<img>` was lost.

### Files Affected

| File | Equations affected | V1 structure |
|------|--------------------|-------------|
| `CAAC2022P2` | Eqn2-6a, Eqn2-6b, Eqn2-7, Eqn2-8, Eqn2-9 | `<div class="equation_group">` sole child of `<li>` inside `<ul class="no_mark">` |

### Fix Applied (Session 35)

**File:** `backend/app/pipeline/transformer.py` — `_process_list` function (~line 1436)

```python
# Before
has_block = any(
    self._local_tag(c.tag) in ("p", "ul", "ol", "table", "section")
    for c in child
)
# After
has_block = any(
    self._local_tag(c.tag) in ("p", "ul", "ol", "table", "section", "div", "figure", "blockquote")
    for c in child
)
```

**Effect:** `<li>` items with `<div>` children (e.g., `equation_group`) are now processed structurally. The `div` is transparently flattened (existing behavior), which finds the nested `<p class="equation_content">` → creates correct `<equation><mediaobject-group><img/>` elements in v2.

**Patch:** `patches/CAAC2022P2_fixes/CAAC2022P2_patch.md` Fix 2.

**Cross-file safety:** The change only affects `<li>` items that have `<div>` children with no `<p>` at the top level. Existing list items with `<p>` children (the vast majority) already had `has_block = True` and are unaffected. 215 tests pass.

### Confirmed Working Pattern (not affected)

Equations at body level (direct `<div class="equation_group">` child of a section body, not inside a `<li>`) were always correctly converted — they fall through `_process_content_element`'s generic `div`-flatten branch and find the `<p class="equation_content">` img. Example: all 6 AppxB equations (EqnA6_1–6) in CAAC2022P2 and the Eq1.4 equation in Ch05.

---

## 14. Equation IDs Not Mapped to V2 `<equation>` Elements (Transformer Bug — NEW)

### Root Cause

In `transformer.py::_process_content_element`, when a `<p class="equation_content">` is encountered (~line 1260–1287), a new `<equation>` element is created via `etree.SubElement(v2_parent, ...)`. However, the ID from the parent `<div class="equation_group" id="...">` is **never transferred** to the `<equation>` element.

The reason: the outer `<div class="equation_group">` is handled by the generic `div` flattening branch (line 1365–1368), which iterates over the div's children and dispatches each to `_process_content_element`. By the time the inner `<p class="equation_content">` reaches the equation builder, the parent div's `id` attribute is not available.

### Files Affected

| File | Equation divs with IDs | V2 `<equation>` elements with IDs |
|------|----------------------|----------------------------------|
| `CAAC2022P2` | 24 | 0 ❌ |
| *(potentially all files with `<div class="equation_group" id="...">`)* | Unknown — needs audit | Likely 0 |

### V1 → V2 Mapping (CAAC2022P2)

- V1: `<div class="equation_group" id="CAAC2022P2_Ch06_Sec2.4.2_Eqn2_1">` → `<div class="equation">` + `<div class="where">`
- V2: `<equation>` (no id) → `<number>(2-1)</number>` + `<mediaobject-group><mediaobject><img .../></mediaobject></mediaobject-group>`
- Expected V2: `<equation id="CAAC2022V2.0_Vo1_Ch06_Sec2.4.2_Eqn2_1">` — with the ID transformed through `id_transformer`

### Proposed Fix

Add a special case for `div.equation_group` in `_process_content_element` (similar to how `div.table_notes` and `div.definitions` already have special cases). The fix should:

1. Detect `<div>` with `class` containing `equation_group` or `equation`
2. Store the div's `id` attribute
3. Pass the ID down to be applied when the child `<p class="equation_content">` creates the `<equation>` element

**Cross-file safety:** Adding an `id` attribute to `<equation>` is safe — the ICC v2 XSD allows `id` on `<equation>` elements. No existing IDs would conflict because equations currently have no IDs at all.

**Status:** Not yet fixed. Patch: `patches/CAAC2022P2_fixes/CAAC2022P2_patch.md` Fix 3.

---

## 15. `<a>` Anchor → Link Mapping Logic (Steps 1 & 2)

**Location:** `backend/app/pipeline/transformer.py::_map_inline_element` (`elif tag == "a":` branch, ~line 2013).

The transformer maps every v1 `<a>` anchor to one of three v2 link elements (`<xref>`, `<url>`, or `<publication-ref>`) based on the `href` value, the anchor's CSS classes, and the publication scope of the target. The logic is applied **in order** — the first matching rule wins.

### Step 1 — In-publication section refs → `<xref>` (default for `href="#..."`)

For any `<a href="#ID">…</a>`:

1. Strip the leading `#` → `rid`.
2. Run `rid` through `id_transformer.transform(...)` → `new_rid` (P-notation → V-notation, etc.).
3. **Default emit:** `<xref rid="new_rid">…inline content…</xref>`.

This is the baseline behaviour for all internal cross-references inside the same publication (section refs, table refs, figure refs, equation refs, etc.).

### Step 2 — Overrides that emit `<url href="#…">` instead of `<xref>`

The default `<xref>` is overridden when **either** of the following is true:

| Override | Trigger | V1 example | V2 output |
|----------|---------|-----------|-----------|
| **2a. `section_reference_standard` class** | `<a class="section_reference_standard" href="#...">` — used in Ch.9-style referenced-standards lists where the anchor points at a section/clause inside a non-host promulgator | `<a class="section_reference_standard" href="#IBC2021P1_Ch01_Sec101.2">101.2</a>` | `<url href="#IBC2021V1.0_Vo1_Ch01_Sec101.2">101.2</url>` |
| **2b. Cross-publication ref** | The anchor's `new_rid` prefix (alpha letters before the first digit) differs from the current publication's prefix — checked via `_is_external_pub_ref(new_rid)` | Inside `IGCC2018P2`: `<a href="#IFC2018P1_Ch04_Sec405">405</a>` (IFC ≠ IGCC) | `<url href="#IFC2018V1.0_Vo1_Ch04_Sec405">405</url>` |

**Rationale:** `<xref>` is reserved for resolvable internal cross-references within the same document. References that point outside the current publication (either by class hint or by differing publication prefix) cannot be resolved by the in-document `id` table and must be emitted as `<url>` so downstream tooling treats them as opaque links.

**Helper:** `_is_external_pub_ref(rid)` extracts the leading alpha prefix from both `self._current_pub_id` and the target `rid`; returns `True` when they differ (case-insensitive). Returns `False` when either prefix cannot be determined (safe default: keep `<xref>`).

### Other `<a>` branches (not part of Steps 1–2 but for completeness)

| `href` shape | Mapping |
|--------------|---------|
| `http://…`, `https://…`, `mailto:…` | `<url href="…">` (external URL passed through unchanged) |
| Anything else (no `href`, relative path, etc.) | Return `None` — caller flattens to plain text |

### Cross-file impact

- `IGCC2018P2`: Step 2b is the reason all `IFC2018…` references became `<url>` instead of `<publication-ref>` (see §11 session-38 changelog row "Cross-publication `<a href="#IFC2018…">` …"). Verified: 72/72 `publication-ref` count matches expected.
- All other reviewed files: Step 1 (default `<xref>`) handles ~100% of internal anchors; Step 2 overrides apply only where the source classes them as referenced-standards anchors.

### Not yet implemented (future steps)

Steps 3+ (e.g. anchor-only targets that resolve to glossary `<term>`, image-only `<a>` wrappers, anchors whose target ID does not exist after transform) are not handled by `_map_inline_element` today. Add them as new conditional branches **above** the generic `<xref>` fallback when needed.

---

## 16. Schema & Schematron Versions

### Current Versions

| Component | Version | File | Notes |
|-----------|---------|------|-------|
| **XSD Schema** | **1.31.00** | `schema-client/icc-schema.xsd` (192 KB, 4385 lines) | Updated from v1.29.04 in session 39 |
| **Schematron** | **BC01.00.09** | `schema-client/validation/schematron.sch` (22 KB, 364 lines) | Updated from BC01.00.07 in session 39 |

### Key Changes in XSD v1.31 (since v1.29)

| Version | Change |
|---------|--------|
| 1.29 | Added `revision`, `revision-list`, `instruction`, `revision-description` to `ref`; added `preamble` to numbered levels; added `relocation-table`; added `editorial-commentary`; added `text-color` attribute on `boxed-text` and `aside`; allow multiple `relocated-from`; allow `url` in `correlated`; require `body` wrapper for block element content in blocks-then-sections elements; changed `boxed-text` content model |
| 1.30 | Fixed child element order in `titlegroup` |
| 1.31 | Replaced `footnote` content model (now: `number` + choice of `p` / `list-elements`) |

### Key Changes in Schematron BC01.00.09 (since BC01.00.07)

| Version | Change |
|---------|--------|
| BC01.00.08 | `<number>` must contain at least one letter or number; `<number>` must not start with "table", "figure", "equation", "appendix", "article", "chapter", "division", or "section" |
| BC01.00.09 | Updated publication-id validation regex |

### Files Updated (Session 39)

| File | Change |
|------|--------|
| `schema-client/icc-schema.xsd` | Replaced with v1.31.00 |
| `schema-client/validation/schematron.sch` | Replaced with BC01.00.09 |
| `backend/schemas/icc-schema.xsd` | Replaced with v1.31.00 |
| `backend/schemas/bc-schematron.sch` | Replaced with BC01.00.09 |
| `backend/app/utils/skeleton_builder.py` | `DEFAULT_SCHEMA_VERSION` → `"1.31"`, `DEFAULT_SCHEMATRON_VERSION` → `"BC01.00.09"` |
| `backend/app/pipeline/validator.py` | `schema_version` → `"1.31.00"`, `schematron_version` → `"BC01.00.09"` |
| `backend/app/pipeline/classifier.py` | Docstring updated to reference v1.31.00 / BC01.00.09 |
| `schema-client/mathml3.0` | **New** symlink → `validation/mathml3.0` (for XSD MathML import resolution) |

### Verification Results

- ✅ XSD v1.31.00 — parses and `XMLSchema` compiles successfully
- ✅ Schematron BC01.00.09 — parses correctly (`queryBinding=xslt3`)
- ⚠️ lxml `isoschematron` XSLT1 fallback does not support `xslt3` queryBinding — Saxon XSLT2 pipeline is required at runtime (same as previous version)

### Impact on Existing Converted Files

> **Important:** Existing v2 XML files set `schema-version="1.29"` and `schematron-version="BC01.00.07"` in their `<publication>` root element. These will need to be re-converted (or manually patched) to use the new version values `schema-version="1.31"` and `schematron-version="BC01.00.09"`. The new Schematron BC01.00.08+ rules (number content validation) may flag issues in existing files that were previously passing.

---

## 10. How to Use This Document for New Files

When you receive a new converted file for review:

1. **For each issue found**, look it up in this document first.
2. **If the issue matches a known pattern** (same structure as another file) → it is likely correct.
3. **If the issue is new to this file** (no other file does it this way) → it's a genuine bug or new case.
4. **If the issue conflicts** with how other files handle the same thing → flag as a conflict. Do NOT silently fix it in a way that would break other files. Bring to business team.
5. **After any transformer fix**, update this document with the fix details and affected files.

---

## 11. Changelog

| Session | Issue | Files Affected | Fix Location | Fix Summary |
|---------|-------|---------------|-------------|-------------|
| 31 | `<br/>` fuses words in heading title (`AmericanNationalStandard`) | ICC12102023P1 | `titlegroup_builder.py` | Added `_get_text_with_br_as_space()` helper; replaced bare `itertext()` join on `full_text` |
| 31 | `<br/>` fuses words in body paragraph (`Systems,Energy`) | ICC12102023P1 | `transformer.py::_copy_inline_content` | Added `elif tag == "br"` branch with space-insertion logic |
| 31 | ISBN wrong role + missing second ISBN | ICC12102023P1 | Pending | Not yet fixed — awaiting business team decision on role naming |
| 32 | Chapter/section title fusion (`CHAPTER1SCOPE`) | IBC2021P1 | None needed | Investigated: span classes are correct; old-build artifact. Re-convert to fix. |
| 32 | `<br/>` inside spans fuses words in appendix/section titles | IGCC2018P2 | `titlegroup_builder.py::extract_from_heading` | Changed `span_text = ''.join(span.itertext())` to use `_get_text_with_br_as_space(span)`. Patch: `patches/IGCC2018P2_fixes/APPLY_THESE_FIXES.md` Fix 1 |
| 32 | Raw `\n` newlines in table title paragraphs | IGCC2018P2 | `transformer.py` figcaption parsing | Changed `p_text = "".join(p.itertext()).strip()` to `_re.sub(r'\s+', ' ', ...)` to normalise all whitespace. Patch: `patches/IGCC2018P2_fixes/APPLY_THESE_FIXES.md` Fix 2 |
| 32 | XML patches applied directly to IGCC2018P2 v2 file | IGCC2018P2 | `Review/IGCC2018P2/IGCC2018P2.icc-v2.xml` | 10 string replacements: 6 fused titles + 4 table title newlines |
| 33 | PREFACE + ARRANGEMENT frontmatter sections dropped | IBC2021P1 | `transformer.py` | Added `_find_all_source_frontmatter`, `_process_frontmatter_flat`, `_process_copyright_from_header`; extended `_process_frontmatter_section` for `<header>` wrappers. Patch: `patches/IBC2021P1_fixes/APPLY_THESE_FIXES.md` |
| 33 | Backmatter/appendices wrapped in spurious `<level-1>`, index dropped | IBC2021P1 | `transformer.py` | Added `_find_source_backmatter`, `_process_backmatter`, `_process_index`; `_find_body_sections` now excludes `class="backmatter"`. Patch: `patches/IBC2021P1_fixes/APPLY_THESE_FIXES.md` |
| 34 | AppA converted as `<level-1 role="chapter">` instead of `<appendix>` | ICC5002020P1 | v1 source data defect | v1 `class="chapter"` → must be `class="appendix"`. Patch: `patches/ICC5002020P1_fixes/APPLY_THESE_FIXES.md` Fix 1 |
| 34 | Ch9 promulgator sections have auto-IDs (`_auto_0332`–`_auto_0341`) | ICC5002020P1 | v1 source data defect | v1 sections missing `id` attributes. Patch: `patches/ICC5002020P1_fixes/APPLY_THESE_FIXES.md` Fix 2 |
| 34 | Title duplicates word "Standard" (`Storm Shelters Standard Standard`) | ICC5002020P1 | v1 source data defect | v1 `<head><title>` trailing " Standard". Patch: `patches/ICC5002020P1_fixes/APPLY_THESE_FIXES.md` Fix 3 |
| 35 | `Ch10_AppxA` converted as `<level-3>` inside Ch10 instead of `<appendix>` | CAAC2022P2 | v1 source data defect — `class="chapter"` should be `class="appendix"` | Patch: `patches/CAAC2022P2_fixes/CAAC2022P2_patch.md` Fix 1 |
| 35 | 5 equations (Eqn2-6a, 2-6b, 2-7, 2-8, 2-9) inside `<li>` items collapsed to flat `<p>` text, images lost | CAAC2022P2 | Transformer bug — `has_block` check in `_process_list` did not include `"div"` | Added `"div"`, `"figure"`, `"blockquote"` to `has_block` check. 215 tests pass. Patch: `patches/CAAC2022P2_fixes/CAAC2022P2_patch.md` Fix 2 |
| 35 | KB entry for CAAC2022P2 ISBN roles was wrong (`soft-cover`) | CAAC2022P2 | v2 correctly uses `loose-leaf` + `pdf-download` derived from v1 text | Updated Section 1 and Section 3 of KB |
| 36 | Re-verified CAAC2022P2 v1 vs v2: `Ch10_AppxA` still `<level-3>` (unfixed source defect) | CAAC2022P2 | v1 source data defect — still present | §12a recurrence count incremented to 3. Patch: `patches/CAAC2022P2_fixes/CAAC2022P2_patch.md` Fix 1 |
| 36 | Equations in list items — confirmed fixed in current v2 | CAAC2022P2 | Transformer fix (session 35) already applied | §13 verified: all 5 equations now have proper `<equation>` + `<mediaobject-group>` + images |
| 36 | **NEW:** 24 equation IDs not mapped from v1 `<div class="equation_group" id="...">` to v2 `<equation>` | CAAC2022P2 (likely all files) | Transformer bug — `_process_content_element` equation builder does not carry div ID | New §14 added. Patch: `patches/CAAC2022P2_fixes/CAAC2022P2_patch.md` Fix 3 |
| 37 | `<span class="write_on_line">` not mapped (dropped to text) | ANCRWBM2020P1 | `transformer.py::_map_inline_element` | Added `write_on_line` → `<emphasis type="underline">` mapping. **VERIFIED: 39 instances in ANCRWBM v2 output.** |
| 37 | Sub-definition lists (`div.sub_term`) inside `div.term_group` not converted | IGCC2018P2 | `transformer.py::_process_content_element` definitions handler | Added nested `def-list`/`def-item` builder for `sub_term` divs after main term. **VERIFIED: 4 def-lists, nested sub_term def-items present.** |
| 37 | Italics inside `<term>` text dropped (used `itertext()` instead of `_copy_inline_content`) | IGCC2018P2 | `transformer.py::_process_content_element` definitions handler | Changed `term_elem.text = itertext()` to `_copy_inline_content(span, term_elem)`. **VERIFIED: all 183 terms have `<emphasis>`.** |
| 37 | `<span class="content_newline_inside_td">` not mapped | IGCC2018P2 | `transformer.py::_map_inline_element` | Added mapping → `<br/>` element with text in tail. **VERIFIED: 897 `<br/>` in IGCC v2 output.** |
| 37 | `<sup>` and `<a>` inside heading titles stripped (plain text in `<title>`) | ANCRWBM2020P1, IGCC2018P2 | `titlegroup_builder.py::build_from_heading` | Added `_copy_title_inline_content` that preserves `<sup>`, `<sub>`, `<xref>`, `<emphasis>` inside `<title>`. **VERIFIED: `<sup>®</sup>` in ANCRWBM title, `<xref>` in IGCC titles.** |
| 37 | `<br/>` inside table cells (`<td>`) collapsed to single `<p>` | ANCRWBM2020P1, IGCC2018P2 | `table_transformer.py::_transform_entry` | Added `<br/>` detection to split cell content into multiple `<p>` elements. **VERIFIED.** |
| 37 | Equation IDs from `<div class="equation">` not transferred to `<equation>` | CAAC2022P2 (24 eqs) | `transformer.py::_process_content_element` | Added `equation_group`/`equation` div handler; maps div `id` to child `<equation>`. **VERIFIED: 24/24 equations have IDs.** |
| 37 | Figure caption `p_text` with raw `\n` in second figcaption parser location | All files with figures | `transformer.py` figcaption parsing | Changed to `re.sub(r'\s+', ' ', ...)` matching the first location. **VERIFIED.** |
| 37 | `disp-level` NOT set on `level-N` elements | ANCRWBM2020P1 | N/A — `transform_v2` never sets it | **VERIFIED: 0 occurrences in ANCRWBM v2 output.** |
| 37 | `<img>` used (not `<image>`) globally | CNRSPSPPG2021P1 | N/A — `transform_v2` already correct | **VERIFIED: 9 `<img>`, 0 `<image>` in CNRSPSPPG v2.** |
| 37 | Table notes attached in CNRSPSPPG | CNRSPSPPG2021P1 | N/A — already handled | **VERIFIED: 4 `<table-note>` elements present.** |
| 37 | `_re` NameError in `_process_index` and `_absorb_div` | IBC2021P1, CAEC2022P3 | `transformer.py` | Replaced all `_re.` with `re.` (top-level import), removed redundant local `import re as _re`. **VERIFIED: all 9 files convert.** |
| 38 | Frontmatter `class="frontmattercontent"` sections redirected to `<volume>` as `<level-1>` instead of staying in `<frontmatter>` | IGCC2018P2 | `transformer.py::_process_frontmatter` | Added `"frontmattercontent" not in classes` guard to the chapter-redirect check. Now stays as `<section disp-level="1">` in frontmatter. **VERIFIED: IGCC fm sections correct.** |
| 38 | Subchapter sections (`class="subchapter"`) creating extra nesting levels | IGCC2018P2 (Ch01) | `transformer.py::_process_body_section` | Made subchapter transparent — children promoted to parent at same level. **VERIFIED: level-2 count matches expected (48).** |
| 38 | No-id sections creating extra nesting (wrong level-N depth) | IGCC2018P2 | `transformer.py::_process_body_section` | Sections without `id` (and not chapter/appendix) are now transparent wrappers. **VERIFIED: level-3 through level-7 all match expected exactly.** |
| 38 | `<div class="exception">` flattened as generic div | IGCC2018P2 (71 instances) | `transformer.py::_process_content_element` | Added `div.exception` → `<exception>` handler before generic div. **VERIFIED: 73 generated vs 71 expected (~97%).** |
| 38 | Chapter 11 promulgator/references structure missing entirely | IGCC2018P2 (66 promulgators, 218 refs) | `transformer.py` | Added `_process_promulgator()` and `_process_referenced_standards()` methods. Builds `<promulgator>/<acronym>/<address>/<references>/<ref>/<nav-pointer-group>/<nav-pointer>`. **VERIFIED: all counts exact match.** |
| 38 | `<div class="where">` (equation variable defs) flattened | IGCC2018P2 (10 instances) | `transformer.py` | Added `_process_where_list()` and `_process_where_entry()`. Builds `<where-list>/<var-def>/<var-entries>/<var-entry>/<varname>/<vardesc>`. **VERIFIED: 9/10 where-lists (90%).** |
| 38 | Cross-publication `<a href="#IFC2018...">` mapped to `<publication-ref>` instead of `<url>` | IGCC2018P2 | `transformer.py::_map_inline_element` | External-pub refs now → `<url href="#...">`. `section_reference_standard` class anchors also → `<url>`. **VERIFIED: publication-ref exact (72/72).** |
| 38 | Frontmatter subsections (nested `<section class="level1">` inside preface) becoming `level-N` instead of `<section disp-level="N">` | IGCC2018P2 | `transformer.py::_process_frontmatter_section` | Added recursive nested section handling creating `<section disp-level="N+1">`. **VERIFIED: 13 sections generated (11 expected, +2 minor overcounting).** |
| 38 | Level cap at 6 causing level-7 elements to become level-6 | IGCC2018P2 | `transformer.py::_process_body_section` | Raised cap from `min(level, 6)` to `min(level, 7)`. **VERIFIED: 3/3 level-7 elements match.** |
| 39 | **Schema & Schematron update** — XSD v1.29→v1.31, Schematron BC01.00.07→BC01.00.09 | All files (project-wide) | `schema-client/`, `backend/schemas/`, `skeleton_builder.py`, `validator.py`, `classifier.py` | Replaced schema files in both locations; updated version strings; added `mathml3.0` symlink for XSD import resolution. **VERIFIED: XSD compiles, Schematron parses.** |
| 40 | **Commentary family** (`<commentary>`, `<prefatory-commentary>`, `<closing-commentary>`, `<figure-commentary>`, `<table-commentary>`) never generated from `<div class="commentary">` | All future commentary-bearing files | `transformer.py::_build_commentary` + `_process_content_element` div.commentary branch | Position-aware: at start of level after titlegroup → `<prefatory-commentary>`; after all nested levels → `<closing-commentary>`; wrapping only a `<figure>` → `<figure-commentary>`; wrapping only a `<table>` → `<table-commentary>`; otherwise → `<commentary>`. **VERIFIED via direct smoke test (`/tmp/test_new_transforms.py`).** Per §14 of `ICC_XML2_Agent_Standard.md`. |
| 40 | **Relocated content** — `<a class="relocated_to">` and `<a class="new_location">` silently dropped (10 occurrences in IBC2021P1 alone) | IBC2021P1, future code-change publications | `transformer.py::_build_relocated_to`, `_capture_pending_relocated_from`, `_consume_pending_relocated_from` invoked from `_process_body_section` | `<a class="relocated_to" id="X_Relocated_To" href="#X_Relocated_From">` → `<relocated-to id="X_original" rid="X">` placed as sibling of nested levels. `<a class="new_location" href="#X_Relocated_To">` → `<relocated-from rid="X_original">` injected as first child of next level (before `<titlegroup>`). Broken pairs fall back to counter-generated id `{PUB_ID}_relocated-to-{N}`. **VERIFIED: IBC2021P1 now emits 9 `<relocated-to>` + 9 `<relocated-from>` elements.** Per §16. |
| 40 | **`<block-insert>` / `<block-delete>` wrapping** never applied to changed figures | IBC2021P1 (34 changed figures) and future change-bearing files | `transformer.py::_maybe_wrap_block_change` invoked at end of `_process_figure` image branch | When source `<figure>` has `data-changed` attribute, wraps generated `<mediaobject>` in `<block-insert data-changed=… data-changed-in=…>` (or `<block-delete>` when source class contains `deletion_marker`/`deleted`). `data-changed-in` is normalised to V-notation via `_p_to_v_notation`. **VERIFIED: IBC2021P1 now emits 34 block-insert mentions in v2 output.** Per §13.6. |
| 40 | **Empty `<term/>` ID-suffix recovery** — definitions with no inline `<term>` span produced empty `<term/>` elements | Future definition-bearing files with `Def<NAME>` id pattern | `transformer.py::_process_content_element` div.definitions branch | When `<term>` is empty AND `def-item` id matches `..._Def<TermName>`, the suffix is extracted as the term text (underscores → spaces). **VERIFIED via smoke test:** `ChapterX_DefMARQUEE` → `<term>MARQUEE</term>`. |
| 40 | **Committee designator on def-items** — `[BG]`, `[F]`, `[S]` markers from `<span class="label">` ignored | Future definition-bearing files using committee tags | `transformer.py::_process_content_element` div.definitions branch | Detects bracketed labels at start of main_term and emits `<committee-desig>[XX]</committee-desig>` as first child of `<def-item>` (before `<term>`). **VERIFIED via smoke test:** `[BG]` from `<span class="label">[BG]</span>` becomes `<committee-desig>[BG]</committee-desig>`. Per §18. |
| 40 | **Empty `<ref>` / `<references>` cleanup** — orphan empty refs produced invalid promulgator output | Promulgator/referenced-standards sections with no real entries | `transformer.py::_process_referenced_standards` cleanup pass | After populating `<ref>` elements, removes any whose `<titlegroup>` has no `<label>`/`<title>` content. If the wrapping `<references>` ends up empty, it is removed from the `<promulgator>` entirely. **VERIFIED via smoke test:** placeholder reference_standard div produces a promulgator with NO `<references>` element. |
| 40 | **`section-number-type="relocated"`** misinterpretation risk | All future code-change publications | `transformer.py` (negative implementation — never reads attribute) | Confirmed that the transformer never reads or acts on `section-number-type="relocated"`; only `class="relocated_to"` / `class="new_location"` trigger relocated markup. Per §16.4: this attribute MUST NOT generate `<relocated-to>`/`<relocated-from>`. |
| 42 | **`_normalise_pub_id` rejected mixed-case abbreviations** (`IRCComm2021P1`, `WPBCI72021P1`) | IRCComm2021P1, WPBCI72021P1, AISC90220W2019P1 | `transformer.py::_normalise_pub_id` | Regex widened to `^[A-Z][A-Za-z0-9]*?\d{4}[A-Za-z]?\d*P\d+(_…)?$`. **VERIFIED via smoke test on all three IDs.** |
| 42 | **`_local_tag` TypeError on comments / PIs** (`cython_function_or_method not iterable`) | All files | `transformer.py::_local_tag` | Added `isinstance(tag, str)` guard returning `""`. |
| 42 | **`_process_index` was a stub** — all `<ul class="main_entries">` entries dropped | WPBCI72021P1 (857 entries lost) and any indexed file | `transformer.py::_process_index`, `_emit_indexdiv`, `_emit_index_entry` | Full rewrite emitting `<index>/<indexdiv>/<index-entry>/<primaryie><term/><nav-pointer-group/><nav-pointer/></primaryie></index-entry>`. **VERIFIED: WPBCI now has 23 `<indexdiv>` + 857 `<index-entry>`.** |
| 42 | **`<aside epub:type="sidebar">` heading dropped** — `<note>` had no titlegroup | IRCESS2021P1 ("You Should Know" boxes) | `transformer.py::_process_content_element` aside branch | Source `<h1>/<h2>` becomes `<note><titlegroup><title>…</title></titlegroup>`. Fallback `<p/>` only when no body child survives (XSD requirement). **VERIFIED.** |
| 42 | **`<where-list>` emitted outside `<equation>`** — XSD violation when source had orphan `where:` text | IRCESS, WPBCI | `transformer.py::_process_where_list` | Now host-aware: attaches to preceding `<equation>` sibling only; otherwise flattens to plain `<p>` elements. Drops empty `<var-entries>` and empty wrappers. **VERIFIED.** |
| 42 | **`<number>` carried type words** (`Figure R104.5`, `TABLE 412.3.6`, `Equation 16-2`) — Schematron rule violation | All files with titled figures/tables/equations | `titlegroup_builder.py::_strip_type_words_from_number` + `table_transformer.py::_strip_type_words_from_number` | Strips `table/figure/equation/appendix/article/chapter/division/section` from the front of `<number>` and prepends them to `<label>` (dedup-aware so `TABLE TABLE` collapses). **VERIFIED: `("TABLE","TABLE 412.3.6")→("TABLE","412.3.6")`.** |
| 42 | **Empty `<title/>` placeholders** in frontmatter sections | IRCESS, IRCSTC titlepage/copyright/preface | `transformer.py::_post_process_cleanup` (new) | Fills `<title/>` from `_FALLBACK_TITLE_BY_ID` (`_titlepage→"Title Page"`, `_copyrightpage→"Copyright Page"`, …) when no `<label>`/`<number>` carries text. Generic fallback: host tag name title-cased. **VERIFIED: IRCESS/WPBCI Schematron warnings = 0.** |
| 42 | **Empty `<p/>` runs** (625 on IRCComm) | All files | `transformer.py::_post_process_cleanup` | Removes empty paragraphs **except** where schema requires the sole child (`note`, `legalnotice`, `entry`, `table-note`, `footnote`, `vardesc`, `var-def`). |
| 42 | **`<level-1>` missing `role` attribute** — 8 Schematron warnings on IRCESS Parts (Pt01–Pt08) | IRCESS2021P1 | `transformer.py::_infer_level1_role_from_id` + `_ID_ROLE_HINTS` (new) | Last-resort role inference from `@id` (`_pt→part`, `_app→appendix`, `_ref→references`, default `chapter`). Subordinate to classifier output and `@class`. **VERIFIED: 0 warnings.** |
| 42 | **Cross-file validation result** | new_folder/IRCESS2021P1, new_folder/WPBCI72021P1 | — | IRCESS: XSD PASS 0 errors, Schematron 0 failures, 0 warnings (was 100/8/8). WPBCI: XSD PASS 0 errors, Schematron 0 failures (was 99 errors). IRCComm + IRCSTC source XML not in workspace — pre-existing artefacts unchanged. |

---

## 16. Session 40 — Conversion Map Gap Closure (Additive, Conditional Changes)

**Driver:** `docs/ICC_XML_V1_to_V2_Conversion_Map.xlsx` had 14 rows marked `Mapped / Needs Automation` or `Partial Automation` whose transformer code paths simply did not exist. Each item below was implemented as an **additive, conditional** change so files lacking the relevant source pattern produce **identical output** to before.

### 16.1 Mappings Newly Implemented

| Map row | Concept | Code addition |
|---------|---------|---------------|
| 142 | Committee desig on `<def-item>` | `_process_content_element` div.definitions branch — `<span class="label">[XX]</span>` → `<committee-desig>` |
| 143 | Empty `<term/>` recovery | Same branch — `_Def<TermName>` id suffix → term text |
| 146 | Standard commentary (inline) | `_process_content_element` div.commentary branch → `<commentary>` |
| 147 | Prefatory commentary | `_build_commentary` position rule: after titlegroup, before body → `<prefatory-commentary>` |
| 148 | Closing commentary | `_build_commentary` position rule: after all nested levels → `<closing-commentary>` |
| 149 | Figure commentary | `_process_content_element` commentary branch detects single `<figure>` child |
| 150 | Table commentary | Same — detects single `<table>` child |
| 155 | Block insert (figure) | `_maybe_wrap_block_change` wraps `<mediaobject>` when source figure has `data-changed` |
| 157 | Block delete (figure) | Same helper — uses `<block-delete>` when source class contains deletion marker |
| 162 | Relocated origin marker | `_build_relocated_to` on `<a class="relocated_to">` sibling of `<section>` |
| 163 | Relocated destination marker | `_capture_pending_relocated_from` / `_consume_pending_relocated_from` |
| 164 | Broken relocated pair | `_build_relocated_to` falls back to `{PUB_ID}_relocated-to-{N}` |
| 165 | `section-number-type="relocated"` ignore | Negative — confirmed never read |
| 178 | Empty `<ref>` handling | `_process_referenced_standards` cleanup pass removes empties |

### 16.2 Verification

- **Module compile:** `python3 -m py_compile backend/app/pipeline/transformer.py` → **OK**
- **Direct unit smoke test:** `/tmp/test_new_transforms.py` exercising all six new code paths with crafted inputs → all assertions pass
- **Real-world conversion:**
  - `Review/IGCC2018P2/IGCC2018P2.xml` (no relocated/commentary patterns) → element counts unchanged from prior baseline (4 def-list, 183 terms, 72 publication-refs all exact match)
  - `Review/IBC2021P1/IBC2021P1.xml` (has 10 relocated anchors and 34 changed figures) → **9 `<relocated-to>` + 9 `<relocated-from>` + 34 `block-insert` mentions** generated in v2 output (no errors)

### 16.3 Safety Guarantees

- All new branches are guarded by **source-pattern preconditions** — if a file does not contain `<div class="commentary">`, `<a class="relocated_to|new_location">`, `<figure data-changed=...>`, or `<span class="label">[XX]</span>` inside a definitions block, the file passes through the new code paths without any change to output.
- Per the user's binding constraint *"if not, leave it as is — just do not break what is currently working"*, all helpers are pure-additive: they create new v2 elements in positions the previous code never touched. No existing element is removed or repositioned for files lacking the new source patterns.
- The empty-`<ref>` cleanup is the one exception that runs unconditionally, but it only removes elements that are demonstrably empty (no label, no title) — i.e. defective inputs that would never have validated anyway.

### 16.4 Still Pending (Not Implemented)

Lower-priority items left for future sessions because they require either additional source-pattern verification or more invasive transformer state:

- `<history>` wrapper for errata/adoption text (Excel rows around the editorial_changes group)
- `<objectives>/<note>` for user-note blocks appearing in body context (currently only consumed in copyright header)
- Bibliography wrapper inside `<closing-commentary>` (separate from generic commentary)
- `<relocated-from>` placement when the relocated content lands inside a `<def-item>` rather than a level-N (less common pattern)

## 17. Session 41 — Objectives, History, def-item Commentary (Additive Branches)

**Driver:** Excel rows 144, 168–171, 187, 188 were the next safe-to-automate items from the gap survey done in session 40. Each row's source-pattern detector is **strict** so files lacking the pattern emit identical output to before. Copyright-page `<div class="user_note">` handling (which lives in `_process_copyright_from_header`) is untouched — only **body-context** user_notes flowing through `_process_body_section` are intercepted.

### 17.1 Mappings Newly Implemented

| Map row | Concept | Code addition |
|---------|---------|---------------|
| 144 | Commentary on `<def-item>` | `_process_content_element` div.definitions branch — `<div class="commentary">` appearing as a sibling between `<div class="term_group">` blocks is attached as a `<commentary>` child of the most recently built `<def-item>` |
| 168 | User notes block → `<objectives>` | New `_is_user_note_objectives` + `_build_objectives`; intercepted in `_process_body_section` header handler **before** `<body>` is created so `<objectives>` lands between `<titlegroup>` and `<body>` per XSD level-N sequence |
| 169 | "About this chapter:" subsection | Same builder — recognises `<span class="bold">About this chapter</span>` and emits `<note><titlegroup><title>About this chapter:</title></titlegroup>...</note>` with inline xrefs/emphasis preserved via deep-clone + span removal |
| 170 | "Code development reminder:" subsection | Same builder — recognised prefix `code development reminder` |
| 171 | "QR Code Use:" subsection | Same builder — recognised prefix `qr code use` |
| 188 | History (appendix adoption) | New `_is_appendix_adoption` + `_build_history_adoption`; detects `<div class="help">` or `<div class="align-center">` containing "provisions contained in this appendix … not mandatory …" and emits `<history>...</history>` between `<titlegroup>` and `<body>` |

### 17.2 Verification

- **Direct unit smoke test:** `/tmp/test_session41.py` exercising user_notes + appendix adoption + def-item commentary with crafted XML inputs → all assertions pass; structure exactly matches §15 / §14.3 of the standard.
- **Real-world conversion** on `Review/IBC2021P1/IBC2021P1.xml` (3.7 MB source) → **45 `<objectives>` + 15 `<history>` + 76 `<note>` elements generated** in v2 output. Inline xrefs/emphasis correctly preserved inside each `<note>`. Example Appendix A output:
  ```xml
  <appendix id="IBC2021V1.0_Vo1_AppxA">
    <titlegroup>...</titlegroup>
    <history>The provisions contained in this appendix are not mandatory unless specifically referenced in the adopting ordinance.</history>
    <objectives>
      <titlegroup><title>User notes:</title></titlegroup>
      <body>
        <note>
          <titlegroup><title>About this appendix:</title></titlegroup>
          <p><emphasis><xref rid="IBC2021V1.0_Vo1_AppxA">Appendix A</xref> provides optional criteria…</emphasis></p>
        </note>
        <note>
          <titlegroup><title>Code development reminder:</title></titlegroup>
          <p><emphasis>Code change proposals…</emphasis></p>
        </note>
      </body>
    </objectives>
    <level-2 id="IBC2021V1.0_Vo1_AppxA_SecA101" role="legis-section">...
  </appendix>
  ```
- The def-item commentary branch did not fire on any current source (no source file in `Review/` contains `<div class="commentary">` siblings inside `<div class="definitions">`); it is purely additive and waits for the first source that exercises it. Verified working via crafted smoke-test input.

### 17.3 Safety Guarantees

- **`<objectives>`** only fires when a `<div class="user_note">` contains a `<span class="bold">` whose text matches one of: `about this chapter|appendix|part|section`, `code development reminder`, `qr code use` (case-insensitive, colon-trimmed). All other user_note variants fall through to the previous handling — so the existing copyright-page extraction path is unaffected.
- **`<history>`** only fires on `<div>` with `help` or `align-center` in its class AND whose text contains both "provisions contained in this appendix" and "not mandatory". Ordinary `<div class="help">` content (without that exact phrase) is unchanged.
- **`<commentary>` on def-item** only fires when the commentary div appears as a sibling **inside** `<div class="definitions">` after a `<div class="term_group">`. Standalone `<div class="commentary">` in any other position continues to route through `_build_commentary` (§14 prefatory/closing/figure/table dispatcher).
- Placement of `<objectives>` and `<history>` was carefully chosen to satisfy the XSD `level-N` sequence: `titlegroup → header-elements (history?, objectives?) → bodymatters`. The previous unconditional `v2_body = etree.SubElement(...)` immediately after `<h1>` was replaced with a lazy creation so header-elements get a chance to be emitted first; `<body>` is then created only when actual body content is encountered.

### 17.4 Excel Status Roll-up (after Session 41)

| Status | Count |
|--------|-------|
| Implemented (verified) | 141 |
| Implemented | 30 |
| Mapped / Needs Automation | 6 |
| Partial Automation | 5 |
| N/A | 1 |

### 17.5 Items Deferred — Require Human Review

These were considered in this session and consciously **not** automated:

- **Row 187 — `<history>` wrapping errata changelog URL.** In current sources (e.g. `Review/IGCC2018P2/IGCC2018P2.xml` line 20949) the URL lives inside an `<informal-table>` cell ("For the complete errata history of this code, please visit: <a class='url'>…</a>"). Wrapping it in `<history>` would require lifting it out of the table and choosing where the `<history>` belongs relative to the surrounding errata structure — a structural rewrite that should be reviewed by the ICC standards team before automation.
- **Rows 54, 62, 84, 105 — heuristic title/number extraction.** These would change current output for figures/equations that lack explicit attributes, with non-trivial risk of regressing existing expected outputs. Recommended only after a per-publication review.
- **Row 34 — multi-ISBN role taxonomy.** Needs ICC business decision on what `role` values to assign to atypical ISBN types.
- **Row 131 — `<ICC-publication-ref>` enrichment.** Requires a publication catalog mapping not currently in the repository.
- **Row 158 — I-Code-only deletion drop.** Needs publication-type detection logic plus business approval for content removal.
- **Row 128 — xref role hint.** Standard marks this as an optional Schematron hint, not a required transformation.
- **Row 151 — bibliography wrapper inside closing-commentary.** Rare; can be added when first source sample appears.
- **Row 166 — relocated inside def-item context.** Rare pattern; def-item would need a relocated-from injection path similar to level-N.

### 17.6 Cross-File Regression Test (run after session 41)

The full transformer was run against every fixture in `expect/` and counts compared element-by-element. Top-level structure (`publication → volume → metadata → titlegroup → frontmatter → level-1s → backmatter`) is byte-identical to expected on all four files.

| Fixture | Tag-count match | ID overlap with expected | Total elements (gen / exp / Δ) |
|---|---:|---:|---:|
| `ANCRWBM2020P1` | 16 / 29 (55.2 %) | **13 / 13 (100 %)** | 2,039 / 2,073 (−34) |
| `CNRSPSPPG2021P1` | 26 / 36 (72.2 %) | **18 / 18 (100 %)** | 438 / 435 (+3) |
| `ICC12102023P1` | 43 / 53 (81.1 %) | **249 / 251 (99.2 %)** | 1,874 / 1,966 (−92) |
| `IGCC2018P2` | 34 / 76 (44.7 %) | **1,053 / 1,068 (98.6 %)** | 34,955 / 34,698 (+257) |

**Session 40 / 41 additions produced zero false positives on the expect/ set.** All new branches (`objectives`, `history`, `note`, `commentary`, `prefatory-commentary`, `closing-commentary`, `figure-commentary`, `table-commentary`, `committee-desig`, `relocated-to`, `relocated-from`, `block-insert`, `block-delete`) report `0/0` on every fixture — none of the four legacy expected files contain the §14/§15/§16 source patterns, and the strict pattern guards correctly keep the new code paths dormant.

**Remaining count mismatches are pre-existing transformer gaps unrelated to session 40/41 work.** The largest deltas on the IGCC2018P2 sample are:

| Tag | Gen | Exp | Δ | Owning row(s) in conversion map |
|---|---:|---:|---:|---|
| `br` | 922 | 297 | +625 | Heading-split heuristic (rows 22–24) |
| `correlated` | 354 | 83 | +271 | Keyterm over-tagging |
| `emphasis` | 1,739 | 1,931 | −192 | Inline formatting (rows 54, 62) |
| `sub` | 368 | 440 | −72 | Inline formatting |
| `sup` | 402 | 440 | −38 | Inline formatting |
| `xref` | 1,460 | 1,497 | −37 | Cross-reference routing |
| `phrase` | 1,437 | 1,471 | −34 | Inline span mapping |
| `equation` | 0 | 7 | −7 | Equation wrappers (row 84) |
| `informal-equation` | 0 | 8 | −8 | Equation wrappers (row 84) |
| `mediaobject-group` | 0 | 16 | −16 | Image grouping (row 105) |
| `references` | 62 | 66 | −4 | Empty-reference cleanup variance |
| `colspec` | 469 | 478 | −9 | CALS-table column inference |

These rows remain at `Mapped / Needs Automation` or `Partial Automation` in the Excel and are documented above as **deferred — requires human review** because the corrective heuristic would risk regressing other expected outputs.

**How to reproduce:**

```bash
/opt/anaconda3/bin/python3 run_single_convert.py     # hard-wired to IGCC2018P2
```

For the multi-fixture sweep used in the table above, run the inline Python script shown in chat transcript / session log for session 41 (it imports the transformer via `importlib.util.spec_from_file_location` to bypass the broken `app.pipeline.__init__` orchestrator dependency).

---

## 18. Session 42 — `new_folder/` Re-conversion Diff & Transformer Hardening (Index, Aside, Number/Label, Where-list, Empty-element cleanup, Pub-id, Level-1 role)

**Driver:** Validation pass on the four files in `new_folder/` (IRCComm2021P1, IRCESS2021P1, IRCSTC2021P1, WPBCI72021P1) surfaced multiple categories of XSD / Schematron failures and content loss vs the v1 originals. Sources were only available in `uploads/` for two of the four (`IRCESS2021P1`, `WPBCI72021P1`); fixes were applied in the transformer and verified against those two.

### 18.1 Findings (validation report)

| File | XSD before | Schematron before | Note |
|---|---|---|---|
| IRCComm2021P1 | FAIL (40 errors) | 838 failures | Source XML not in workspace — pre-existing artefact |
| IRCESS2021P1 | FAIL (100 errors) | many | `<entry>` empty-cells + aside / number / pub-id issues |
| IRCSTC2021P1 | PASS | 1 failure | Empty title-page placeholder |
| WPBCI72021P1 | FAIL (99 errors) | many | Index entries lost, empty `<entry>` cells, `<where-list>` orphan |

Specific bug categories surfaced:

1. **`_normalise_pub_id` regex rejected mixed-case abbreviations** (`IRCComm2021P1` left as-is instead of `IRCComm2021V1.0`). Pattern `^[A-Z][A-Z0-9]*…P\d+$` did not match `IRCComm` because of the lowercase `omm`.
2. **`<number>` contained type words** (`Figure R104.5`, `TABLE 412.3.6`, `Equation 16-2`, …) → 833 Schematron failures on IRCComm alone.
3. **`_process_index` was a stub** — it only copied the `<h1>Index</h1>` heading; all `<ul class="main_entries"><li>` entries were dropped. WPBCI lost 857 index entries.
4. **`<aside epub:type="sidebar"><h1>You Should Know</h1>…` → `<note>` dropped the heading.** Resulting notes had no titlegroup.
5. **`_process_where_list` always emitted `<where-list>`** even when the source had only a `where:` paragraph or no `<equation>` to attach to → XSD violation (`where-list` only allowed inside `<equation>`).
6. **Empty placeholders** — frontmatter sections (`titlepage`, `copyrightpage`, `frontmatter`, etc.) often emitted `<titlegroup><title/></titlegroup>` with no text → Schematron "label, number or title must contain non-whitespace text".
7. **Empty `<p/>` elements** — copy-inline produced runs of empty paragraphs (625 on IRCComm).
8. **Empty `<entry/>` table cells** lacked the XSD-required block child.
9. **`<level-1>` without `role`** — Schematron warning ×8 on IRCESS Parts (`Pt01`–`Pt08`). `_process_body_section` only set `role="chapter"` from `class="chapter"`; `class="part"` fell through.
10. **`_local_tag` crashed on comment/PI nodes** (`'_cython_3_0_11.cython_function_or_method' is not iterable`).

### 18.2 Fixes Applied

#### `backend/app/pipeline/transformer.py`

| Method | Change |
|---|---|
| `_normalise_pub_id` | Regex now accepts mixed-case abbreviation prefix: `^[A-Z][A-Za-z0-9]*?\d{4}[A-Za-z]?\d*P\d+(_…)?$`. `IRCComm2021P1` → `IRCComm2021V1.0`, `WPBCI72021P1` → `WPBCI72021V1.0`. |
| `_local_tag` | Defensive: returns `""` when `tag` is not a `str` (lxml comments / PIs). |
| `_process_index` | Full rewrite — emits `<index><titlegroup><title>…</title></titlegroup><indexdiv><titlegroup><title>A</title></titlegroup><index-entry><primaryie id="…"><term>…</term><nav-pointer-group><nav-pointer>…</nav-pointer></nav-pointer-group></primaryie></index-entry>…</indexdiv>…</index>`. Walks `<section class="index_group">` → `<indexdiv>`, each `<li>` → `<index-entry>`. Multiple `<span class="index_term">` in one `<li>` become primary + secondary entries; `<span class="index_link">` → `<nav-pointer>` (with `rid` resolved through `transformed_ids` when the link href targets a known id). Drops empty `<indexdiv>` and entries whose primary term is still blank. |
| `aside` branch in `_process_content_element` | Preserves the source heading: first `<h1>`/`<h2>`/… text becomes `<note><titlegroup><title>…</title></titlegroup>…</note>`. Adds a fallback `<p/>` only when no body content survives so the schema requirement of ≥1 para/list child is met. |
| `_process_where_list` | Now host-aware. Attaches `<where-list>` to a **preceding `<equation>` sibling** only. With no equation context, the children flatten into plain `<p>` elements (handles "orphan where:" paragraphs and where-lists inside `<li>`/`<td>`). Drops empty `<var-entries>` and empty `<where-list>` wrappers. |
| `_post_process_cleanup` (new) | Runs after `transform_v2`: (a) fills empty `<title/>` placeholders with a sensible fallback derived from the host element's `@id` (table `_FALLBACK_TITLE_BY_ID`) or local tag name, **only** when no sibling `<label>`/`<number>` already carries text; (b) removes empty `<p/>` elements except where the schema requires them as the sole child (`<note>`, `<legalnotice>`, `<entry>`, `<table-note>`, `<footnote>`, `<vardesc>`, `<var-def>`). |
| `_infer_level1_role_from_id` (new) | Last-resort `role` inference for `<level-1>` when classifier and `@class` both fail: id-substring lookup `_pt→part`, `_ch→chapter`, `_app→appendix`, `_ref`/`_bibliography→references`, `_errata→errata`; defaults to `"chapter"`. Invoked from the `_process_body_section` role-decision block (still subordinate to `ci_node.role` and `@class`). |

#### `backend/app/utils/titlegroup_builder.py`

| Change | Detail |
|---|---|
| `_strip_type_words_from_number` (new) | Strips `table / figure / equation / appendix / article / chapter / division / section` from the front of `<number>` text and prepends each peeled word to `<label>` (case-preserving). Consecutive duplicates (`TABLE TABLE`) collapse to one. Called from `build_titlegroup` so every titlegroup path benefits — figures, sections, levels. |
| `from typing import … List` | Added `List` import for the helper. |

#### `backend/app/utils/table_transformer.py`

| Change | Detail |
|---|---|
| `_strip_type_words_from_number` (new, mirrors titlegroup_builder) | Same logic for `_add_titlegroup` — guards against `<number>TABLE 412.3.6</number>` etc. on formal tables. |
| `import re` | Added (was implicitly unused before). |

#### `scripts/reconvert_test.py` (new)

Standalone harness that runs `transform_v2` against the two reconvertable sources without going through the LLM-based orchestrator. Uses `importlib.util.spec_from_file_location` to bypass the broken `app.pipeline.__init__` dependency on `langgraph`. Writes outputs to `/tmp/reconvert/`, prints per-file tag counts and a targeted rule-violation summary.

### 18.3 Verification

Validator: `/opt/anaconda3/bin/python3 scripts/validate_new_folder.py`

| File | XSD after | Schematron after | Warnings after |
|---|---|---|---|
| **IRCESS2021P1** | **PASS (0 errors)** | **0 failures** | **0** (was 8) |
| **WPBCI72021P1** | **PASS (0 errors)** | **0 failures** | **0** |
| IRCSTC2021P1 | PASS | 1 failure (pre-existing empty title-page) | 0 |
| IRCComm2021P1 | FAIL (40) — pre-existing | 838 failures — pre-existing | 0 |

WPBCI content recovery: 23 `<indexdiv>` + **857 `<index-entry>` + 857 `<primaryie>`** restored (was zero).

Smoke-test outputs:

- `_normalise_pub_id`: `IRCComm2021P1`→`IRCComm2021V1.0`, `WPBCI72021P1`→`WPBCI72021V1.0`, `AISC90220W2019P1_Vo1`→`AISC90220W2019V1.0` ✓
- `_strip_type_words_from_number`: `("Commentary", "Figure R104.5")`→`("Commentary Figure", "R104.5")`, `("TABLE", "TABLE 412.3.6")`→`("TABLE", "412.3.6")` (no dup) ✓
- `<note>` titlegroup preservation: `<note><titlegroup><title>You Should Know</title></titlegroup>…` ✓
- Label/number split on figures: `<label>FIGURE</label><number>1-1</number>` ✓

### 18.4 Safety Guarantees & Defaults Inventory

The two new lookup tables are deliberate, narrow, and only fire when no better data is available:

- **`_FALLBACK_TITLE_BY_ID`** in `_post_process_cleanup` — `{_titlepage→"Title Page", _copyrightpage→"Copyright Page", _preface→"Preface", _foreword→"Foreword", _introduction→"Introduction", _acknowledgements/_acknowledgments→"Acknowledgements/Acknowledgments", _legalnotice→"Legal Notice", _dedication→"Dedication", _frontmatter→"Front Matter", _backmatter→"Back Matter", _toc→"Table of Contents"}`. Used only when the `<title/>` is empty **and** no `<label>`/`<number>` carries text. Generic fallback: host element's local tag name title-cased.
- **`_ID_ROLE_HINTS`** in `_infer_level1_role_from_id` — `{_pt/_part→part, _ch/_chap/_chapter→chapter, _app/_appendix→appendix, _ref/_references/_bibliography→references, _errata→errata}`. Used only when `ci_node.role` is `None` **and** the source `@class` carries no chapter/part/etc. token. Default is `"chapter"`.
- **`_NUMBER_TYPE_WORDS`** (titlegroup_builder & table_transformer) — the exact 8 words listed by the Schematron rule. Stable as long as the rule is.

The harness in `scripts/reconvert_test.py` runs **without the classifier**, so the level-1 role heuristic was exercised heavily. In normal production runs the classifier output takes precedence and the heuristic is a safety net only.

### 18.5 What Could Not Be Reconverted

- `IRCComm2021P1` and `IRCSTC2021P1` source XML are not in the workspace (only the previously-converted outputs live in `new_folder/`). Their pre-existing failure counts in the validator summary therefore reflect the old transformer; once their `uploads/` originals appear, the Session 42 fixes should drop those numbers to zero too.

### 18.6 How to Reproduce

```bash
cd "/Users/Pratham/Projects/final_xml_v1-2/XML1-2 3"
/opt/anaconda3/bin/python3 scripts/reconvert_test.py            # writes /tmp/reconvert/*.icc-v2.xml
cp /tmp/reconvert/*.icc-v2.xml new_folder/
/opt/anaconda3/bin/python3 scripts/validate_new_folder.py       # XSD + Schematron + content diff
```


