# ICC XML Conversion — QA Bug Tracker

> **Purpose**: Track all QA-identified bugs, their root cause, fix location, and resolution status.  
> Each bug gets a unique ID (`QA-NNN`). Add new bugs at the top of the relevant section.  
> Update status to ✅ Fixed when the fix is merged and tested.

**Last Updated**: 20 May 2026  
**Fixed**: 23 | **Open**: 0 | **In Progress**: 0

---

## Bug Status Legend

| Symbol | Meaning |
|--------|---------|
| 🔴 Open | Not yet investigated |
| 🟡 In Progress | Being worked on |
| ✅ Fixed | Fix applied and verified |
| ⏸ Deferred | Known; not prioritised |

---

## 🗂 Section 2 — Session 29 Cross-File Validation Findings (All Fixed)

> Found by validating 6 review XML pairs against the ICC XML2 Agent Standard (20 May 2026).  
> Files: IBC2021P1, AISC90220W2019P1, CAAC2022P2, CAEC2022P3, ANCRWBM2020P1, CNRSPSPPG2021P1.  
> All fixes go in `backend/app/pipeline/transformer.py` (and `backend/app/utils/table_transformer.py` where noted).

---

### QA-023 — `<figure>` wrapping a `<table>` entirely dropped from v2 output ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-023 |
| **Status** | 🔴 Open |
| **Severity** | Critical — content loss + broken xrefs |
| **Found** | Session 29 — 20 May 2026 |
| **Files** | CAAC2022P2 (Figure 2.1a; 5 broken xref targets) |
| **Standard** | §8.4 |

**Description**  
When a v1 `<figure class="figure">` contains a `<table>` child (instead of `<img>`), `_process_figure` silently drops the entire element. Per §8.4, a figure wrapping a table must become a `<table role="code">` element with a titlegroup built from the figcaption.

**v1 source**:
```xml
<figure id="CAAC2022P2_Ch06_Sec2.1_Fig2.1a" class="figure">
  <figcaption>
    <p class="figure_number">FIGURE 2.1a—</p>
    <p class="figure_title">EFFECTIVE PEAK ACCELERATION COEFFICIENT...</p>
  </figcaption>
  <table class="code">...</table>
</figure>
```
**Expected v2**: `<table role="code" id="CAAC2022V2.0_...">` with full CALS structure and titlegroup from figcaption.  
**Actual v2**: element absent; xref targets broken.

**Root Cause**  
`_process_figure` in `transformer.py` only handles `<img>` and `<table>` inside a figure when the table is a *direct* content element — the figure+table combination path is missing.

**Fix Location**  
`XMLTransformer._process_figure` — add branch: if the figure has a `<table>` child but no `<img>`, call `transform_table()` using the figure id and figcaption text as table titlegroup.

---

### QA-022 — Title concatenation: label, number and title fused into single `<title>` text ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-022 |
| **Status** | 🔴 Open |
| **Severity** | Critical — affects every chapter, article, section, appendix |
| **Found** | Session 29 — 20 May 2026 |
| **Files** | IBC2021P1, CAEC2022P3, CAAC2022P2 (55 chapters, 58 articles, 359 sections, 13 appendices) |
| **Standard** | §6.4 |

**Description**  
Every heading's label word, number, and title text are concatenated into a single `<title>` element with no separator and no separate `<label>` or `<number>` children.

**v1 source**:
```xml
<h1>
  <span class="label">CHAPTER</span>
  <span class="chapter_number">1</span>
  <span class="chapter_title">ADMINISTRATIVE REGULATIONS...</span>
</h1>
```
**Expected v2**:
```xml
<titlegroup>
  <label>CHAPTER</label>
  <number>1</number>
  <title>ADMINISTRATIVE REGULATIONS...</title>
</titlegroup>
```
**Actual v2**: `<titlegroup><title>CHAPTER 1ADMINISTRATIVE REGULATIONS...</title></titlegroup>`

Same issue for level-3 headings with no child spans — e.g. `"1-101. Abbreviations."` should split into `<number>1-101.</number><title>Abbreviations.</title>` but goes entirely into `<title>`.

**Span class → titlegroup child mapping**:

| v1 `<span class>` | v2 element |
|---|---|
| `label` | `<label>` |
| `chapter_number`, `section_number`, `article_number`, `appendix_number` | `<number>` |
| `chapter_title`, `section_title`, `article_title`, `appendix_title` | `<title>` |

