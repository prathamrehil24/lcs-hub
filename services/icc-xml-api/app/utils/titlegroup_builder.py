"""
Titlegroup Builder for ICC XML 2.0

Builds titlegroup elements per ICC_XML2_Agent_Standard.md Section 6.4.
"""

import re
from typing import Optional, Dict, Tuple, List
from lxml import etree

from app.core.logging import get_logger

logger = get_logger(__name__)


class TitlegroupBuilder:
    """
    Builds <titlegroup> elements with proper structure.
    
    Per standard Section 6.4:
    <titlegroup>
        <label>...</label>           [if present]
        <number>...</number>         [if present]
        <committee-desig>...</committee-desig>  [if present]
        <correlated>...</correlated> [if present]
        <title>...</title>           [required]
    </titlegroup>
    
    CRITICAL RULE (Section 6.4 Step 3):
    DO NOT change casing of <title>, <label>, or <number> text. Ever.
    """
    
    ICC_NAMESPACE = "https://schema.iccsafe.org/book/schema/1.0"
    
    def __init__(self):
        """Initialize titlegroup builder."""
        pass
    
    def extract_from_heading(
        self,
        heading_element: etree._Element
    ) -> Dict[str, Optional[str]]:
        """
        Extract titlegroup components from heading element.
        
        Per Section 6.4 Step 1:
        Extract from Gen 1 heading elements (h1, h2, etc. with spans):
        - <span class="label"> → label
        - <span class="section_number"> or epub:type="ordinal" → number
        - <span class="chapter_title"> or epub:type="title" → title
        - [XX] committee designation
        
        Args:
            heading_element: Source heading element (h1, h2, etc.)
            
        Returns:
            Dictionary with label, number, committee_desig, correlated, title
        """
        components = {
            'label': None,
            'number': None,
            'committee_desig': None,
            'correlated': None,
            'title': None
        }
        
        # Get full text content — use br-aware walker so that
        # e.g. American<br/>National<br/>Standard doesn't fuse into one word.
        full_text = re.sub(r'\s+', ' ', self._get_text_with_br_as_space(heading_element)).strip()
        
        # Extract committee designation [XX]
        committee_match = re.search(r'\[([A-Z]{1,3})\]', full_text)
        if committee_match:
            components['committee_desig'] = f"[{committee_match.group(1)}]"
        
        # Use local-name() XPath so XHTML-namespaced spans are found too.
        # v1 source has xmlns="http://www.w3.org/1999/xhtml" so all elements
        # are in that namespace; findall('.//span') would find nothing.
        for span in heading_element.xpath('.//*[local-name()="span"]'):
            span_class = span.get('class', '')
            span_text = re.sub(r'\s+', ' ', self._get_text_with_br_as_space(span)).strip()

            if not span_text:
                continue

            sc = span_class.lower()

            # Label: class="label"
            if sc == 'label':
                components['label'] = span_text

            # Number: chapter_number, section_number, article_number,
            #         appendix_number, ordinal, or any *_number pattern
            elif ('number' in sc or 'ordinal' in sc
                  or span.get('{http://www.idpf.org/2007/ops}type') == 'ordinal'):
                if not components['number']:  # take first match only
                    number, correlated = self._split_correlated_number(span_text)
                    components['number'] = number
                    if correlated:
                        components['correlated'] = correlated

            # Title: chapter_title, section_title, article_title, appendix_title,
            #        level1_title, level2_title, …title, or epub:type="title"
            elif ('title' in sc
                  or span.get('{http://www.idpf.org/2007/ops}type') == 'title'):
                if not components['title']:  # take first match only
                    components['title'] = span_text

        # If no title found from spans, fall back to full heading text minus
        # label and number (handles plain headings with no child spans).
        if not components['title']:
            title_text = full_text
            if components['label']:
                title_text = title_text.replace(components['label'], '', 1)
            if components['number']:
                title_text = title_text.replace(components['number'], '', 1)
            if components['committee_desig']:
                title_text = title_text.replace(components['committee_desig'], '', 1)
            components['title'] = title_text.strip()
        
        logger.debug(f"Extracted titlegroup components: {components}")
        return components
    
    def _split_correlated_number(
        self,
        number_text: str
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        Split correlated numbers from main number.
        
        Per Section 6.5:
        IF <number> contains two numbers (e.g. "412.3.6 [F] TABLE 412.3.6"):
            Keep first number in <number>.
            Move everything after first number into <correlated>.
        
        Args:
            number_text: Full number text
            
        Returns:
            Tuple of (number, correlated) or (number, None)
        """
        # Pattern for dual numbers with optional committee designation
        # Example: "412.3.6 [F] TABLE 412.3.6"
        match = re.match(r'^([\d\.]+)\s+(.+)$', number_text.strip())
        
        if match:
            first_num = match.group(1)
            rest = match.group(2)
            
            # Check if rest contains another number reference
            if re.search(r'\d+', rest):
                return first_num, rest
        
        # No correlated number found
        return number_text.strip(), None
    
    def build_titlegroup(
        self,
        parent: etree._Element,
        label: Optional[str] = None,
        number: Optional[str] = None,
        committee_desig: Optional[str] = None,
        correlated: Optional[str] = None,
        title: Optional[str] = None
    ) -> etree._Element:
        """
        Build titlegroup element with proper structure and order.
        
        Per Section 6.4 Step 2:
        <titlegroup>
            <label>...</label>           [if present]
            <number>...</number>         [if present]
            <committee-desig>...</committee-desig>  [if present]
            <correlated>...</correlated> [if present]
            <title>...</title>           [required]
        </titlegroup>
        
        Per Section 6.4 Step 3:
        DO NOT change casing of title, label, or number text.
        
        Per Section 6.4 Step 4:
        No <br> tags inside <title>. Strip them.
        
        Args:
            parent: Parent element to add titlegroup to
            label: Label text (e.g., "Chapter", "SECTION")
            number: Number text (e.g., "8", "412.3.6")
            committee_desig: Committee designation (e.g., "[BG]")
            correlated: Correlated number (e.g., "[F] TABLE 412.3.6")
            title: Title text (required)
            
        Returns:
            Created <titlegroup> element
        """
        if not title:
            logger.warning("Titlegroup created without title - this may be invalid")

        # Schematron: <number> must not contain the words
        # table/figure/equation/appendix/article/chapter/division/section.
        # If they appear at the start of `number`, peel them off and prepend
        # to `label` (preserving case + any modifier words like "Commentary").
        label, number = self._strip_type_words_from_number(label, number)

        titlegroup = etree.SubElement(parent, f"{{{self.ICC_NAMESPACE}}}titlegroup")

        # Add elements in required order
        if label:
            label_elem = etree.SubElement(titlegroup, f"{{{self.ICC_NAMESPACE}}}label")
            # DO NOT change casing per Section 6.4 Step 3
            label_elem.text = label
        
        if number:
            number_elem = etree.SubElement(titlegroup, f"{{{self.ICC_NAMESPACE}}}number")
            # DO NOT change casing per Section 6.4 Step 3
            number_elem.text = number
        
        if committee_desig:
            committee_elem = etree.SubElement(titlegroup, f"{{{self.ICC_NAMESPACE}}}committee-desig")
            committee_elem.text = committee_desig
        
        if correlated:
            corr_elem = etree.SubElement(titlegroup, f"{{{self.ICC_NAMESPACE}}}correlated")
            corr_elem.text = correlated
        
        if title:
            title_elem = etree.SubElement(titlegroup, f"{{{self.ICC_NAMESPACE}}}title")
            # Strip <br> tags per Section 6.4 Step 4
            clean_title = self._strip_br_tags(title)
            # DO NOT change casing per Section 6.4 Step 3
            title_elem.text = clean_title
        
        logger.debug(f"Built titlegroup: {title or '(no title)'}")
        return titlegroup

    # Schematron-forbidden type words inside <number>. Match is case-insensitive.
    _NUMBER_TYPE_WORDS = (
        "table", "figure", "equation", "appendix",
        "article", "chapter", "division", "section",
    )

    def _strip_type_words_from_number(
        self,
        label: Optional[str],
        number: Optional[str],
    ) -> Tuple[Optional[str], Optional[str]]:
        """Move any leading type words (Table/Figure/etc.) from `number` into `label`.

        The Schematron rule forbids those words inside <number>. Per the
        conversion spec, the type word belongs in <label>. Source documents
        sometimes also use modifiers like "Commentary Figure …" — in that case
        the modifier already sits in `label`, so we append the type word to it
        with a space.
        """
        if not number:
            return label, number
        new_number = number.strip()
        peeled: List[str] = []
        while True:
            m = re.match(
                r'^(' + '|'.join(self._NUMBER_TYPE_WORDS) + r')\b[\.:\u2014\u2013\-]?\s*',
                new_number,
                flags=re.IGNORECASE,
            )
            if not m:
                break
            peeled.append(m.group(1))
            new_number = new_number[m.end():]
        if not peeled:
            return label, number
        if not new_number:
            # Nothing left as the identifier — discard the cleaned number
            new_number = None
        new_label_parts: List[str] = []
        if label:
            new_label_parts.append(label.strip())
        # De-duplicate consecutive identical words (case-insensitive). Sources
        # like "TABLE 412.3.6" already have the type word in the label; we
        # don't want to produce "TABLE TABLE".
        for word in peeled:
            if new_label_parts and new_label_parts[-1].lower() == word.lower():
                continue
            new_label_parts.append(word)
        new_label = " ".join(p for p in new_label_parts if p)
        return new_label, new_number

    def _strip_br_tags(self, text: str) -> str:
        """
        Strip <br> tags from title text.
        
        Per Section 6.4 Step 4:
        No <br> tags inside <title>. Strip them.
        
        Args:
            text: Title text possibly containing <br> tags
            
        Returns:
            Clean title text
        """
        # Remove <br>, <br/>, <br />, etc.
        clean = re.sub(r'<br\s*/?>',  ' ', text)
        # Normalize whitespace
        clean = re.sub(r'\s+', ' ', clean)
        return clean.strip()
    
    def _get_text_with_br_as_space(self, element: etree._Element) -> str:
        """
        Walk element tree and collect text, inserting a space at each <br/>.

        lxml stores text after a <br/> as the .tail of the <br/> element.
        Plain itertext() yields those tail strings with no separator, fusing
        adjacent words.  This helper inserts a space whenever a <br/> is
        encountered so that e.g. American<br/>National becomes "American National".
        """
        parts = []
        if element.text:
            parts.append(element.text)
        for child in element:
            tag = child.tag
            local = etree.QName(tag).localname if tag and not callable(tag) else ''
            if local == 'br':
                if parts and parts[-1] and not parts[-1][-1].isspace():
                    parts.append(' ')
            else:
                child_text = self._get_text_with_br_as_space(child)
                if child_text:
                    parts.append(child_text)
            if child.tail:
                parts.append(child.tail)
        return ''.join(parts)

    def build_from_heading(
        self,
        parent: etree._Element,
        heading_element: etree._Element
    ) -> etree._Element:
        """
        Extract components from heading and build titlegroup.
        
        Convenience method that combines extraction and building.
        
        Args:
            parent: Parent element
            heading_element: Source heading element
            
        Returns:
            Built <titlegroup> element
        """
        components = self.extract_from_heading(heading_element)
        
        # Find the title span element for inline content preservation (sup, xref, etc.)
        title_span = None
        for span in heading_element.xpath('.//*[local-name()="span"]'):
            sc = (span.get('class') or '').lower()
            if 'title' in sc or span.get('{http://www.idpf.org/2007/ops}type') == 'title':
                title_span = span
                break
        
        tg = self.build_titlegroup(
            parent,
            label=components['label'],
            number=components['number'],
            committee_desig=components['committee_desig'],
            correlated=components['correlated'],
            title=components['title']
        )
        
        # If the title span has inline children (sup, sub, a), rebuild title with mixed content
        if title_span is not None and self._has_inline_children(title_span):
            title_elem = tg.find(f"{{{self.ICC_NAMESPACE}}}title")
            if title_elem is not None:
                # Clear plain text and rebuild with inline content
                title_elem.text = None
                for child in list(title_elem):
                    title_elem.remove(child)
                self._copy_title_inline_content(title_span, title_elem)
        
        return tg
    
    def _has_inline_children(self, elem: etree._Element) -> bool:
        """Check if element has any inline child elements (sup, sub, a)."""
        for child in elem.iter():
            if child is elem:
                continue
            tag = self._local_tag(child.tag)
            if tag in ('sup', 'sub', 'a', 'em', 'i', 'strong', 'b'):
                return True
            if tag == 'span':
                sc = (child.get('class') or '').lower()
                if 'superscript' in sc or 'subscript' in sc:
                    return True
        return False
    
    def _local_tag(self, tag: str) -> str:
        """Strip namespace from tag."""
        if '}' in tag:
            return tag.split('}', 1)[1]
        return tag
    
    def _copy_title_inline_content(self, src: etree._Element, dest: etree._Element) -> None:
        """
        Copy inline content from source to title element, preserving sup/sub/xref.
        Strips <br/> per RULE 3.7.
        """
        NS = self.ICC_NAMESPACE
        # Copy text
        if src.text:
            text = re.sub(r'\s+', ' ', src.text)
            dest.text = text
        
        for child in src:
            tag = self._local_tag(child.tag)
            if tag == 'br':
                # Strip <br/> in titles, add space to tail of previous or dest.text
                if len(dest) > 0:
                    last = dest[-1]
                    last.tail = (last.tail or '') + ' '
                else:
                    dest.text = (dest.text or '') + ' '
                # Append child's tail text
                if child.tail:
                    if len(dest) > 0:
                        dest[-1].tail = (dest[-1].tail or '') + child.tail
                    else:
                        dest.text = (dest.text or '') + child.tail
            elif tag == 'sup':
                elem = etree.SubElement(dest, f"{{{NS}}}sup")
                elem.text = ''.join(child.itertext()).strip()
                elem.tail = child.tail
            elif tag == 'sub':
                elem = etree.SubElement(dest, f"{{{NS}}}sub")
                elem.text = ''.join(child.itertext()).strip()
                elem.tail = child.tail
            elif tag == 'a':
                href = child.get('href', '')
                if href.startswith('#'):
                    elem = etree.SubElement(dest, f"{{{NS}}}xref")
                    elem.set('rid', href[1:])
                elif href.startswith('http') or href.startswith('mailto:'):
                    elem = etree.SubElement(dest, f"{{{NS}}}url")
                    elem.set('href', href)
                else:
                    # Unknown anchor — just copy text
                    if len(dest) > 0:
                        dest[-1].tail = (dest[-1].tail or '') + ''.join(child.itertext())
                    else:
                        dest.text = (dest.text or '') + ''.join(child.itertext())
                    if child.tail:
                        if len(dest) > 0:
                            dest[-1].tail = (dest[-1].tail or '') + child.tail
                        else:
                            dest.text = (dest.text or '') + child.tail
                    continue
                elem.text = ''.join(child.itertext()).strip()
                elem.tail = child.tail
            elif tag == 'span':
                sc = (child.get('class') or '').lower()
                if 'superscript' in sc or 'sup' in sc:
                    elem = etree.SubElement(dest, f"{{{NS}}}sup")
                    elem.text = ''.join(child.itertext()).strip()
                    elem.tail = child.tail
                elif 'subscript' in sc or 'sub' in sc:
                    elem = etree.SubElement(dest, f"{{{NS}}}sub")
                    elem.text = ''.join(child.itertext()).strip()
                    elem.tail = child.tail
                elif 'italic' in sc:
                    elem = etree.SubElement(dest, f"{{{NS}}}emphasis")
                    elem.text = ''.join(child.itertext()).strip()
                    elem.tail = child.tail
                else:
                    # Unknown span — flatten text
                    text = ''.join(child.itertext())
                    if len(dest) > 0:
                        dest[-1].tail = (dest[-1].tail or '') + text
                    else:
                        dest.text = (dest.text or '') + text
                    if child.tail:
                        if len(dest) > 0:
                            dest[-1].tail = (dest[-1].tail or '') + child.tail
                        else:
                            dest.text = (dest.text or '') + child.tail
            elif tag in ('em', 'i'):
                elem = etree.SubElement(dest, f"{{{NS}}}emphasis")
                elem.text = ''.join(child.itertext()).strip()
                elem.tail = child.tail
            elif tag in ('strong', 'b'):
                elem = etree.SubElement(dest, f"{{{NS}}}emphasis")
                elem.set('type', 'bold')
                elem.text = ''.join(child.itertext()).strip()
                elem.tail = child.tail
            else:
                # Unknown element — flatten text
                text = ''.join(child.itertext())
                if len(dest) > 0:
                    dest[-1].tail = (dest[-1].tail or '') + text
                else:
                    dest.text = (dest.text or '') + text
                if child.tail:
                    if len(dest) > 0:
                        dest[-1].tail = (dest[-1].tail or '') + child.tail
                    else:
                        dest.text = (dest.text or '') + child.tail


def build_titlegroup(
    parent: etree._Element,
    label: Optional[str] = None,
    number: Optional[str] = None,
    title: Optional[str] = None,
    committee_desig: Optional[str] = None,
    correlated: Optional[str] = None
) -> etree._Element:
    """
    Convenience function to build a titlegroup.
    
    Args:
        parent: Parent element
        label: Label text
        number: Number text
        title: Title text
        committee_desig: Committee designation
        correlated: Correlated number
        
    Returns:
        <titlegroup> element
    """
    builder = TitlegroupBuilder()
    return builder.build_titlegroup(
        parent,
        label=label,
        number=number,
        committee_desig=committee_desig,
        correlated=correlated,
        title=title
    )
