# ICC XML 1.0 → 2.0 Conversion Playbook

> **For:** AI Agents and Automated Conversion Pipelines
> **Source Standard:** BC01.03 (April 2026) — ICC XML 2.0 Coding Conversion Requirements
> **Schema:** icc-schema.xsd v1.29.04 | **Schematron:** BC01.00.07
>
> This is your operational playbook. Process the source XML 1.0 file top-to-bottom. For each element you encounter, find the matching RULE below and apply it. Every rule includes the exact source pattern, the exact target output, and decision logic for edge cases.

---

## PHASE 0: PRE-CONVERSION SETUP

Before touching any content, extract these values from the source file. You will use them throughout the conversion.

### 0.1 Extract Source Identity

```
READ: <iccxml> root attributes and <head><title> content.

EXTRACT:
  PUB_ABBREV    = Publication abbreviation (IBC, IMC, IRC, IPC, etc.)
  PUB_YEAR      = Publication year (2018, 2021, 2024)
  PUB_VERSION   = Derive from source P-number:
                   P1 → V1.0, P2 → V2.0, P3 → V3.0, etc.
  PUB_ID        = "{PUB_ABBREV}{PUB_YEAR}{PUB_VERSION}"
                   Example: IBC2024V2.0
  PARENT_DOC    = "{PUB_ABBREV}{PUB_YEAR}V1.0"
                   Always V1.0 regardless of current version.
  PUB_TITLE     = From <title> in <head>. Verbatim. Never change.
  PUB_EDITION   = From source. Verbatim.
```

### 0.2 Determine Schematron Ruleset

```
LOOKUP from the DCP Assets Excel or derive from publication type:

  I-Code (IBC, IMC, IRC, IPC, IFGC, IWUIC, IPSDC, ISPSC, IFC, IgCC, IEBC, IECC, IPMC, IZC)
    AND all Spanish I-Codes
    → "I-Code"

  State codes / Non-US country codes → "Custom State"
  City codes                         → "Custom Local"
  Commentary publications            → "Commentary"
  Standards                          → "Standards"
  Resource documents                 → "Resource"
```

### 0.3 Initialize Counters

```
SET level_counter = 0           # Current nesting depth for level numbering
SET relocated_to_counter = 0    # For broken relocated-to fallback IDs
SET figure_position_counter = {}  # Per-level counter for unnumbered figures
```

### 0.4 Verify Schema Versions

```
CHECK Content Hub (content-hub.iccsafe.org) for current:
  - schema-version (e.g. "1.29.04")
  - schematron-version with BC prefix (e.g. "BC01.00.07")

IF versions cannot be verified → FLAG for human confirmation before delivery.
```

---

## PHASE 1: DOCUMENT SHELL

Create the XML 2.0 document shell before processing any content.

### RULE 1.1 — Root Element

**Source Pattern:**
```xml
<?xml version="1.0" encoding="us-ascii"?>
<!DOCTYPE iccxml SYSTEM "iccxml.dtd">
<iccxml xmlns="http://www.w3.org/1999/xhtml"
  xmlns:epub="http://www.idpf.org/2007/ops"
  xmlns:m="http://www.w3.org/1998/Math/MathML">
```

**Action:**
```
1. REMOVE the <?xml?> declaration
2. REMOVE the <!DOCTYPE> declaration
3. REPLACE <iccxml> with <publication>
4. REPLACE xmlns with ICC namespace
5. REMOVE xmlns:epub entirely
6. KEEP xmlns:m only if source contains MathML
7. ADD schema-version, schematron-version, xsi:schemaLocation
```

**Target Output:**
```xml
<publication
  xmlns="https://schema.iccsafe.org/book/schema/1.0"
  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
  xmlns:m="http://www.w3.org/1998/Math/MathML"
  id="{PUB_ID}"
  schema-version="{CURRENT_SCHEMA_VERSION}"
  schematron-version="BC{CURRENT_BC_VERSION}"
  xsi:schemaLocation="https://schema.iccsafe.org/book/schema/1.0
    ../../SchemaDevelopment/Schema2.0/schema/icc-schema.xsd">
```

### RULE 1.2 — Volume Element

**Action:**
```
CREATE <volume> as first child of <publication>.
  id="{PUB_ID}_Vo1"
  (Vo2, Vo3 etc. for multi-volume publications)
```

### RULE 1.3 — Metadata Block

**Action:**
```
CREATE <metadata> as first child of <volume>.
INSERT meta tags in THIS ORDER (schematron-ruleset MUST be first):

  <meta name="schematron-ruleset">{RULESET}</meta>
  <meta name="title">{PUB_TITLE}</meta>         ← from source XML 1.0 ONLY
  <meta name="edition">{PUB_EDITION}</meta>      ← from source XML 1.0 ONLY
  <meta name="parent-document">{PARENT_DOC}</meta>
  <meta name="publication-id">{PUB_ID}</meta>
  <meta name="publication-abbrev">{PUB_ABBREV}</meta>
  <meta name="year">{PUB_YEAR}</meta>
  <meta name="version">Version {VERSION_NUMBER}</meta>
  <meta name="output-type">DCP/Evolve</meta>
  <meta name="origin">[VENDOR NAME]</meta>
  <meta name="date-origin">{TODAY_YYYY-MM-DD}</meta>
```

**NEVER source title, edition, or year from:**
- Back conversion Excel files
- Jira tickets
- Any external source

### RULE 1.4 — Volume Titlegroup

**Action:**
```
CREATE <titlegroup> immediately after </metadata>.
  <titlegroup>
    <title>{PUB_TITLE}</title>   ← from source XML 1.0 ONLY
  </titlegroup>
```

---

## PHASE 2: FRONTMATTER

Process the source `<head>` and any content before the main body chapters.

### RULE 2.1 — TOC (Table of Contents)