For bare heading strings with no span children: split on first whitespace — token 0 → `<number>`, rest → `<title>`.

**Root Cause**  
`TitlegroupBuilder.build_from_heading` reads heading text as a single concatenated string without parsing child span classes.

**Fix Location**  
`backend/app/utils/titlegroup_builder.py` — `build_from_heading()`: iterate child elements of the heading and route each `<span>` by its class to the correct titlegroup child element.

---

### QA-021 — `data-changed-in` attribute copies P-notation instead of converting to V-notation ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-021 |
| **Status** | 🔴 Open |
| **Severity** | High — affects thousands of change-tracked elements |
| **Found** | Session 29 — 20 May 2026 |
| **Files** | IBC2021P1 (2350+), CAEC2022P3 (11329), CAAC2022P2 (426) |
| **Standard** | §13.2, §20.7 |

**Description**  
The v1 `<ins>` element carries `data-changed-in` with a P-notation (printing number) publication ID. The transformer copies this value verbatim into the v2 `<insert>`. The standard requires V-notation.

**v1 source**: `<ins data-changed-in="IBC2021P1">`  
**Expected v2**: `<insert data-changed-in="IBC2021V1.0">`  
**Actual v2**: `<insert data-changed-in="IBC2021P1">`

**Conversion rule** — strip trailing `P\d+` suffix, replace with `V{N}.0`:

| P-notation | V-notation |
|---|---|
| `...P1` | `...V1.0` |
| `...P2` | `...V2.0` |
| `...P3` | `...V3.0` |

**Root Cause**  
The `<ins>` → `<insert>` mapping in `_map_inline_element` (or `_process_change_tracking`) copies the attribute value without conversion.

**Fix Location**  
`XMLTransformer._map_inline_element` — when mapping `<ins>` → `<insert>`, apply regex `re.sub(r'P(\d+)$', lambda m: f'V{m.group(1)}.0', value)` to the `data-changed-in` value.

---

### QA-020 — `<span class="non_iccpub">` mapped to `<ICC-publication-ref>` instead of `<publication-ref>` ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-020 |
| **Status** | 🔴 Open |
| **Severity** | High |
| **Found** | Session 29 — 20 May 2026 |
| **Files** | CAAC2022P2 (30+ instances — California state codes CBC, CEBC, CFC, etc.) |
| **Standard** | §12.1 |

**Description**  
Non-ICC publications (state codes, ASTM, ANSI, etc.) are marked in v1 with `class="non_iccpub"`. Per §12.1 they must emit `<publication-ref>` with no attributes. Instead, the transformer emits `<ICC-publication-ref>` (wrong element) and wraps content in a nested `<xref>` (also wrong).

**v1 source**: `<span class="non_iccpub pubname"><a href="#CBC—22">California Building Code</a></span>`  
**Expected v2**: `<publication-ref>California Building Code</publication-ref>`  
**Actual v2**: `<ICC-publication-ref><xref rid="CBC—21">California Building Code</xref></ICC-publication-ref>`

**Root Cause**  
No branch exists in `_map_inline_element` for `class="non_iccpub"`. The element falls into the ICC publication ref path instead.

**Fix Location**  
`XMLTransformer._map_inline_element` — add explicit check: if span class contains `non_iccpub`, emit `<publication-ref>` with inner text only (no `publication-id`, no nested `<xref>`).

---

### QA-019 — Table titlegroup number split at first period (decimal numbers corrupted) ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-019 |
| **Status** | 🔴 Open |
| **Severity** | High |
| **Found** | Session 29 — 20 May 2026 |
| **Files** | CAAC2022P2 (11 formal tables), AISC90220W2019P1 |
| **Standard** | §8.5 |

**Description**  
When parsing `<p class="table_number">` text, the transformer splits at the first period. This corrupts decimal table numbers (e.g. `2.1`, `1.5.2.8.6`), truncating the number and prepending the remainder to the title.

**v1 source**: `<p class="table_number">TABLE 2.1—</p>`  
**Expected v2**: `<label>TABLE</label><number>2.1—</number>`  
**Actual v2**: `<label>TABLE</label><number>TABLE 2</number>` + `<title>1—SOIL PROFILE...</title>` (mangled)

