# ICC5002020P1 — Source Data Fixes

**Status:** All 3 issues below are **source data defects in the v1 XML** — there are no transformer bugs.  
**Action:** Fix the v1 source file, then re-convert. Do NOT edit the v2 XML manually (except Issue 3 if re-conversion is not possible).

---

## Summary of Issues

| # | Severity | Issue | Root Cause | Fix Location |
|---|----------|-------|-----------|-------------|
| 1 | Critical | AppA converted as `<level-1 role="chapter">` instead of `<appendix>` in backmatter | v1 has `class="chapter"` instead of `class="appendix"` | Fix v1 source → re-convert |
| 2 | Major | Ch9 10 promulgator sections have auto-generated IDs (`_auto_0332`–`_auto_0341`) | v1 sections have no `id` attribute | Fix v1 source → re-convert |
| 3 | Minor | Title says "Storm Shelters Standard" (word "Standard" duplicated) | v1 `<head><title>` has trailing " Standard" | Fix v1 source → re-convert (or manual v2 patch — see below) |

---

## Fix 1 (Critical): AppA — Change `class="chapter"` to `class="appendix"`

**File:** `ICC5002020P1.xml`  
**Line:** 2943

**Find:**
```xml
<section id="ICC5002020P1_AppA" class="chapter" epub:type="chapter">
```

**Replace with:**
```xml
<section id="ICC5002020P1_AppA" class="appendix" epub:type="appendix">
```

**Effect after re-conversion:**
- AppA will be correctly placed inside a `<backmatter>` element
- AppA will become an `<appendix>` element (not `<level-1>`)
- Children levels will shift correctly: v1 `class="level1"` → `<level-1>` inside `<appendix>`

> **Why not manually fix v2?** The manual fix requires: renaming `<level-1>` → `<appendix>`, wrapping in `<backmatter>`, renaming all child `<level-2>` → `<level-1>`, `<level-3>` → `<level-2>`, etc. This is ~90 elements. Re-converting is far safer.

---

## Fix 2 (Major): Ch9 — Add `id` attributes to 10 promulgator sections

**File:** `ICC5002020P1.xml`  
**Lines:** 2605, 2639, 2674, 2721, 2749, 2778, 2827, 2854, 2888, 2915

Apply all 10 replacements below:

**Replace 1** (line 2605, ACI):
```xml
<section class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org">ACI</a></p>
```
→
```xml
<section id="ICC5002020P1_Ch9_ACI" class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org">ACI</a></p>
```

**Replace 2** (line 2639, ASCE):
```xml
<section class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org">ASCE</a></p>
```
→
```xml
<section id="ICC5002020P1_Ch9_ASCE" class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org">ASCE</a></p>
```

**Replace 3** (line 2674, ASTM):
```xml
<section class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org">ASTM</a></p>
```
→
```xml
<section id="ICC5002020P1_Ch9_ASTM" class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org">ASTM</a></p>
```

**Replace 4** (line 2721, DOC):
```xml
<section class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org"><span class="bold">DOC</span></a></p>
```
→
```xml
<section id="ICC5002020P1_Ch9_DOC" class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org"><span class="bold">DOC</span></a></p>
```

**Replace 5** (line 2749, FM):
```xml
<section class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org"><span class="bold">FM</span></a></p>
```
→
```xml
<section id="ICC5002020P1_Ch9_FM" class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org"><span class="bold">FM</span></a></p>
```

**Replace 6** (line 2778, ICC):
```xml
<section class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org"><span class="bold">ICC</span></a></p>
```
→
```xml
<section id="ICC5002020P1_Ch9_ICC" class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org"><span class="bold">ICC</span></a></p>
```

**Replace 7** (line 2827, ISEA):
```xml
<section class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org"><span class="bold">ISEA</span></a></p>
```
→
```xml
<section id="ICC5002020P1_Ch9_ISEA" class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org"><span class="bold">ISEA</span></a></p>
```

**Replace 8** (line 2854, NFPA):
```xml
<section class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org"><span class="bold">NFPA</span></a></p>
```
→
```xml
<section id="ICC5002020P1_Ch9_NFPA" class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org"><span class="bold">NFPA</span></a></p>
```

**Replace 9** (line 2888, TMS):
```xml
<section class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org"><span class="bold">TMS</span></a></p>
```
→
```xml
<section id="ICC5002020P1_Ch9_TMS" class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org"><span class="bold">TMS</span></a></p>
```

**Replace 10** (line 2915, UL):
```xml
<section class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org"><span class="bold">UL</span></a></p>
```
→
```xml
<section id="ICC5002020P1_Ch9_UL" class="level1">
<div class="promulgator">
<p class="promulgator_acronym"><a class="section_reference_standard" href="http://www.ahrinet.org"><span class="bold">UL</span></a></p>
```

**Effect after re-conversion:**  
Ch9 promulgator sections will have stable semantic IDs (`ICC5002020V1.0_Vo1_Ch9_ACI` etc.) instead of `_auto_0332`–`_auto_0341`.

---

## Fix 3 (Minor): Title — Remove duplicate "Standard"

**File:** `ICC5002020P1.xml`  
**Line:** 5

**Find:**
```xml
<title>Standard for the Design and Construction of Storm Shelters Standard</title>
```

**Replace with:**
```xml
<title>Standard for the Design and Construction of Storm Shelters</title>
```

**Effect after re-conversion:**  
v2 lines 6 and 20 will read: `Standard for the Design and Construction of Storm Shelters`

### Alternative: Manual fix in v2 (if re-conversion is not possible for Issue 3 only)

**File:** `ICC5002020P1.icc-v2.xml`

**Fix line 6:**
```xml
<meta name="title">Standard for the Design and Construction of Storm Shelters Standard</meta>
```
→
```xml
<meta name="title">Standard for the Design and Construction of Storm Shelters</meta>
```

**Fix line 20:**
```xml
<title>Standard for the Design and Construction of Storm Shelters Standard</title>
```
→
```xml
<title>Standard for the Design and Construction of Storm Shelters</title>
```

---

## Recommendation: Re-Convert vs Manual Fix

| Issue | Recommended Action | Why |
|-------|-------------------|-----|
| 1 — AppA `class="chapter"` | **Fix v1 + Re-convert** | Manual v2 fix requires renaming ~90 nested elements across multiple levels; re-convert is the only safe option |
| 2 — Ch9 missing IDs | **Fix v1 + Re-convert** | Auto-IDs are fragile; meaningful IDs needed for cross-references and external linking |
| 3 — Title duplication | **Fix v1 + Re-convert** OR manual v2 patch | Only 2 text changes in v2; safe to do manually if re-conversion is costly |

**If you re-convert:** Apply all 3 fixes to `ICC5002020P1.xml` before running the conversion.  
**If you only manual-patch:** Only Issue 3 is safe to patch manually in v2.

---

## No Transformer Changes Required

These issues are all caused by incorrect data in the v1 source XML. The transformer correctly:
- Maps `class="chapter"` → `<level-1 role="chapter">` (correct behavior; wrong source class)
- Assigns auto-IDs when source sections have no `id` attribute (correct behavior; source is missing IDs)
- Passes through `<head><title>` text as-is (correct behavior; source has duplicate word)
