"""
XML Transformer Module - ICC XML 2.0 Standard Compliant

Stage 4 of the conversion pipeline: Transform source XML v1.0 to XML v2.0.

This module implements the complete ICC XML 2.0 standard as defined in
ICC_XML2_Agent_Standard.md. It creates the proper document skeleton and
transforms all content according to the standard rules.

Key Features:
- Builds complete <publication><volume> skeleton
- Creates required <metadata> section
- Proper <frontmatter>, <body>, <backmatter> structure
- CALS table transformations
- Titlegroup construction
- Change tracking support
"""

import copy
import re
from typing import Optional, Dict, Any, List
from pathlib import Path
from lxml import etree

from app.core.logging import get_logger
from app.models import CINode, NodeType
from app.utils.id_transformer import IDTransformer
from app.utils.skeleton_builder import SkeletonBuilder
from app.utils.metadata_extractor import MetadataExtractor
from app.utils.titlegroup_builder import TitlegroupBuilder
from app.utils.table_transformer import TableTransformer
from app.utils.change_tracker import ChangeTracker

logger = get_logger(__name__)


class TransformerError(Exception):
    """Exception raised when transformation fails."""
    pass


class XMLTransformer:
    """
    Transforms source XML v1.0 to ICC-compliant XML v2.0.
    
    Implements complete ICC_XML2_Agent_Standard.md:
    - Section 3: Document Skeleton
    - Section 5: Metadata
    - Section 6: Structural Transformation
    - Section 7: Frontmatter
    - Section 8: Tables (CALS)
    - Section 13: Change Tracking
    """
    
    # ICC XML 2.0 namespace (per standard Section 2)
    ICC_NAMESPACE = "https://schema.iccsafe.org/book/schema/1.0"
    XML_V2_NAMESPACE = ICC_NAMESPACE  # Alias for consistency with code

    # ePub namespace used in v1.0 source — must be stripped from output
    EPUB_NS = "http://www.idpf.org/2007/ops"

    # Required namespaces per standard Section 2
    NAMESPACES = {
        None: ICC_NAMESPACE,  # Default namespace
        'xsi': 'http://www.w3.org/2001/XMLSchema-instance',
        'm': 'http://www.w3.org/1998/Math/MathML',
    }
    
    def __init__(self, source_file_name: Optional[str] = None):
        """
        Initialize transformer.
        
        Args:
            source_file_name: Original source filename for metadata extraction
        """
        self.source_file_name = source_file_name
        self.skeleton_builder = SkeletonBuilder()
        self.metadata_extractor = MetadataExtractor()
        self.titlegroup_builder = TitlegroupBuilder()
        self.table_transformer = TableTransformer(
            copy_inline_content=lambda src, v2: self._copy_inline_content(src, v2)
        )
        self.change_tracker = None  # Will be initialized with publication ID
        self.id_transformer = IDTransformer()
        
        self.element_count = 0
        self.transformed_ids = {}  # Map old IDs to new IDs
        self.metadata = {}  # Extracted metadata
        # Counter for broken/missing relocated-to IDs (per §16.3 of standard).
        # Reset per-transform() call.
        self._relocated_to_counter = 0
    
    def transform(self, root_node: CINode) -> etree._Element:
        """
        Transform CI tree to XML v2.0 root element.
        
        Args:
            root_node: Root of classified CI tree
            
        Returns:
            Root lxml element for XML v2.0
            
        Raises:
            TransformerError: If transformation fails
        """
        logger.info("Starting transformation to XML v2.0")
        
        # Reset state
        self.element_count = 0
        self.transformed_ids = {}
        self._relocated_to_counter = 0
        
        # Create root element based on classification
        root_element = self._transform_node(root_node)
        
        logger.info(f"Transformation complete: {self.element_count} elements created")
        return root_element
    
    def _transform_node(self, node: CINode, parent: Optional[etree._Element] = None) -> etree._Element:
        """
        Transform a single CI node to XML v2.0 element.
        
        Args:
            node: CI node to transform
            parent: Parent XML element (None for root)
            
        Returns:
            Transformed XML element
        """
        # Determine target element name
        element_name = self._get_target_element_name(node)
        
        # Create element with namespace
        element = etree.Element(
            f"{{{self.XML_V2_NAMESPACE}}}{element_name}",
            nsmap=self.NAMESPACES if parent is None else None
        )
        
        self.element_count += 1
        
        # Transform and set ID
        if node.source_attrs and 'id' in node.source_attrs:
            old_id = node.source_attrs['id']
            new_id = self.id_transformer.transform(old_id)
            element.set('id', new_id)
            self.transformed_ids[old_id] = new_id
            logger.debug(f"Transformed ID: {old_id} → {new_id}")
        
        # Copy other relevant attributes (except id which was already handled)
        if node.source_attrs:
            for attr_name, attr_value in node.source_attrs.items():
                if attr_name not in ['id', 'class']:  # Skip id (handled) and class (not in v2.0)
                    element.set(attr_name, attr_value)
        
        # Set classification attributes
        self._set_classification_attributes(element, node)
        
        # Handle content based on node type
        if node.node_type == NodeType.METADATA and node.title_info:
            # Add title element as direct child
            self._add_title_element(element, node)
        
        elif node.node_type == NodeType.STRUCTURAL and node.title_info:
            # Structural elements with title info get title as first child
            self._add_title_element(element, node)
        
        elif node.node_type == NodeType.INLINE:
            # Add text content for inline elements
            if node.text_content:
                element.text = node.text_content
        
        elif node.node_type == NodeType.IMAGE:
            # Handle image element
            self._transform_image(element, node)
        
        elif node.node_type == NodeType.TABLE:
            # Handle table element
            self._transform_table(element, node)
        
        elif node.node_type == NodeType.LIST:
            # Handle list element
            self._transform_list(element, node)
        
        # Transform children
        for child in node.children:
            child_element = self._transform_node(child, parent=element)
            element.append(child_element)
        
        return element
    
    def _get_target_element_name(self, node: CINode) -> str:
        """
        Get the target XML v2.0 element name for a node.
        
        Args:
            node: CI node
            
        Returns:
            Element name (e.g., 'level-1', 'title', 'p')
        """
        # Use classified target element if available
        if node.target_element:
            return node.target_element
        
        # Fallback based on node type
        if node.node_type == NodeType.STRUCTURAL:
            # Default structural elements to level-2
            return 'level-2'
        
        elif node.node_type == NodeType.METADATA:
            # Title/heading elements
            return 'title'
        
        elif node.node_type == NodeType.INLINE:
            # Map common inline elements
            inline_map = {
                'em': 'emphasis',
                'strong': 'strong',
                'i': 'emphasis',
                'b': 'strong',
                'span': 'inline',
                'a': 'link',
            }
            return inline_map.get(node.source_tag, 'inline')
        
        elif node.node_type == NodeType.LIST:
            return 'list'
        
        elif node.node_type == NodeType.LIST_ITEM:
            return 'list-item'
        
        elif node.node_type == NodeType.TABLE:
            return 'table'
        
        elif node.node_type == NodeType.IMAGE:
            return 'image'
        
        else:
            # Default to paragraph
            return 'p'
    
    def _set_classification_attributes(self, element: etree._Element, node: CINode):
        """
        Set classification attributes on element.
        
        Args:
            element: XML element
            node: CI node with classification data
        """
        # Set role attribute
        if node.role:
            element.set('role', node.role)
        
        # Set disp_level attribute
        if node.disp_level:
            element.set('disp-level', node.disp_level)
        
        # Set list type
        if node.list_type:
            element.set('list-type', str(node.list_type.value) if hasattr(node.list_type, 'value') else str(node.list_type))
        
        # Set table role
        if node.table_role:
            element.set('table-role', str(node.table_role.value) if hasattr(node.table_role, 'value') else str(node.table_role))
    
    def _add_title_element(self, parent: etree._Element, node: CINode):
        """
        Add title element with label, number, and title text.
        
        Args:
            parent: Parent element
            node: CI node with title info
        """
        if not node.title_info:
            return
        
        # Create title wrapper
        title_elem = etree.SubElement(parent, f"{{{self.XML_V2_NAMESPACE}}}title")
        
        # Add label (e.g., "CHAPTER")
        if node.title_info.label:
            label_elem = etree.SubElement(title_elem, f"{{{self.XML_V2_NAMESPACE}}}label")
            label_elem.text = node.title_info.label
        
        # Add number (e.g., "8")
        if node.title_info.number:
            num_elem = etree.SubElement(title_elem, f"{{{self.XML_V2_NAMESPACE}}}num")
            num_elem.text = node.title_info.number
        
        # Add title text
        if node.title_info.title:
            title_text_elem = etree.SubElement(title_elem, f"{{{self.XML_V2_NAMESPACE}}}title-text")
            title_text_elem.text = node.title_info.title
        
        # Add correlated number if present
        if node.title_info.correlated_number:
            corr_elem = etree.SubElement(title_elem, f"{{{self.XML_V2_NAMESPACE}}}correlated-num")
            corr_elem.text = node.title_info.correlated_number
    
    def _transform_image(self, element: etree._Element, node: CINode):
        """
        Transform image element.
        
        Args:
            element: Image element
            node: CI node
        """
        # Get image source from attributes
        if node.source_attrs:
            if 'src' in node.source_attrs:
                element.set('src', node.source_attrs['src'])
            
            if 'alt' in node.source_attrs:
                element.set('alt', node.source_attrs['alt'])
            
            if 'width' in node.source_attrs:
                element.set('width', node.source_attrs['width'])
            
            if 'height' in node.source_attrs:
                element.set('height', node.source_attrs['height'])
    
    def _transform_table(self, element: etree._Element, node: CINode):
        """
        Transform table element.
        
        Args:
            element: Table element
            node: CI node
        """
        # Tables are transformed recursively with their children
        # The table-role attribute is already set by _set_classification_attributes
        pass
    
    def _transform_list(self, element: etree._Element, node: CINode):
        """
        Transform list element.
        
        Args:
            element: List element
            node: CI node
        """
        # Lists are transformed recursively with their children
        # The list-type attribute is already set by _set_classification_attributes
        pass
    
    def transform_and_update_references(self, root_node: CINode) -> etree._Element:
        """
        Transform CI tree and update all ID references.
        
        This performs a two-pass transformation:
        1. Transform the tree and build ID mapping
        2. Update all rid attributes to use new IDs
        
        Args:
            root_node: Root of classified CI tree
            
        Returns:
            Root XML v2.0 element with updated references
        """
        # First pass: transform tree
        root_element = self.transform(root_node)
        
        # Second pass: update all references
        self._update_references(root_element)
        
        return root_element
    
    def _update_references(self, root: etree._Element):
        """
        Update all rid attributes to use transformed IDs.
        
        Args:
            root: Root XML element
        """
        updated_count = 0
        
        # Find all elements with rid attribute
        for elem in root.iter():
            if 'rid' in elem.attrib:
                old_rid = elem.get('rid')
                
                # Transform the rid
                if old_rid in self.transformed_ids:
                    new_rid = self.transformed_ids[old_rid]
                elif re.search(r'V\d+\.\d+', old_rid):
                    # Already V-notation — no transformation needed
                    new_rid = old_rid
                else:
                    # Transform even if not in map (handles edge cases)
                    new_rid = self.id_transformer.transform(old_rid)
                
                elem.set('rid', new_rid)
                updated_count += 1
                logger.debug(f"Updated rid: {old_rid} → {new_rid}")
        
        logger.info(f"Updated {updated_count} rid attributes")
    
    # Characters that must be preserved as XML numeric entity references.
    # lxml converts &#xNNNN; → Unicode on parse and emits the bare char on
    # serialise; this table restores them so the output matches the source.
    _ENTITY_RESTORE: Dict[str, str] = {
        "′": "&#x2032;",   # ′  PRIME (feet)
        "″": "&#x2033;",   # ″  DOUBLE PRIME (inches)
        " ": "&#x00A0;",   # non-breaking space
        "–": "&#x2013;",   # – EN DASH
        "—": "&#x2014;",   # — EM DASH
    }

    @classmethod
    def _restore_entities(cls, xml_text: str) -> str:
        """Replace Unicode chars that should stay as XML entity references."""
        for char, entity in cls._ENTITY_RESTORE.items():
            xml_text = xml_text.replace(char, entity)
        return xml_text

    def to_xml_string(
        self,
        root_element: etree._Element,
        pretty_print: bool = True,
        xml_declaration: bool = False,
    ) -> str:
        """
        Convert XML element to string.
        
        Args:
            root_element: Root XML element
            pretty_print: Format with indentation
            xml_declaration: Include XML declaration (Note: cannot use with unicode encoding)
            
        Returns:
            XML as string
        """
        if xml_declaration:
            # Convert to bytes first with declaration, then decode
            xml_bytes = etree.tostring(
                root_element,
                pretty_print=pretty_print,
                xml_declaration=True,
                encoding='utf-8',
            )
            return self._restore_entities(xml_bytes.decode('utf-8'))
        else:
            return self._restore_entities(etree.tostring(
                root_element,
                pretty_print=pretty_print,
                xml_declaration=False,
                encoding='unicode',
            ))
    
    def to_xml_bytes(
        self,
        root_element: etree._Element,
        pretty_print: bool = True,
        xml_declaration: bool = True,
    ) -> bytes:
        """
        Convert XML element to bytes.
        
        Args:
            root_element: Root XML element
            pretty_print: Format with indentation
            xml_declaration: Include XML declaration
            
        Returns:
            XML as bytes
        """
        xml_bytes = etree.tostring(
            root_element,
            pretty_print=pretty_print,
            xml_declaration=xml_declaration,
            encoding='utf-8',
        )
        return self._restore_entities(xml_bytes.decode('utf-8')).encode('utf-8')

    def save_to_file(
        self,
        root_element: etree._Element,
        output_path: Path,
        pretty_print: bool = True,
    ):
        """
        Save XML v2.0 to file.
        
        Args:
            root_element: Root XML element
            output_path: Output file path
            pretty_print: Format with indentation
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        xml_bytes = etree.tostring(
            root_element,
            pretty_print=pretty_print,
            xml_declaration=True,
            encoding='utf-8',
        )
        restored = self._restore_entities(xml_bytes.decode('utf-8'))
        output_path.write_text(restored, encoding='utf-8')

        logger.info(f"Saved XML v2.0 to {output_path}")
    
    def get_statistics(self) -> Dict[str, Any]:
        """
        Get transformation statistics.
        
        Returns:
            Dictionary with statistics
        """
        return {
            'total_elements': self.element_count,
            'transformed_ids': len(self.transformed_ids),
        }


    # ==========================================================================
    # NEW SOURCE-DRIVEN TRANSFORMATION PATH (transform_v2)
    # Fixes all structural issues identified in session 8 analysis:
    #   - Builds proper <publication>/<volume> skeleton
    #   - Routes content into frontmatter / body correctly
    #   - Produces CALS tables, proper titlegroups, inline mapping
    #   - Strips ePub namespace attributes
    #   - Preserves full text content via source XML walk
    # Old transform() / transform_and_update_references() are kept intact
    # so existing unit tests continue to pass.
    # ==========================================================================

    def transform_v2(
        self,
        source_tree: etree._ElementTree,
        classified_tree: CINode,
    ) -> etree._Element:
        """
        Transform source XML v1.0 to ICC-compliant XML v2.0.

        This is the correct production path.  It walks the *source* XML tree
        directly (preserving all text/inline content) and uses the classified
        CI tree only as a classification lookup.

        Args:
            source_tree: Parsed lxml ElementTree of source XML v1.0
            classified_tree: Classified CI tree (AI output)

        Returns:
            Root <publication> element
        """
        logger.info("Starting transform_v2 (source-driven path)")

        source_root = source_tree.getroot()

        # Reset tracking state
        self.element_count = 0
        self.transformed_ids = {}

        # Build classification map: source_id → CINode
        cls_map = self._build_classification_map(classified_tree)

        # Resolve pub_id first so the extractor can use it for derived metadata.
        # (AISC-style sources store the ID on section.volume, not the root element.)
        raw_pub_id = self._extract_pub_id_from_source(source_root)
        if raw_pub_id:
            source_root.set("id", raw_pub_id)  # let extractor find it via root.get('id')

        # Extract metadata from source (uses root id attribute set above when available)
        metadata = self.metadata_extractor.extract_from_source(
            source_root, self.source_file_name
        )

        # Ensure publication-id uses V-notation, not P-notation
        pub_id = metadata.get("publication-id") or raw_pub_id or "UNKNOWN"
        pub_id = self._normalise_pub_id(pub_id)
        metadata["publication-id"] = pub_id
        self._current_pub_id = pub_id

        # Re-derive metadata fields from the normalised pub_id so that
        # abbreviation, year, and schematron-ruleset are always accurate.
        if pub_id and pub_id != "UNKNOWN":
            abbrev_match = re.match(r'^([A-Za-z]+)', pub_id)
            if abbrev_match:
                metadata["publication-abbrev"] = abbrev_match.group(1)

            year_match = re.search(r'(20\d{2})', pub_id)
            if year_match:
                metadata["year"] = year_match.group(1)

            # Determine schematron ruleset from abbreviation (§5.2)
            abbrev = metadata.get("publication-abbrev", "").upper()
            _STANDARDS = {
                'AISC', 'ASCE', 'ASTM', 'AWS', 'ACI', 'NFPA',
                'ANCRWBM', 'ANSI', 'ASHRAE', 'SMACNA', 'UL',
            }
            # California and other US state codes (prefix = 2-letter state abbrev)
            _STATE_PREFIXES = ('CA', 'NY', 'TX', 'FL', 'IL', 'OH', 'PA', 'GA')
            if abbrev in _STANDARDS:
                metadata["schematron-ruleset"] = "Standards"
            elif any(abbrev.startswith(sp) for sp in _STATE_PREFIXES):
                metadata["schematron-ruleset"] = "Custom State"
            elif pub_id.startswith('I') and len(pub_id) > 1 and pub_id[1].isupper():
                metadata["schematron-ruleset"] = "I-Code"

            parent = re.sub(r'V\d+\.\d+', 'V1.0', pub_id)
            metadata["parent-document"] = parent

        volume_title = self.metadata_extractor.generate_volume_title(source_root, metadata)

        # Build skeleton: <publication><volume><metadata><titlegroup><frontmatter>
        # NOTE: <body> is NOT a child of <volume> per XSD; <level-1> elements go
        # directly under <volume> after <frontmatter>.
        root = self.skeleton_builder.build_complete_skeleton(
            pub_id,
            volume_number=1,
            metadata=metadata,
            volume_title=volume_title,
        )

        NS = self.ICC_NAMESPACE
        volume = root.find(f"{{{NS}}}volume")
        frontmatter = volume.find(f"{{{NS}}}frontmatter")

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

        # Update all rid references to use V-notation IDs
        self._update_references(root)

        # Final cleanup pass: remove empty <p/> elements, supply fallback
        # titles for placeholder <title/>, etc. These keep the output
        # XSD-/Schematron-compliant.
        self._post_process_cleanup(root)

        level1_count = len([c for c in volume if self._local_tag(c.tag) == "level-1"])
        logger.info(
            f"transform_v2 complete: pub_id={pub_id}, "
            f"frontmatter_children={len(frontmatter)}, level-1_count={level1_count}"
        )
        return root

    # ---------- helpers for transform_v2 ----------

    def _local_tag(self, tag: str) -> str:
        """Strip XML namespace from a tag name.

        Returns an empty string for non-element nodes (comments,
        processing instructions) whose .tag is a Cython callable rather
        than a string.
        """
        if not isinstance(tag, str):
            return ""
        return tag.split("}", 1)[1] if "}" in tag else tag

    def _build_classification_map(self, root_node: CINode) -> Dict[str, CINode]:
        """Return {source_id: CINode} for all nodes that have a source id."""
        result: Dict[str, CINode] = {}

        def _walk(node: CINode) -> None:
            src_id = node.source_attrs.get("id")
            if src_id:
                result[src_id] = node
            for child in node.children:
                _walk(child)

        _walk(root_node)
        return result

    def _normalise_pub_id(self, raw_id: str) -> str:
        """Convert P-notation IDs to V-notation publication IDs (no _VoN suffix).

        Accepts mixed-case abbreviation prefixes (e.g. ``IRCComm2021P1``) — the
        prefix must begin with an uppercase letter but may continue with any
        mix of letters/digits (e.g. ``IRCComm``).
        """
        # Already V-notation: IBC2024V1.0  →  keep as-is (strip _VoN if present)
        v_match = re.match(r"^([A-Z][A-Za-z0-9]*V\d+\.\d+)", raw_id)
        if v_match:
            return v_match.group(1)
        # P-notation with trailing rest: AISC90220W2019P1_xxx  →  AISC90220W2019V1.0
        p_rest = re.match(r"^([A-Z][A-Za-z0-9]*?\d{4}[A-Za-z]?\d*)P(\d+)_", raw_id)
        if p_rest:
            return f"{p_rest.group(1)}V{p_rest.group(2)}.0"
        # P-notation bare: AISC90220W2019P1  →  AISC90220W2019V1.0
        p_bare = re.match(r"^([A-Z][A-Za-z0-9]*?\d{4}[A-Za-z]?\d*)P(\d+)$", raw_id)
        if p_bare:
            return f"{p_bare.group(1)}V{p_bare.group(2)}.0"
        return raw_id

    # Mapping from source-id token → schematron-required level-1 role.
    # Tokens are matched case-insensitively as suffixes/segments of the id
    # (e.g. ``_Pt01`` → ``part``).
    _ID_ROLE_HINTS = (
        ("_pt", "part"),
        ("_part", "part"),
        ("_ch", "chapter"),
        ("_chap", "chapter"),
        ("_chapter", "chapter"),
        ("_app", "appendix"),
        ("_appendix", "appendix"),
        ("_ref", "references"),
        ("_references", "references"),
        ("_bibliography", "references"),
        ("_errata", "errata"),
    )

    def _infer_level1_role_from_id(self, src_id: Optional[str]) -> Optional[str]:
        """Guess a level-1 ``role`` from the source id.

        Schematron requires every <level-1> to carry one of:
        chapter / part / references / appendix / errata. When the classifier
        does not provide a role and the source @class doesn't say either,
        fall back to id-based heuristics so we don't emit role-less level-1s.
        Defaults to ``"chapter"`` because that is the overwhelmingly common
        case in code publications.
        """
        if not src_id:
            return "chapter"
        lid = src_id.lower()
        for needle, role in self._ID_ROLE_HINTS:
            if needle in lid:
                return role
        return "chapter"

    # ------------------------------------------------------------------
    # Post-process cleanup (run after the whole tree is built)
    # ------------------------------------------------------------------

    # Map a section id substring to a fallback title for placeholder
    # <titlegroup><title/></titlegroup> recovery.
    _FALLBACK_TITLE_BY_ID = (
        ("_titlepage", "Title Page"),
        ("_copyrightpage", "Copyright Page"),
        ("_copyright_page", "Copyright Page"),
        ("_dedication", "Dedication"),
        ("_preface", "Preface"),
        ("_foreword", "Foreword"),
        ("_introduction", "Introduction"),
        ("_acknowledgements", "Acknowledgements"),
        ("_acknowledgments", "Acknowledgments"),
        ("_legalnotice", "Legal Notice"),
        ("_frontmatter", "Front Matter"),
        ("_backmatter", "Back Matter"),
        ("_toc", "Table of Contents"),
    )

    def _post_process_cleanup(self, root: etree._Element) -> None:
        """Run a few cleanup passes on the finished tree.

        - Provide a fallback <title> text for empty placeholders so the
          document satisfies the schematron "label, number or title must
          contain non-whitespace text" rule.
        - Remove empty <p/> elements that have no text and no children.
        """
        NS = self.ICC_NAMESPACE

        # 1) Fallback titles for empty <title/> placeholders inside <section>
        # / <level-N> elements.
        for title in root.iter(f"{{{NS}}}title"):
            if (title.text or "").strip():
                continue
            if len(title) > 0:
                continue
            tg = title.getparent()
            if tg is None or self._local_tag(tg.tag) != "titlegroup":
                continue
            host = tg.getparent()
            if host is None:
                continue
            # If the titlegroup has a non-empty number/label, leave title empty
            # (the schematron rule "label, number or title must contain text"
            # is satisfied by the other element).
            sibling_has_text = any(
                self._local_tag(c.tag) in ("label", "number") and (c.text or "").strip()
                for c in tg
            )
            if sibling_has_text:
                continue
            fallback = self._derive_fallback_title(host)
            if fallback:
                title.text = fallback

        # 2) Drop truly empty <p/> elements (no text, no children, no tail).
        # Run multiple passes because removing one empty <p> may expose
        # another. Keep <p> elements that have meaningful attributes
        # (e.g. role) so we do not silently drop intentional placeholders.
        for _ in range(3):
            removed_any = False
            for p in list(root.iter(f"{{{NS}}}p")):
                if (p.text or "").strip():
                    continue
                if len(p) > 0:
                    continue
                # Preserve <p> with attributes that influence rendering
                if any(k for k in p.attrib if k not in ("id",)):
                    continue
                parent = p.getparent()
                if parent is None:
                    continue
                # Schema requires <note>, <legalnotice>, <entry>, etc. to
                # have ≥1 child. Don't drop the last <p> in those parents.
                parent_local = self._local_tag(parent.tag)
                if parent_local in (
                    "note", "legalnotice", "vardesc", "var-def",
                    "entry", "table-note", "footnote",
                ):
                    siblings = [
                        c for c in parent
                        if self._local_tag(c.tag) in ("p", "ul", "ol")
                        and c is not p
                    ]
                    if not siblings:
                        continue
                parent.remove(p)
                removed_any = True
            if not removed_any:
                break

    def _derive_fallback_title(self, host: etree._Element) -> Optional[str]:
        """Pick a default title for a parent section/level whose <title> is empty.

        Strategy:
          1. Match the host @id against well-known substrings.
          2. Fall back to the host's local tag, e.g. "appendix" → "Appendix".
        """
        if host is None:
            return None
        host_id = host.get("id") or ""
        lid = host_id.lower()
        for needle, label in self._FALLBACK_TITLE_BY_ID:
            if needle in lid:
                return label
        # Generic last-resort: use the host's local tag, e.g. "appendix"
        local = self._local_tag(host.tag)
        if local.startswith("level-"):
            return None  # leave numeric levels alone — they carry numbers
        if local:
            return local.replace("-", " ").title()
        return None

    def _extract_pub_id_from_source(self, source_root: etree._Element) -> Optional[str]:
        """Find the publication ID by looking for a section.volume with an id attr."""
        for elem in source_root.iter():
            if self._local_tag(elem.tag) == "section":
                classes = (elem.get("class") or "").split()
                if "volume" in classes and elem.get("id"):
                    return elem.get("id")
        return None

    def _find_source_section_by_class(
        self, root: etree._Element, class_name: str
    ) -> Optional[etree._Element]:
        """Return the first <section> element that has *class_name* in its class list."""
        for elem in root.iter():
            if self._local_tag(elem.tag) == "section":
                if class_name in (elem.get("class") or "").split():
                    return elem
        return None

    def _find_all_source_frontmatter(
        self, source_root: etree._Element
    ) -> List[etree._Element]:
        """Return all <section class="frontmatter"> direct children of the volume."""
        volume = self._find_source_section_by_class(source_root, "volume")
        container = volume
        if container is None:
            # Fallback: look for <body> tag in source_root (XHTML bridge case)
            for elem in source_root.iter():
                if self._local_tag(elem.tag) == "body":
                    container = elem
                    break
        if container is None:
            container = source_root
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
        container = volume
        if container is None:
            for elem in source_root.iter():
                if self._local_tag(elem.tag) == "body":
                    container = elem
                    break
        if container is None:
            container = source_root
        for child in container:
            if self._local_tag(child.tag) == "section":
                if "backmatter" in (child.get("class") or "").split():
                    return child
        return None

    def _find_body_sections(self, source_root: etree._Element) -> List[etree._Element]:
        """
        Return direct children of the volume <section> that are body content
        (i.e. not frontmatter or backmatter sections).
        """
        volume = self._find_source_section_by_class(source_root, "volume")
        container = volume
        if container is None:
            # Fallback: look for <body> tag in source_root (XHTML bridge case)
            for elem in source_root.iter():
                if self._local_tag(elem.tag) == "body":
                    container = elem
                    break
        if container is None:
            container = source_root
        results = []
        for child in container:
            if self._local_tag(child.tag) != "section":
                continue
            classes = (child.get("class") or "").split()
            if "frontmatter" in classes or "backmatter" in classes:
                continue
            results.append(child)
        return results

    def _process_frontmatter(
        self,
        src_fm: etree._Element,
        v2_fm: etree._Element,
        cls_map: Dict[str, CINode],
        pub_id: str,
        v2_volume: Optional[etree._Element] = None,
    ) -> None:
        """Route source frontmatter children into the v2 <frontmatter> element.

        XSD requires strict child order in <frontmatter>:
          titlepage → copyright-page → publisher-note → preface → section → foreword → toc
        We use two passes: first pass adds <copyright-page>, second adds all sections.

        Chapters nested inside source frontmatter (common in AISC publications) are
        redirected to <volume> as <level-1> elements when v2_volume is provided.
        """
        NS = self.ICC_NAMESPACE

        def _is_toc(child: etree._Element) -> bool:
            return any(
                self._local_tag(c.tag) == "nav"
                and ("table_of_contents" in (c.get("class") or "")
                     or c.get(f"{{{self.EPUB_NS}}}type") == "toc")
                for c in child
            )

        def _fm_section_id(child: etree._Element, sec: etree._Element) -> None:
            src_id = child.get("id")
            if src_id:
                new_id = self.id_transformer.transform(src_id)
                sec.set("id", new_id)
                self.transformed_ids[src_id] = new_id
            else:
                self.element_count += 1
                sec.set("id", f"{pub_id}_Fm_auto_{self.element_count:04d}")

        children = [c for c in src_fm if self._local_tag(c.tag) == "section"]

        # Pass 1 — copyright-page (must come before sections in XSD order)
        copyright_added = False
        for child in children:
            if _is_toc(child):
                continue
            classes = (child.get("class") or "").split()
            epub_type = child.get(f"{{{self.EPUB_NS}}}type", "")
            if "copyright_page" in classes or epub_type == "copyright-page":
                cp = etree.SubElement(v2_fm, f"{{{NS}}}copyright-page")
                self._process_copyright_page(child, cp, pub_id)
                copyright_added = True
                break  # only one copyright-page expected

        if not copyright_added:
            etree.SubElement(v2_fm, f"{{{NS}}}copyright-page")

        # Pass 2 — sections and chapters (in source order, copyright already done)
        for child in children:
            if _is_toc(child):
                continue
            classes = (child.get("class") or "").split()
            epub_type = child.get(f"{{{self.EPUB_NS}}}type", "")

            if "copyright_page" in classes or epub_type == "copyright-page":
                continue  # already handled

            if ("chapter" in classes or epub_type == "chapter") and "frontmattercontent" not in classes:
                if v2_volume is not None:
                    self._process_body_section(child, v2_volume, cls_map, pub_id, level=1)
                continue

            if epub_type in ("frontmattercontent", "preface") or "preface" in classes:
                sec = etree.SubElement(v2_fm, f"{{{NS}}}section")
                _fm_section_id(child, sec)
                sec.set("disp-level", "1")
                self._process_frontmatter_section(child, sec, cls_map, pub_id)
            else:
                # Generic frontmatter section (title pages, foreword, etc.)
                has_heading = any(
                    self._local_tag(hc.tag) in ("h1", "h2", "h3", "h4", "h5", "h6")
                    for hc in child
                )
                sec = etree.SubElement(v2_fm, f"{{{NS}}}section")
                _fm_section_id(child, sec)
                if has_heading:
                    sec.set("disp-level", "1")
                self._process_frontmatter_section(child, sec, cls_map, pub_id)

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
            full_text = re.sub(r'\s+', ' ', "".join(div_elem.itertext())).strip()
            if not full_text:
                return
            if "isbn" in full_text.lower() and re.search(r'[\d\-]{10,}', full_text):
                isbn_match = re.search(r'[\d\-]{10,}', full_text)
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
        # Set backmatter ID
        bm_id = src_bm.get("id")
        if bm_id:
            new_bm_id = self.id_transformer.transform(bm_id)
            v2_bm.set("id", new_bm_id)
            self.transformed_ids[bm_id] = new_bm_id
        else:
            v2_bm.set("id", f"{pub_id}_Vo1_Back")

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
        """Build <index> element from source class="index" section.

        Produces:
          <index id="...">
            <titlegroup><title>Index</title></titlegroup>
            <indexdiv>
              <titlegroup><title>A</title></titlegroup>
              <index-entry id="..."><primaryie><term>Access</term></primaryie></index-entry>
              ...
            </indexdiv>
            ...
          </index>

        Source structure handled:
          <section class="index">
            <h1 class="index_title">Index</h1>
            <figure>...</figure>                      # ignored (cover image)
            <section class="index_group" epub:type="index-group">
              <h2 class="index_section_heading">A</h2>
              <ul class="main_entries">
                <li id="..."><span class="index_term">Access</span>
                             [<span class="index_link">44</span>]
                             [, <span class="index_term">subentry</span>...]</li>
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

        # ---- Index title (h1) ----
        index_title_text = "Index"
        for child in src_idx:
            if self._local_tag(child.tag) in ("h1", "h2", "h3", "h4", "h5", "h6"):
                text = re.sub(r'\s+', ' ', "".join(child.itertext())).strip()
                if text:
                    index_title_text = text
                break
        tg = etree.SubElement(v2_idx, f"{{{NS}}}titlegroup")
        title_elem = etree.SubElement(tg, f"{{{NS}}}title")
        title_elem.text = index_title_text

        # ---- Index groups / entries ----
        # An index_group section becomes one <indexdiv>. A flat <ul> at the
        # top level (no index_group wrappers) becomes a single unnamed <indexdiv>.
        groups: List[etree._Element] = []
        for child in src_idx:
            if self._local_tag(child.tag) != "section":
                continue
            classes = (child.get("class") or "").split()
            if "index_group" in classes or child.get(
                f"{{{self.EPUB_NS}}}type"
            ) == "index-group":
                groups.append(child)

        if groups:
            for grp in groups:
                self._emit_indexdiv(grp, v2_idx, pub_id)
        else:
            # No groups — flatten direct ULs into a single anonymous indexdiv
            uls = [c for c in src_idx if self._local_tag(c.tag) == "ul"]
            if uls:
                indexdiv = etree.SubElement(v2_idx, f"{{{NS}}}indexdiv")
                for ul in uls:
                    for li in ul:
                        if self._local_tag(li.tag) == "li":
                            self._emit_index_entry(li, indexdiv, pub_id)

    def _emit_indexdiv(
        self,
        src_group: etree._Element,
        v2_idx: etree._Element,
        pub_id: str,
    ) -> None:
        """Convert one <section class="index_group"> to <indexdiv>."""
        NS = self.ICC_NAMESPACE
        indexdiv = etree.SubElement(v2_idx, f"{{{NS}}}indexdiv")

        # Heading (h2 letter or similar) → titlegroup
        heading_text = None
        for child in src_group:
            if self._local_tag(child.tag) in ("h1", "h2", "h3", "h4", "h5", "h6"):
                heading_text = re.sub(r'\s+', ' ', "".join(child.itertext())).strip()
                break
        if heading_text:
            tg = etree.SubElement(indexdiv, f"{{{NS}}}titlegroup")
            t = etree.SubElement(tg, f"{{{NS}}}title")
            t.text = heading_text

        # Collect <li> from all <ul> descendants in source order
        for ul in src_group:
            if self._local_tag(ul.tag) != "ul":
                continue
            for li in ul:
                if self._local_tag(li.tag) == "li":
                    self._emit_index_entry(li, indexdiv, pub_id)

        # XSD requires at least one <index-entry> in an <indexdiv>. If none
        # were emitted (e.g. empty group), drop the <indexdiv>.
        has_entry = any(
            self._local_tag(c.tag) == "index-entry" for c in indexdiv
        )
        if not has_entry:
            v2_idx.remove(indexdiv)

    def _emit_index_entry(
        self,
        src_li: etree._Element,
        indexdiv: etree._Element,
        pub_id: str,
    ) -> None:
        """Convert one source <li> entry into an <index-entry>.

        Spans encountered, in source order, partition the entry:
          - first <span class="index_term"> → primary <term>
          - subsequent <span class="index_term"> → secondary <term>s
          - <span class="index_link"> → <nav-pointer> inside the current
            primary/secondary <nav-pointer-group>
        Plain text nodes (commas, "See also") become tails on the preceding
        term/nav-pointer.
        """
        NS = self.ICC_NAMESPACE
        src_id = src_li.get("id")

        entry = etree.SubElement(indexdiv, f"{{{NS}}}index-entry")
        primaryie = etree.SubElement(entry, f"{{{NS}}}primaryie")
        if src_id:
            new_id = self.id_transformer.transform(src_id)
            primaryie.set("id", new_id)
            self.transformed_ids[src_id] = new_id
        else:
            self.element_count += 1
            primaryie.set("id", f"{pub_id}_Ie_auto_{self.element_count:04d}")
        primary_term = etree.SubElement(primaryie, f"{{{NS}}}term")
        primary_npg: Optional[etree._Element] = None

        # current target: where the next term/nav-pointer attaches
        current_ie = primaryie
        current_term = primary_term
        current_npg = None  # nav-pointer-group of current_ie
        seen_primary_term_text = False
        secondary_count = 0

        def _terms_in_li(li: etree._Element) -> List[etree._Element]:
            return [
                s for s in li.xpath('./*[local-name()="span"]')
            ]

        for node in src_li.xpath('./*[local-name()="span"]'):
            cls = (node.get("class") or "").lower()
            text = re.sub(r'\s+', ' ', "".join(node.itertext())).strip().rstrip(",")
            if not text:
                continue
            if "index_term" in cls:
                if not seen_primary_term_text:
                    primary_term.text = text
                    seen_primary_term_text = True
                    current_term = primary_term
                    current_ie = primaryie
                    current_npg = None
                else:
                    # New secondary entry
                    secondary_count += 1
                    sec = etree.SubElement(entry, f"{{{NS}}}secondaryie")
                    sec_term = etree.SubElement(sec, f"{{{NS}}}term")
                    sec_term.text = text
                    current_ie = sec
                    current_term = sec_term
                    current_npg = None
            elif "index_link" in cls or "index_locator" in cls:
                # Attach to current ie's nav-pointer-group
                if current_npg is None:
                    current_npg = etree.SubElement(
                        current_ie, f"{{{NS}}}nav-pointer-group"
                    )
                npt = etree.SubElement(current_npg, f"{{{NS}}}nav-pointer")
                npt.text = text
                # If the link is an <a href="#...">, record rid
                a = node.find('.//{http://www.w3.org/1999/xhtml}a')
                if a is None:
                    # try without namespace
                    for desc in node.iter():
                        if self._local_tag(desc.tag) == "a":
                            a = desc
                            break
                if a is not None:
                    href = a.get("href", "")
                    if href.startswith("#"):
                        target = href[1:]
                        mapped = self.transformed_ids.get(target)
                        if mapped:
                            npt.set("rid", mapped)
                        else:
                            npt.set("rid", target)

        # Fallback: if no span content found, use all li text as primary term
        if not seen_primary_term_text:
            text = re.sub(r'\s+', ' ', "".join(src_li.itertext())).strip().rstrip(",")
            if text:
                primary_term.text = text

        # Per XSD primaryie requires <term>; if term still empty, drop the
        # whole entry to keep the document valid.
        if not (primary_term.text or "").strip():
            indexdiv.remove(entry)

    _ISBN_ROLE_MAP = [
        ("loose-leaf", "loose-leaf"),
        ("pdf", "pdf-download"),
        ("soft cover", "soft-cover"),
        ("paperback", "soft-cover"),
        ("hard cover", "hard-cover"),
        ("hardcover", "hard-cover"),
    ]

    def _detect_isbn_role(self, text: str) -> str:
        """Map ISBN text description to role attribute value."""
        lower = text.lower()
        for keyword, role in self._ISBN_ROLE_MAP:
            if keyword in lower:
                return role
        return "soft-cover"

    def _process_copyright_page(
        self,
        src_cp: etree._Element,
        v2_cp: etree._Element,
        pub_id: str,
    ) -> None:
        """Convert copyright-page source content into the v2 <copyright-page>.

        Per §7.2: all rights and ISBN content goes inside a single <legalnotice>.
        """
        NS = self.ICC_NAMESPACE
        # <legalnotice> only allows <p> children per XSD.
        # <isbn> elements must sit directly on <copyright-page>, not inside <legalnotice>.
        # Collect isbns first so they can be inserted before <legalnotice>.
        isbn_elems = []
        legalnotice_paras = []

        for child in src_cp:
            tag = self._local_tag(child.tag)
            classes = " ".join(child.get("class", "").split()).lower()
            full_text = "".join(child.itertext()).strip()

            if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
                p = etree.Element(f"{{{NS}}}p")
                p.set("role", "rights-ICC")
                self._copy_inline_content(child, p)
                legalnotice_paras.append(p)

            elif tag == "p":
                if "isbn" in classes:
                    isbn_match = re.search(r'[\d\-]{10,}', full_text)
                    isbn_num = isbn_match.group(0) if isbn_match else full_text
                    role = self._detect_isbn_role(full_text)
                    isbn_elem = etree.Element(f"{{{NS}}}isbn")
                    isbn_elem.set("role", role)
                    isbn_elem.text = isbn_num
                    isbn_elems.append(isbn_elem)
                elif "rights" in classes or "copyright" in classes:
                    p = etree.Element(f"{{{NS}}}p")
                    p.set("role", "rights-ICC")
                    self._copy_inline_content(child, p)
                    legalnotice_paras.append(p)
                else:
                    p = etree.Element(f"{{{NS}}}p")
                    self._copy_inline_content(child, p)
                    legalnotice_paras.append(p)

            elif tag == "table":
                tbl = self.table_transformer.transform_table(child)
                v2_cp.append(tbl)

            elif tag in ("ul", "ol"):
                self._process_list(child, v2_cp, cls_map={}, pub_id=pub_id)

        # <isbn> elements go directly on <copyright-page>
        for isbn_elem in isbn_elems:
            v2_cp.append(isbn_elem)

        # <legalnotice> with all <p> children (requires at least one <p>)
        if legalnotice_paras:
            legalnotice = etree.SubElement(v2_cp, f"{{{NS}}}legalnotice")
            for p in legalnotice_paras:
                legalnotice.append(p)
        else:
            # Ensure at least a placeholder so copyright-page is not empty
            legalnotice = etree.SubElement(v2_cp, f"{{{NS}}}legalnotice")
            etree.SubElement(legalnotice, f"{{{NS}}}p")

    def _process_frontmatter_section(
        self,
        src_sec: etree._Element,
        v2_sec: etree._Element,
        cls_map: Dict[str, CINode],
        pub_id: str,
        depth: int = 1,
    ) -> None:
        """Build titlegroup + body for a frontmatter section (preface, etc.).
        
        Nested <section> children become <section disp-level="N+1"> instead of level-N.
        """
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
            elif tag == "section":
                # Nested sections in frontmatter → <section disp-level="N+1">
                child_sec = etree.SubElement(v2_sec, f"{{{NS}}}section")
                child_id = child.get("id")
                if child_id:
                    new_id = self.id_transformer.transform(child_id)
                    child_sec.set("id", new_id)
                    self.transformed_ids[child_id] = new_id
                else:
                    self.element_count += 1
                    child_sec.set("id", f"{pub_id}_auto_{self.element_count:04d}")
                child_sec.set("disp-level", str(depth + 1))
                self._process_frontmatter_section(child, child_sec, cls_map, pub_id, depth=depth + 1)
            else:
                if v2_body is None:
                    # XSD requires <titlegroup> before <body> in <section>
                    if not heading_done:
                        tg = etree.SubElement(v2_sec, f"{{{NS}}}titlegroup")
                        etree.SubElement(tg, f"{{{NS}}}title")
                        heading_done = True
                    v2_body = etree.SubElement(v2_sec, f"{{{NS}}}body")
                self._process_content_element(child, v2_body, cls_map, pub_id, level=2)

    # ------------------------------------------------------------------
    # Relocated content (§16): <relocated-to> / <relocated-from>
    # ------------------------------------------------------------------

    def _build_relocated_to(
        self,
        src_a: etree._Element,
        v2_parent: etree._Element,
        pub_id: str,
    ) -> None:
        """
        Convert <a class="relocated_to"> to <relocated-to id="..._original" rid="...">.

        Per §16.2 of ICC_XML2_Agent_Standard.md:
          Gen 1: <a class="relocated_to" href="#X_Relocated_From" id="X_Relocated_To">
          Gen 2: <relocated-to rid="[NEW_LOCATION_ID]" id="[ORIGINAL_ID]_original">

        Per §16.3 broken pair fallback:
          id = "[PUB_ID]_relocated-to-[N]", rid = "[PUB_ID]"
        """
        NS = self.ICC_NAMESPACE
        v2_rel = etree.SubElement(v2_parent, f"{{{NS}}}relocated-to")

        # Derive id from src 'id' (strip trailing _Relocated_To) and append _original
        src_id = src_a.get("id") or ""
        href = src_a.get("href") or ""
        rid_raw = href[1:] if href.startswith("#") else ""

        if src_id:
            base_id = re.sub(r'_Relocated_To$', '', src_id, flags=re.IGNORECASE)
            new_id = self.id_transformer.transform(base_id) + "_original"
            v2_rel.set("id", new_id)
        else:
            # Broken pair fallback: counter-generated id
            self._relocated_to_counter += 1
            v2_rel.set("id", f"{pub_id}_relocated-to-{self._relocated_to_counter}")

        if rid_raw:
            # Strip _Relocated_From suffix from rid base, then transform
            base_rid = re.sub(r'_Relocated_From$', '', rid_raw, flags=re.IGNORECASE)
            v2_rel.set("rid", self.id_transformer.transform(base_rid))
        else:
            v2_rel.set("rid", pub_id)

    def _capture_pending_relocated_from(self, src_a: etree._Element, pub_id: str) -> None:
        """
        Record a <a class="new_location"> for injection into the NEXT section.

        Per §16.1: <relocated-from> goes INSIDE the level, after opening tag,
        before <titlegroup>. We store the computed rid in
        self._pending_relocated_from for the next _process_body_section call
        to consume.
        """
        href = src_a.get("href") or ""
        rid_raw = href[1:] if href.startswith("#") else ""
        if rid_raw:
            base_rid = re.sub(r'_Relocated_To$', '', rid_raw, flags=re.IGNORECASE)
            rid = self.id_transformer.transform(base_rid) + "_original"
        else:
            rid = pub_id
        # Stack-like single slot — usually only one pending at a time
        self._pending_relocated_from = rid

    def _consume_pending_relocated_from(self, v2_elem: etree._Element) -> None:
        """Insert <relocated-from rid="..."/> as first child of v2_elem if pending."""
        NS = self.ICC_NAMESPACE
        rid = getattr(self, "_pending_relocated_from", None)
        if not rid:
            return
        rel_from = etree.Element(f"{{{NS}}}relocated-from")
        rel_from.set("rid", rid)
        v2_elem.insert(0, rel_from)
        self._pending_relocated_from = None

    # ------------------------------------------------------------------
    # Commentary (§14): commentary / prefatory-commentary / closing-commentary
    # ------------------------------------------------------------------

    def _build_commentary(
        self,
        src_div: etree._Element,
        v2_level: etree._Element,
        v2_body: Optional[etree._Element],
        cls_map: Dict[str, CINode],
        pub_id: str,
        level: int,
        heading_done: bool,
    ) -> None:
        """
        Convert <div class="commentary"> into the right commentary element per §14.

        Position-aware selection:
          - First child of the level, before <body> populated → <prefatory-commentary>
          - After all nested sections, body content done → <closing-commentary>
          - Otherwise → <commentary> nested in body

        v2_level is the level-N element being built (chapter, level-N).
        v2_body is its <body> (may be None if not created yet).
        """
        NS = self.ICC_NAMESPACE

        # Determine if any nested level-(N+1) already added as a sibling of body
        has_nested_level = any(
            self._local_tag(c.tag).startswith("level-") or
            self._local_tag(c.tag) in ("section", "appendix")
            for c in v2_level
        )

        if heading_done and v2_body is None and not has_nested_level:
            # Before <body> exists and after titlegroup → prefatory-commentary
            elem_name = "prefatory-commentary"
            parent = v2_level
        elif has_nested_level and (v2_body is None or len(v2_body) == 0):
            # After all nested levels and body has no content → closing-commentary
            elem_name = "closing-commentary"
            parent = v2_level
        else:
            # Default: commentary nested in body
            elem_name = "commentary"
            parent = v2_body if v2_body is not None else v2_level

        v2_com = etree.SubElement(parent, f"{{{NS}}}{elem_name}")
        src_id = src_div.get("id")
        if src_id:
            new_id = self.id_transformer.transform(src_id)
            v2_com.set("id", new_id)
            self.transformed_ids[src_id] = new_id

        # Recurse: process inner content as body of the commentary
        for child in src_div:
            self._process_content_element(child, v2_com, cls_map, pub_id, level + 1)

    # ------------------------------------------------------------------
    # User notes → <objectives> (§15) and appendix adoption → <history>
    # ------------------------------------------------------------------

    # Recognised leading-bold prefixes inside a user_note paragraph that
    # signal an "objectives subsection" per the conversion map rows 169-171.
    _USER_NOTE_PREFIXES = (
        "about this chapter",
        "about this appendix",
        "about this part",
        "about this section",
        "code development reminder",
        "qr code use",
    )

    def _is_user_note_objectives(self, src_div: etree._Element) -> bool:
        """Return True if div looks like a user_note suitable for <objectives>.

        Heuristic: must be div.user_note AND contain at least one
        <span class="bold"> whose text starts with one of the recognised
        prefixes (About this chapter / Code development reminder / etc.).
        Otherwise fall through to existing handling so that copyright-page
        user_notes and other variants are not disturbed.
        """
        if self._local_tag(src_div.tag) != "div":
            return False
        if "user_note" not in (src_div.get("class") or "").split():
            return False
        for span in src_div.iter():
            if self._local_tag(span.tag) != "span":
                continue
            sc = (span.get("class") or "").lower()
            if "bold" not in sc:
                continue
            stext = ("".join(span.itertext()) or "").strip().lower().rstrip(":").strip()
            for prefix in self._USER_NOTE_PREFIXES:
                if stext.startswith(prefix):
                    return True
        return False

    def _build_objectives(
        self,
        src_div: etree._Element,
        v2_level: etree._Element,
        cls_map: Dict[str, CINode],
        pub_id: str,
        level: int,
    ) -> None:
        """Build <objectives> from a user_note div per §15.

        Output shape::

            <objectives>
              <titlegroup><title>User notes:</title></titlegroup>
              <body>
                <note>
                  <titlegroup><title>About this chapter:</title></titlegroup>
                  <p>…</p>
                </note>
                …
              </body>
            </objectives>
        """
        NS = self.ICC_NAMESPACE
        v2_obj = etree.SubElement(v2_level, f"{{{NS}}}objectives")
        # Outer title (default "User notes:" but copy from source if present)
        header_text = "User notes:"
        for p in src_div:
            if self._local_tag(p.tag) != "p":
                continue
            ptxt = ("".join(p.itertext()) or "").strip()
            if ptxt.lower().startswith("user note"):
                header_text = ptxt
                break
        tg_out = etree.SubElement(v2_obj, f"{{{NS}}}titlegroup")
        ttl_out = etree.SubElement(tg_out, f"{{{NS}}}title")
        ttl_out.text = header_text
        v2_body = etree.SubElement(v2_obj, f"{{{NS}}}body")

        for p in src_div:
            if self._local_tag(p.tag) != "p":
                continue
            ptxt = ("".join(p.itertext()) or "").strip()
            # Skip the "User notes:" header paragraph
            if ptxt.lower().startswith("user note") and ptxt.lower().rstrip(":").strip() in (
                "user note", "user notes"
            ):
                continue
            # Find the first <span class="bold"> whose text matches a prefix.
            # That span becomes the <note>'s <title>; the remaining inline
            # content becomes the <note>'s <p>.
            title_span = None
            title_text = None
            for span in p.iter():
                if self._local_tag(span.tag) != "span":
                    continue
                sc = (span.get("class") or "").lower()
                if "bold" not in sc:
                    continue
                cand = ("".join(span.itertext()) or "").strip()
                cand_norm = cand.lower().rstrip(":").strip()
                if any(cand_norm.startswith(pref) for pref in self._USER_NOTE_PREFIXES):
                    title_span = span
                    title_text = cand
                    break
            note = etree.SubElement(v2_body, f"{{{NS}}}note")
            if title_text:
                tg = etree.SubElement(note, f"{{{NS}}}titlegroup")
                ttl = etree.SubElement(tg, f"{{{NS}}}title")
                # Normalise to single trailing colon
                ttl.text = title_text.rstrip(":").strip() + ":"
            v2_p = etree.SubElement(note, f"{{{NS}}}p")
            # Clone <p>, remove the title span (preserving its tail text),
            # then copy remaining inline content into the note's <p>.
            p_clone = copy.deepcopy(p)
            if title_span is not None:
                target_text = title_text
                for span in list(p_clone.iter()):
                    if self._local_tag(span.tag) != "span":
                        continue
                    sc = (span.get("class") or "").lower()
                    if "bold" not in sc:
                        continue
                    cand = ("".join(span.itertext()) or "").strip()
                    if cand == target_text:
                        parent = span.getparent()
                        if parent is None:
                            break
                        idx = list(parent).index(span)
                        tail = span.tail or ""
                        if idx > 0:
                            prev = parent[idx - 1]
                            prev.tail = (prev.tail or "") + tail
                        else:
                            parent.text = (parent.text or "") + tail
                        parent.remove(span)
                        break
            self._copy_inline_content(p_clone, v2_p)

    def _is_appendix_adoption(self, src_div: etree._Element) -> bool:
        """Return True if div carries the appendix adoption boilerplate.

        Triggers on text like "The provisions contained in this appendix
        are not mandatory unless specifically referenced in the adopting
        ordinance." Restricted to divs carrying 'help' or 'align-center'
        in their class so that ordinary content divs are not affected.
        """
        if self._local_tag(src_div.tag) != "div":
            return False
        classes = (src_div.get("class") or "").split()
        if not ({"help", "align-center"} & set(classes)):
            return False
        text = ("".join(src_div.itertext()) or "").strip().lower()
        return (
            "provisions contained in this appendix" in text
            and "not mandatory" in text
        )

    def _build_history_adoption(
        self,
        src_div: etree._Element,
        v2_level: etree._Element,
    ) -> None:
        """Build <history> from an appendix adoption div per §15."""
        NS = self.ICC_NAMESPACE
        v2_hist = etree.SubElement(v2_level, f"{{{NS}}}history")
        # <history> is mixed-content allowing inline elements. Copy the
        # full inline text content, normalising whitespace.
        text = " ".join(("".join(src_div.itertext()) or "").split())
        v2_hist.text = text

    def _process_body_section(
        self,
        src_sec: etree._Element,
        v2_parent: etree._Element,
        cls_map: Dict[str, CINode],
        pub_id: str,
        level: int,
    ) -> etree._Element:
        """
        Recursively build a level-N element for a source <section>.

        Chapters → level-1 role="chapter"
        First nested sections → level-2 role="legis-section"
        Deeper sections → level-3, level-4 … (no role unless AI provided one)
        Appendices → <appendix> element
        """
        NS = self.ICC_NAMESPACE
        classes = (src_sec.get("class") or "").split()
        src_id = src_sec.get("id")
        ci_node = cls_map.get(src_id) if src_id else None

        # --- Fix 4: Detect promulgator sections and route to dedicated handler ---
        if "promulgator" in classes:
            self._process_promulgator(src_sec, v2_parent, cls_map, pub_id)
            return v2_parent  # promulgator creates its own elements

        # --- Fix 2: subchapter is transparent — flatten children into parent ---
        if "subchapter" in classes:
            # Process children at the SAME level (don't create an element for subchapter)
            for child in src_sec:
                tag = self._local_tag(child.tag)
                if tag == "section":
                    self._process_body_section(child, v2_parent, cls_map, pub_id, level)
                # Skip heading/header — subchapter titles are dropped
            return v2_parent

        # Sections without an id are transparent wrappers — promote children
        if not src_id and "chapter" not in classes and "appendix" not in classes:
            for child in src_sec:
                tag = self._local_tag(child.tag)
                if tag == "section":
                    self._process_body_section(child, v2_parent, cls_map, pub_id, level)
            return v2_parent

        # Determine element name + role
        if "appendix" in classes:
            elem_name = "appendix"
            role = None
        elif "editorial_changes" in classes:
            elem_name = "level-1"
            role = None
        else:
            elem_name = f"level-{min(level, 7)}"
            if level == 1:
                # Level-1: accept semantic roles from classifier (chapter, part,
                # references, appendix, errata). Otherwise infer from source
                # @class or @id so schematron's required role attribute is
                # always present.
                if ci_node and ci_node.role:
                    role = ci_node.role
                elif "chapter" in classes:
                    role = "chapter"
                elif "part" in classes:
                    role = "part"
                elif "references" in classes or "bibliography" in classes:
                    role = "references"
                elif "errata" in classes:
                    role = "errata"
                else:
                    role = self._infer_level1_role_from_id(src_id)
            elif level == 2:
                # Per ICC spec: first section level always gets legis-section, no exceptions
                role = "legis-section"
            else:
                # Per ICC spec: subsection descendant levels carry NO role attribute
                role = None

        v2_elem = etree.SubElement(v2_parent, f"{{{NS}}}{elem_name}")

        # ID
        if src_id:
            new_id = self.id_transformer.transform(src_id)
            v2_elem.set("id", new_id)
            self.transformed_ids[src_id] = new_id
            self.element_count += 1
        else:
            # Per §4.3: every structural element must have an id; generate one when missing
            self.element_count += 1
            fallback_id = f"{pub_id}_auto_{self.element_count:04d}"
            v2_elem.set("id", fallback_id)
            logger.warning(f"No source id for {elem_name} at level {level}; assigned {fallback_id}")

        # role only — disp-level is XSD-allowed only on <section>, not level-N
        if role:
            v2_elem.set("role", role)

        # If a previous sibling was <a class="new_location">, inject <relocated-from>
        # as the first child of this level-N (per §16.1).
        self._consume_pending_relocated_from(v2_elem)

        # Children: first heading → titlegroup, rest → <body>
        # A <header> wrapper around the heading is transparent — look inside it.
        heading_done = False
        v2_body: Optional[etree._Element] = None

        for child in src_sec:
            tag = self._local_tag(child.tag)
            child_classes = (child.get("class") or "").split()

            # §16.2 — Relocated content anchor tags appear as block siblings of <section>
            # in the source. They are NOT inline content of a paragraph.
            if tag == "a":
                if "relocated_to" in child_classes:
                    # Emit <relocated-to> as a sibling of nested sections inside
                    # this level (per §16.1: at original location, before replacing
                    # content). XSD allows this in level-N-bodymatters alongside
                    # level-(N+1) and section.
                    self._build_relocated_to(child, v2_elem, pub_id)
                    continue
                if "new_location" in child_classes:
                    # Capture for injection into the NEXT created level/section
                    self._capture_pending_relocated_from(child, pub_id)
                    continue

            # §14 — Commentary divs. Position determines which element:
            #   - Before any <section> child (heading_done but body empty/no nested sections yet)
            #     AND no body content emitted → <prefatory-commentary> (before <body>)
            #   - After all nested sections → <closing-commentary> (sibling of nested levels)
            #   - Otherwise nested inside body → <commentary>
            if tag == "div" and "commentary" in child_classes:
                self._build_commentary(child, v2_elem, v2_body, cls_map, pub_id, level, heading_done)
                continue

            # <header> often wraps the section heading in ePub sources
            if tag == "header" and not heading_done:
                non_heading_content = []
                for hchild in child:
                    htag = self._local_tag(hchild.tag)
                    if htag in ("h1", "h2", "h3", "h4", "h5", "h6") and not heading_done:
                        self.titlegroup_builder.build_from_heading(v2_elem, hchild)
                        heading_done = True
                        # NOTE: do NOT create v2_body yet — header-elements
                        # (<history>, <objectives>) must come BEFORE <body>
                        # per XSD level-N sequence.
                    elif htag not in ("h1", "h2", "h3", "h4", "h5", "h6"):
                        non_heading_content.append(hchild)
                # §15 / row 187-188 — intercept appendix adoption and user_note
                # divs in source order and emit <history> / <objectives> as
                # siblings of <titlegroup>, before <body>.
                leftover = []
                for nhe in non_heading_content:
                    if self._is_appendix_adoption(nhe):
                        self._build_history_adoption(nhe, v2_elem)
                        continue
                    if self._is_user_note_objectives(nhe):
                        self._build_objectives(nhe, v2_elem, cls_map, pub_id, level)
                        continue
                    leftover.append(nhe)
                # Remaining non-heading header content (e.g. opener images)
                # goes into <body>.
                if leftover:
                    if v2_body is None:
                        v2_body = etree.SubElement(v2_elem, f"{{{NS}}}body")
                    for nhe in leftover:
                        self._process_content_element(nhe, v2_body, cls_map, pub_id, level + 1)
                continue

            if tag in ("h1", "h2", "h3", "h4", "h5", "h6") and not heading_done:
                self.titlegroup_builder.build_from_heading(v2_elem, child)
                heading_done = True
                v2_body = etree.SubElement(v2_elem, f"{{{NS}}}body")
            elif tag == "section":
                # Nested sections become level-(N+1) siblings of <body>, not children
                # per XSD: level-N-bodymatters = body? → (level-N+1 | section)*
                self._process_body_section(child, v2_elem, cls_map, pub_id, level + 1)
            else:
                if v2_body is None:
                    # XSD: level-N requires <titlegroup> before <body>
                    if not heading_done and elem_name.startswith("level-"):
                        tg = etree.SubElement(v2_elem, f"{{{NS}}}titlegroup")
                        etree.SubElement(tg, f"{{{NS}}}title")
                        heading_done = True
                    v2_body = etree.SubElement(v2_elem, f"{{{NS}}}body")
                self._process_content_element(
                    child, v2_body, cls_map, pub_id, level + 1
                )

        # Remove empty <body> — body is optional (minOccurs=0) and XSD requires ≥1 child
        if v2_body is not None and len(v2_body) == 0 and not (v2_body.text or "").strip():
            v2_elem.remove(v2_body)

        return v2_elem

    def _process_content_element(
        self,
        src_elem: etree._Element,
        v2_parent: etree._Element,
        cls_map: Dict[str, CINode],
        pub_id: str,
        level: int,
    ) -> None:
        """Dispatch a source element to the appropriate v2 builder."""
        NS = self.ICC_NAMESPACE
        tag = self._local_tag(src_elem.tag)

        if tag == "section":
            self._process_body_section(src_elem, v2_parent, cls_map, pub_id, level)

        elif tag == "p":
            p_cls = (src_elem.get("class") or "").lower()

            if "equation_content" in p_cls or "equation_center" in p_cls:
                # Equation image paragraph → <equation><mediaobject-group><mediaobject><img>
                src_img_eq = None
                for desc in src_elem.iter():
                    if self._local_tag(desc.tag) == "img":
                        src_img_eq = desc
                        break
                v2_eq = etree.SubElement(v2_parent, f"{{{NS}}}equation")
                if src_img_eq is not None:
                    mg = etree.SubElement(v2_eq, f"{{{NS}}}mediaobject-group")
                    mo = etree.SubElement(mg, f"{{{NS}}}mediaobject")
                    img_src = src_img_eq.get("src", "")
                    ext = img_src.rsplit(".", 1)[-1].lower() if "." in img_src else "jpg"
                    mime_map = {"jpg": "image/jpg", "jpeg": "image/jpg",
                                "png": "image/png", "svg": "image/svg+xml",
                                "gif": "image/gif"}
                    v2_img = etree.SubElement(mo, f"{{{NS}}}img")
                    v2_img.set("rendition", "parent-image")
                    v2_img.set("mime-type", mime_map.get(ext, "image/jpg"))
                    if img_src:
                        v2_img.set("src", img_src)
                    alt = src_img_eq.get("alt", "")
                    if alt:
                        v2_img.set("alt", alt)
                else:
                    # No img child — copy text content
                    v2_p = etree.SubElement(v2_eq, f"{{{NS}}}p")
                    self._copy_inline_content(src_elem, v2_p)

            elif "equation_number" in p_cls:
                # Equation number line — attach to the preceding <equation> if possible
                num_text = "".join(src_elem.itertext()).strip()
                if len(v2_parent) and self._local_tag(v2_parent[-1].tag) == "equation":
                    v2_eq = v2_parent[-1]
                    v2_num = etree.Element(f"{{{NS}}}number")
                    v2_num.text = num_text
                    v2_eq.insert(0, v2_num)
                else:
                    v2_p = etree.SubElement(v2_parent, f"{{{NS}}}p")
                    v2_p.text = num_text

            else:
                v2_p = etree.SubElement(v2_parent, f"{{{NS}}}p")
                self._copy_inline_content(src_elem, v2_p)

        elif tag in ("ul", "ol"):
            self._process_list(src_elem, v2_parent, cls_map, pub_id)

        elif tag == "table":
            tbl = self.table_transformer.transform_table(src_elem)
            v2_parent.append(tbl)

        elif tag == "div" and "table_notes" in (src_elem.get("class") or ""):
            # Attach to the most recently added table / informal-table sibling
            if len(v2_parent):
                last_lt = self._local_tag(v2_parent[-1].tag)
                if last_lt in ("table", "informal-table"):
                    self._build_table_notes(src_elem, v2_parent[-1])

        elif tag == "img":
            # Block-level standalone image: <mediaobject><img/></mediaobject>
            v2_mo = etree.SubElement(v2_parent, f"{{{NS}}}mediaobject")
            v2_img = etree.SubElement(v2_mo, f"{{{NS}}}img")
            for attr in ("src", "alt", "width", "height"):
                val = src_elem.get(attr)
                if val:
                    v2_img.set(attr, val)

        elif tag == "figure":
            self._process_figure(src_elem, v2_parent, cls_map, pub_id)

        elif tag == "aside":
            # <aside> has no equivalent in ICC schema; map to <note> (publishing-elements).
            # <note> allows an optional <titlegroup>, so preserve the source
            # <h1>/<h2> heading (e.g. "You Should Know") instead of dropping it.
            aside_id = src_elem.get("id")
            v2_note = etree.SubElement(v2_parent, f"{{{NS}}}note")
            if aside_id:
                v2_note.set("id", self.id_transformer.transform(aside_id))

            # Find first heading child for titlegroup
            heading_done = False
            for child in src_elem:
                ctag = self._local_tag(child.tag)
                if ctag in ("h1", "h2", "h3", "h4", "h5", "h6") and not heading_done:
                    head_text = re.sub(
                        r'\s+', ' ', "".join(child.itertext()),
                    ).strip()
                    if head_text:
                        tg = etree.SubElement(v2_note, f"{{{NS}}}titlegroup")
                        t = etree.SubElement(tg, f"{{{NS}}}title")
                        t.text = head_text
                    heading_done = True
                    continue
                self._process_content_element(child, v2_note, cls_map, pub_id, level)

            # XSD: <note> requires at least one para/list child after the
            # optional titlegroup. Add an empty <p/> as a safety net only if
            # no body content made it across.
            has_body = any(
                self._local_tag(c.tag) != "titlegroup" for c in v2_note
            )
            if not has_body:
                etree.SubElement(v2_note, f"{{{NS}}}p")

        elif tag == "div" and "exception" in (src_elem.get("class") or "").split():
            # Fix 3: Exception element: div.exception → <exception>
            v2_exc = etree.SubElement(v2_parent, f"{{{NS}}}exception")
            for child in src_elem:
                self._process_content_element(child, v2_exc, cls_map, pub_id, level)

        elif tag == "div" and "definitions" in (src_elem.get("class") or ""):
            # Definition list: div.definitions → <def-list> per §18
            def_list = etree.SubElement(v2_parent, f"{{{NS}}}def-list")
            last_def_item: Optional[etree._Element] = None
            for tg in src_elem:
                tg_cls = (tg.get("class") or "").lower()
                tg_local = self._local_tag(tg.tag)
                # §14.3 / row 144 — commentary div appearing between
                # term_groups inside definitions: attach <commentary> as
                # last child of the most recently built <def-item>.
                if tg_local == "div" and "commentary" in tg_cls.split():
                    if last_def_item is not None:
                        v2_com = etree.SubElement(
                            last_def_item, f"{{{NS}}}commentary"
                        )
                        com_id = tg.get("id")
                        if com_id:
                            new_id = self.id_transformer.transform(com_id)
                            v2_com.set("id", new_id)
                            self.transformed_ids[com_id] = new_id
                        for ch in tg:
                            self._process_content_element(
                                ch, v2_com, cls_map, pub_id, level + 1
                            )
                    continue
                if tg_local != "div" or "term_group" not in tg_cls:
                    continue
                def_item = etree.SubElement(def_list, f"{{{NS}}}def-item")
                # Find the main_term <p> inside the term_group
                for node in tg.iter():
                    if self._local_tag(node.tag) == "p":
                        term_elem = etree.SubElement(def_item, f"{{{NS}}}term")
                        def_elem = etree.SubElement(def_item, f"{{{NS}}}def")
                        v2_def_p = etree.SubElement(def_elem, f"{{{NS}}}p")
                        src_id = node.get("id")
                        if src_id:
                            def_item.set("id", self.id_transformer.transform(src_id))
                        committee_desig_text = None
                        for span in node.xpath('.//*[local-name()="span"]'):
                            sc = (span.get("class") or "").lower()
                            if "label" in sc and committee_desig_text is None:
                                # §18 — committee designator like [BG], [F], etc.
                                label_text = "".join(span.itertext()).strip()
                                m = re.match(r'^\[[^\]]+\]$', label_text)
                                if m:
                                    committee_desig_text = label_text
                            elif "term" in sc and "term" not in (term_elem.text or ""):
                                self._copy_inline_content(span, term_elem)
                            elif "definition" in sc:
                                self._copy_inline_content(span, v2_def_p)
                        # Empty <term/> recovery from ID suffix:
                        # ID pattern: ..._Def<TermName> → use <TermName> as term text
                        term_is_empty = (
                            not (term_elem.text or "").strip()
                            and len(term_elem) == 0
                        )
                        if term_is_empty and src_id:
                            m = re.search(r'_Def([A-Za-z][A-Za-z0-9_\-]*)$', src_id)
                            if m:
                                term_elem.text = m.group(1).replace("_", " ").strip()
                        # §18 — Insert <committee-desig> as first child of def-item
                        if committee_desig_text:
                            cd = etree.Element(f"{{{NS}}}committee-desig")
                            cd.text = committee_desig_text
                            def_item.insert(0, cd)
                        break
                # Fix E: Handle sub_term divs inside the term_group
                sub_terms = [c for c in tg if self._local_tag(c.tag) == "div" and "sub_term" in (c.get("class") or "")]
                if sub_terms:
                    sub_def_list = etree.SubElement(def_item, f"{{{NS}}}def-list")
                    for sub_div in sub_terms:
                        sub_def_item = etree.SubElement(sub_def_list, f"{{{NS}}}def-item")
                        sub_p = sub_div.find(".//{%s}p" % "") if sub_div.find("p") is None else sub_div.find("p")
                        if sub_p is None:
                            # Try finding any <p> descendant
                            for desc in sub_div.iter():
                                if self._local_tag(desc.tag) == "p":
                                    sub_p = desc
                                    break
                        if sub_p is not None:
                            src_id = sub_p.get("id")
                            if src_id:
                                sub_def_item.set("id", self.id_transformer.transform(src_id))
                            sub_term_elem = etree.SubElement(sub_def_item, f"{{{NS}}}term")
                            sub_def_elem = etree.SubElement(sub_def_item, f"{{{NS}}}def")
                            sub_v2_p = etree.SubElement(sub_def_elem, f"{{{NS}}}p")
                            for span in sub_p.xpath('.//*[local-name()="span"]'):
                                sc = (span.get("class") or "").lower()
                                if "term" in sc:
                                    self._copy_inline_content(span, sub_term_elem)
                                elif "definition" in sc:
                                    self._copy_inline_content(span, sub_v2_p)
                # Remember last def-item so commentary divs that follow can
                # attach themselves to it (§14.3 / row 144).
                last_def_item = def_item

        elif tag == "div" and ("equation_group" in (src_elem.get("class") or "") or
                               "equation" in (src_elem.get("class") or "").split()):
            # Equation group/equation div — flatten children but pass ID to <equation> created
            eq_id = src_elem.get("id")
            start_count = len(v2_parent)
            for child in src_elem:
                self._process_content_element(child, v2_parent, cls_map, pub_id, level)
            # Attach the div's id to the first <equation> child created
            if eq_id:
                for i in range(start_count, len(v2_parent)):
                    if self._local_tag(v2_parent[i].tag) == "equation":
                        v2_parent[i].set("id", self.id_transformer.transform(eq_id))
                        break

        elif tag == "div" and "where" in (src_elem.get("class") or "").split():
            # Fix 5: Where-list: div.where → <where-list>
            self._process_where_list(src_elem, v2_parent, cls_map, pub_id)

        elif tag == "div" and "commentary" in (src_elem.get("class") or "").split():
            # §14 — Commentary nested in body content. Determine flavour from
            # what the div directly wraps:
            #   - wraps a <figure> → <figure-commentary>
            #   - wraps a <table> → <table-commentary>
            #   - else → <commentary>
            NS = self.ICC_NAMESPACE
            child_tags = [self._local_tag(c.tag) for c in src_elem]
            if "figure" in child_tags and "table" not in child_tags:
                elem_name = "figure-commentary"
            elif "table" in child_tags and "figure" not in child_tags:
                elem_name = "table-commentary"
            else:
                elem_name = "commentary"
            v2_com = etree.SubElement(v2_parent, f"{{{NS}}}{elem_name}")
            com_id = src_elem.get("id")
            if com_id:
                new_id = self.id_transformer.transform(com_id)
                v2_com.set("id", new_id)
                self.transformed_ids[com_id] = new_id
            for child in src_elem:
                self._process_content_element(child, v2_com, cls_map, pub_id, level)

        elif tag in ("div", "blockquote", "header"):
            # Generic block wrapper — flatten into parent
            for child in src_elem:
                self._process_content_element(child, v2_parent, cls_map, pub_id, level)

        # Silently skip: head, script, style, meta, link, and unknown tags

    def _find_li_label(self, li_elem: etree._Element) -> Optional[str]:
        """
        Find <span class="label"> text in the first <p> or directly in <li>.
        Returns the label text or None.
        """
        for child in li_elem:
            clt = self._local_tag(child.tag)
            if clt == "p":
                for span in child:
                    if self._local_tag(span.tag) == "span":
                        sc = (span.get("class") or "").lower()
                        if "label" in sc:
                            return "".join(span.itertext()).strip()
                # Only check first <p>
                break
            elif clt == "span":
                sc = (child.get("class") or "").lower()
                if "label" in sc:
                    return "".join(child.itertext()).strip()
        return None

    def _process_list(
        self,
        src_list: etree._Element,
        v2_parent: etree._Element,
        cls_map: Dict[str, CINode],
        pub_id: str,
    ) -> None:
        """Convert <ul>/<ol> to v2 <ul>/<ol> with proper type attribute."""
        NS = self.ICC_NAMESPACE
        tag = self._local_tag(src_list.tag)
        classes = (src_list.get("class") or "").split()

        li_items = [c for c in src_list if self._local_tag(c.tag) == "li"]

        # Determine list element and type attribute
        if tag == "ol":
            v2_list = etree.SubElement(v2_parent, f"{{{NS}}}ol")
            v2_list.set("type", "custom")
            needs_label = True
        else:
            v2_list = etree.SubElement(v2_parent, f"{{{NS}}}ul")
            if any("where" in c for c in classes):
                v2_list.set("type", "where")
                needs_label = False
            elif any(self._find_li_label(li) is not None for li in li_items):
                v2_list.set("type", "custom")
                needs_label = True
            else:
                v2_list.set("type", "none")
                needs_label = False

        for child in src_list:
            if self._local_tag(child.tag) != "li":
                continue
            v2_li = etree.SubElement(v2_list, f"{{{NS}}}li")

            # Add <label> from <span class="label"> when required
            label_text = self._find_li_label(child) if needs_label else None
            if label_text:
                v2_label = etree.SubElement(v2_li, f"{{{NS}}}label")
                v2_label.text = label_text

            # li may contain block children or only inline content
            has_block = any(
                self._local_tag(c.tag) in ("p", "ul", "ol", "table", "section", "div", "figure", "blockquote")
                for c in child
            )
            if has_block:
                first_p_done = False
                for lchild in child:
                    llt = self._local_tag(lchild.tag)
                    if llt == "p" and label_text and not first_p_done:
                        # Copy first <p> content but skip the label span
                        v2_p = etree.SubElement(v2_li, f"{{{NS}}}p")
                        self._copy_inline_content(lchild, v2_p, skip_label_span=True)
                        first_p_done = True
                    else:
                        self._process_content_element(
                            lchild, v2_li, cls_map, pub_id, level=5
                        )
            else:
                v2_p = etree.SubElement(v2_li, f"{{{NS}}}p")
                self._copy_inline_content(child, v2_p, skip_label_span=bool(label_text))

    def _build_table_notes(
        self,
        notes_div: etree._Element,
        v2_table: etree._Element,
    ) -> None:
        """
        Convert <div class="table_notes"> → <table-notes><table-note>.

        Rule 4.4: ALL note content goes into ONE <table-note>.
        Do NOT create a separate <table-note> for a list within the notes.
        """
        NS = self.ICC_NAMESPACE
        v2_tnotes = etree.SubElement(v2_table, f"{{{NS}}}table-notes")
        v2_tnote = etree.SubElement(v2_tnotes, f"{{{NS}}}table-note")
        self._collect_note_content(notes_div, v2_tnote)

    def _collect_note_content(
        self,
        src_elem: etree._Element,
        v2_note: etree._Element,
    ) -> None:
        """
        Recursively walk <div class="table_notes"> / <div class="figure_note"> /
        <div class="list"> wrappers and collect all <p>, <ol>, <ul> into v2_note.
        """
        NS = self.ICC_NAMESPACE
        for child in src_elem:
            lt = self._local_tag(child.tag)
            if lt == "p":
                v2_p = etree.SubElement(v2_note, f"{{{NS}}}p")
                self._copy_inline_content(child, v2_p)
            elif lt in ("ol", "ul"):
                self._process_list(child, v2_note, {}, "")
            elif lt == "div":
                # Transparent wrappers: figure_note, list, etc.
                self._collect_note_content(child, v2_note)

    def _process_figure(
        self,
        src_fig: etree._Element,
        v2_parent: etree._Element,
        cls_map: Dict[str, CINode],
        pub_id: str,
    ) -> None:
        """Convert <figure> — if it contains a table treat it as a table, else as image."""
        NS = self.ICC_NAMESPACE
        # Find table or img among descendants (namespace-aware)
        src_table = None
        src_img = None
        for desc in src_fig.iter():
            lt = self._local_tag(desc.tag)
            if lt == "table" and src_table is None:
                src_table = desc
            if lt == "img" and src_img is None:
                src_img = desc

        if src_table is not None:
            fig_id = src_fig.get("id")
            table_id = None
            table_label = None
            table_number = None
            table_title = None
            if fig_id:
                table_id = self.id_transformer.transform(fig_id)
                self.transformed_ids[fig_id] = table_id

            # Extract title/number from <figcaption> using class-based p elements.
            # Accept both table_number/table_title AND figure_number/figure_title
            # (a <figure> wrapping a table may use figure caption classes).
            for desc in src_fig.iter():
                if self._local_tag(desc.tag) == "figcaption":
                    for p in desc:
                        if self._local_tag(p.tag) != "p":
                            continue
                        p_class = (p.get("class") or "").lower()
                        p_text = re.sub(r'\s+', ' ', "".join(p.itertext())).strip()
                        if ("table_number" in p_class or "tbl_number" in p_class
                                or "figure_number" in p_class or "fig_number" in p_class):
                            # Split first whitespace: "TABLE 2.1—" → label="TABLE", number="2.1—"
                            m = re.match(r'^(\S+)\s+(.+)$', p_text)
                            if m:
                                table_label = m.group(1)
                                table_number = m.group(2).strip()
                            else:
                                table_number = p_text
                        elif ("table_title" in p_class or "tbl_title" in p_class
                              or "figure_title" in p_class or "fig_title" in p_class):
                            table_title = p_text
                    if not table_number and not table_title:
                        # Fallback: full caption text, split first word as label
                        full_text = "".join(desc.itertext()).strip()
                        if full_text:
                            m = re.match(r'^(\S+)\s+(.+)$', full_text)
                            if m:
                                table_label = m.group(1)
                                table_number = m.group(2).strip()
                            else:
                                table_number = full_text
                    break

            tbl = self.table_transformer.transform_table(
                src_table,
                table_id=table_id,
                has_number=bool(table_number),
                table_number=table_number,
                table_title=table_title,
                table_label=table_label,
            )
            v2_parent.append(tbl)
            # Attach table notes if present as a sibling inside the figure
            for child in src_fig:
                if (self._local_tag(child.tag) == "div"
                        and "table_notes" in (child.get("class") or "")):
                    self._build_table_notes(child, tbl)
                    break
        elif src_img is not None:
            fig_id = src_fig.get("id")

            # --- Extract label, number, title from figcaption (HTML-style v1) ---
            fig_label = None
            fig_number = None
            fig_title = None
            for child in src_fig:
                child_lt = self._local_tag(child.tag)
                if child_lt == "figcaption":
                    for p in child:
                        if self._local_tag(p.tag) != "p":
                            continue
                        p_class = (p.get("class") or "").lower()
                        p_text = re.sub(r'\s+', ' ', "".join(p.itertext())).strip()
                        if "figure_number" in p_class or "fig_number" in p_class:
                            # Parse "FIGURE R301.2(1)" → label="FIGURE", number="R301.2(1)"
                            m = re.match(r'^(\S+)\s+(.+)$', p_text)
                            if m:
                                fig_label = m.group(1)
                                fig_number = m.group(2).strip()
                            else:
                                fig_number = p_text
                        elif "figure_title" in p_class or "fig_title" in p_class:
                            fig_title = p_text
                    break
                # Already-structured v1: <titlegroup><label>/<number>/<title>
                if child_lt == "titlegroup":
                    for sub in child:
                        sub_lt = self._local_tag(sub.tag)
                        sub_text = "".join(sub.itertext()).strip()
                        if sub_lt == "label":
                            fig_label = sub_text
                        elif sub_lt == "number":
                            fig_number = sub_text
                        elif sub_lt == "title":
                            fig_title = sub_text

            # Use <informal-figure> when there is no label and no number from source
            is_informal = not (fig_label or fig_number)
            v2_fig_tag = "informal-figure" if is_informal else "figure"
            v2_fig = etree.SubElement(v2_parent, f"{{{NS}}}{v2_fig_tag}")

            # Only set id on formal figures (informal-figure has no id per standard)
            if not is_informal and fig_id:
                new_id = self.id_transformer.transform(fig_id)
                v2_fig.set("id", new_id)
                self.transformed_ids[fig_id] = new_id

            # Build <titlegroup> only for formal figures (informal-figure doesn't allow it)
            if not is_informal and (fig_label or fig_number or fig_title):
                self.titlegroup_builder.build_titlegroup(
                    v2_fig,
                    label=fig_label,
                    number=fig_number,
                    title=fig_title,
                )

            # Build <mediaobject><img .../></mediaobject>
            v2_mediaobj = etree.SubElement(v2_fig, f"{{{NS}}}mediaobject")
            v2_img = etree.SubElement(v2_mediaobj, f"{{{NS}}}img")
            src_val = src_img.get("src", "")
            if src_val:
                v2_img.set("src", src_val)
            # mime-type from file extension
            ext = src_val.rsplit(".", 1)[-1].lower() if "." in src_val else ""
            _mime_map = {
                "jpg": "image/jpg", "jpeg": "image/jpg",
                "png": "image/png", "svg": "image/svg+xml",
            }
            v2_img.set("mime-type", _mime_map.get(ext, "image/jpg"))
            v2_img.set("rendition", "parent-image")
            # alt: prefer existing, else build from label+number
            alt_val = src_img.get("alt", "")
            if not alt_val and (fig_label or fig_number):
                alt_val = f"{fig_label or ''} {fig_number or ''}".strip()
            if alt_val:
                v2_img.set("alt", alt_val)

            # informal-figure: put title in <caption> AFTER <mediaobject>
            if is_informal and fig_title:
                cap = etree.SubElement(v2_fig, f"{{{NS}}}caption")
                cap_p = etree.SubElement(cap, f"{{{NS}}}p")
                cap_p.text = fig_title

            # §13.6 — Wrap <mediaobject> in <block-insert> / <block-delete> when
            # source figure carries data-changed.
            self._maybe_wrap_block_change(src_fig, v2_fig, v2_mediaobj)

    def _maybe_wrap_block_change(
        self,
        src_fig: etree._Element,
        v2_fig: etree._Element,
        v2_mediaobj: etree._Element,
    ) -> None:
        """
        Per §13.6: when the source <figure> carries data-changed/data-changed-in,
        wrap its <mediaobject> in <block-insert> (default) or <block-delete>
        (when source class indicates deletion).

        Safe/additive: only runs when source has data-changed; otherwise leaves
        the mediaobject in place.
        """
        NS = self.ICC_NAMESPACE
        data_changed = src_fig.get("data-changed")
        if not data_changed:
            return

        data_changed_in = src_fig.get("data-changed-in")
        if data_changed_in:
            data_changed_in = self._p_to_v_notation(data_changed_in)

        src_classes = (src_fig.get("class") or "").lower()
        is_delete = ("deletion_marker" in src_classes) or ("deleted" in src_classes)
        wrapper_name = "block-delete" if is_delete else "block-insert"

        wrapper = etree.Element(f"{{{NS}}}{wrapper_name}")
        wrapper.set("data-changed", data_changed)
        if data_changed_in:
            wrapper.set("data-changed-in", data_changed_in)

        # Replace <mediaobject> with <wrapper><mediaobject>...</mediaobject></wrapper>
        idx = list(v2_fig).index(v2_mediaobj)
        v2_fig.remove(v2_mediaobj)
        wrapper.append(v2_mediaobj)
        v2_fig.insert(idx, wrapper)

    def _copy_inline_content(
        self,
        src_elem: etree._Element,
        v2_elem: etree._Element,
        skip_label_span: bool = False,
        _in_insert: bool = False,
    ) -> None:
        """
        Copy mixed content (text + inline children + tail text) from a source
        element into a v2 element, mapping inline tags to their v2 equivalents.

        Handles:
          - Direct text  (src_elem.text)
          - Inline child elements (span, em, strong, a, sub, sup, …)
          - Tail text after each child  (child.tail)

        skip_label_span: if True, skip the first <span class="label"> encountered
          (used when a <label> has already been emitted outside this <p>).
        """
        # Append src direct text rather than overwrite so recursive calls
        # (flattening unknown spans into an already-populated parent) don't clobber
        # previously built text/tail content.
        if src_elem.text:
            if len(v2_elem):
                last = v2_elem[-1]
                last.tail = (last.tail or "") + src_elem.text
            else:
                v2_elem.text = (v2_elem.text or "") + src_elem.text
        _label_skipped = False

        for child in src_elem:
            tag = self._local_tag(child.tag)

            # Skip <span class="label"> once when building li content
            if skip_label_span and not _label_skipped and tag == "span":
                sc = (child.get("class") or "").lower()
                if "label" in sc:
                    _label_skipped = True
                    # Carry the tail (text after the span) into parent text
                    tail = (child.tail or "").lstrip()
                    if tail:
                        if len(v2_elem):
                            last = v2_elem[-1]
                            last.tail = (last.tail or "") + tail
                        else:
                            v2_elem.text = (v2_elem.text or "") + tail
                    continue

            if tag in ("span", "em", "i", "strong", "b", "u", "a", "sub", "sup", "code"):
                v2_child = self._map_inline_element(child, _in_insert=_in_insert)
                if v2_child is not None:
                    v2_elem.append(v2_child)
                    v2_child.tail = child.tail
                elif tag == "span":
                    # Unknown span class — recurse into children to flatten inline content.
                    # child.text is handled by _copy_inline_content's append-to-parent logic.
                    self._copy_inline_content(child, v2_elem, _in_insert=_in_insert)
                    # carry the span's tail into the last appended child or text
                    if child.tail:
                        if len(v2_elem):
                            last = v2_elem[-1]
                            last.tail = (last.tail or "") + child.tail
                        else:
                            v2_elem.text = (v2_elem.text or "") + child.tail
                else:
                    # Non-span unknown inline — merge its text into surrounding text
                    inline_text = "".join(child.itertext())
                    tail = child.tail or ""
                    if len(v2_elem):
                        last = v2_elem[-1]
                        last.tail = (last.tail or "") + inline_text + tail
                    else:
                        v2_elem.text = (v2_elem.text or "") + inline_text + tail

            elif tag == "img":
                # Inline image: <inline-mediaobject><img/></inline-mediaobject>
                NS = self.ICC_NAMESPACE
                imo = etree.SubElement(v2_elem, f"{{{NS}}}inline-mediaobject")
                v2_img = etree.SubElement(imo, f"{{{NS}}}img")
                for attr in ("src", "alt", "width", "height"):
                    val = child.get(attr)
                    if val:
                        v2_img.set(attr, val)
                imo.tail = child.tail

            elif tag == "ins":
                # Change tracking: <ins data-changed …> → <insert>
                # Flatten to text if inside xref (formatting-elements only) or inside insert
                v2_local = self._local_tag(v2_elem.tag)
                _flatten = _in_insert or v2_local in ("xref", "insert")
                if _flatten:
                    inline_text = "".join(child.itertext())
                    tail = child.tail or ""
                    if len(v2_elem):
                        last = v2_elem[-1]
                        last.tail = (last.tail or "") + inline_text + tail
                    else:
                        v2_elem.text = (v2_elem.text or "") + inline_text + tail
                else:
                    v2_ins = etree.SubElement(
                        v2_elem, f"{{{self.ICC_NAMESPACE}}}insert"
                    )
                    for attr_name, attr_val in child.attrib.items():
                        local = self._local_tag(attr_name)
                        if local == "data-changed":
                            v2_ins.set(local, attr_val)
                        elif local == "data-changed-in":
                            v2_ins.set(local, self._p_to_v_notation(attr_val))
                    self._copy_inline_content(child, v2_ins, _in_insert=True)
                    v2_ins.tail = child.tail

            elif tag == "br":
                # <br/> in paragraph content: treat as a single space separator.
                # The text after the <br/> is stored as child.tail in lxml;
                # strip its leading whitespace and prepend one space so that
                # e.g. "Systems,<br/>Energy" becomes "Systems, Energy".
                tail_content = (child.tail or "").lstrip()
                combined = (" " + tail_content) if tail_content else ""
                if len(v2_elem):
                    last = v2_elem[-1]
                    last.tail = (last.tail or "") + combined
                else:
                    v2_elem.text = (v2_elem.text or "") + combined

            else:
                # Block-level element inside inline content — extract text only
                inline_text = "".join(child.itertext())
                tail = child.tail or ""
                if len(v2_elem):
                    last = v2_elem[-1]
                    last.tail = (last.tail or "") + inline_text + tail
                else:
                    v2_elem.text = (v2_elem.text or "") + inline_text + tail

    @staticmethod
    def _p_to_v_notation(pub_id: str) -> str:
        """Convert P-notation publication ID to V-notation. e.g. IBC2021P1 → IBC2021V1.0."""
        return re.sub(r'P(\d+)$', lambda m: f'V{m.group(1)}.0', pub_id)

    def _is_external_pub_ref(self, rid: str) -> bool:
        """True if rid belongs to a different publication than the current one."""
        pub_id = getattr(self, '_current_pub_id', None)
        if not pub_id:
            return False
        pub_prefix = re.match(r'^([A-Za-z]+)', pub_id)
        rid_prefix = re.match(r'^([A-Za-z]+)', rid)
        if not pub_prefix or not rid_prefix:
            return False
        return pub_prefix.group(1).upper() != rid_prefix.group(1).upper()

    def _extract_pub_id_from_rid(self, rid: str) -> str:
        """Extract publication-id (e.g. ISPSC2021V1.0) from a full rid."""
        m = re.match(r'^([A-Za-z][A-Za-z0-9]*V\d+\.\d+)', rid)
        return m.group(1) if m else rid

    def _map_inline_element(
        self, src_elem: etree._Element, _in_insert: bool = False
    ) -> Optional[etree._Element]:
        """
        Map a source inline element to its v2.0 equivalent.

        Returns None for unknown/pass-through spans (caller will flatten text).
        """
        NS = self.ICC_NAMESPACE
        tag = self._local_tag(src_elem.tag)
        classes = (src_elem.get("class") or "").split()
        cls_str = " ".join(classes)

        if tag == "span":
            if "italic" in cls_str:
                elem = etree.Element(f"{{{NS}}}emphasis")
            elif "bold" in cls_str:
                elem = etree.Element(f"{{{NS}}}emphasis")
                elem.set("type", "bold")
            elif "formal_usage" in cls_str:
                elem = etree.Element(f"{{{NS}}}phrase")
                elem.set("role", "keyterm")
            elif "non_iccpub" in cls_str:
                # Non-ICC publication (state codes, ASTM, ANSI, etc.) → <publication-ref>
                # with plain text only — no publication-id, no nested <xref>.
                elem = etree.Element(f"{{{NS}}}publication-ref")
                elem.text = "".join(src_elem.itertext()).strip()
                elem.tail = src_elem.tail
                return elem
            elif "iccpub" in cls_str:
                elem = etree.Element(f"{{{NS}}}publication-ref")
                pub_attr = src_elem.get("data-pub-id") or src_elem.get("title")
                if pub_attr:
                    elem.set("publication-id", pub_attr)
            elif "deletion_marker" in cls_str:
                # deletion_marker_nonICC / deletion_marker_nonICC_CA / bottom_deletion_marker
                # → <delete role="deletion-marker"> inline marker per §13.3
                elem = etree.Element(f"{{{NS}}}delete")
                elem.set("role", "deletion-marker")
                data_changed = src_elem.get("data-changed")
                if data_changed:
                    elem.set("data-changed", data_changed)
                data_changed_in = src_elem.get("data-changed-in")
                if data_changed_in:
                    elem.set("data-changed-in", self._p_to_v_notation(data_changed_in))
                elem.tail = src_elem.tail
                return elem
            elif "write_on_line" in cls_str:
                elem = etree.Element(f"{{{NS}}}emphasis")
                elem.set("type", "underline")
            elif "content_newline_inside_td" in cls_str:
                # Line-break separator in table cells — emit as <br/>
                elem = etree.Element(f"{{{NS}}}br")
                elem.tail = "".join(src_elem.itertext())
                return elem
            elif "superscript" in cls_str or "sup" in cls_str:
                elem = etree.Element(f"{{{NS}}}sup")
            elif "subscript" in cls_str or "sub" in cls_str:
                elem = etree.Element(f"{{{NS}}}sub")
            else:
                # Unknown span class — caller will flatten to text
                return None

        elif tag in ("em", "i"):
            elem = etree.Element(f"{{{NS}}}emphasis")
        elif tag in ("strong", "b"):
            elem = etree.Element(f"{{{NS}}}emphasis")
            elem.set("type", "bold")
        elif tag == "sub":
            elem = etree.Element(f"{{{NS}}}sub")
        elif tag == "sup":
            elem = etree.Element(f"{{{NS}}}sup")
        elif tag == "code":
            elem = etree.Element(f"{{{NS}}}code")
        elif tag == "u":
            # Underline has no semantic v2 equivalent — pass through as emphasis
            elem = etree.Element(f"{{{NS}}}emphasis")
        elif tag == "a":
            href = src_elem.get("href", "")
            a_classes = (src_elem.get("class") or "").split()
            if href.startswith("#"):
                rid = href[1:]
                new_rid = self.id_transformer.transform(rid)
                # Fix 6: section_reference_standard with # href → <url href="#...">
                # Also cross-publication refs (external pub) → <url href="#...">
                if "section_reference_standard" in a_classes or self._is_external_pub_ref(new_rid):
                    elem = etree.Element(f"{{{NS}}}url")
                    elem.set("href", f"#{new_rid}")
                else:
                    elem = etree.Element(f"{{{NS}}}xref")
                    elem.set("rid", new_rid)
            elif href.startswith("http") or href.startswith("mailto:"):
                elem = etree.Element(f"{{{NS}}}url")
                elem.set("href", href)
            else:
                return None
        else:
            return None

        # Recursively copy inline content into the new element
        self._copy_inline_content(src_elem, elem, _in_insert=_in_insert)
        # Strip trailing whitespace from <sup>/<sub> — schematron requires no trailing space
        if tag in ("sup", "sub") or (tag == "span" and
                ("superscript" in cls_str or "sup" in cls_str or
                 "subscript" in cls_str or "sub" in cls_str)):
            if elem.text:
                elem.text = elem.text.rstrip()
            if len(elem) > 0:
                last_child = elem[-1]
                if last_child.tail:
                    last_child.tail = last_child.tail.rstrip()
        return elem

    # ------------------------------------------------------------------
    # Fix 4: Promulgator / References system
    # ------------------------------------------------------------------

    def _process_promulgator(
        self,
        src_sec: etree._Element,
        v2_parent: etree._Element,
        cls_map: Dict[str, CINode],
        pub_id: str,
    ) -> None:
        """
        Convert <section class="promulgator"> to:
          <promulgator id="...">
            <acronym>...</acronym>
            <address><orgname>...<street>...<city>...<state>...<postalcode>...</address>
            <references>
              <ref id="..."><titlegroup><label>...</label><title>...</title></titlegroup>
                <nav-pointer-group><nav-pointer rid="...">...</nav-pointer></nav-pointer-group>
              </ref>
            </references>
          </promulgator>
        """
        NS = self.ICC_NAMESPACE
        src_id = src_sec.get("id")

        v2_prom = etree.SubElement(v2_parent, f"{{{NS}}}promulgator")
        if src_id:
            new_id = self.id_transformer.transform(src_id)
            v2_prom.set("id", new_id)
            self.transformed_ids[src_id] = new_id

        # Process children of the promulgator section
        for child in src_sec:
            tag = self._local_tag(child.tag)
            classes = (child.get("class") or "").split()
            cls_str = " ".join(classes).lower()

            if tag == "p" and "promulgator_acronym" in cls_str:
                v2_acr = etree.SubElement(v2_prom, f"{{{NS}}}acronym")
                # May contain a plain text or an <a> with URL
                a_elem = None
                for desc in child:
                    if self._local_tag(desc.tag) == "a":
                        a_elem = desc
                        break
                if a_elem is not None:
                    href = a_elem.get("href", "")
                    if href.startswith("http"):
                        v2_url = etree.SubElement(v2_acr, f"{{{NS}}}url")
                        v2_url.set("href", href)
                        v2_url.text = "".join(a_elem.itertext()).strip()
                    else:
                        v2_acr.text = "".join(child.itertext()).strip()
                else:
                    v2_acr.text = "".join(child.itertext()).strip()

            elif tag == "div" and "promulgator_contact_info" in cls_str:
                v2_addr = etree.SubElement(v2_prom, f"{{{NS}}}address")
                for span in child:
                    if self._local_tag(span.tag) != "span":
                        continue
                    span_cls = (span.get("class") or "").lower()
                    span_text = "".join(span.itertext()).strip()
                    if "promulgator_name" in span_cls:
                        etree.SubElement(v2_addr, f"{{{NS}}}orgname").text = span_text
                    elif "street_address" in span_cls:
                        etree.SubElement(v2_addr, f"{{{NS}}}street").text = span_text
                    elif "city" in span_cls:
                        etree.SubElement(v2_addr, f"{{{NS}}}city").text = span_text
                    elif "state" in span_cls:
                        etree.SubElement(v2_addr, f"{{{NS}}}state").text = span_text
                    elif "postal_code" in span_cls:
                        etree.SubElement(v2_addr, f"{{{NS}}}postalcode").text = span_text

            elif tag == "div" and "referenced_standards" in cls_str:
                self._process_referenced_standards(child, v2_prom, pub_id)

        # Consolidate multiple <references> into one
        refs_elems = [c for c in v2_prom if self._local_tag(c.tag) == "references"]
        if len(refs_elems) > 1:
            # Keep the first, move all <ref> children from others into it
            first_refs = refs_elems[0]
            for extra in refs_elems[1:]:
                for ref_child in list(extra):
                    first_refs.append(ref_child)
                v2_prom.remove(extra)

    def _process_referenced_standards(
        self,
        src_div: etree._Element,
        v2_prom: etree._Element,
        pub_id: str,
    ) -> None:
        """
        Convert <div class="referenced_standards"> to <references> with <ref> children.
        """
        NS = self.ICC_NAMESPACE
        v2_refs = etree.SubElement(v2_prom, f"{{{NS}}}references")

        for child in src_div:
            if self._local_tag(child.tag) != "div":
                continue
            child_cls = (child.get("class") or "").lower()
            if "reference_standard" not in child_cls:
                continue

            ref_id = child.get("id")
            v2_ref = etree.SubElement(v2_refs, f"{{{NS}}}ref")
            if ref_id:
                new_ref_id = self.id_transformer.transform(ref_id)
                v2_ref.set("id", new_ref_id)
                self.transformed_ids[ref_id] = new_ref_id

            # Build titlegroup with label (number) and title
            v2_tg = etree.SubElement(v2_ref, f"{{{NS}}}titlegroup")
            for p in child:
                if self._local_tag(p.tag) != "p":
                    continue
                p_cls = (p.get("class") or "").lower()
                if "reference_standard_number" in p_cls:
                    v2_label = etree.SubElement(v2_tg, f"{{{NS}}}label")
                    self._copy_inline_content(p, v2_label)
                elif "reference_standard_title" in p_cls:
                    v2_title = etree.SubElement(v2_tg, f"{{{NS}}}title")
                    self._copy_inline_content(p, v2_title)
                elif "sections_referencing_standard" in p_cls:
                    # Build nav-pointer-group from section references
                    v2_npg = etree.SubElement(v2_ref, f"{{{NS}}}nav-pointer-group")
                    for span in p:
                        if self._local_tag(span.tag) != "span":
                            continue
                        span_cls = (span.get("class") or "").lower()
                        if "section_referencing_standard" not in span_cls:
                            continue
                        # Get the full text of the span (includes parenthetical)
                        full_text = "".join(span.itertext()).strip()
                        # Find the <a> to get the rid
                        a_elem = None
                        for desc in span:
                            if self._local_tag(desc.tag) == "a":
                                a_elem = desc
                                break
                        v2_np = etree.SubElement(v2_npg, f"{{{NS}}}nav-pointer")
                        if a_elem is not None:
                            href = a_elem.get("href", "")
                            if href.startswith("#"):
                                rid = self.id_transformer.transform(href[1:])
                                v2_np.set("rid", rid)
                        v2_np.text = full_text

        # Cleanup pass: drop empty <ref> (no titlegroup label/title content)
        # and drop the wrapping <references> if all refs are empty.
        for v2_ref in list(v2_refs):
            tg = v2_ref.find(f"{{{NS}}}titlegroup")
            has_content = False
            if tg is not None:
                for ch in tg:
                    if (ch.text or "").strip() or len(ch) > 0:
                        has_content = True
                        break
            if not has_content:
                v2_refs.remove(v2_ref)
        if len(v2_refs) == 0:
            v2_prom.remove(v2_refs)

    # ------------------------------------------------------------------
    # Fix 5: Where-list structure
    # ------------------------------------------------------------------

    def _process_where_list(
        self,
        src_div: etree._Element,
        v2_parent: etree._Element,
        cls_map: Dict[str, CINode],
        pub_id: str,
    ) -> None:
        """
        Convert <div class="where"> to:
          <where-list>
            <var-def><p>where:</p></var-def>
            <var-entries>
              <var-entry><varname>X =</varname><vardesc><p>...</p></vardesc></var-entry>
            </var-entries>
          </where-list>

        XSD only allows <where-list> inside an <equation> (see schema
        comment "2-24-2026 GS only permit where-list in block equations").

        Resolution strategy:
          1. If the preceding sibling in *v2_parent* is an <equation>,
             append the where-list inside that equation.
          2. Otherwise (no equation context, or hosted inside <li>/<td>),
             flatten the contents into plain <p> elements so we don't
             produce an invalid structure.
        """
        NS = self.ICC_NAMESPACE
        prev_sibling = v2_parent[-1] if len(v2_parent) else None
        prev_local = self._local_tag(prev_sibling.tag) if prev_sibling is not None else ""

        host: Optional[etree._Element] = None
        if prev_local == "equation":
            host = prev_sibling

        if host is None:
            # No equation to attach to — flatten contents into <p>.
            for child in src_div:
                tag = self._local_tag(child.tag)
                child_cls = (child.get("class") or "").lower()
                if tag == "p":
                    v2_p = etree.SubElement(v2_parent, f"{{{NS}}}p")
                    self._copy_inline_content(child, v2_p)
                elif tag == "div" and "dual_columns" in child_cls:
                    for p_child in child:
                        if self._local_tag(p_child.tag) != "p":
                            continue
                        v2_p = etree.SubElement(v2_parent, f"{{{NS}}}p")
                        self._copy_inline_content(p_child, v2_p)
            return

        v2_wl = etree.SubElement(host, f"{{{NS}}}where-list")

        for child in src_div:
            tag = self._local_tag(child.tag)
            child_cls = (child.get("class") or "").lower()

            if tag == "p" and "dual_columns" not in child_cls:
                # "where:" paragraph → <var-def>
                v2_vd = etree.SubElement(v2_wl, f"{{{NS}}}var-def")
                v2_p = etree.SubElement(v2_vd, f"{{{NS}}}p")
                self._copy_inline_content(child, v2_p)

            elif tag == "div" and "dual_columns" in child_cls:
                # Variable entries
                v2_entries = etree.SubElement(v2_wl, f"{{{NS}}}var-entries")
                for p_child in child:
                    if self._local_tag(p_child.tag) != "p":
                        continue
                    self._process_where_entry(p_child, v2_entries)
                # XSD: var-entries requires >=1 var-entry; drop if empty
                if len(v2_entries) == 0:
                    v2_wl.remove(v2_entries)

        # XSD: where-list requires at least one var-def OR var-entries. If
        # we produced nothing, drop the empty wrapper.
        if len(v2_wl) == 0:
            host.remove(v2_wl)

    def _process_where_entry(
        self,
        src_p: etree._Element,
        v2_entries: etree._Element,
    ) -> None:
        """
        Convert a <p> with <span class="column1">X</span> = <span class="column2">desc</span>
        to <var-entry><varname>X =</varname><vardesc><p>desc</p></vardesc></var-entry>
        """
        NS = self.ICC_NAMESPACE
        v2_entry = etree.SubElement(v2_entries, f"{{{NS}}}var-entry")
        v2_varname = etree.SubElement(v2_entry, f"{{{NS}}}varname")
        v2_vardesc = etree.SubElement(v2_entry, f"{{{NS}}}vardesc")
        v2_vd_p = etree.SubElement(v2_vardesc, f"{{{NS}}}p")

        # Parse the <p>: column1 content + " =" goes to varname,
        # column2 content goes to vardesc
        # Structure: <span class="column1">...</span> = <span class="column2">...</span>
        found_eq = False
        for child in src_p:
            if self._local_tag(child.tag) != "span":
                continue
            span_cls = (child.get("class") or "").lower()
            if "column1" in span_cls:
                # Copy inline content to varname
                self._copy_inline_content(child, v2_varname)
            elif "column2" in span_cls:
                # Copy inline content to vardesc <p>
                self._copy_inline_content(child, v2_vd_p)
                found_eq = True

        # Add " =" to varname text (comes from text between column1 and column2 spans)
        # The "=" sign is in the tail of the column1 span or src_p text
        # Append it to varname
        eq_text = ""
        for child in src_p:
            if self._local_tag(child.tag) == "span":
                span_cls = (child.get("class") or "").lower()
                if "column1" in span_cls:
                    # The "=" is in child.tail
                    tail = (child.tail or "").strip()
                    if tail:
                        eq_text = " " + tail
                    break

        if eq_text:
            if len(v2_varname):
                last = v2_varname[-1]
                last.tail = (last.tail or "") + eq_text
            else:
                v2_varname.text = (v2_varname.text or "") + eq_text

    # ==========================================================================
    # END OF transform_v2 methods
    # ==========================================================================


def transform_to_xml_v2(
    root_node: CINode,
    output_path: Optional[Path] = None,
) -> etree._Element:
    """
    Quick function to transform CI tree to XML v2.0.
    
    Args:
        root_node: Root of classified CI tree
        output_path: Optional path to save output
        
    Returns:
        Root XML v2.0 element
    """
    transformer = XMLTransformer()
    root_element = transformer.transform_and_update_references(root_node)
    
    if output_path:
        transformer.save_to_file(root_element, output_path)
    
    return root_element
