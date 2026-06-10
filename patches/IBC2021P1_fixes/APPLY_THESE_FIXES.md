# IBC2021P1 — Transformer Fixes

> **Purpose:** Two transformer bugs found during IBC2021P1 review.  
> Apply all changes manually to your version of the code.  
> These are surgical changes to `backend/app/pipeline/transformer.py`.

---

## Fix 1 — PREFACE and ARRANGEMENT sections dropped

**File:** `backend/app/pipeline/transformer.py`  
**Root cause:** The transformer calls `_find_source_section_by_class(source_root, "frontmatter")` which returns only the FIRST matching section (FmCOPYRIGHT). IBC has 3 sibling `class="frontmatter"` sections at the volume level. FmPREFACE and FmARRANGEMENT are never found.

---

### Step 1 — Add two new helper methods after `_find_source_section_by_class`

Find the method (around line 688):
```python
    def _find_source_section_by_class(
        self, root: etree._Element, class_name: str
    ) -> Optional[etree._Element]:
        """Return the first <section> element that has *class_name* in its class list."""
        for elem in root.iter():
            if self._local_tag(elem.tag) == "section":
                if class_name in (elem.get("class") or "").split():
                    return elem
        return None
```

**After this method**, insert the following two new methods:

```python
    def _find_all_source_frontmatter(
        self, source_root: etree._Element
    ) -> List[etree._Element]:
        """Return all <section class="frontmatter"> direct children of the volume."""
        volume = self._find_source_section_by_class(source_root, "volume")
        container = volume if volume is not None else source_root
        return [
            c for c in container
            if self._local_tag(c.tag) == "section"
            and "frontmatter" in (c.get("class") or "").split()
        ]

    def _find_source_backmatter(
        self, source_root: etree._Element
    ) -> Optional[etree._Element]:
        """Return the <section class="backmatter"> direct child of the volume, if any."""
        volume = self._find_source_section_by_class(source_root, "volume")
        container = volume if volume is not None else source_root
        for child in container:
            if self._local_tag(child.tag) == "section":
                if "backmatter" in (child.get("class") or "").split():
                    return child
        return None
```

---

### Step 2 — Modify `_find_body_sections` to also exclude backmatter

Find:
```python
    def _find_body_sections(self, source_root: etree._Element) -> List[etree._Element]:
        """
        Return direct children of the volume <section> that are body content
        (i.e. not the frontmatter section).
        """
        volume = self._find_source_section_by_class(source_root, "volume")
        container = volume if volume is not None else source_root
        results = []
        for child in container:
            if self._local_tag(child.tag) != "section":
                continue
            classes = (child.get("class") or "").split()
            if "frontmatter" in classes:
                continue
            results.append(child)
        return results
```

Replace with:
```python
    def _find_body_sections(self, source_root: etree._Element) -> List[etree._Element]:
        """
        Return direct children of the volume <section> that are body content
        (i.e. not frontmatter or backmatter sections).
        """
        volume = self._find_source_section_by_class(source_root, "volume")
        container = volume if volume is not None else source_root
        results = []
        for child in container:
            if self._local_tag(child.tag) != "section":
                continue
            classes = (child.get("class") or "").split()
            if "frontmatter" in classes or "backmatter" in classes:
                continue
            results.append(child)
        return results
```

---

### Step 3 — Modify `transform_v2` to use the new helpers

Find (around line 615):
```python
        # Locate source content regions
        src_frontmatter = self._find_source_section_by_class(source_root, "frontmatter")
        src_body_sections = self._find_body_sections(source_root)

        # --- Populate frontmatter ---
        # Pass volume so that chapter sections nested inside source frontmatter
        # (e.g. Ch01/Ch02 stored under frontmatter in AISC source) are routed
        # directly to <volume> as <level-1> elements.
        if src_frontmatter is not None:
            self._process_frontmatter(src_frontmatter, frontmatter, cls_map, pub_id, volume)
        else:
            # XSD requires at least an empty <copyright-page>
            etree.SubElement(frontmatter, f"{{{NS}}}copyright-page")

        # --- Populate body: <level-1> elements go directly under <volume> ---
        for src_section in src_body_sections:
            self._process_body_section(src_section, volume, cls_map, pub_id, level=1)
```