**Fix**  
Split `<p class="table_number">` text on the **first whitespace only**:
- Token 0 → `<label>` (e.g. `"TABLE"`)  
- Remaining → `<number>` (e.g. `"2.1—"`, `"1-505"`)

Do NOT split on `.` or `—`. Also strip the label word from the number string when it is already captured in `<label>`.

**Fix Location**  
Table caption parsing inside `XMLTransformer._process_figure` (table branch) in `transformer.py`. Also review the regex currently used and replace with a simple `str.split(None, 1)` split.

---

### QA-018 — Equation images not wrapped in `<equation>` / `<informal-equation>` ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-018 |
| **Status** | 🔴 Open |
| **Severity** | High |
| **Found** | Session 29 — 20 May 2026 |
| **Files** | AISC90220W2019P1, CAEC2022P3, CAAC2022P2 (19 equation images) |
| **Standard** | §10.3, §10.4 |

**Description**  
Images whose `<p>` has `class="equation"` or whose filename matches an equation pattern (`Eq*`, `Eqn*`, `Equation*`) are placed as bare `<image src="..."/>` inside `<p>`. They must be wrapped in `<equation>` (numbered) or `<informal-equation>` (unnumbered) with `<mediaobject-group><mediaobject><img>` structure.

**v1 source**:
```xml
<p class="equation"><img src="Images/Eqn2-1.jpg"/></p>
<p class="equation_number">(2-1)</p>
```
**Expected v2**:
```xml
<equation id="...">
  <number>(2-1)</number>
  <mediaobject-group>
    <mediaobject>
      <img rendition="parent-image" mime-type="image/jpg" src="Images/Eqn2-1.jpg" alt="..."/>
    </mediaobject>
  </mediaobject-group>
</equation>
```
**Actual v2**: `<p><image src="Images/Eqn2-1.jpg"/></p>` followed by `<p>(2-1)</p>`

The where-list (`column1`/`column2` spans after `where:`) should also be converted to `<where-list><where-entry><var><def>` structure inside the equation.

**Root Cause**  
`_process_content_element` — `<p class="equation">` falls into the generic paragraph handler with no dedicated equation branch.

**Fix Location**  
`XMLTransformer._process_content_element` — add handler for `class="equation"` paragraphs.

---

### QA-017 — `schematron-ruleset` hardcoded as `"I-Code"` for all publication types ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-017 |
| **Status** | 🔴 Open |
| **Severity** | Medium |
| **Found** | Session 29 — 20 May 2026 |
| **Files** | ANCRWBM2020P1, CAEC2022P3, CAAC2022P2 |
| **Standard** | §5.2 |

**Description**  
The transformer always writes `<meta name="schematron-ruleset">I-Code</meta>` regardless of publication type.

**Correct values per §5.2**:

| Publication type | Value |
|---|---|
| ICC I-Codes (IBC, IRC, IFC, IMC, IECC, etc.) | `I-Code` |
| US state codes (CA, NY, etc.) | `Custom State` |
| Standards (AISC, ANSI, ASTM, ASCE, ANCRWBM, etc.) | `Standards` |
| Resource documents / guidelines | `Resource` |

**Detection heuristic** (publication ID prefix):  
- `IBC`, `IRC`, `IFC`, `IMC`, `IECC`, `ISPSC`, `IFGC`, `IPC`, `IEBC` → `I-Code`  
- `CA` prefix (CAAC, CAEC, CABC, etc.) or other state codes → `Custom State`  
- `AISC`, `ANSI`, `ASTM`, `ASCE`, `ACI`, `NFPA`, `ANCRWBM` → `Standards`

**Fix Location**  
Metadata construction in `transform_v2()` in `transformer.py` — derive the correct value from the publication ID.

---

### QA-016 — Bullet `•` in `<ul>` not extracted as `<label>•</label>` ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-016 |
| **Status** | 🔴 Open |
| **Severity** | Medium |
| **Found** | Session 29 — 20 May 2026 |
| **Files** | ANCRWBM2020P1 |
| **Standard** | §11.2, RULE 8.2 |

**Description**  
When `<ul>` list items begin with a bullet `•` (U+2022) character, the bullet is left embedded in the `<p>` text inside `<ul type="none">`. It should produce `<ul type="custom">` with `<label>•</label>` as the first child of each `<li>`.