**Source Pattern:**
```xml
<nav class="table_of_contents" ...>
  <ol>
    <li><a href="#...">...</a></li>
  </ol>
</nav>
```

**Action:**
```
DISCARD ENTIRELY. Do not convert. TOC is auto-generated in XML 2.0.
```

### RULE 2.2 — Copyright Page: ISBN

**Source Pattern:** ISBN text within copyright section.

**Action:**
```
CREATE <copyright-page> inside <frontmatter>.
CREATE one <isbn> per ISBN found.

  <isbn role="{ROLE}">{ISBN_TEXT}</isbn>

  ROLE is restricted to: "loose-leaf" | "pdf-download" | "soft-cover"
  Multiple ISBNs per publication are allowed.
```

### RULE 2.3 — Copyright Page: Legal Notice

**Source Pattern:**
```xml
<p class="rights_statement_ICC">ALL RIGHTS RESERVED...</p>
```

**Action:**
```
WRAP in <legalnotice>:
  <legalnotice>
    <p role="rights-icc">ALL RIGHTS RESERVED...</p>
  </legalnotice>
```

### RULE 2.4 — Frontmatter Sections

**Source Pattern:**
```xml
<section class="preface" ...>
  <h1 class="preface">SECTION TITLE</h1>
  <p>Content...</p>
</section>
```

**Decision Tree:**
```
STEP 1: Does the section have a label, number, or title?
  NO → Does it have nested <section> children?
    NO  → UNWRAP. Merge content into preceding section/body.
    YES → Keep as container, process children.
  YES → Continue to STEP 2.

STEP 2: Determine disp-level.
  IF title text is ALL CAPS → disp-level="1"
  IF title text is Title Case → disp-level="2"
  DO NOT change the case of the title text.

STEP 3: Build output.
  <section disp-level="{LEVEL}" id="{PUB_ID}_Vo{N}_Fm_{SECTION_ID}">
    <titlegroup>
      <title>{TITLE_TEXT}</title>        ← preserve source casing exactly
    </titlegroup>
    <body>                               ← REQUIRED after titlegroup
      {CONTENT}
    </body>
  </section>
```

---

## PHASE 3: MAIN BODY STRUCTURE

This is the core of the conversion. Process every `<section>` in the source body.

### RULE 3.1 — Level Assignment (Well-Structured Documents)

**Source Pattern:**
```xml
<section class="chapter" epub:type="chapter" id="IBC2024P1_Ch08">
  <section class="level1" id="IBC2024P1_Ch08_Sec808">
    <section class="level2" id="IBC2024P1_Ch08_Sec808.1">
      <section class="level3" id="IBC2024P1_Ch08_Sec808.1.1">
```

**Action:**
```
Levels increment SEQUENTIALLY as they nest in source.
They are NOT bound to Gen 1 class names.

  section.chapter → level-1
  section.level1  → level-2
  section.level2  → level-3
  section.level3  → level-4
  section.level4  → level-5
```

**Target Output:**
```xml
<level-1 role="chapter" id="{PUB_ID}_Vo1_Ch08">
  <level-2 role="legis-section" id="{PUB_ID}_Vo1_Ch08_Sec808">
    <level-3 id="{PUB_ID}_Vo1_Ch08_Sec808.1">
      <level-4 id="{PUB_ID}_Vo1_Ch08_Sec808.1.1">
```

### RULE 3.2 — Level Assignment (Improperly Nested Documents)

**Source Pattern:**
```xml
<h1>Section A</h1>     ← depth 1
<h2>Subsection</h2>    ← depth 2
<h1>Section B</h1>     ← depth 1 AGAIN (improper restart)
<h2>Subsection</h2>    ← depth 2 AGAIN
```

**Action:**
```
NEVER restart level numbering. Continue incrementing:

  h1 (first)  → level-1
  h2          → level-2
  h1 (second) → level-3    ← NOT level-1 again
  h2          → level-4    ← NOT level-2 again
```

### RULE 3.3 — Role Assignment

**Decision Tree:**
```
FOR EACH level element:

  IF content represents a chapter:
    role="chapter"
    
  IF content is the FIRST section level (regardless of level number):
    role="legis-section"
    NOTE: This could be level-2, level-3, or even level-5 depending on nesting.
    DO NOT put role on any descendant levels after this.
    
  IF content represents a "Part":
    role="part"
    
  IF content represents an appendix:
    DO NOT use a level with role="appendix".
    USE the <appendix> element instead.
    
  ALL OTHER subsection levels:
    NO role attribute.
```

### RULE 3.4 — Part Structure: Chapter 1 I-Codes

**Source Pattern:**
```
Chapter 1
  Part I — Administration
    Section 101
  Part II — Definitions
    Section 201
```

**Action:**
```
DROP Part I / Part II as structural levels.
Chapter-Part-Section → level-1 → level-2 → level-3

  level-1 (chapter)
    level-2 (section, role="legis-section")
      level-3 (subsection)
```

### RULE 3.5 — Part Structure: Part as Sibling of Chapter

**Source Pattern:** Part I, Part II at same level as Chapter 1, Chapter 2.

**Action:**
```
Part gets the SAME level number as its sibling chapters.

  <level-1 role="part" id="{PUB_ID}_Pt01" tocautoadd="yes">
    <titlegroup>
      <label>Part</label>
      <number>I</number>
      <title>Administrative</title>
    </titlegroup>
  </level-1>
  <level-1 role="chapter" id="{PUB_ID}_Pt01_Ch01" tocautoadd="yes" indexnum="Ch 1">
```

### RULE 3.6 — Levels With No Title

**Source Pattern:**
```xml
<level-2 role="legis-section" id="...">
  <titlegroup/>      ← empty
  <body>...</body>
</level-2>
```

**Action:**
```
UNWRAP the level. Merge its content into the parent level's body.
All subsequent levels adjust their numbering accordingly.
```

### RULE 3.7 — Titlegroup Construction

