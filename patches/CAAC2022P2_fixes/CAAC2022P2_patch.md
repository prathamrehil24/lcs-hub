# CAAC2022P2 — Comparison, Patch & Fix Guide (Updated)

**File:** `Review/CAAC2022P2/CAAC2022P2.xml` (v1) vs `Review/CAAC2022P2/CAAC2022P2.icc-v2.xml` (v2)  
**Date:** 2026-06-01 (supersedes 2026-05-28)  
**Status:** 1 unfixed source defect + 1 new transformer bug + 1 resolved transformer bug + 1 resolved KB correction

---

## Mismatch Table

| # | Element | V1 Value | V2 Value | Severity | Source Defect or Transformer Bug | KB Pattern | Fix Needed |
|---|---------|----------|----------|----------|----------------------------------|-----------|------------|
| 1 | `Ch10_AppxA` section class | `class="chapter"` | `<level-3>` nested inside Ch10 body (line 36370) | **Critical** | Source defect | **Known** — KB §12a, recurrence 3 (ICC5002020P1, CAAC2022P2) | Yes — fix v1 source |
| 2 | 5 equations in `<li>` items (Eqn2-6a/6b/7/8/9) | `<div class="equation_group">` with img | `<equation>` with `<mediaobject-group>` + img ✅ | **Resolved** | Transformer bug (fixed session 35) | **Known** — KB §13 | No — re-convert applied |
| 3 | All 24 equation `<div>` IDs | `id="CAAC2022P2_Ch06_Sec..._EqnN"` (24 IDs) | `<equation>` elements have **no `id` attribute** | **Major** | Transformer bug | **NEW** — not in KB | Yes — transformer fix |
| 4 | Change tracking counts | 550 `<ins>` + 91 deletion markers | 365 `<insert>` + 77 `<delete role="deletion-marker">` | **Info** | Expected behavior | N/A — structural flattening | No fix needed |
| 5 | ISBN roles (KB doc error) | "loose-leaf edition" + "PDF download" | `role="loose-leaf"` + `role="pdf-download"` ✅ | **Resolved** | KB documentation error (fixed session 35) | **Known** — KB §3 | No |

---

## Cross-check Against CONVERTED_FILES_KNOWLEDGE_BASE

| Issue | KB Section | Match Type | Assessment |
|-------|-----------|------------|------------|
| Issue 1 — `Ch10_AppxA` `class="chapter"` | §12a | **Known recurring** — 3rd occurrence (ICC5002020P1 AppA, CAAC2022P2 Ch10_AppxA) | Source defect. Increment recurrence to 3. |
| Issue 2 — Equations in list items | §13 | **Known** — documented & fixed session 35 | **Resolved.** V2 file was re-converted with fix. All 5 equations now correct. |
| Issue 3 — Equation IDs missing | *Not documented* | **NEW** | New transformer bug: `_process_content_element` creates `<equation>` but never maps the parent `<div class="equation_group">` `id` to it. Affects all files with equations. |
| Issue 4 — Change tracking counts | §7 (implicit) | **Expected** | V1 `<ins>` wrapping structural elements (45 instances) are flattened — `<insert>` only wraps leaf text in v2. Deletion markers: 91 v1 (44 nonICC + 42 nonICC_CA + 5 positional) → 77 v2 `<delete role="deletion-marker">`. Difference from `deletion_marker_nonICC` vs `deletion_marker_nonICC_CA` distinction lost in v2. Not a bug. |
| Issue 5 — ISBN roles | §3 | **Known** — corrected session 35 | Resolved. KB now correctly documents `loose-leaf` + `pdf-download`. |

---

## Correct Behavior Confirmed (Not Issues)