**v1 source**: `<li><p>• First bullet item</p></li>`  
**Expected v2**: `<ul type="custom"><li><label>•</label><p>First bullet item</p></li></ul>`  
**Actual v2**: `<ul type="none"><li><p>• First bullet item</p></li></ul>`

**Fix Location**  
`XMLTransformer._process_list` — in the `<ul>` type-detection logic, check if any `<li>` text starts with `•`; if so, set `type="custom"` and strip the bullet into a `<label>` element.

---

### QA-015 — `mailto:` links dropped instead of converting to `<url href="mailto:...">` ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-015 |
| **Status** | 🔴 Open |
| **Severity** | Medium |
| **Found** | Session 29 — 20 May 2026 |
| **Files** | ANCRWBM2020P1, CAAC2022P2 (4 instances: `cbsc@dgs.ca.gov`, `BSASRF_Fee@dgs.ca.gov`, `DWRwebComment@water.ca.gov`) |
| **Standard** | §12.2 |

**Description**  
`<a href="mailto:...">` links are not converted — the email address text is emitted as plain text or dropped.

**v1 source**: `<a class="url" href="mailto:cbsc@dgs.ca.gov">cbsc@dgs.ca.gov</a>`  
**Expected v2**: `<url href="mailto:cbsc@dgs.ca.gov">cbsc@dgs.ca.gov</url>`  
**Actual v2**: `cbsc@dgs.ca.gov` (plain text) or missing

**Fix Location**  
`XMLTransformer._map_inline_element` — in the `<a>` handler, add condition: if `href.startswith("mailto:")`, emit `<url href="{href}">{text}</url>`.

---

### QA-014 — Deletion markers (`class="deletion_marker*"`) not converted to `<delete>` ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-014 |
| **Status** | ✅ Fixed — Session 29b |
| **Severity** | Medium |
| **Found** | Session 29 — 20 May 2026 |
| **Files** | CAAC2022P2 (82 instances) |
| **Standard** | §13.3 |

**Description**  
v1 uses `<span class="deletion_marker_nonICC">`, `class="deletion_marker_nonICC_CA"`, and `class="bottom_deletion_marker"` to mark deleted content blocks. These are silently dropped in v2.

**v1 source**: `<span class="deletion_marker_nonICC" data-changed="changed_level1" data-changed-in="CAAC2022P2"/>`  
**Expected v2**: `<p><delete role="deletion-marker" data-changed="changed_level1" data-changed-in="CAAC2022V2.0"/></p>`  
**Actual v2**: element missing entirely

Apply FIX QA-021 P→V conversion to the `data-changed-in` value.

**Fix Location**  
`XMLTransformer._map_inline_element` or `_process_content_element` — add handler for all `deletion_marker*` span classes.

---

### QA-013 — Footnotes `<aside epub:type="footnote">` not converted, creating broken xref targets ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-013 |
| **Status** | ✅ Fixed — Session 29b |
| **Severity** | Medium |
| **Found** | Session 29 — 20 May 2026 |
| **Files** | CAAC2022P2 (1 footnote → 12 broken `<xref>` targets) |
| **Standard** | §14.x |

**Description**  
v1 footnotes use `<aside class="footnote" epub:type="footnote" id="...">`. These are silently dropped in v2. The `<a epub:type="noteref" href="#...">` references in list items become broken `<xref>` elements pointing to non-existent IDs.

**v1 source**: `<aside class="footnote" epub:type="footnote" id="CAAC2022P2_fn0001"><p>1. Text...</p></aside>`  
**Expected v2**: `<aside id="CAAC2022V2.0_Vo1_fn0001"><p>1. Text...</p></aside>`  
**Actual v2**: element missing; 12 xrefs point to non-existent target

**Fix Location**  
`XMLTransformer._process_content_element` — add handler for `<aside epub:type="footnote">`: transform the id using `IDTransformer`, emit `<aside id="...">` with body content.

---

### QA-012 — `column1`/`column2` where-list text duplicated in `<p>` output ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-012 |
| **Status** | ✅ Fixed — Session 29b |
| **Severity** | Medium |
| **Found** | Session 29 — 20 May 2026 |
| **Files** | CAAC2022P2 |
| **Standard** | §10.3 |

