"""
XML Enricher Module

Stage 5 of the conversion pipeline: Rule-based structural enrichment of XML v2.0.

No AI is used. All fixes are deterministic XPath + regex applied to the transformed
tree. Using the same model that classified (Stage 3) to also validate its own output
would introduce self-consistency bias — the model would tend to agree with its own
prior decisions and miss the same errors it originally made.

Rules applied (in order):
  1. Fix missing <body> wrappers inside level-N / appendix elements
  2. Flatten nested <titlegroup> elements (invalid per ICC schema)
  3. Split correlated section numbers out of <number> text
       e.g. "802.1 (E802.1)" → <number>802.1</number><correlated-number>E802.1</correlated-number>
  4. Convert where-list markup to <where-list> / <where-list-item> structure
       Case A: <ul type="where"> already flagged by transformer
       Case B: <p>where:</p> immediately followed by a <ul> or <ol>
"""

import re
import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from lxml import etree

logger = logging.getLogger(__name__)

# ICC XML 2.0 namespace
NS = "https://schema.iccsafe.org/book/schema/1.0"

# Tags that must have a <body> child when they contain content
STRUCTURAL_TAGS = {"level-1", "level-2", "level-3", "level-4", "level-5", "appendix"}

# Matches "802.1 (E802.1)" or "802.1 [E802.1]"  —  primary (correlated)
_CORRELATED_RE = re.compile(r"^([\d.]+)\s*[\(\[]([A-Za-z][\d.]+)[\)\]]$")


# ---------------------------------------------------------------------------
# Report types
# ---------------------------------------------------------------------------

@dataclass
class EnrichmentFix:
    """Record of a single enrichment fix applied to the tree."""
    rule: str
    element_tag: str
    element_id: str
    description: str


@dataclass
class EnrichmentReport:
    """Summary of all enrichment fixes applied during Stage 5."""
    fixes_applied: List[EnrichmentFix] = field(default_factory=list)
    flags_for_review: List[str] = field(default_factory=list)

    @property
    def total_fixes(self) -> int:
        return len(self.fixes_applied)

    def by_rule(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for fix in self.fixes_applied:
            counts[fix.rule] = counts.get(fix.rule, 0) + 1
        return counts

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_fixes": self.total_fixes,
            "fixes_by_rule": self.by_rule(),
            "flags_for_review": self.flags_for_review,
        }


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class EnricherError(Exception):
    """Raised when the enrichment stage fails unrecoverably."""


# ---------------------------------------------------------------------------
# Enricher
# ---------------------------------------------------------------------------