| Item | V1 | V2 | Status |
|------|----|----|--------|
| 44 "chapter omitted" reserved chapters | `class="chapter omitted"` | `<level-1 role="chapter">` with `<p>(RESERVED)</p>` | ✅ Correct |
| Footnote (fn0001) in Ch01 | `<aside class="footnote">` + `<a class="footnote_reference">` | `<note id="...fn0001">` + `<sup><xref rid="...fn0001">` | ✅ Correct |
| Table notes (5 tables) | `<div class="table_notes"><div class="figure_note">` | `<table-notes><table-note>` | ✅ Correct |
| 63 Exception divs | `<div class="exception">` | Content flattened to `<p>` with bold "Exception:" run-in | ✅ Correct |
| 30 images (all) | `<img src="Images/...">` | `<img src="Images/...">` — all 30 unique images preserved | ✅ Correct |
| 85 tables (25 formal + 60 informal) | `<table>` / `<table class="informal">` | `<table>` (25) + `<informal-table>` (60) = 85 total | ✅ Correct |
| 2 ISBNs | "loose-leaf edition" + "PDF download" | `role="loose-leaf"` + `role="pdf-download"` | ✅ Correct |
| PREFACE + ACKNOWLEDGMENTS | Pattern A (container) | `<section disp-level="1">` inside `<frontmatter>` | ✅ Correct |
| TOC / nav | `<nav epub:type="toc">` | Discarded (per QA-010) | ✅ Correct |
| 24 equations total | 24 `<div class="equation_group">` | 24 `<equation>` elements, all with images | ✅ Correct (structure) |
| 248 publication-refs | `<a class="section_reference_standard">` etc. | `<publication-ref>` (51 with internal-id, 106 with publication-id) | ✅ Correct |
| Cross-references | 2055 `<a class="section_reference">` + 162 external | 2201 `<xref>` | ✅ Correct (146 extra from equation_reference, figure_reference, table_reference classes) |
| No title fusion | — | No `[a-z][A-Z]` fusions in any v2 `<title>` | ✅ Correct |
| No newlines in titles | — | 0 `<title>` elements with `\n` | ✅ Correct |
| Only 1 auto-generated ID | — | `CAAC2022V2.0_auto_0001` (California Agency subsection) | ✅ Acceptable — v1 section lacks ID |
| 8 empty `<emphasis/>` elements | v1 has 8 empty italic/bold spans | v2 mirrors them | ✅ Correct pass-through |

---

## Fix 1 (Critical): Ch10_AppxA — Change `class="chapter"` to `class="appendix"`

**Root cause:** Source data defect. `CAAC2022P2_Ch10_AppxA` is a History Note Appendix for Chapter 10 but has `class="chapter"` instead of `class="appendix"`.  
**V2 effect:** Mapped to `<level-3>` (line 36370) deeply nested inside Ch10 body instead of an `<appendix>` at the volume level.

**File:** `Review/CAAC2022P2/CAAC2022P2.xml`  
**Line:** 17225

**Find:**
```xml
<section id="CAAC2022P2_Ch10_AppxA" class="chapter" epub:type="chapter">
```

**Replace with:**
```xml
<section id="CAAC2022P2_Ch10_AppxA" class="appendix" epub:type="appendix">
```

**After re-convert:** `Ch10_AppxA` will appear as `<appendix id="CAAC2022V2.0_Vo1_Ch10_AppxA">` at the volume level alongside the other 13 appendices.

> **Why not manual v2 fix?** Would require renaming the `<level-3>` to `<appendix>`, re-parenting it from inside Ch10 to volume level, and renaming all child `<level-4>` to `<level-1>`, `<level-5>` to `<level-2>`, etc. Re-converting is far safer.

**Recurrence:** Same pattern as ICC5002020P1 AppA (Session 34). Both have `class="chapter"` on appendix sections. This is the 3rd occurrence of KB §12a.

**Recommendation:** Fix v1 source → **re-convert**

---

## Fix 2 (Resolved): Equations in List Items

**Status:** ✅ **RESOLVED in current v2 file.**