**Source Pattern:**
```xml
<header>
  <h1 class="chapter" epub:type="title">
    <span class="label" epub:type="label">CHAPTER</span>
    <span class="chapter_number" epub:type="ordinal">8</span>
    <span class="chapter_title" epub:type="title">Interior Finishes</span>
  </h1>
</header>
```

**Action:**
```
EXTRACT components from source heading spans:

  span.label / epub:type="label"    → <label>
  span.section_number / chapter_number / epub:type="ordinal" → <number>
  span.chapter_title / level2_title / epub:type="title"      → <title>
  span.label containing [XX] committee code                  → <committee-desig>

BUILD <titlegroup>:
  <titlegroup>
    <label>{LABEL_TEXT}</label>
    <number>{NUMBER_TEXT}</number>
    <committee-desig>{[XX]}</committee-desig>      ← if present
    <correlated>{CORRELATED_TEXT}</correlated>      ← if dual-numbered (see 3.8)
    <title>{TITLE_TEXT}</title>
  </titlegroup>

RULES:
  - NEVER change casing of <title>, <label>, or <number> content
  - NEVER use <br> tags inside <title>. Strip them.
  - <body> element is REQUIRED after </titlegroup>
```

### RULE 3.8 — Correlated Content

**Source Pattern:**
```xml
<span class="label">TABLE 412.3.6 [F] TABLE 412.3.6</span>
```

**Action:**
```
IF <number> contains two numbers (dual-numbered content):
  1. Keep the FIRST number in <number>
  2. Move everything after the first number into <correlated>

OUTPUT:
  <titlegroup>
    <label>TABLE</label>
    <number>412.3.6</number>
    <correlated>[F] TABLE 412.3.6</correlated>
  </titlegroup>
```

### RULE 3.9 — User Notes (Objectives)

**Source Pattern:** "User Notes" at beginning of chapter/appendix.

**Action:**
```
CREATE <objectives> after </titlegroup> and before <body>:

  <objectives>
    <titlegroup>
      <title>User notes:</title>
    </titlegroup>
    <body>
      <note>                                    ← one per subsection
        <titlegroup>
          <title>About this chapter:</title>
        </titlegroup>
        <p><emphasis>
          <xref rid="{CHAPTER_ID}">Chapter N</xref>
          provides requirements...
        </emphasis></p>
      </note>
      <note>
        <titlegroup>
          <title>Code development reminder:</title>
        </titlegroup>
        <p><emphasis>Code change proposals...</emphasis></p>
      </note>
    </body>
  </objectives>

RULES:
  - Each subsection (About this Chapter, Code Development Reminder, QR Code Use)
    gets its OWN <note> with its OWN <titlegroup>
  - Chapter references in text must use <xref rid="...">
```

### RULE 3.10 — Body Element Requirement

**Action:**
```
AFTER EVERY <titlegroup>, insert <body> to wrap the content that follows.
This applies to: levels, sections, appendices, and any structural element
that has a titlegroup.

  <level-3 id="...">
    <titlegroup>...</titlegroup>
    <body>                          ← REQUIRED
      <p>Content...</p>
    </body>
  </level-3>
```

---

## PHASE 4: TABLES

### RULE 4.1 — Table Type Decision

**Decision Tree:**
```
IF table has a number → <table role="code">
IF table has no number → <informal-table>
  <informal-table> MAY have role="code"
```

### RULE 4.2 — HTML to CALS Conversion

**Source Pattern:**
```xml
<table class="code" frame="box" rules="all">
  <thead>
    <tr>
      <th class="center">Header</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td class="left">Data</td>
    </tr>
  </tbody>
</table>
```

**Action:**
```
1. Count columns → set cols="N" on <tgroup>
2. Generate <colspec colname="col1"/> ... <colspec colname="colN"/>
3. Convert elements:
     <thead> → <thead> (keep)
     <tbody> → <tbody> (keep)
     <tr>    → <row>
     <th>    → <entry>
     <td>    → <entry>
4. Wrap table content in <tgroup cols="N">

ENTRY ATTRIBUTES:
  - Determine align:
      IF source entry has explicit align="" attr → use it (PRIORITY)
      ELSE IF source entry has class="center|left|right" → convert to align
      ELSE → default align="left"
  - ALL entries: valign="middle"
  - IF source entry has style="" (shading) → persist to output
```

**Target Output:**
```xml
<table role="code" frame="all" id="{PUB_ID}_Vo1_{LOCATION}_Tbl{NUMBER}">
  <titlegroup>
    <label>{LABEL}</label>          ← follow source casing
    <number>{NUMBER}</number>
    <title>{TITLE}</title>          ← follow source casing
  </titlegroup>
  <tgroup cols="3">
    <colspec colname="col1"/>
    <colspec colname="col2"/>
    <colspec colname="col3"/>
    <thead>
      <row>
        <entry align="center" valign="middle">Header</entry>
      </row>
    </thead>
    <tbody>
      <row>
        <entry align="left" valign="middle">Data</entry>
      </row>
    </tbody>
  </tgroup>
</table>
```

### RULE 4.3 — Table Marked as Figure in XML 1.0

**Source Pattern:**
```xml
<figure class="figure" id="IBCComm2021V2.0_Ch18_Sec1803.5.3_CommFig1803.5.3">
  <figcaption>
    <p class="table_number">TABLE 1808.8.2</p>
    <p class="table_title">MINIMUM CONCRETE COVER</p>
  </figcaption>
  <table class="code" frame="box" rules="all">...</table>
</figure>
```

**Detection:**
```
IF <figure> contains:
  - <figcaption> with class="table_number" OR class="table_title"
  - AND a <table> child element
THEN this is actually a table, not a figure.
```

**Action:**
```
1. REPLACE outer <figure> with <table>
2. CHANGE id prefix: CommFig → Com_Tbl, Fig → Tbl
3. MOVE figcaption content into <titlegroup>
4. ADD role="code" to <table>
```