class XMLEnricher:
    """
    Rule-based XML v2.0 enricher (Stage 5).

    Applies deterministic structural fixes to the tree produced by Stage 4
    (Transform). All rules use lxml iteration / XPath + regex — no AI calls.

    Usage:
        enricher = XMLEnricher()
        root, report = enricher.enrich(transformed_root)
    """

    def __init__(self) -> None:
        self._report = EnrichmentReport()

    # -----------------------------------------------------------------------
    # Public interface
    # -----------------------------------------------------------------------

    def enrich(
        self, root: etree._Element
    ) -> Tuple[etree._Element, EnrichmentReport]:
        """
        Apply all enrichment rules to the XML v2.0 tree in place.

        Args:
            root: Root element of the transformed XML v2.0 tree.

        Returns:
            Tuple of (same root element, enrichment report).

        Raises:
            EnricherError: If a rule raises an unexpected exception.
        """
        self._report = EnrichmentReport()

        try:
            self._fix_missing_body(root)
            self._fix_nested_titlegroups(root)
            self._fix_correlated_numbers(root)
            self._fix_where_lists(root)
        except EnricherError:
            raise
        except Exception as exc:
            logger.error("Enrichment failed: %s", exc, exc_info=True)
            raise EnricherError(f"Enrichment failed: {exc}") from exc

        logger.info(
            "Enrichment complete: %d fixes applied %s",
            self._report.total_fixes,
            self._report.by_rule(),
        )
        return root, self._report

    def get_statistics(self) -> Dict[str, Any]:
        """Return enrichment statistics as a plain dict (for pipeline state)."""
        return self._report.to_dict()

    # -----------------------------------------------------------------------
    # Rule 1: Missing <body> inside level-N / appendix elements
    # -----------------------------------------------------------------------

    def _fix_missing_body(self, root: etree._Element) -> None:
        """
        Ensure every structural element that has non-titlegroup content
        has that content wrapped inside a <body> element.

        Well-formed level element:
            <level-2>
              <titlegroup>...</titlegroup>   <!-- optional -->
              <body>                         <!-- required when content exists -->
                <p>...</p>
                <level-3>...</level-3>
              </body>
            </level-2>

        If stray children exist outside <body>, they are wrapped in one.
        """
        for elem in root.iter():
            tag = _local(elem.tag)
            if tag not in STRUCTURAL_TAGS:
                continue

            titlegroup: Optional[etree._Element] = None
            body: Optional[etree._Element] = None
            stray: List[etree._Element] = []

            for child in elem:
                ctag = _local(child.tag)
                if ctag == "titlegroup":
                    titlegroup = child
                elif ctag == "body":
                    body = child
                else:
                    stray.append(child)

            # Already well-formed or genuinely empty — nothing to do
            if body is not None or not stray:
                continue

            # Build <body> and move stray children into it
            new_body = etree.Element(f"{{{NS}}}body")

            insert_at = (
                list(elem).index(titlegroup) + 1
                if titlegroup is not None
                else len(elem)
            )

            for child in stray:
                elem.remove(child)
                new_body.append(child)

            elem.insert(insert_at, new_body)

            elem_id = elem.get("id", "(no id)")
            self._record_fix(
                "missing_body",
                tag,
                elem_id,
                f"Wrapped {len(stray)} stray children in <body>",
            )
            logger.debug("Fixed missing <body> in <%s id='%s'>", tag, elem_id)

    # -----------------------------------------------------------------------
    # Rule 2: Nested <titlegroup> elements
    # -----------------------------------------------------------------------

    def _fix_nested_titlegroups(self, root: etree._Element) -> None:
        """
        Flatten nested <titlegroup> elements.

        A <titlegroup> inside another <titlegroup> is invalid per ICC schema.
        The inner titlegroup's children are lifted into the outer one and the
        inner wrapper is removed. Repeated until no nesting remains.
        """
        changed = True
        while changed:
            changed = False
            for tg in root.iter(f"{{{NS}}}titlegroup"):
                inner_list = tg.findall(f"{{{NS}}}titlegroup")
                if not inner_list:
                    continue
                for inner in inner_list:
                    idx = list(tg).index(inner)
                    for i, child in enumerate(list(inner)):
                        inner.remove(child)
                        tg.insert(idx + i, child)
                    tg.remove(inner)
                    changed = True

                    parent = tg.getparent()
                    parent_id = (
                        parent.get("id", "(no id)") if parent is not None else "(root)"
                    )
                    self._record_fix(
                        "nested_titlegroup",
                        "titlegroup",
                        parent_id,
                        "Flattened nested <titlegroup>",
                    )
                    logger.debug(
                        "Flattened nested <titlegroup> in element id='%s'", parent_id
                    )

    # -----------------------------------------------------------------------
    # Rule 3: Correlated numbers inside <number> text
    # -----------------------------------------------------------------------

    def _fix_correlated_numbers(self, root: etree._Element) -> None:
        """
        Split combined number+correlated-number text inside <number> elements.

        Pattern: "802.1 (E802.1)"  or  "802.1 [E802.1]"
        Result:  <number>802.1</number>
                 <correlated-number>E802.1</correlated-number>
        """
        for num_elem in list(root.iter(f"{{{NS}}}number")):
            text = (num_elem.text or "").strip()
            if not text:
                continue

            match = _CORRELATED_RE.match(text)
            if not match:
                continue

            primary, correlated = match.group(1), match.group(2)

            # Update the <number> text in place
            num_elem.text = primary

            # Insert <correlated-number> immediately after <number>
            parent = num_elem.getparent()
            if parent is None:
                continue

            idx = list(parent).index(num_elem)
            corr_elem = etree.Element(f"{{{NS}}}correlated-number")
            corr_elem.text = correlated
            parent.insert(idx + 1, corr_elem)

            grandparent = parent.getparent()
            gp_id = (
                grandparent.get("id", "(no id)")
                if grandparent is not None
                else "(root)"
            )
            self._record_fix(
                "correlated_number",
                "number",
                gp_id,
                f"Split '{text}' → <number>{primary}</number>"
                f"<correlated-number>{correlated}</correlated-number>",
            )
            logger.debug("Split correlated number '%s' in id='%s'", text, gp_id)

    # -----------------------------------------------------------------------
    # Rule 4: Where-list conversion
    # -----------------------------------------------------------------------

    def _fix_where_lists(self, root: etree._Element) -> None:
        """
        Convert where-list markup to ICC v2 <where-list> / <where-list-item>.

        Case A: <ul type="where"> already flagged by the transformer
                → rename container, rename <li> to <where-list-item>

        Case B: <p> whose text starts with "where:" immediately followed
                by a <ul> or <ol>
                → remove the paragraph, convert the list to <where-list>
        """
        self._convert_flagged_where_lists(root)
        self._detect_paragraph_where_lists(root)

    def _convert_flagged_where_lists(self, root: etree._Element) -> None:
        """Convert <ul type="where"> → <where-list>."""
        for ul in list(root.iter(f"{{{NS}}}ul")):
            if ul.get("type") != "where":
                continue

            parent = ul.getparent()
            if parent is None:
                continue

            idx = list(parent).index(ul)
            wl = _build_where_list_from_ul(ul)
            parent.remove(ul)
            parent.insert(idx, wl)

            parent_id = parent.get("id", "(no id)")
            self._record_fix(
                "where_list",
                "where-list",
                parent_id,
                "Converted <ul type='where'> to <where-list>",
            )
            logger.debug("Converted flagged where-list in id='%s'", parent_id)

    def _detect_paragraph_where_lists(self, root: etree._Element) -> None:
        """
        Detect <p>where:</p> immediately followed by a <ul>/<ol> and convert.
        Operates on every container element; re-scans after each change so
        adjacent patterns are not missed.
        """
        for parent in root.iter():
            changed = True
            while changed:
                changed = False
                children = list(parent)
                for i, child in enumerate(children[:-1]):
                    next_child = children[i + 1]
                    if (
                        _local(child.tag) == "p"
                        and _is_where_paragraph(child)
                        and _local(next_child.tag) in ("ul", "ol")
                        and next_child.get("type") != "where"  # not already handled
                    ):
                        idx_p = list(parent).index(child)
                        parent.remove(child)
                        parent.remove(next_child)
                        wl = _build_where_list_from_ul(next_child)
                        parent.insert(idx_p, wl)

                        parent_id = parent.get("id", "(no id)")
                        self._record_fix(
                            "where_list",
                            "where-list",
                            parent_id,
                            "Detected 'where:' paragraph + list → <where-list>",
                        )
                        logger.debug(
                            "Converted 'where:' paragraph where-list in id='%s'",
                            parent_id,
                        )
                        changed = True
                        break

    # -----------------------------------------------------------------------
    # Internal helpers
    # -----------------------------------------------------------------------

    def _record_fix(
        self, rule: str, tag: str, elem_id: str, description: str
    ) -> None:
        self._report.fixes_applied.append(
            EnrichmentFix(
                rule=rule,
                element_tag=tag,
                element_id=elem_id,
                description=description,
            )
        )