Replace with:
```python
        # Locate source content regions
        src_frontmatter_list = self._find_all_source_frontmatter(source_root)
        src_body_sections = self._find_body_sections(source_root)
        src_backmatter = self._find_source_backmatter(source_root)

        # --- Populate frontmatter ---
        # Pass volume so that chapter sections nested inside source frontmatter
        # (e.g. Ch01/Ch02 stored under frontmatter in AISC source) are routed
        # directly to <volume> as <level-1> elements.
        if len(src_frontmatter_list) == 1:
            # Container pattern: single frontmatter section with sub-sections inside
            self._process_frontmatter(src_frontmatter_list[0], frontmatter, cls_map, pub_id, volume)
        elif len(src_frontmatter_list) > 1:
            # Flat pattern (IBC): multiple sibling frontmatter sections at volume level
            self._process_frontmatter_flat(src_frontmatter_list, frontmatter, cls_map, pub_id)
        else:
            # XSD requires at least an empty <copyright-page>
            etree.SubElement(frontmatter, f"{{{NS}}}copyright-page")

        # --- Populate body: <level-1> elements go directly under <volume> ---
        for src_section in src_body_sections:
            self._process_body_section(src_section, volume, cls_map, pub_id, level=1)

        # --- Populate backmatter: appendices and index go inside <backmatter> ---
        if src_backmatter is not None:
            self._process_backmatter(src_backmatter, volume, cls_map, pub_id)
```

---

### Step 4 — Modify `_process_frontmatter_section` to handle `<header>` wrappers

Find:
```python
    def _process_frontmatter_section(
        self,
        src_sec: etree._Element,
        v2_sec: etree._Element,
        cls_map: Dict[str, CINode],
        pub_id: str,
    ) -> None:
        """Build titlegroup + body for a frontmatter section (preface, etc.)."""
        NS = self.ICC_NAMESPACE
        heading_done = False
        v2_body: Optional[etree._Element] = None

        for child in src_sec:
            tag = self._local_tag(child.tag)
            if tag in ("h1", "h2", "h3", "h4", "h5", "h6") and not heading_done:
                self.titlegroup_builder.build_from_heading(v2_sec, child)
                heading_done = True
                v2_body = etree.SubElement(v2_sec, f"{{{NS}}}body")
            else:
                if v2_body is None:
                    # XSD requires <titlegroup> before <body> in <section>
                    if not heading_done:
                        tg = etree.SubElement(v2_sec, f"{{{NS}}}titlegroup")
                        etree.SubElement(tg, f"{{{NS}}}title")
                        heading_done = True
                    v2_body = etree.SubElement(v2_sec, f"{{{NS}}}body")
                self._process_content_element(child, v2_body, cls_map, pub_id, level=2)
```

Replace with:
```python
    def _process_frontmatter_section(
        self,
        src_sec: etree._Element,
        v2_sec: etree._Element,
        cls_map: Dict[str, CINode],
        pub_id: str,
    ) -> None:
        """Build titlegroup + body for a frontmatter section (preface, etc.)."""
        NS = self.ICC_NAMESPACE
        heading_done = False
        v2_body: Optional[etree._Element] = None

        for child in src_sec:
            tag = self._local_tag(child.tag)
            if tag == "header" and not heading_done:
                # Transparent <header> wrapper — extract heading + non-heading content
                for hchild in child:
                    htag = self._local_tag(hchild.tag)
                    if htag in ("h1", "h2", "h3", "h4", "h5", "h6") and not heading_done:
                        self.titlegroup_builder.build_from_heading(v2_sec, hchild)
                        heading_done = True
                        v2_body = etree.SubElement(v2_sec, f"{{{NS}}}body")
                    else:
                        if v2_body is None:
                            if not heading_done:
                                tg = etree.SubElement(v2_sec, f"{{{NS}}}titlegroup")
                                etree.SubElement(tg, f"{{{NS}}}title")
                                heading_done = True
                            v2_body = etree.SubElement(v2_sec, f"{{{NS}}}body")
                        self._process_content_element(hchild, v2_body, cls_map, pub_id, level=2)
                continue
            elif tag in ("h1", "h2", "h3", "h4", "h5", "h6") and not heading_done:
                self.titlegroup_builder.build_from_heading(v2_sec, child)
                heading_done = True
                v2_body = etree.SubElement(v2_sec, f"{{{NS}}}body")
            else:
                if v2_body is None:
                    # XSD requires <titlegroup> before <body> in <section>
                    if not heading_done:
                        tg = etree.SubElement(v2_sec, f"{{{NS}}}titlegroup")
                        etree.SubElement(tg, f"{{{NS}}}title")
                        heading_done = True
                    v2_body = etree.SubElement(v2_sec, f"{{{NS}}}body")
                self._process_content_element(child, v2_body, cls_map, pub_id, level=2)
```