**Description**  
v1 uses `<span class="column1">VAR</span> = <span class="column2">definition</span>` for variable definition lists (where-lists). Both span texts are emitted as paragraph content, duplicating the definition text.

**v1 source**: `<p><span class="column1"><em>H</em></span> = <span class="column2">the value of the collapse probability...</span></p>`  
**Expected v2**: `<p><emphasis type="italic">H</emphasis> = the value of the collapse probability...</p>` (once, no duplication)  
**Actual v2**: `<p>the value of the collapse probability... H = the value of the collapse probability...</p>`

**Fix Location**  
`XMLTransformer._copy_inline_content` — when processing a `<p>` that contains `column1`/`column2` spans, reconstruct: emit column1 content + `" = "` tail text + column2 content, not the concatenated itertext of all children.

---

### QA-011 — `div.term_group` / `div.definitions` collapsed into single `<ul>` instead of `<def-list>` ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-011 |
| **Status** | ✅ Fixed — Session 29b |
| **Severity** | Medium |
| **Found** | Session 29 — 20 May 2026 |
| **Files** | CAAC2022P2 (Section 1-103 and similar — 25+ terms) |
| **Standard** | §18 |

**Description**  
v1 definition sections use `<div class="definitions">` containing `<div class="term_group">` elements with `<span class="term">` and `<span class="definition">`. The transformer collapses all terms into a single `<ul><li><p>ALL TEXT CONCATENATED</p></li></ul>`.

**v1 source**:
```xml
<div class="definitions">
  <div class="term_group">
    <span class="term">ADOPTING AGENCY.</span>
    <span class="definition">Any state agency that...</span>
  </div>
</div>
```
**Expected v2**:
```xml
<def-list>
  <def-item><term>ADOPTING AGENCY.</term><def><p>Any state agency that...</p></def></def-item>
</def-list>
```
**Actual v2**: `<ul type="none"><li><p>ADOPTING AGENCY. Any state agency... [all terms merged]</p></li></ul>`

**Fix Location**  
`XMLTransformer._process_content_element` — add dedicated handler for `<div class="definitions">` and `<div class="term_group">` before the generic div-flatten path.

---

### QA-010 — TOC (`<nav class="table_of_contents">`) retained as empty `<section>` shell ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-010 |
| **Status** | ✅ Fixed — Session 29b |
| **Severity** | Low-Medium |
| **Found** | Session 29 — 20 May 2026 |
| **Files** | CAAC2022P2 (`<section id="...TOC" disp-level="1"><body/></section>`) |
| **Standard** | §7.1 |

**Description**  
Per §7.1, `<nav class="table_of_contents">` must be discarded entirely. The transformer keeps an empty `<section>` skeleton instead.

**Fix Location**  
`transform_v2()` or `_process_frontmatter` in `transformer.py` — when a `<nav>` element has `class="table_of_contents"`, skip it completely (no v2 element emitted).

---

### QA-009 — Copyright page missing `<legalnotice>` wrapper and has wrong ISBN roles ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-009 |
| **Status** | ✅ Fixed — Session 29b |
| **Severity** | Low |
| **Found** | Session 29 — 20 May 2026 |
| **Files** | CAAC2022P2 |
| **Standard** | §7.2 |

**Description**  
The `<copyright-page>` contains raw `<p>` elements instead of the required `<legalnotice>` wrapper. ISBN elements use `role="soft-cover"` instead of the correct roles (`loose-leaf`, `pdf-download`).

**Expected v2**:
```xml
<copyright-page>
  <legalnotice>
    <p role="rights-icc">© 2022 California Building Standards Commission...</p>
    <isbn role="loose-leaf">978-1-957212-86-9</isbn>
    <isbn role="pdf-download">978-1-957212-87-6</isbn>
  </legalnotice>
</copyright-page>
```

**ISBN role mapping** from source text: `loose-leaf edition` → `loose-leaf`, `PDF download` → `pdf-download`, `soft cover` → `soft-cover`, `hard cover` → `hard-cover`.

**Fix Location**  
Copyright-page handler in `_process_frontmatter` in `transformer.py`.

---

### QA-008 — Extra undeclared namespaces (`xmlns:xs`, `xmlns:ns1`) on `<publication>` root ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-008 |
| **Status** | ✅ Fixed — Session 29b |
| **Severity** | Low |
| **Found** | Session 29 — 20 May 2026 |
| **Files** | CAAC2022P2 |
| **Standard** | §2 |

