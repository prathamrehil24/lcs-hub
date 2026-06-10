"""
XML Normalizer Module

Stage 2 of the conversion pipeline: Normalize XML v1.0 to Canonical Intermediate (CI) tree.

Responsibilities:
- Convert lxml ElementTree to CI tree structure
- Extract title information from headings
- Identify node types (structural, inline, metadata)
- Build parent-child relationships
- Prepare for AI classification
"""

from typing import Dict, List, Optional
from lxml import etree

from app.core.logging import get_logger
from app.models import CINode, NodeType, TitleInfo
from app.utils.xml_helpers import (
    extract_title_parts,
    get_all_text,
    get_attrs_dict,
    get_classes,
    get_element_text,
    get_nesting_level,
    has_class,
    is_empty_element,
    remove_namespace,
)

logger = get_logger(__name__)


class NormalizerError(Exception):
    """Exception raised when normalization fails."""
    pass


class XMLNormalizer:
    """
    Converts lxml ElementTree to Canonical Intermediate (CI) tree.
    
    The CI tree is a normalized, JSON-serializable representation
    that decouples parsing from transformation.
    """
    
    # Element types mapping
    STRUCTURAL_ELEMENTS = {
        'section', 'div', 'article', 'chapter', 'part',
        'appendix', 'body', 'front', 'back', 'header', 'footer', 'main',
    }
    
    HEADING_ELEMENTS = {
        'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
        'title', 'heading',
    }
    
    INLINE_ELEMENTS = {
        'span', 'a', 'em', 'strong', 'i', 'b', 'u',
        'sub', 'sup', 'code', 'emphasis',
    }
    
    LIST_ELEMENTS = {'ul', 'ol', 'list'}
    LIST_ITEM_ELEMENTS = {'li', 'list-item'}
    
    TABLE_ELEMENTS = {'table'}
    
    IMAGE_ELEMENTS = {'img', 'image', 'figure'}
    
    def __init__(self):
        """Initialize normalizer."""
        self.node_counter = 0
        self.node_map: Dict[str, CINode] = {}  # Map element IDs to CI nodes
    
    def normalize(self, tree: etree._ElementTree) -> CINode:
        """
        Normalize an lxml tree to CI tree.
        
        Args:
            tree: Parsed lxml ElementTree
            
        Returns:
            Root CI node
        """
        self.node_counter = 0
        self.node_map = {}
        
        root_element = tree.getroot()
        logger.info(f"Normalizing tree with root: {remove_namespace(root_element.tag)}")
        
        root_node = self._process_element(root_element, parent_id=None, nesting_level=0)
        
        logger.info(f"Created CI tree with {self.node_counter} nodes")
        return root_node
    
    def _process_element(
        self,
        element: etree._Element,
        parent_id: Optional[str],
        nesting_level: int,
    ) -> CINode:
        """
        Process a single element and its children.
        
        Args:
            element: lxml element
            parent_id: Parent node ID
            nesting_level: Nesting depth from root
            
        Returns:
            CI node
        """
        # Generate node ID
        node_id = self._generate_node_id()
        
        # Get basic element info
        tag = remove_namespace(element.tag)
        classes = get_classes(element)
        attrs = get_attrs_dict(element)
        
        # Determine node type
        node_type = self._determine_node_type(tag, classes)
        
        # Create base CI node
        ci_node = CINode(
            node_id=node_id,
            node_type=node_type,
            source_tag=tag,
            source_classes=classes,
            source_attrs=attrs,
            parent_id=parent_id,
            nesting_level=nesting_level,
        )
        
        # Extract title information for headings
        if tag in self.HEADING_ELEMENTS:
            title_parts = extract_title_parts(element)
            if any(title_parts.values()):
                ci_node.title_info = TitleInfo(**title_parts)
        
        # Get text content for inline/content elements
        if node_type in [NodeType.INLINE, NodeType.CONTENT]:
            text = get_element_text(element)
            if text:
                ci_node.text_content = text
        
        # Process children
        for child_element in element:
            # Skip empty elements
            if is_empty_element(child_element):
                continue
            
            child_node = self._process_element(
                child_element,
                parent_id=node_id,
                nesting_level=nesting_level + 1,
            )
            ci_node.children.append(child_node)
        
        # Store in node map if it has an ID
        if 'id' in attrs:
            self.node_map[attrs['id']] = ci_node
        
        return ci_node
    
    def _determine_node_type(self, tag: str, classes: List[str]) -> NodeType:
        """
        Determine the node type based on tag and classes.
        
        Args:
            tag: Element tag name
            classes: CSS classes
            
        Returns:
            NodeType enum value
        """
        tag_lower = tag.lower()
        
        # Heading elements -> metadata
        if tag_lower in self.HEADING_ELEMENTS:
            return NodeType.METADATA
        
        # Structural elements
        if tag_lower in self.STRUCTURAL_ELEMENTS:
            return NodeType.STRUCTURAL
        
        # List elements
        if tag_lower in self.LIST_ELEMENTS:
            return NodeType.LIST
        
        if tag_lower in self.LIST_ITEM_ELEMENTS:
            return NodeType.LIST_ITEM
        
        # Table elements
        if tag_lower in self.TABLE_ELEMENTS:
            return NodeType.TABLE
        
        # Image elements
        if tag_lower in self.IMAGE_ELEMENTS:
            return NodeType.IMAGE
        
        # Inline elements
        if tag_lower in self.INLINE_ELEMENTS:
            return NodeType.INLINE
        
        # Check classes for hints
        if 'chapter' in classes or 'section' in classes:
            return NodeType.STRUCTURAL
        
        if 'figure' in classes or 'image' in classes:
            return NodeType.IMAGE
        
        # Default to structural for unknown block-level elements
        # Default to inline for unknown inline elements
        block_elements = {'div', 'p', 'blockquote', 'pre'}
        if tag_lower in block_elements:
            return NodeType.STRUCTURAL
        
        return NodeType.INLINE
    
    def _generate_node_id(self) -> str:
        """Generate unique node ID."""
        self.node_counter += 1
        return f"n{self.node_counter:06d}"
    
    def get_statistics(self, root_node: CINode) -> dict:
        """
        Get statistics about the CI tree.
        
        Args:
            root_node: Root CI node
            
        Returns:
            Dictionary with statistics
        """
        stats = {
            'total_nodes': 0,
            'structural_nodes': 0,
            'inline_nodes': 0,
            'metadata_nodes': 0,
            'list_nodes': 0,
            'table_nodes': 0,
            'image_nodes': 0,
            'nodes_with_title_info': 0,
            'max_nesting_level': 0,
        }
        
        def count_nodes(node: CINode):
            stats['total_nodes'] += 1
            
            # Count by type
            if node.node_type == NodeType.STRUCTURAL:
                stats['structural_nodes'] += 1
            elif node.node_type == NodeType.INLINE:
                stats['inline_nodes'] += 1
            elif node.node_type == NodeType.METADATA:
                stats['metadata_nodes'] += 1
            elif node.node_type == NodeType.LIST:
                stats['list_nodes'] += 1
            elif node.node_type == NodeType.TABLE:
                stats['table_nodes'] += 1
            elif node.node_type == NodeType.IMAGE:
                stats['image_nodes'] += 1
            
            # Count nodes with title info
            if node.title_info:
                stats['nodes_with_title_info'] += 1
            
            # Track max nesting level
            if node.nesting_level > stats['max_nesting_level']:
                stats['max_nesting_level'] = node.nesting_level
            
            # Recurse to children
            for child in node.children:
                count_nodes(child)
        
        count_nodes(root_node)
        
        logger.info(f"CI tree statistics: {stats}")
        return stats
    
    def find_nodes_by_type(
        self,
        root_node: CINode,
        node_type: NodeType,
    ) -> List[CINode]:
        """
        Find all nodes of a specific type.
        
        Args:
            root_node: Root CI node
            node_type: Node type to find
            
        Returns:
            List of matching nodes
        """
        results = []
        
        def traverse(node: CINode):
            if node.node_type == node_type:
                results.append(node)
            
            for child in node.children:
                traverse(child)
        
        traverse(root_node)
        return results
    
    def find_nodes_needing_classification(
        self,
        root_node: CINode,
    ) -> List[CINode]:
        """
        Find nodes that need AI classification.
        
        Typically structural nodes (sections, divs) that will become
        level-N elements in XML v2.0.
        
        Args:
            root_node: Root CI node
            
        Returns:
            List of nodes needing classification
        """
        return self.find_nodes_by_type(root_node, NodeType.STRUCTURAL)
    
    @classmethod
    def normalize_tree(cls, tree: etree._ElementTree) -> CINode:
        """
        Convenience method to normalize a tree.
        
        Args:
            tree: lxml ElementTree
            
        Returns:
            Root CI node
        """
        normalizer = cls()
        return normalizer.normalize(tree)


def normalize_xml(tree: etree._ElementTree) -> CINode:
    """
    Quick function to normalize XML tree to CI tree.
    
    Args:
        tree: lxml ElementTree
        
    Returns:
        Root CI node
    """
    normalizer = XMLNormalizer()
    return normalizer.normalize(tree)