---

### Step 5 — Add `_process_frontmatter_flat`, `_process_copyright_from_header`, `_process_backmatter`, and `_process_index` methods

Find this line:
```python
    _ISBN_ROLE_MAP = [
```

**Before this line**, insert the following four new methods:

```python
    def _process_frontmatter_flat(
        self,
        src_fm_sections: List[etree._Element],
        v2_fm: etree._Element,
        cls_map: Dict[str, CINode],
        pub_id: str,
    ) -> None:
        """
        Handle the IBC flat frontmatter pattern: multiple sibling
        class="frontmatter" sections at the volume level.

        First section → copyright-page (content from its <header> div structure)
        Remaining sections → <section> children of <frontmatter>
        """
        NS = self.ICC_NAMESPACE

        def _fm_section_id(src: etree._Element, sec: etree._Element) -> None:
            src_id = src.get("id")
            if src_id:
                new_id = self.id_transformer.transform(src_id)
                sec.set("id", new_id)
                self.transformed_ids[src_id] = new_id
            else:
                self.element_count += 1
                sec.set("id", f"{pub_id}_Fm_auto_{self.element_count:04d}")

        # First section provides copyright content
        cp = etree.SubElement(v2_fm, f"{{{NS}}}copyright-page")
        if src_fm_sections:
            self._process_copyright_from_header(src_fm_sections[0], cp, pub_id)

        # Remaining sections become <section> elements in frontmatter
        for src_sec in src_fm_sections[1:]:
            sec = etree.SubElement(v2_fm, f"{{{NS}}}section")
            _fm_section_id(src_sec, sec)
            sec.set("disp-level", "1")
            self._process_frontmatter_section(src_sec, sec, cls_map, pub_id)

    def _process_copyright_from_header(
        self,
        src_sec: etree._Element,
        v2_cp: etree._Element,
        pub_id: str,
    ) -> None:
        """
        Extract copyright content from a flat frontmatter section whose
        content lives inside a <header><div class="user_note"> structure (IBC).

        ISBN lines → <isbn role="..."> children of copyright-page
        Other text → <legalnotice><p> children
        """
        NS = self.ICC_NAMESPACE
        isbn_elems: List[etree._Element] = []
        legalnotice_paras: List[etree._Element] = []

        def _absorb_div(div_elem: etree._Element) -> None:
            full_text = _re.sub(r'\s+', ' ', "".join(div_elem.itertext())).strip()
            if not full_text:
                return
            if "isbn" in full_text.lower() and _re.search(r'[\d\-]{10,}', full_text):
                isbn_match = _re.search(r'[\d\-]{10,}', full_text)
                isbn_num = isbn_match.group(0) if isbn_match else full_text
                role = self._detect_isbn_role(full_text)
                isbn_elem = etree.Element(f"{{{NS}}}isbn")
                isbn_elem.set("role", role)
                isbn_elem.text = isbn_num
                isbn_elems.append(isbn_elem)
            else:
                p = etree.Element(f"{{{NS}}}p")
                p.text = full_text
                legalnotice_paras.append(p)

        for child in src_sec:
            tag = self._local_tag(child.tag)
            if tag == "header":
                for hchild in child:
                    htag = self._local_tag(hchild.tag)
                    if htag in ("h1", "h2", "h3", "h4", "h5", "h6"):
                        pass  # Copyright heading — not needed in copyright-page
                    elif htag == "div":
                        div_class = (hchild.get("class") or "").lower()
                        if "user_note" in div_class:
                            for div_child in hchild:
                                _absorb_div(div_child)
                        else:
                            _absorb_div(hchild)

        for isbn_elem in isbn_elems:
            v2_cp.append(isbn_elem)

        if legalnotice_paras:
            legalnotice = etree.SubElement(v2_cp, f"{{{NS}}}legalnotice")
            for p in legalnotice_paras:
                legalnotice.append(p)
        else:
            legalnotice = etree.SubElement(v2_cp, f"{{{NS}}}legalnotice")
            etree.SubElement(legalnotice, f"{{{NS}}}p")

    def _process_backmatter(
        self,
        src_bm: etree._Element,
        v2_volume: etree._Element,
        cls_map: Dict[str, CINode],
        pub_id: str,
    ) -> None:
        """
        Build <backmatter> from source class="backmatter" section.

        class="appendix" children → <appendix> elements
        class="index" children   → <index> element (titlegroup only; entries omitted)
        """
        NS = self.ICC_NAMESPACE
        children = [c for c in src_bm if self._local_tag(c.tag) == "section"]
        if not children:
            return

        v2_bm = etree.SubElement(v2_volume, f"{{{NS}}}backmatter")

        for child in children:
            classes = (child.get("class") or "").split()
            if "appendix" in classes:
                self._process_body_section(child, v2_bm, cls_map, pub_id, level=1)
            elif "index" in classes:
                self._process_index(child, v2_bm, pub_id)

    def _process_index(
        self,
        src_idx: etree._Element,
        v2_parent: etree._Element,
        pub_id: str,
    ) -> None:
        """
        Build <index> element from source class="index" section.

        Produces <index id="..."><titlegroup><title>INDEX</title></titlegroup></index>.
        Index entries are not converted — they are regenerated by downstream typesetting.
        """
        NS = self.ICC_NAMESPACE
        src_id = src_idx.get("id")

        v2_idx = etree.SubElement(v2_parent, f"{{{NS}}}index")
        if src_id:
            new_id = self.id_transformer.transform(src_id)
            v2_idx.set("id", new_id)
            self.transformed_ids[src_id] = new_id
        else:
            self.element_count += 1
            v2_idx.set("id", f"{pub_id}_Index_auto_{self.element_count:04d}")

        for child in src_idx:
            tag = self._local_tag(child.tag)
            if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
                tg = etree.SubElement(v2_idx, f"{{{NS}}}titlegroup")
                title_elem = etree.SubElement(tg, f"{{{NS}}}title")
                title_elem.text = _re.sub(r'\s+', ' ', "".join(child.itertext())).strip()
                break

```