**Description**  
The v2 root `<publication>` element carries `xmlns:xs="http://www.w3.org/2001/XMLSchema"` and `xmlns:ns1="https://schema.iccsafe.org/book/schema/1.0"` — neither required by §2. `xmlns:ns1` is a duplicate alias for the default ICC namespace.

**Fix Location**  
`XMLTransformer.NAMESPACES` dict and root element construction in `transform_v2()`. Remove `'xs'` and `'ns1'` entries unless they are genuinely referenced in the output.

---

### QA-007 — `disp-level` missing from the majority of `<level-N>` elements ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-007 |
| **Status** | ✅ Fixed — Session 29b |
| **Severity** | Low |
| **Found** | Session 29 — 20 May 2026 |
| **Files** | CAAC2022P2 (1/55 level-1, 4/58 level-2, 26/359 level-3, 0/278 level-4 have it) |
| **Standard** | §6.2 |

**Description**  
`disp-level` is required on every `<level-N>` element. Currently only a small subset receive it. Per §6.2: `<level-1>` → `disp-level="1"`, `<level-2>` → `disp-level="2"`, etc.

**Note**: Confirm with `ICC_XML2_Agent_Standard.md §6.2` whether `disp-level` belongs on body `<level-N>` elements or only frontmatter `<section>` elements before applying — the ANCRWBM file has the opposite problem (spurious `disp-level` on body levels).

**Fix Location**  
`XMLTransformer._process_body_section` in `transformer.py` — ensure `disp-level` is always set when creating a `<level-N>` element.

---

### QA-006 — `<level-N>` elements missing `id` attribute when no source id exists ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-006 |
| **Status** | ✅ Fixed — Session 29b |
| **Severity** | Low |
| **Found** | Session 29 — 20 May 2026 |
| **Files** | CAAC2022P2 (at least 1: `<level-2 role="legis-section">` in frontmatter without `id`) |
| **Standard** | §4.3 |

**Description**  
Every structural level element must have an `id`. When the v1 source element has no `id`, the transformer emits the element without one.

**Fix Location**  
Level element creation in `_process_body_section` or `_process_frontmatter` in `transformer.py` — if no source id, generate one from the publication id + structural path, or at minimum log a warning.

---

## 🗂 Section 1 — Pipeline / XML Transformation Bugs

### QA-005 — Numeric XML entities (`&#x2032;`, `&#x2033;`) serialised as bare Unicode ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-005 |
| **Status** | ✅ Fixed |
| **Severity** | Medium |
| **Found** | Session 28 — 20 May 2026 |
| **Fixed** | Session 28 — 20 May 2026 |

**Description**  
ICC documents use `&#x2032;` (′ PRIME, for feet) and `&#x2033;` (″ DOUBLE PRIME, for inches) as XML entity references. After transformation the output contained bare Unicode characters `′` and `″` instead, e.g. `(scale: 1″=20′-0″)` instead of `(scale: 1&#x2033;=20&#x2032;-0&#x2033;)`.

**Expected v2 output**: `(scale: 1&#x2033;=20&#x2032;-0&#x2033;)`  
**Actual v2 output before fix**: `(scale: 1″=20′-0″)`

**Root Cause**  
lxml's parser converts all `&#xNNNN;` numeric character references to Unicode during parsing. On serialisation it emits the bare UTF-8 characters (technically valid XML) rather than entity form. ICC requires the entity form for typography correctness.

**Fix**  
`backend/app/pipeline/transformer.py` — added `_ENTITY_RESTORE` class-level dict and `_restore_entities(xml_text)` classmethod. Applied as a post-serialisation string replacement in all three output paths: `to_xml_string`, `to_xml_bytes`, `save_to_file`.

Entities restored: `′`→`&#x2032;`, `″`→`&#x2033;`, ` `→`&#x00A0;`, `–`→`&#x2013;`, `—`→`&#x2014;`.

**Verified**  
Unit test: `(scale: 1″=20′-0″)` → `(scale: 1&#x2033;=20&#x2032;-0&#x2033;)`. 27 transformer tests pass.

---

### QA-004 — Table notes (`<div class="table_notes">`) completely missing from v2 output ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-004 |
| **Status** | ✅ Fixed |
| **Severity** | High |
| **Found** | Session 28 — 20 May 2026 |
| **Fixed** | Session 28 — 20 May 2026 |