**Target Output:**
```xml
<table rules="all" frame="box" role="code"
  id="IBC2021V2.0Comm_Ch18_Sec1803.5.3_Com_Tbl1803.5.3">
  <titlegroup>
    <label>TABLE</label>
    <number>1808.8.2</number>
    <title>MINIMUM CONCRETE COVER</title>
  </titlegroup>
  <tgroup cols="...">...</tgroup>
</table>
```

### RULE 4.4 — Table Notes

**Action:**
```
Wrap table notes in <table-notes><table-note>.
There should be ONLY ONE <table-note> under <table-notes>.
Do NOT create a separate <table-note> for a list within the notes.
```

---

## PHASE 5: FIGURES AND IMAGES

### RULE 5.1 — Figure Type Decision

**Decision Tree:**
```
IF figure has a number → <figure>
IF figure has figure-notes but no number:
  → Create <figure> with:
    <label>FIGURE</label>
    <number>{ANCESTOR_LEVEL_NUMBER}</number>
  → If multiple such figures in same level:
    Append position: <number>123.4.5(3)</number>
IF figure has no number AND no special content → <informal-figure>
```

### RULE 5.2 — Figure Conversion

**Source Pattern:**
```xml
<figure class="figure" id="IRCComm2024P1_Pt03_Ch03_SecR301.2_FigR301.2_1">
  <figcaption>
    <p class="figure_number">FIGURE R301.2(1)</p>
    <p class="figure_title">WEATHERING PROBABILITY MAP</p>
  </figcaption>
  <img src="Images/FigR301.2_1.jpg" alt="FIGURE R301.2(1)"/>
</figure>
```

**Action:**
```
1. REPLACE <figcaption> with <titlegroup>
2. EXTRACT label, number, title from figcaption children
3. WRAP <img> in <mediaobject>
4. ADD mime-type, rendition="parent-image" to <img>
5. UPDATE src to Images/ folder with correct filename
```

**Target Output:**
```xml
<figure id="IRC2024V1.1_Pt03_Ch03_SecR301.2_Com_FigR301.2_1">
  <titlegroup>
    <label>FIGURE</label>                       ← follow source casing
    <number>R301.2(1)</number>
    <title>WEATHERING PROBABILITY MAP FOR CONCRETE<sup> a, b</sup></title>
  </titlegroup>
  <mediaobject>
    <img mime-type="image/svg+xml"
      src="Images/IRC2024V1.1_Pt03_Ch03_SecR301_2_figR301_2_1.svg"
      rendition="parent-image"
      alt="FIGURE R301.2(1)"/>
  </mediaobject>
</figure>
```

### RULE 5.3 — Image File Rules

```
1. ALL images must be in a folder called Images/
2. ONLY images referenced in the XML appear in that folder
3. Image filename must match figure id + extension (.jpg, .svg, .png)
4. DO NOT adjust image files in Photoshop or Illustrator. Use as-is.
5. IF image is missing from source → ESCALATE TO ICC. Do not create substitutes.

MIME-TYPE MAPPING:
  .jpg / .jpeg → mime-type="image/jpg"
  .png         → mime-type="image/png"
  .svg         → mime-type="image/svg+xml"

ALL <img> elements get:
  rendition="parent-image"
  alt="{DESCRIPTIVE_TEXT}"
```

---

## PHASE 6: EQUATIONS

### RULE 6.1 — Equation Type Decision

```
IF equation has number and/or label → <equation> (formal)
IF equation has no number AND no label → <informal-equation>
IF equation is within running text or table cell → <inline-equation>
```

### RULE 6.2 — MathML Policy (ABSOLUTE)

```
NEVER create MathML. The rule is:

IF source has image file AND MathML → USE image file. DISCARD MathML.
IF source has image file only       → USE image file.
IF source has MathML only           → ESCALATE TO ICC. Do not convert.
IF source has neither               → ESCALATE TO ICC.
```

### RULE 6.3 — Formal Equation

**Target Output:**
```xml
<equation id="{PUB_ID}_Vo1_{LOCATION}_Eq{NUMBER}">
  <label>Equation</label>                  ← follow source casing exactly
  <number>14-1</number>
  <mediaobject-group>
    <mediaobject>
      <img alt="Eq 14-1" src="Images/{FILENAME}.jpg" rendition="parent-image"/>
    </mediaobject>
  </mediaobject-group>
  <where-list>
    <var-def><p>where:</p></var-def>       ← REQUIRED before var-entries
    <var-entries>
      <var-entry>
        <varname><emphasis>R</emphasis> = </varname>
        <vardesc><p>Rainfall intensity in inches per hour</p></vardesc>
      </var-entry>
    </var-entries>
  </where-list>
</equation>
```

### RULE 6.4 — Equation With No Number/Label

```
STEP 1: Use closest numbered level ancestor's <number> to create one.
STEP 2: If not available → convert to <informal-equation> and DROP the id.
```

### RULE 6.5 — Stacked Equations

```
Multiple formal equations under the same parent <equation>.
They share the same <label> and <number> values.
Use source equation image files. Do not convert to MathML.
```

### RULE 6.6 — Inline Equation

```
<inline-equation> has:
  - NO <titlegroup>
  - NO <where-list>
  - NO id

<entry align="left" valign="middle">
  <inline-equation>
    <mediaobject>
      <img src="Images/inline_eq.jpg" rendition="parent-image"/>
    </mediaobject>
  </inline-equation>
</entry>
```

### RULE 6.7 — Fractions in Running Text

```
New conversions:    <no-break>1 1/2</no-break>
In-flight titles:   1&#160;1/2 (non-breaking space character)

NEVER use <sup>/<sub> to represent fractions. Unwrap them.
Fractions within equations: use source image files, not markup.
```

---

## PHASE 7: INLINE ELEMENT CONVERSION

Apply these element-by-element as you encounter them in any content.

