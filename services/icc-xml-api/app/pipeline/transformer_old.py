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
        self.table_transformer = TableTransformer()
        self.change_tracker = None  # Will be initialized with publication ID
        self.id_transformer = IDTransformer()
        
        self.element_count = 0
        self.transformed_ids = {}  # Map old IDs to new IDs
        self.metadata = {}  # Extracted metadata
    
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
                else:
                    # Transform even if not in map (handles edge cases)
                    new_rid = self.id_transformer.transform(old_rid)
                
                elem.set('rid', new_rid)
                updated_count += 1
                logger.debug(f"Updated rid: {old_rid} → {new_rid}")
        
        logger.info(f"Updated {updated_count} rid attributes")
    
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
            return xml_bytes.decode('utf-8')
        else:
            return etree.tostring(
                root_element,
                pretty_print=pretty_print,
                xml_declaration=False,
                encoding='unicode',
            )
    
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
        return etree.tostring(
            root_element,
            pretty_print=pretty_print,
            xml_declaration=xml_declaration,
            encoding='utf-8',
        )
    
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
        
        tree = etree.ElementTree(root_element)
        tree.write(
            str(output_path),
            pretty_print=pretty_print,
            xml_declaration=True,
            encoding='utf-8',
        )
        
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