The transformer bug in `_process_list` (session 35) has been applied and this v2 file was re-converted. All 5 previously-collapsed equations (Eqn2-6a, 2-6b, 2-7, 2-8, 2-9) now appear as proper `<equation>` elements with `<mediaobject-group>` and images:

| Equation | V2 line | Image present |
|----------|---------|---------------|
| Eqn2-6a | 14217 | ✅ `Images/Eqn2-6a.jpg` |
| Eqn2-6b | 14241 | ✅ `Images/Eqn2-6b.jpg` |
| Eqn2-7 | 14258 | ✅ `Images/Eqn2-7.jpg` |
| Eqn2-8 | 14407 | ✅ `Images/Eqn2-8.jpg` |
| Eqn2-9 | 14420 | ✅ `Images/Eqn2-9.jpg` |

No further action needed.

---

## Fix 3 (Major — NEW): Equation IDs Not Mapped

**Root cause:** Transformer bug. In `transformer.py::_process_content_element` (line ~1267), when a `<p class="equation_content">` is encountered, a new `<equation>` element is created via `etree.SubElement(v2_parent, ...)` but the ID from the parent `<div class="equation_group" id="...">` is never transferred to the `<equation>` element.

**V1 source:** 24 equation `<div>` elements each have a unique ID (e.g., `CAAC2022P2_Ch06_Sec2.4.2_Eqn2_1`).

**V2 result:** All 24 `<equation>` elements have `Attributes: {}` — no `id`, no attributes at all.

**Affected equations (all 24):**

| V1 ID | V2 equation | ID present |
|-------|------------|------------|
| `CAAC2022P2_Ch06_Sec1.5.2_Eqn1` | Eq1.4 | ❌ No ID |
| `CAAC2022P2_Ch06_Sec2.4.2_Eqn2_1` | (2-1) | ❌ No ID |
| `CAAC2022P2_Ch06_Sec2.4.2_Eqn2_2` | (2-2) | ❌ No ID |
| … (18 more) | … | ❌ No ID |
| `CAAC2022P2_Ch06_Sec6_A6_EqnA6_6` | (A6-6) | ❌ No ID |

### Transformer Fix Required

**File:** `backend/app/pipeline/transformer.py`  
**Function:** `_process_content_element` (~line 1260–1287)

The equation creation block needs to look up the ID on its parent `<div class="equation_group">` and transfer it. However, the current code receives only the inner `<p class="equation_content">` — it does not have access to the outer `<div>` at this point because the `<div>` was flattened transparently.

**Proposed fix approach:**

When the `<div class="equation_group">` is flattened in the generic `div` branch (line 1365–1368), the ID on the div is lost. The fix should either:

**(Option A — preferred):** Add a special case for `div.equation_group` (like `div.table_notes` and `div.definitions` already have) that passes the div's `id` down to the equation builder.

**(Option B):** When creating the `<equation>` element from `<p class="equation_content">`, walk up the v1 source tree to find the parent `<div class="equation_group">` and grab its ID.

**Recommendation:** Fix transformer (Option A) → **re-convert**

---

## Re-convert vs Manual Patch Decision

| Issue | Status | Recommended Action | Rationale |
|-------|--------|-------------------|-----------|
| 1 — Ch10_AppxA class | **Unfixed** | Fix v1 source + **re-convert** | Manual v2 fix requires re-parenting ~30 nested elements |
| 2 — 5 equations in lists | **Resolved** | No action needed | Already fixed and re-converted |
| 3 — 24 equation IDs | **NEW** | Fix transformer + **re-convert** | 24 elements missing IDs; manual fix tedious and error-prone |
| 4 — Change tracking counts | **Expected** | No action needed | Structural flattening is by design |
| 5 — ISBN KB note | **Resolved** | No action needed | KB corrected session 35 |

**Combined action:** Fix v1 source (Fix 1), fix transformer for equation IDs (Fix 3), then re-convert once.