### RULE 7.1 — Direct Element Mappings

```
SOURCE                                    → TARGET
─────────────────────────────────────────────────────────────────
<span class="italic">                     → <emphasis>
<span class="bold">                       → <emphasis type="bold">
<span class="formal_usage">              → <phrase role="keyterm">
<span class="label">[BG]</span> (committee)→ <committee-desig>[BG]</committee-desig>
<a href="#internal_id">                   → <xref rid="{V_NOTATION_ID}">
<a href="http://external_url">           → <url href="http://external_url">
<span class="iccpub">                    → <ICC-publication-ref publication-id="{PUB_ID}">
<span class="non_iccpub">               → <publication-ref>   (no attributes)
<sup>                                     → <sup>   (retained)
<sub>                                     → <sub>   (retained)
```

### RULE 7.2 — Aside/Footnote

**Source Pattern:**
```xml
<aside class="footnote" epub:type="footnote" id="...">
  <p><span class="footnote_number">*</span> Some text.</p>
</aside>
```

**Action:**
```
1. STRIP class, epub:type, id attributes
2. DROP the <p> wrapper (aside acts as para-element)
3. DROP the <span class="footnote_number"> wrapper
4. KEEP the footnote symbol as plain text

OUTPUT:
  <aside>*Some text.</aside>
```

### RULE 7.3 — ICC Publication Reference

**Source Pattern:**
```xml
<span class="iccpub pubname">
  <a class="book_reference iccpub" href="#IFC2024P1">International Fire Code</a>
</span>
```

**Action:**
```
1. EXTRACT publication abbreviation from href (IFC2024P1 → IFC2024V1.0)
2. CREATE <ICC-publication-ref>

OUTPUT:
  <ICC-publication-ref publication-id="IFC2024V1.0">
    International Fire Code
  </ICC-publication-ref>

FOR LINKING TO A SPECIFIC SECTION:
  <ICC-publication-ref publication-id="IRC2024V1.0"
    internal-id="IRC2024V1.0_Ch08_Sec808">
    IRC Section 808
  </ICC-publication-ref>
```

### RULE 7.4 — Non-ICC Publication Reference

**Source Pattern:**
```xml
<span class="non_iccpub">UL Fire Resistance Directory</span>
```

**Action:**
```
  <publication-ref>UL Fire Resistance Directory</publication-ref>
  (No attributes)
```

### RULE 7.5 — URL and Email Links

```
ICCsafe.org domain links → <url href="http://shop.iccsafe.org">shop.iccsafe.org</url>
ICC email addresses      → <url href="mailto:adoptions@iccsafe.org">adoptions@iccsafe.org</url>

ALL ICCsafe.org links must be live.
```

### RULE 7.6 — Cross-Reference (xref)

```
<xref rid="{ID}"> requires:
  - rid attribute (REQUIRED)
  - rid value MUST correspond to an existing id in the same XML file
  - rid values MUST use V-notation (never P-notation)
  - rid values will NOT be refreshed by Content Hub (unlike id values)
```

---

## PHASE 8: LISTS

### RULE 8.1 — Ordered Lists

**Action:**
```
ALL <ol> elements: type="custom"
EVERY <li> must start with <label> containing the explicit position value.
ALL <li>s should fall under ONE <ol>.

OUTPUT:
  <ol type="custom">
    <li><label>1.</label><p>First item.</p></li>
    <li><label>2.</label><p>Second item.</p></li>
    <li><label>a.</label><p>Sub item.</p></li>
  </ol>
```

### RULE 8.2 — Unordered Lists

**Decision Tree (based on CHILD content, not parent class):**
```
IF child <li> has <span class="label">•</span>:
  → <ul type="custom"> with <label>•</label> in each <li>
  
IF child <li> has <span class="label">[X]</span>:
  → <ul type="custom"> with <label>[X]</label> in each <li>
  
IF child <li> has NO <span> or span has no class="label":
  → <ul type="none">
  
DEFAULT (no other condition matches):
  → <ul type="disc">

NOTE: Gen 1 class="no_mark" is NOT converted. Do not carry it to Gen 2.
```

### RULE 8.3 — Lists in Table Notes

```
Do NOT create a separate <table-note> for a list.
There should be ONLY ONE <table-note> under <table-notes>.
```

---

## PHASE 9: COMMENTARY

### RULE 9.1 — Commentary Type Decision

**Source Pattern:** All Gen 1 commentary uses `<div class="commentary">`.

**Decision Tree (based on POSITION in document):**
```
WHERE is the commentary?

  AT START OF CHAPTER, before any numbered sections:
    → <prefatory-commentary>
    → Has its own <titlegroup>
    → Placed BEFORE <body> in the level-1

  AFTER CODE CONTENT within a specific section:
    → <commentary>
    → Placed AFTER </body> inside the level it comments on

  AFTER ALL CHILD NUMBERED LEVELS (e.g. bibliography at chapter end):
    → <closing-commentary>
    → Placed as last child of the level-1

  WRAPPING A COMMENTARY-SPECIFIC FIGURE:
    → <figure-commentary>

  WRAPPING A COMMENTARY-SPECIFIC TABLE:
    → <table-commentary>
```

### RULE 9.2 — Standard Commentary

**Source Pattern:**
```xml
<section class="level2" id="IBCComm2024P1_Ch17_Sec1702.1">
  <h1 class="level2">...</h1>
  <p>Code content...</p>
  <div class="commentary" id="IBCComm2024P1_Ch17_Sec1702.1_Comment">
    <p>Commentary content...</p>
  </div>
</section>
```

**Target Output:**
```xml
<level-3 id="IBC2024V2.0_Vo1_Ch17_Sec1702.1">
  <titlegroup>
    <number>1702.1</number>
    <title>General.</title>
  </titlegroup>
  <body>
    <p>Code content...</p>
  </body>
  <commentary id="IBC2024V2.0_Vo1_Ch21_ComSec1702.1">
    <p>Commentary content...</p>
  </commentary>
</level-3>
```

