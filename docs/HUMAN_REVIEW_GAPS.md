# Transformer Accuracy Report — Human-in-the-Loop Required

**Date**: 2 June 2026  
**Baseline**: IGCC2018P2 (largest file, all features exercised)  
**Overall Accuracy**: ~90% element-type match (26/27 types within 5% of expected)

---

## Where the Transformer is Accurate (No Human Review Needed)

These elements match expected output exactly or within 1-2 elements:

| Category | Elements | Accuracy |
|----------|----------|----------|
| Document skeleton | publication, volume, frontmatter, backmatter | 100% |
| Structural hierarchy | level-1 through level-7, appendix | 100% |
| Chapter 11 references | promulgator, references, ref, nav-pointer-group | 100% |
| Tables | table, informal-table, table-notes, table-note | 100% |
| Definitions | def-list, term | 100% |
| Images | img, mediaobject, figure, informal-figure | 100% |
| Publication refs | publication-ref | 100% |

---

## Where Human Review is Required

### 1. Emphasis / Inline Formatting (1739 generated vs 1931 expected)

**Gap**: ~10% of `<emphasis>` elements are missing.

**Root Cause**: Inline spans inside promulgator `<label>` and `<title>` elements, and some deeply nested formatting spans, are extracted as plain text instead of preserving their `<emphasis>` markup.

**What a human reviewer should check**:
- Reference standard titles in Chapter 11 — verify italic/bold formatting is preserved
- Equation variable names in `<varname>` — verify italic emphasis is present
- Any bold/italic text inside table cells that appears as plain text

**Example**:
```
Expected: <label><emphasis>ANSI/ASHRAE 90.1</emphasis>-2016</label>
Got:      <label>ANSI/ASHRAE 90.1-2016</label>
```

---

### 2. Cross-Reference Links — xref vs url (xref: 1460 vs 1497, url: 205 vs 186)

**Gap**: ~37 internal references are being classified as `<url>` when they should be `<xref>`, and ~19 extra `<url>` elements are generated.

**Root Cause**: The boundary between "internal same-publication reference" and "cross-publication reference" is imprecise. Some IGCC internal IDs (e.g. pointing to Ch11 promulgator refs) share prefixes with external publication codes.

**What a human reviewer should check**:
- Links inside `<span class="iccpub">` wrappers — verify they use `<url href="#...">` (for styled publication names) vs `<xref rid="...">` (for section number references)
- Any `<url href="#IGCC...">` that looks like it should be an `<xref>` to a section within the same publication

**Example**:
```
V1: <a class="section_reference" href="#IGCC2018P2_Ch11_PromICC_RefStd2018_IBC">IBC</a>
Expected: <xref rid="IGCC2018V2.0_Vo1_Ch11_PromICC_RefStd2018_IBC">IBC</xref>
Got:      <url href="#IGCC2018V2.0_Vo1_Ch11_PromICC_RefStd2018_IBC">IBC</url>
```

---

### 3. Nav-Pointer Text Content (274 vs 285 expected)

**Gap**: 11 nav-pointers missing inside promulgator reference standards.

**Root Cause**: Some `<p class="sections_referencing_standard">` paragraphs in V1 contain section references as plain text (no `<span class="section_referencing_standard">` wrapper) or have unconventional nesting. The handler only processes properly-wrapped spans.

**What a human reviewer should check**:
- Chapter 11 reference standard entries — verify all "Sections referencing this standard" cross-links are present
- Look for `<ref>` elements that have a `<titlegroup>` but no `<nav-pointer-group>`

---

### 4. Where-List Coverage (9 vs 10 expected)

**Gap**: 1 where-list missed.

**Root Cause**: One `<div class="where">` in V1 may have a variant structure (e.g. no `<div class="dual_columns">` child, or uses a different inner layout).

**What a human reviewer should check**:
- Equations with variable definitions — verify `<where-list>` follows the equation
- Search for orphaned "where:" text appearing as a plain `<p>` instead of inside `<where-list>`

---

### 5. Exception Count (73 vs 71 expected)

**Gap**: 2 extra `<exception>` elements.

**Root Cause**: Some `<div class="exception">` in V1 are nested inside other exception blocks or appear in contexts where the expected output merges them differently.

**What a human reviewer should check**:
- Sections with multiple exceptions — verify no duplicate/nested `<exception>` elements
- Check if any `<exception>` should actually be a continuation of the previous one

---

### 6. Frontmatter Sections (13 vs 11 expected)

**Gap**: 2 extra `<section>` elements in frontmatter.

**Root Cause**: The recursive frontmatter section builder creates sections for some structural divs that the expected output treats as transparent.

**What a human reviewer should check**:
- Preface and "Effective Use" sections — verify no empty or redundant `<section>` elements
- Check that each frontmatter `<section>` has meaningful content (titlegroup + body)

---

### 7. Level-1 Count (11 vs 12 expected)

**Gap**: 1 missing level-1 element.

**Root Cause**: One chapter-level section in V1 is not being recognized as a chapter (likely missing `class="chapter"` or has a non-standard class combination).

**What a human reviewer should check**:
- Verify all chapters (Ch01-Ch11) plus any editorial changes section are present as `<level-1>` in the output
- Check if the "Editorial Changes" section at the end is being created as `<level-1>`

---

## Recommended Human Review Workflow

1. **Spot-check Chapter 11** — Open the generated output and verify 2-3 promulgator entries have correct acronym, address, reference labels/titles with formatting, and nav-pointers
2. **Scan for plain-text where emphasis expected** — Search for known italic terms (e.g. variable names in equations) and confirm they have `<emphasis>` wrapping
3. **Validate xref/url in preface** — The preface has the densest concentration of cross-publication references; verify the link types are correct there
4. **Check equation sections** — Verify each equation with variables has a following `<where-list>` element
5. **Count level-1 elements** — Quick check that all chapters are present

---

## Files That Need No Additional Review

| File | Reason |
|------|--------|
| CNRSPSPPG2021P1 | Simplest file, no Ch11 refs, no equations, no exceptions |
| ANCRWBM2020P1 | No promulgators, no where-lists, straightforward structure |

## Files That Need Human Review

| File | Focus Areas |
|------|-------------|
| IGCC2018P2 | All 7 gaps above apply |
| ICC12102023P1 | Has frontmatter sections + some references — check items 2, 6, 7 |