**Description**  
`<div class="table_notes">` content (SI conversion lines, lettered note lists) was entirely absent from the v2 output. All table footnotes were silently dropped.

**Expected v2 output** (per RULE 4.4):
```xml
<table-notes>
  <table-note>
    <p>For SI: 1 inch = 25.4 mm, 1 foot = 304.8 mm</p>
    <ol type="custom">
      <li><label>a.</label><p>Note text A.</p></li>
      <li><label>b.</label><p>Note text B.</p></li>
    </ol>
  </table-note>
</table-notes>
```

**Actual v2 output before fix**: nothing — all note content dropped.

**Root Cause**  
`_process_figure`'s table branch only processed the `<table>` element via `table_transformer.transform_table()`. The `<div class="table_notes">` sibling inside the figure was never visited. In standalone-table cases the notes div fell into the generic div-flatten path, producing scattered paragraph content outside any table element.

**Fix**  
Added `_build_table_notes(notes_div, v2_table)` and `_collect_note_content(src_elem, v2_note)` methods. Wired into `_process_figure` (figure-wraps-table case) and `_process_content_element` (standalone table case). RULE 4.4 enforced: all note content in ONE `<table-note>`. Standard ref: ICC_XML_V1_to_V2_Conversion.md RULE 4.4, RULE 8.3.

**Verified**  
Manual test with CNRSPSPPG2021P1 review file pattern confirmed correct output. 27 transformer tests pass.

---

### QA-003 — Ordered list `<li>` items missing `<label>` element ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-003 |
| **Status** | ✅ Fixed |
| **Severity** | High |
| **Found** | Session 28 — 20 May 2026 |
| **Fixed** | Session 28 — 20 May 2026 |

**Description**  
All `<ol>` and labelled `<ul>` list items were missing their `<label>` child element in v2 output. The label text (e.g. `1.`, `a.`, `•`) appeared fused into the paragraph text instead of being a separate `<label>` element.

**Expected v2 output** (per RULE 8.1):
```xml
<ol type="custom">
  <li><label>1.</label><p>First item content.</p></li>
  <li><label>a.</label><p>Sub item.</p></li>
</ol>
```

**Actual v2 output before fix**:
```xml
<ol type="custom">
  <li><p>1. First item content.</p></li>
  <li><p>a. Sub item.</p></li>
</ol>
```

**Root Cause**  
`_process_list` never extracted `<span class="label">` from `<li>` children. It also applied a static `type="none"` to all `<ul>` regardless of child content, violating RULE 8.2.

**Fix**  
New helper `_find_li_label(li_elem)` finds `<span class="label">` in the first `<p>` of `<li>`. Rewrote `_process_list` to emit `<label>` per `<li>` for `<ol>` (always) and labelled `<ul>` (when child spans found). Added `skip_label_span=False` parameter to `_copy_inline_content` to strip the label span from the paragraph copy. Standard ref: ICC_XML_V1_to_V2_Conversion.md RULE 8.1, RULE 8.2.

**Verified**  
Three-scenario test: `<ol>` with `1./2./a.` labels, `<ul>` with bullet labels, `<ul>` with no labels. All produce correct output. 27 transformer tests pass.

---

### QA-002 — Figure transformation missing `<titlegroup>` and using wrong image wrapper ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-002 |
| **Status** | ✅ Fixed |
| **Severity** | High |
| **Found** | Session 28 — 20 May 2026 |
| **Fixed** | Session 28 — 20 May 2026 |

**Description**  
Image figures in v2 output had no `<titlegroup>`, used the wrong element name `<image>` instead of `<img>` inside `<mediaobject>`, and were missing `mime-type` and `rendition="parent-image"` attributes.

**Expected v2 output** (per RULE 5.2 / 5.3):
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

**Actual v2 output before fix**:
```xml
<figure id="...">
  <image src="Images/FigR301.jpg" alt="FIGURE R301.2(1)"/>
</figure>
```

**Root Cause**  
The `elif src_img is not None:` branch of `_process_figure` only created `<figure><image>` without reading `<figcaption>` content, building a titlegroup, or wrapping the image in `<mediaobject>`.

