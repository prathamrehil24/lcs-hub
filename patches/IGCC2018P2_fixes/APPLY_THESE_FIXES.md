# IGCC2018P2 — Transformer Fixes

> **Purpose:** Two transformer bugs found during IGCC2018P2 review.  
> Apply both changes manually to your version of the code.  
> These are surgical single-line/block changes — they will not conflict with other development unless you edited the exact same lines.

---

## Fix 1 — `<br/>` inside title spans causes word fusion

**File:** `backend/app/utils/titlegroup_builder.py`  
**Method:** `extract_from_heading`

### What's wrong

Inside the `for span in heading_element.xpath(...)` loop, span text is extracted with:

```python
span_text = ''.join(span.itertext()).strip()
```

When a span contains a nested `<br/>` (e.g. `<span class="appendix_title">text<br/>continuation</span>`),
`itertext()` yields the two text nodes with no separator → words fuse.

**Examples in IGCC2018P2 v2 output (wrong → expected):**
- Appendix A: `ENVELOPE ANDDUCT INSULATION` → `ENVELOPE AND DUCT INSULATION`
- Appendix I: `PERFORMANCETESTING (FPT)` → `PERFORMANCE TESTING (FPT)`
- Appendix J: `USINGTHE NATIONAL GREEN` → `USING THE NATIONAL GREEN`
- Annex 1: `ANNEXASHRAE STANDARD 169` → `ANNEX ASHRAE STANDARD 169`
- Annex 1 Sec101: `SECTION A3:CLIMATE ZONE` → `SECTION A3: CLIMATE ZONE`
- Appendix F Sec F101: `Process/IntegratedProject Delivery` → `Process/Integrated Project Delivery`

### The fix

**Find this line** (inside `extract_from_heading`, inside the `for span in` loop — approximately line 80):

```python
span_text = ''.join(span.itertext()).strip()
```

**Replace with:**

```python
span_text = re.sub(r'\s+', ' ', self._get_text_with_br_as_space(span)).strip()
```

> `_get_text_with_br_as_space` already exists in this class — it was added in session 31 for `full_text` extraction. This fix applies the same helper to individual span text.

### Verify the fix is correct

After changing, search for `_get_text_with_br_as_space` in the file — it should appear in:
1. The method definition (around line 247)
2. The `full_text =` line in `extract_from_heading` (already fixed in session 31)
3. The `span_text =` line you just changed (new)

---

## Fix 2 — Table titles with raw `\n` newlines

**File:** `backend/app/pipeline/transformer.py`  
**Method:** `_process_figure_or_table` (or the block that handles figcaption)

### What's wrong

When extracting paragraph text from `<p class="table_title">`, the code does:

```python
p_text = "".join(p.itertext()).strip()
```

Some v1 source paragraphs have a literal `\n` newline in their text (not a `<br/>` element). This `\n` passes through to the v2 `<title>` element unchanged.

**Examples in IGCC2018P2 v2 output (wrong → expected):**
- Table 701.4.6.1A: `LIGHTING POWER DENSITIES USING THE\nBUILDING AREA METHOD` → `...USING THE BUILDING AREA METHOD`
- Table 801.4.2.3.1: `FLOOR COVERING DEEMED TO COMPLY\nWITH VOC EMISSION LIMITS` → `...COMPLY WITH VOC EMISSION LIMITS`
- Table 801.4.2.6.1: `CEILING AND WALL PRODUCTS DEEMED TO\nCOMPLY WITH VOC EMISSION LIMITS` → `...DEEMED TO COMPLY WITH VOC EMISSION LIMITS`
- AppxB Table B101.6: `(SUPERSEDES TABLE 6.8.1-6 IN ...)\nGAS- AND OIL-FIRED...` → _(newline → space)_

### The fix

**Find this line** (inside figcaption parsing — approximately line 1321):

```python
p_text = "".join(p.itertext()).strip()
```

**Replace with:**

```python
p_text = re.sub(r'\s+', ' ', "".join(p.itertext())).strip()
```

> `re` is already imported in `transformer.py` as `_re`. If you see `import re as _re` at the top, use `_re.sub` instead of `re.sub`.

### Verify the fix is correct

After changing, confirm the line now normalises all whitespace (spaces, tabs, newlines) to a single space before assigning to `p_text`. The `.strip()` at the end removes any leading/trailing whitespace.

---

## Additional note — Source data typo (no transformer fix needed)

The IGCC2018P2 v1 source has `<title>2018 International Green Conservation Code</title>` — "Conservation" should be "Construction". This is a **source data typo**, not a transformer bug. Flag to the data/content team.

---

## After applying both fixes

Re-run the conversion pipeline on `IGCC2018P2` to regenerate the v2 XML.  
Expected result: all 7 fused titles and 4 table title newlines are resolved.

If you want to verify without re-running the full pipeline, the specific v2 lines to check are:

| Element | Expected v2 text |
|---------|-----------------|
| `<appendix id="...AppxA">` titlegroup | `<title>CLIMATE ZONES AND PRESCRIPTIVE BUILDING ENVELOPE AND DUCT INSULATION TABLES</title>` |
| `<appendix id="...AppxI">` titlegroup | `<title>ADDITIONAL GUIDANCE FOR FUNCTIONAL AND PERFORMANCE TESTING (FPT)...</title>` |
| `<appendix id="...AppxJ">` titlegroup | `<title>OPTION FOR RESIDENTIAL COMPLIANCE USING THE NATIONAL GREEN BUILDING STANDARD</title>` |
| `<appendix id="...Annex1">` titlegroup | `<title>REFERENCED STANDARD REPRODUCTION ANNEX ASHRAE STANDARD 169</title>` |
| `<appendix id="...Annex1_Sec101">` titlegroup | `<title>ASHRAE STANDARD 169-2013, SECTION A3: CLIMATE ZONE DEFINITIONS</title>` |
| `<appendix id="...AppxF_SecF101">` titlegroup | `<title>Integrated Design Process/Integrated Project Delivery</title>` |
| Table 701.4.6.1A title | `<title>LIGHTING POWER DENSITIES USING THE BUILDING AREA METHOD</title>` |
| Table 801.4.2.3.1 title | `<title>FLOOR COVERING DEEMED TO COMPLY WITH VOC EMISSION LIMITS</title>` |
| Table 801.4.2.6.1 title | `<title>CEILING AND WALL PRODUCTS DEEMED TO COMPLY WITH VOC EMISSION LIMITS</title>` |