# ---------------------------------------------------------------------------
# Module-level helpers
# ---------------------------------------------------------------------------

def _local(tag: str) -> str:
    """Strip Clark-notation namespace: '{ns}name' → 'name'."""
    if tag and tag.startswith("{"):
        return tag.split("}", 1)[1]
    return tag


def _is_where_paragraph(p_elem: etree._Element) -> bool:
    """Return True if all text in the <p> starts with 'where:' (case-insensitive)."""
    text = "".join(p_elem.itertext()).strip().lower()
    return text.startswith("where:")


def _build_where_list_from_ul(ul: etree._Element) -> etree._Element:
    """
    Build a <where-list> from a <ul> or <ol> element.

    Each <li> becomes a <where-list-item>. If the <li> has block children
    they are moved as-is; if it only has inline text a <p> wrapper is added.
    """
    wl = etree.Element(f"{{{NS}}}where-list")
    # Preserve any id attribute
    if ul.get("id"):
        wl.set("id", ul.get("id"))

    for li in ul:
        if _local(li.tag) != "li":
            continue
        wli = etree.SubElement(wl, f"{{{NS}}}where-list-item")

        block_children = [c for c in li if _local(c.tag) not in ("", None)]
        if block_children:
            for child in list(li):
                li.remove(child)
                wli.append(child)
        else:
            # Inline-only <li> — wrap text in <p>
            p = etree.SubElement(wli, f"{{{NS}}}p")
            p.text = li.text or ""
            if li.tail:
                p.tail = li.tail

    return wl


# ---------------------------------------------------------------------------
# Convenience function
# ---------------------------------------------------------------------------

def enrich_xml(
    root: etree._Element,
) -> Tuple[etree._Element, EnrichmentReport]:
    """Enrich an XML v2.0 tree in place and return (root, report)."""
    return XMLEnricher().enrich(root)