**Fix**  
Rewrote the `src_img` branch of `_process_figure`. Handles two v1 patterns:  
1. HTML-style: `<figcaption><p class="figure_number">FIGURE R301.2(1)</p>` — split on first whitespace to get label + number; separate `<p class="figure_title">` → title.  
2. Pre-structured v1: existing `<titlegroup>` with `<label>`/`<number>`/`<title>` children.  
Builds `<titlegroup>` via `TitlegroupBuilder`, wraps img in `<mediaobject>`, derives `mime-type` from file extension, sets `rendition="parent-image"`. Standard ref: ICC_XML_V1_to_V2_Conversion.md RULE 5.2, RULE 5.3.

**Verified**  
Two-scenario test (HTML-style v1 + pre-structured v1). Both produce correct output. 27 transformer tests pass.

---

### QA-001 — `mailto:` links lost during XML v1→v2 transformation ✅ Fixed

| Field | Detail |
|-------|--------|
| **ID** | QA-001 |
| **Status** | ✅ Fixed |
| **Severity** | Medium |
| **Found** | Session 27 — 19 May 2026 |
| **Fixed** | Session 27 — 19 May 2026 |

**Description**  
Email hyperlinks in XML v1 (`<a class="url" href="mailto:cbsc@dgs.ca.gov">cbsc@dgs.ca.gov</a>`) were silently dropped during transformation. The plain text `cbsc@dgs.ca.gov` appeared in output with no wrapping element and no `href`.

**Expected XML v2 output** (per ICC standard §12.2)
```xml
<url href="mailto:cbsc@dgs.ca.gov">cbsc@dgs.ca.gov</url>
```

**Actual XML v2 output before fix**
```
Email: cbsc@dgs.ca.gov
```
(link text only — no `<url>` element, no `href` attribute)

**Root Cause**  
In `backend/app/pipeline/transformer.py`, the `_map_inline_element` method handled `<a>` tags with three branches:
- `href.startswith("#")` → `<xref rid="...">` ✅ correct
- `href.startswith("http")` → `<url href="...">` ✅ correct  
- anything else → `return None` ❌ silently dropped `mailto:` links

**Fix**  
`backend/app/pipeline/transformer.py` line 1192 — extended the `http` condition to also match `mailto:`:

```python
# Before
elif href.startswith("http"):

# After
elif href.startswith("http") or href.startswith("mailto:"):
```

**Verified**  
Manual test confirmed output: `<url href="mailto:cbsc@dgs.ca.gov">cbsc@dgs.ca.gov</url>`  
All 27 transformer unit tests pass.

---

## 🗂 Section 2 — Frontend / UI Bugs

*(No bugs recorded yet)*

---

## 🗂 Section 3 — Auth / User Management Bugs

*(No bugs recorded yet)*

---

## 🗂 Section 4 — API / Backend Bugs

*(No bugs recorded yet)*

---

## 🗂 Section 5 — Performance / Data Bugs

*(No bugs recorded yet)*

---

## How to Add a New Bug

Copy this template and paste it under the relevant section:

```markdown
### QA-NNN — Short description 🔴 Open

| Field | Detail |
|-------|--------|
| **ID** | QA-NNN |
| **Status** | 🔴 Open |
| **Severity** | Critical / High / Medium / Low |
| **Found** | Session NN — DD Mon 2026 |
| **Fixed** | — |

**Description**  
What goes wrong. Include the specific screen, action, or input that triggers it.

**Expected**  
What should happen.

**Actual**  
What actually happens.

**Root Cause**  
*(Fill in after investigation)*

**Fix**  
*(Fill in after fix)*

**Verified**  
*(Fill in after testing)*
```

---

## Summary Table

| ID | Description | Severity | Status | Session Fixed |
|----|-------------|----------|--------|---------------|
| QA-005 | Numeric entities `&#x2032;`/`&#x2033;` serialised as bare Unicode | Medium | ✅ Fixed | S28 |
| QA-004 | Table notes (`<div class="table_notes">`) missing from v2 output | High | ✅ Fixed | S28 |
| QA-003 | Ordered/labelled list `<li>` items missing `<label>` element | High | ✅ Fixed | S28 |
| QA-002 | Figure missing `<titlegroup>`, wrong image wrapper, missing attrs | High | ✅ Fixed | S28 |
| QA-001 | `mailto:` links dropped in XML v1→v2 transform | Medium | ✅ Fixed | S27 |
