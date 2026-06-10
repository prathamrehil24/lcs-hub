"""
Table Transformer for ICC XML 2.0

Transforms HTML tables to CALS table structure per ICC_XML2_Agent_Standard.md Section 8.
"""

from typing import Callable, Optional, Dict, List
import re
from lxml import etree

from app.core.logging import get_logger

logger = get_logger(__name__)


class TableTransformer:
    """
    Transforms HTML tables to ICC XML 2.0 CALS table structure.

    Per standard Section 8:
    - HTML table elements → CALS table elements
    - Formal tables have numbers → <table role="code">
    - Informal tables have no numbers → <informal-table>
    - Table titlegroup for number and title
    - CALS structure with tgroup, colspec, thead, tbody
    """

    ICC_NAMESPACE = "https://schema.iccsafe.org/book/schema/1.0"

    _BLOCK_TAGS = {"p", "ul", "ol", "table", "div", "section", "figure", "blockquote"}

    def __init__(self, copy_inline_content: Optional[Callable] = None):
        """Initialize table transformer.

        Args:
            copy_inline_content: Optional callable(src_elem, v2_elem) that copies
                mixed inline content (text + inline children) from source to v2 element.
                When provided, cell content is processed with full inline fidelity
                (xref, insert, emphasis …).  When absent, plain text is used.
        """
        self._copy_inline_fn = copy_inline_content

    # ------------------------------------------------------------------
    # Namespace-agnostic element helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _find_local(parent: etree._Element, tag: str) -> Optional[etree._Element]:
        """Return first child/descendant matching tag regardless of namespace."""
        results = parent.xpath(f'.//*[local-name()="{tag}"]')
        return results[0] if results else None

    @staticmethod
    def _find_direct_local(parent: etree._Element, tag: str) -> list:
        """Return direct children matching tag regardless of namespace."""
        return parent.xpath(f'*[local-name()="{tag}"]')

    @staticmethod
    def _find_all_local(parent: etree._Element, tag: str) -> list:
        """Return all descendants matching tag regardless of namespace."""
        return parent.xpath(f'.//*[local-name()="{tag}"]')
    
    def transform_table(
        self,
        source_table: etree._Element,
        table_id: Optional[str] = None,
        has_number: bool = False,
        table_number: Optional[str] = None,
        table_title: Optional[str] = None,
        table_label: Optional[str] = None,
    ) -> etree._Element:
        """
        Transform HTML table to CALS table structure.
        
        Per Section 8.2:
        HTML <table> → <table role="code"> or <informal-table>
        <thead> → <thead>
        <tbody> → <tbody>
        <tr> → <row>
        <td>, <th> → <entry>
        
        Args:
            source_table: Source HTML table element
            table_id: Table ID (for formal tables)
            has_number: Whether table has a number
            table_number: Table number text
            table_title: Table title text
            
        Returns:
            Transformed CALS table element
        """
        logger.debug(f"Transforming table: {table_id or 'informal'}")
        
        # Determine table element type
        if has_number or table_number:
            # Formal table
            table_elem = etree.Element(f"{{{self.ICC_NAMESPACE}}}table")
            table_elem.set('role', 'code')
            
            if table_id:
                table_elem.set('id', table_id)
            
            # Add titlegroup for formal table
            if table_label or table_number or table_title:
                self._add_titlegroup(table_elem, table_number, table_title, table_label)
        else:
            # Informal table
            table_elem = etree.Element(f"{{{self.ICC_NAMESPACE}}}informal-table")
            # Informal tables can have role="code" too
            table_elem.set('role', 'code')
        
        # Count columns
        col_count = self._count_columns(source_table)
        
        # Create tgroup
        tgroup = etree.SubElement(table_elem, f"{{{self.ICC_NAMESPACE}}}tgroup")
        tgroup.set('cols', str(col_count))
        
        # Add colspec for each column
        for i in range(col_count):
            colspec = etree.SubElement(tgroup, f"{{{self.ICC_NAMESPACE}}}colspec")
            colspec.set('colname', f"col{i+1}")
            colspec.set('colnum', str(i+1))
        
        # Transform thead
        thead = self._find_local(source_table, 'thead')
        if thead is not None:
            self._transform_thead(tgroup, thead)

        # Transform tbody
        tbody = self._find_local(source_table, 'tbody')
        if tbody is not None:
            self._transform_tbody(tgroup, tbody)
        else:
            # If no tbody, treat all rows as tbody
            self._transform_tbody_from_rows(tgroup, source_table)
        
        logger.debug(f"Table transformation complete: {col_count} columns")
        return table_elem
    
    def _add_titlegroup(
        self,
        table_elem: etree._Element,
        table_number: Optional[str],
        table_title: Optional[str],
        table_label: Optional[str] = None,
    ):
        """
        Add titlegroup to formal table.

        Per Section 8.5 (BC01.03):
        Follow source casing exactly for label and title.

        Args:
            table_elem: Table element
            table_number: Table number
            table_title: Table title
            table_label: Label word (e.g. "Table", "TABLE") from source
        """
        titlegroup = etree.SubElement(table_elem, f"{{{self.ICC_NAMESPACE}}}titlegroup")

        # Schematron rule: <number> must not contain type words
        # (table/figure/equation/appendix/article/chapter/division/section).
        # Strip any leading type-word from `table_number` and push it into
        # `table_label` so the resulting <number> only contains the bare id.
        table_label, table_number = self._strip_type_words_from_number(
            table_label, table_number,
        )

        # Add label only when we actually have label text
        effective_label = table_label or (None if not table_number else None)
        if table_label:
            label = etree.SubElement(titlegroup, f"{{{self.ICC_NAMESPACE}}}label")
            label.text = table_label

        # Add number
        if table_number:
            number = etree.SubElement(titlegroup, f"{{{self.ICC_NAMESPACE}}}number")
            number.text = table_number

        # Add title
        if table_title:
            title = etree.SubElement(titlegroup, f"{{{self.ICC_NAMESPACE}}}title")
            title.text = table_title

    # Schematron-forbidden type words inside <number>. Match is case-insensitive.
    _NUMBER_TYPE_WORDS = (
        "table", "figure", "equation", "appendix",
        "article", "chapter", "division", "section",
    )

    @classmethod
    def _strip_type_words_from_number(
        cls,
        label: Optional[str],
        number: Optional[str],
    ) -> tuple:
        """Move any leading type words from `number` into `label`.

        See TitlegroupBuilder._strip_type_words_from_number for the rule.
        Returns ``(label, number)`` tuple.
        """
        if not number:
            return label, number
        new_number = number.strip()
        peeled = []
        pattern = r'^(' + '|'.join(cls._NUMBER_TYPE_WORDS) + r')\b[\.:\u2014\u2013\-]?\s*'
        while True:
            m = re.match(pattern, new_number, flags=re.IGNORECASE)
            if not m:
                break
            peeled.append(m.group(1))
            new_number = new_number[m.end():]
        if not peeled:
            return label, number
        if not new_number:
            new_number = None
        new_label_parts = []
        if label:
            new_label_parts.append(label.strip())
        # De-duplicate consecutive identical words (case-insensitive)
        for word in peeled:
            if new_label_parts and new_label_parts[-1].lower() == word.lower():
                continue
            new_label_parts.append(word)
        new_label = " ".join(p for p in new_label_parts if p)
        return new_label, new_number
    
    def _count_columns(self, source_table: etree._Element) -> int:
        """
        Count maximum number of columns in table.
        
        Args:
            source_table: Source table element
            
        Returns:
            Maximum column count
        """
        max_cols = 0

        for row in self._find_all_local(source_table, 'tr'):
            col_count = 0
            for cell in self._find_direct_local(row, 'td') + self._find_direct_local(row, 'th'):
                colspan = cell.get('colspan', '1')
                try:
                    col_count += int(colspan)
                except ValueError:
                    col_count += 1
            if col_count > max_cols:
                max_cols = col_count

        return max_cols if max_cols > 0 else 1
    
    def _transform_thead(
        self,
        tgroup: etree._Element,
        source_thead: etree._Element
    ):
        """
        Transform table header.

        Args:
            tgroup: Parent tgroup element
            source_thead: Source thead element
        """
        rows = self._find_direct_local(source_thead, 'tr')
        if not rows:
            return
        thead = etree.SubElement(tgroup, f"{{{self.ICC_NAMESPACE}}}thead")
        for source_row in rows:
            self._transform_row(thead, source_row)

    def _transform_tbody(
        self,
        tgroup: etree._Element,
        source_tbody: etree._Element
    ):
        """
        Transform table body.

        Args:
            tgroup: Parent tgroup element
            source_tbody: Source tbody element
        """
        rows = self._find_direct_local(source_tbody, 'tr')
        if not rows:
            return
        tbody = etree.SubElement(tgroup, f"{{{self.ICC_NAMESPACE}}}tbody")
        for source_row in rows:
            self._transform_row(tbody, source_row)

    def _transform_tbody_from_rows(
        self,
        tgroup: etree._Element,
        source_table: etree._Element
    ):
        """Transform tbody from direct tr children (when no tbody wrapper exists)."""
        rows = self._find_direct_local(source_table, 'tr')
        if not rows:
            return
        tbody = etree.SubElement(tgroup, f"{{{self.ICC_NAMESPACE}}}tbody")
        for source_row in rows:
            self._transform_row(tbody, source_row)
    
    def _transform_row(
        self,
        parent: etree._Element,
        source_row: etree._Element
    ):
        """
        Transform table row (tr → row).

        Args:
            parent: Parent element (thead or tbody)
            source_row: Source tr element
        """
        row = etree.SubElement(parent, f"{{{self.ICC_NAMESPACE}}}row")
        col_cursor = 1
        for source_cell in (self._find_direct_local(source_row, 'td') +
                             self._find_direct_local(source_row, 'th')):
            col_cursor = self._transform_entry(row, source_cell, col_cursor)

    def _transform_entry(
        self,
        row: etree._Element,
        source_cell: etree._Element,
        col_cursor: int = 1,
    ) -> int:
        """
        Transform table cell (td/th → entry).

        Per Section 8.3:
        - Determine align from explicit attribute or class
        - Set valign="middle" for all entries
        - Persist style attributes for shading

        Args:
            row: Parent row element
            source_cell: Source td or th element
            col_cursor: 1-based column index of this cell

        Returns:
            Updated col_cursor (after this cell's span)
        """
        entry = etree.SubElement(row, f"{{{self.ICC_NAMESPACE}}}entry")

        # Set colspan if present — use actual column cursor for namest/nameend
        colspan = 1
        if source_cell.get('colspan'):
            try:
                colspan = int(source_cell.get('colspan'))
            except ValueError:
                colspan = 1
        if colspan > 1:
            entry.set('namest', f"col{col_cursor}")
            entry.set('nameend', f"col{col_cursor + colspan - 1}")

        # Set rowspan if present
        if source_cell.get('rowspan'):
            try:
                entry.set('morerows', str(int(source_cell.get('rowspan')) - 1))
            except ValueError:
                pass
        
        # Determine align attribute (Section 8.3)
        align = self._determine_align(source_cell)
        entry.set('align', align)
        
        # Set valign="middle" for all entries (Section 8.3)
        entry.set('valign', 'middle')
        
        # Add content — preserve inline elements when a copy_inline_content function
        # is available; fall back to plain text extraction otherwise.
        NS = self.ICC_NAMESPACE
        children = list(source_cell)
        has_block = any(
            c.tag.split("}")[-1] in self._BLOCK_TAGS for c in children
        )

        if self._copy_inline_fn and has_block:
            # Cell contains block children (<p>, <ul>, …) — process each in turn.
            for child in children:
                ctag = child.tag.split("}")[-1]
                if ctag == "p":
                    p = etree.SubElement(entry, f"{{{NS}}}p")
                    self._copy_inline_fn(child, p)
                # other block types (tables, lists) are silently collapsed to text for now
                else:
                    text = "".join(child.itertext()).strip()
                    if text:
                        p = etree.SubElement(entry, f"{{{NS}}}p")
                        p.text = text
        elif self._copy_inline_fn:
            # Cell has only inline/text content — check for <br/> to split into multiple <p>.
            has_br = any(c.tag.split("}")[-1] == "br" for c in children)
            if has_br:
                # Split cell content at <br/> elements into separate <p> elements
                p = etree.SubElement(entry, f"{{{NS}}}p")
                if source_cell.text:
                    p.text = source_cell.text
                for child in children:
                    ctag = child.tag.split("}")[-1]
                    if ctag == "br":
                        # Start a new <p> after <br/>
                        p = etree.SubElement(entry, f"{{{NS}}}p")
                        if child.tail:
                            p.text = child.tail
                    else:
                        # Inline element — wrap in temp parent for copy_inline_fn
                        from copy import deepcopy
                        tmp = etree.Element("tmp")
                        tmp.append(deepcopy(child))
                        self._copy_inline_fn(tmp, p)
            else:
                text_or_children = source_cell.text or len(children) > 0
                if text_or_children:
                    p = etree.SubElement(entry, f"{{{NS}}}p")
                    self._copy_inline_fn(source_cell, p)
        else:
            # Fallback: plain text only.
            text_content = "".join(source_cell.itertext()).strip()
            if text_content:
                p = etree.SubElement(entry, f"{{{NS}}}p")
                p.text = text_content

        # XSD requires <entry> to have at least one child element — add empty <p> if needed
        if len(entry) == 0:
            etree.SubElement(entry, f"{{{NS}}}p")

        return col_cursor + colspan

    def _determine_align(self, source_cell: etree._Element) -> str:
        """
        Determine alignment for entry element.
        
        Per Section 8.3:
        Priority: explicit align > class > default (left)
        
        Args:
            source_cell: Source cell element
            
        Returns:
            Alignment value (left, center, right)
        """
        # Check explicit align attribute
        if source_cell.get('align'):
            return source_cell.get('align')
        
        # Check class attribute
        cell_class = source_cell.get('class', '')
        if 'center' in cell_class:
            return 'center'
        if 'right' in cell_class:
            return 'right'
        if 'left' in cell_class:
            return 'left'
        
        # Default to left
        return 'left'


def transform_table_to_cals(
    source_table: etree._Element,
    table_id: Optional[str] = None,
    table_number: Optional[str] = None,
    table_title: Optional[str] = None
) -> etree._Element:
    """
    Convenience function to transform a table to CALS structure.
    
    Args:
        source_table: Source HTML table element
        table_id: Table ID
        table_number: Table number
        table_title: Table title
        
    Returns:
        CALS table element
    """
    transformer = TableTransformer()
    return transformer.transform_table(
        source_table,
        table_id=table_id,
        has_number=bool(table_number),
        table_number=table_number,
        table_title=table_title
    )