---

## Fix 2 — Index/Backmatter dropped

This is handled automatically by Fix 1 (Steps 1–5 above). The same `_find_source_backmatter` + `_process_backmatter` + `_process_index` methods resolve the backmatter issue.

**Summary of what changes for backmatter:**
- `_find_body_sections` now skips `class="backmatter"` sections (no longer creates a spurious `<level-1>` container)
- A new `_process_backmatter` method creates the `<backmatter>` element in `<volume>`
- Appendices go directly inside `<backmatter>` per XSD
- The index section produces an `<index>` element with just the titlegroup

---

## After applying all fixes

Re-run the conversion pipeline on `IBC2021P1` to regenerate the v2 XML.

### Expected result

**Frontmatter:**
```xml
<frontmatter>
  <copyright-page>
    <isbn role="soft-cover">978-1-60983-955-0</isbn>
    <isbn role="loose-leaf">978-1-60983-956-7</isbn>
    <legalnotice>
      <p>COPYRIGHT © 2020</p>
      <p>ALL RIGHTS RESERVED. ...</p>
    </legalnotice>
  </copyright-page>
  <section id="IBC2021V1.0_Vo1_FmPREFACE" disp-level="1">
    <titlegroup><title>PREFACE</title></titlegroup>
    <body>...</body>
  </section>
  <section id="IBC2021V1.0_Vo1_FmARRANGEMENTANDFORMAT..." disp-level="1">
    <titlegroup><title>ARRANGEMENT AND FORMAT OF THE 2021 IBC</title></titlegroup>
    <body>...</body>
  </section>
</frontmatter>
```

**Backmatter:**
```xml
<backmatter>
  <appendix id="IBC2021V1.0_Vo1_AppxA">...</appendix>
  ...
  <appendix id="IBC2021V1.0_Vo1_AppxO">...</appendix>
  <index id="IBC2021V1.0_Vo1_Index">
    <titlegroup><title>INDEX</title></titlegroup>
  </index>
</backmatter>
```

### Verify no regressions

Run the test suite — all 215 tests should pass:
```
cd backend && python3 -m pytest tests/ -q
```

### Additional notes

- The chapter title fusion (e.g. `CHAPTER1SCOPE...`) is from an old build artifact. Re-converting IBC2021P1 will fix this automatically — the span classes (`label`, `chapter_number`, `chapter_title`) are correct in the v1 source.
- 12 `<informal-table>` elements in the old build will also be corrected to formal `<table>` elements on re-conversion.
- These fixes do NOT affect any other publications (IGCC2018P2, ICC12102023P1, etc.) since those use the single-container frontmatter pattern.