### RULE 9.3 — Commentary with Definitions

```
Commentary for a <def-item>:
  - Placed AFTER </def>
  - BEFORE </def-item>

  <def-item id="...">
    <committee-desig>[BG]</committee-desig>
    <term>TERM.</term>
    <def><p>Definition text.</p></def>
    <commentary id="...">                    ← here
      <p>Commentary about this term.</p>
    </commentary>
  </def-item>

Commentary about a GROUP of definitions:
  - Can appear before, between, or after <def-item> elements
```

### RULE 9.4 — Prefatory Commentary

**Target Output:**
```xml
<level-1 id="{PUB_ID}_Vo1_Ch03" role="chapter">
  <titlegroup>...</titlegroup>
  <prefatory-commentary id="{PUB_ID}_Vo1_Ch03_ComGENERALCOMMENTS">
    <titlegroup>
      <title>General Comments</title>
    </titlegroup>
    <p><xref rid="{PUB_ID}_Vo1_Ch03">Chapter 3</xref> provides...</p>
  </prefatory-commentary>
  <body>
    ...
  </body>
</level-1>
```

### RULE 9.5 — Closing Commentary

```
Placed after all child numbered levels, as last child of the parent level.
Often contains bibliography:

  <closing-commentary id="{PUB_ID}_Vo1_Ch03_Com">
    <bibliography>
      <titlegroup><title>Bibliography</title></titlegroup>
      <p>FEMA 213, <emphasis>Answers to Questions...</emphasis></p>
    </bibliography>
  </closing-commentary>
```

---

## PHASE 10: CHANGE TRACKING

### RULE 10.1 — Insert Element

**Source Pattern:**
```xml
<ins data-changed="changed_level0" data-changed-in="IMC2021P2">
  [A] APPENDIX
</ins>
```

**Action:**
```
CONVERT <ins> to <insert>.
CONVERT data-changed-in value from P-notation to V-notation.

  <insert data-changed="changed_level0" data-changed-in="IMC2021V3.0">
    [A] APPENDIX
  </insert>

RULES:
  - Two attributes expected. If one or both missing in source, do NOT add them.
  - NEVER merge adjacent <insert> elements into one.
  - Each non-whitespace text node descendant of an element with data-changed
    must be INDIVIDUALLY wrapped with <insert>.
```

### RULE 10.2 — class="changed_ICC" Handling

**Source Pattern:**
```xml
<section data-changed="changed_level0" data-changed-in="IMC2021P2">
  <header>
    <h1><span class="bold"><ins>APPENDIX</ins></span></h1>
  </header>
</section>
```

**Action:**
```
Each non-whitespace text node descendant → wrap individually with <insert>.
Each <mediaobject> descendant of equation/figure → wrap with <block-insert>.
```

### RULE 10.3 — Delete Element

**Source Patterns (ALL FIVE convert identically):**
```
class="deletion_marker"
class="deletion_marker_paragraph"
class="deletion_marker_nonICC"
class="deletion_marker_nonICC_[state/city]"
class="deletion_marker_nonICC_para"
```

**Action:**
```
ALL → <p><delete role="deletion-marker" data-changed="{LEVEL}"
         data-changed-in="{PUB_ID}"/></p>

  Both data-changed and data-changed-in are REQUIRED.
```

### RULE 10.4 — Deleted Content in I-Codes

```
FOR I-CODE PUBLICATIONS ONLY:
  Content marked <del> or class="deleted_ICC" → REMOVE ENTIRELY.
  Do not convert to XML 2.0.

FOR ALL OTHER PUBLICATION TYPES:
  Convert normally.
```

### RULE 10.5 — Changed Level Values

```
changed_level0 → I-Code/Standard change → renders BLUE online
changed_level1 → Custom State change    → renders RED online
changed_level2 → Custom Local change    → renders FUCHSIA online

EXPECTED IN EACH PUBLICATION TYPE:
  I-Code         → only changed_level0
  Custom State   → changed_level0 and changed_level1 (level1 = default)
  Custom Local   → all three levels (level2 = default)
```

### RULE 10.6 — Block-Level Change Tracking

```
<block-insert> and <block-delete> are used ONLY with:
  - <equation> / <informal-equation>
  - <figure> / <informal-figure>

They wrap <mediaobject> or <mediaobject-group> to indicate the
content was added or deleted.

  <figure id="...">
    <titlegroup>...</titlegroup>
    <block-delete data-changed="changed_level0" data-changed-in="{PUB_ID}">
      <mediaobject-group>
        <mediaobject>
          <img src="Images/..." rendition="parent-image"/>
        </mediaobject>
      </mediaobject-group>
    </block-delete>
  </figure>
```

---

## PHASE 11: RELOCATED CONTENT

### RULE 11.1 — Relocated-To

**Source Pattern:**
```xml
<a class="relocated_to"
  href="#IBC2024P1_Ch08_Sec806.6.1_Relocated_From"
  id="IBC2024P1_Ch08_Sec806.6.1_Relocated_To"
  data-id="IBC2024P1_Ch08_Sec806.5">
  Section before 806.5 relocated to 806.6.1
</a>
```

**Action:**
```
CREATE <relocated-to> at the original location.
  id = REQUIRED
  rid = points to the new location

  <relocated-to
    rid="{PUB_ID}_Vo1_Ch08_Sec806.6.1"
    id="{PUB_ID}_Vo1_Ch08_Sec806.5_original">
    Section before 806.5 relocated to 806.6.1
  </relocated-to>
```

### RULE 11.2 — Relocated-From

**Source Pattern:**
```xml
<a class="new_location"
  href="#IBC2024P1_Ch08_Sec806.6.1_Relocated_To"
  id="IBC2024P1_Ch08_Sec806.6.1_Relocated_From">
  Section 806.6.1 relocated from before 806.5
</a>
```

**Action:**
```
CREATE <relocated-from> inside the level at the new location.
Place AFTER the level opening tag, BEFORE <titlegroup>.
  rid = REQUIRED (points to original location)
  id  = NO id attribute on relocated-from

  <level-4 id="{PUB_ID}_Vo1_Ch08_Sec806.6.1">
    <relocated-from rid="{PUB_ID}_Vo1_Ch08_Sec806.5_original">
      Section 806.6.1 relocated from 806.5
    </relocated-from>
    <titlegroup>...</titlegroup>
```

### RULE 11.3 — Broken/Missing IDs

```
IF relocated-to has no linking information:
  INCREMENT relocated_to_counter
  id = "{PUB_ID}_relocated-to-{relocated_to_counter}"
  rid = "{PUB_ID}"

IF relocated-from has no linking information:
  rid = "{PUB_ID}"
  (no id attribute)

In context of <def-item>, treat <def-item> as a numbered level.
Same rules apply for broken pairs within definition lists.

NEVER create content to force linking.
```

### RULE 11.4 — section-number-type="relocated"

```
Gen 1: section-number-type="relocated"
Action: IGNORE. This does NOT generate relocated-from or relocated-to markup.
```

---

## PHASE 12: DEFINITIONS

### RULE 12.1 — Definition List Conversion

**Source Pattern:**
```xml
<div class="term_group">
  <p class="main_term" id="IBC2024P1_Ch02_Sec202_DefTERM">
    <span class="label">[BG]</span>
    <span class="term">TERM.</span>
    <span class="definition content_inline">Definition text.</span>
  </p>
</div>
```

**Target Output:**
```xml
<def-list>
  <def-item id="{PUB_ID}_Vo1_Ch02_Sec202_DefTERM">
    <committee-desig>[BG]</committee-desig>
    <term>TERM.</term>
    <def>
      <p>Definition text.</p>
    </def>
  </def-item>
</def-list>
```

### RULE 12.2 — Empty Term Recovery

```
IF converted <term/> element has no content:
  1. EXTRACT term text from source ID value
     Example: DefROOF_RECOVER → "ROOF RECOVER"
  2. PLACE in <term> wrapped with <delete> if deletion

  <def-item id="OKIRC2018V1.0_Pt04_Ch11_SecN1101.6_DefROOF_RECOVER">
    <term>
      <delete role="deletion-marker" revision-by="ICC"
        data-changed-in="OKIRC2018V1.0" data-changed="changed_level0">
        ROOF RECOVER
      </delete>
    </term>
    <def><p/></def>
  </def-item>
```

---

## PHASE 13: BACKMATTER

### RULE 13.1 — Editorial Changes / Errata

**Source Pattern:**
```xml
<section class="editorial_changes" epub:type="editorial_changes"
  id="IWUIC2021P2_EDITORIAL">
```

**Action:**
```
CONVERT to <level-1 role="errata">.
Each content update entry in its own <p>.
Other level structure from Gen 1 should NOT be converted as structure.
Title casing follows source.

  <level-1 role="errata" id="{PUB_ID}_Vo1_ContentUpdates">
    <titlegroup>
      <title>EDITORIAL CHANGES – SECOND PRINTING</title>
    </titlegroup>
    <history>
      For the complete update history: 
      <url href="https://www.iccsafe.org/contentupdates/">
        https://www.iccsafe.org/contentupdates/
      </url>
    </history>
    <body>
      <p>Page XX, Section YY: now reads...</p>
    </body>
  </level-1>
```

### RULE 13.2 — History Element

```
Used in TWO contexts:
  1. ERRATA: wraps "complete update history" URL
  2. APPENDICES: wraps adoption text
     "The provisions contained in this appendix are not mandatory
      unless specifically referenced in the adopting ordinance."
```

### RULE 13.3 — Index

**Target Output:**
```xml
<index>
  <titlegroup><title>INDEX</title></titlegroup>   ← follow source casing
  <index-entry>
    <primaryie id="{PUB_ID}_Vo1_Idx_Prim{N}">     ← takes id
      <term>Primary Term</term>
      <nav-pointer-group>
        <nav-pointer rid="{SECTION_ID}">808</nav-pointer>
      </nav-pointer-group>
    </primaryie>
    <secondaryie>                                   ← NO id
      <term>Secondary Term</term>
      <nav-pointer-group>...</nav-pointer-group>
    </secondaryie>
    <tertiaryie>                                    ← NO id
      <term>Tertiary Term</term>
    </tertiaryie>
  </index-entry>
</index>

NAV-POINTER RULES:
  - rid comes from source XML 1.0
  - IF rid not present in source → omit rid attribute in result
  - Convert any P-notation rids to V-notation
```

---

## PHASE 14: EDGE CASES

### RULE 14.1 — Buried Title/Number in Emphasis

**Detection:**
```
Section has no <number>/<title> in titlegroup
AND <body> starts with <emphasis> containing a number and title.
```

**Action:**
```
1. EXTRACT <number> from content between initial <emphasis> and </xref>
   (number element may contain both label and number text to avoid breaking xref)
2. EXTRACT <title> from content between </xref> and </emphasis>
3. PLACE both into <titlegroup>
```

### RULE 14.2 — Sections Without Title Info

```
IF section has no <label>/<number>/<title>
AND does NOT have an initial <emphasis> with that info:
  UNWRAP the section.
  MERGE contents into the preceding body element.
```

### RULE 14.3 — Empty References

```
IF only one <ref> under <references> AND it is empty:
  DROP the entire <references> element.

IF there are populated <ref> elements alongside a deleted <ref>:
  USE <delete role="deletion-marker"> on individual text nodes of the deleted ref.
```

---

## PHASE 15: ID CONVERSION REFERENCE

Every ID in the output must use V-notation. Convert all P-notation IDs.

### 15.1 — Publication ID

```
IBC2024P1      → IBC2024V1.0
IMC2021P2      → IMC2021V2.0
IPC2018P5      → IPC2018V5.0
```

### 15.2 — Element ID Patterns

```
Chapter:     {PUB_ID}_Vo{N}_Ch{NN}
Section:     {PUB_ID}_Vo{N}_Ch{NN}_Sec{NNN.N}
Table:       {PUB_ID}_Vo{N}_Ch{NN}_Sec{NNN}_Tbl{NNN.N}
Figure:      {PUB_ID}_Vo{N}_Ch{NN}_Sec{NNN}_Fig{NNN.N}
Equation:    {PUB_ID}_Vo{N}_Ch{NN}_Sec{NNN}_Eq{N-N}
Commentary:  {PUB_ID}_Vo{N}_Ch{NN}_ComSec{NNN.N}
Definition:  {PUB_ID}_Vo{N}_Ch{NN}_Sec{NNN}_Def{TERM}
Part:        {PUB_ID}_Pt{NN}
Appendix:    {PUB_ID}_Vo{N}_Back_Appx{X}
Index:       {PUB_ID}_Vo{N}_Idx_Prim{N}
Errata:      {PUB_ID}_Vo{N}_ContentUpdates
```

### 15.3 — Critical ID Rule

```
id attribute values → WILL be refreshed on load to Content Hub
rid attribute values → will NOT be refreshed

Therefore: rid values MUST always use correct XML 2.0 V-notation IDs.
```

---

## PHASE 16: POST-CONVERSION VALIDATION CHECKLIST

Run every check below. Each is PASS/FAIL. Fix all FAILs before delivery.

### Structure
- [ ] Root element is `<publication>`, not `<iccxml>`
- [ ] No `xmlns:epub` namespace present
- [ ] No Gen 1 elements remain (`<h1>`, `<header>`, `<div class="...">`, `<figcaption>`)
- [ ] No `epub:type` attributes anywhere
- [ ] No P1/P2 in any id or rid attribute
- [ ] `<body>` exists after every `<titlegroup>`
- [ ] No empty `<titlegroup/>` elements
- [ ] Level numbering is sequential (never restarts)
- [ ] `role="legis-section"` appears exactly once per chapter subtree
- [ ] No role attribute on descendant levels below legis-section
- [ ] Appendices use `<appendix>` element, not level with role
- [ ] No `<nav class="table_of_contents">` (TOC auto-generated)

### Metadata
- [ ] `<meta name="schematron-ruleset">` is the FIRST meta tag
- [ ] Schematron-ruleset value is from the allowed list
- [ ] `parent-document` uses `[ABBREV][YEAR]V1.0` format
- [ ] `publication-abbrev` is present
- [ ] `title`, `edition`, `year` are verbatim from source XML 1.0
- [ ] Volume titlegroup `<title>` is from source XML 1.0 only

### Tables
- [ ] All `<table>` have `role="code"`
- [ ] Tables use CALS structure (`<tgroup>/<row>/<entry>`)
- [ ] All `<entry>` have `align` and `valign="middle"`
- [ ] Table label/title casing matches source exactly
- [ ] Gen 1 figures containing tables are converted to `<table>` with `_Tbl` id

### Figures & Images
- [ ] All images in Images/ folder
- [ ] No unreferenced images
- [ ] Image filenames match figure id + extension
- [ ] All `<img>` have `mime-type`, `src`, `rendition="parent-image"`, `alt`
- [ ] Figure label/title casing matches source

### Equations
- [ ] No MathML was created
- [ ] All equations use image files in `<mediaobject>`
- [ ] Formal equations have at least `<label>` or `<number>` with content
- [ ] Informal equations have no id
- [ ] `<where-list>` includes `<var-def>` before `<var-entries>`
- [ ] Equation label casing matches source

### Change Tracking
- [ ] No adjacent `<insert>` elements were merged
- [ ] All 5 deletion_marker classes converted to `<delete role="deletion-marker">`
- [ ] `<delete>` has both `data-changed` and `data-changed-in`
- [ ] I-Code `<del>` / `deleted_ICC` content removed (not converted)
- [ ] `<block-insert>/<block-delete>` used only with equation/figure
- [ ] `data-changed-in` values use V-notation

### Cross-References
- [ ] All `<a>` converted to `<xref>` (internal) or `<url>` (external)
- [ ] `<xref>` rid values correspond to existing ids
- [ ] ICC publications use `<ICC-publication-ref>`
- [ ] Non-ICC publications use `<publication-ref>` (no attributes)
- [ ] ICCsafe.org URLs are live wrapped in `<url>`
- [ ] Emails use `<url href="mailto:...">`

### Lists
- [ ] All `<ol>` have `type="custom"` with `<label>` in each `<li>`
- [ ] `<ul>` type determined by child content
- [ ] Gen 1 `class="no_mark"` not carried to Gen 2

### Commentary
- [ ] Correct commentary element based on position
- [ ] Commentary for def-item placed after `</def>`, before `</def-item>`

### Relocated
- [ ] `<relocated-to>` has both `id` and `rid`
- [ ] `<relocated-from>` has `rid` only (no id)
- [ ] Broken pairs use monotonically increasing fallback IDs
- [ ] `section-number-type="relocated"` ignored

---

## ESCALATION MATRIX

| Situation | Action |
|-----------|--------|
| Equation has MathML only, no image | ESCALATE TO ICC |
| Equation has neither MathML nor image | ESCALATE TO ICC |
| Image file missing from source | ESCALATE TO ICC |
| Schema/schematron version unknown | Check Content Hub |
| Rule not covered in this playbook | FLAG FOR HUMAN REVIEW |
| Ambiguous content type | FLAG FOR HUMAN REVIEW |
| Content casing unclear | FOLLOW SOURCE. Never change. |

---

*End of Conversion Playbook. Version 1.0.0. Based on BC01.03 (April 2026).*
