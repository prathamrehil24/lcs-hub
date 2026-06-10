"""
Change Tracking Module for ICC XML 2.0

Handles <insert>, <delete>, <block-insert>, <block-delete> elements
per ICC_XML2_Agent_Standard.md Section 13.
"""

from typing import Optional
from lxml import etree

from app.core.logging import get_logger

logger = get_logger(__name__)


class ChangeTracker:
    """
    Adds change tracking markup to XML 2.0 elements.
    
    Per standard Section 13:
    - <insert> for changed text content
    - <delete> for deletion markers
    - <block-insert> for figures/equations
    - <block-delete> for figures/equations
    - data-changed attribute with levels
    - data-changed-in attribute with publication ID
    """
    
    ICC_NAMESPACE = "https://schema.iccsafe.org/book/schema/1.0"
    
    # Change levels per Section 13.1
    CHANGE_LEVELS = {
        'i-code': 'changed_level0',
        'state': 'changed_level1',
        'local': 'changed_level2',
    }
    
    def __init__(self, publication_id: Optional[str] = None):
        """
        Initialize change tracker.
        
        Args:
            publication_id: Publication ID for data-changed-in attribute
        """
        self.publication_id = publication_id
    
    def wrap_text_insert(
        self,
        text: str,
        change_level: str = 'changed_level0',
        changed_in: Optional[str] = None
    ) -> etree._Element:
        """
        Wrap text in <insert> element.
        
        Per Section 13.2:
        ATTRIBUTES (both expected, but if one is missing in source, do not add it):
            data-changed="changed_level0|changed_level1|changed_level2"
            data-changed-in="[PUBLICATION_ID]"
        
        RULES:
        - NEVER merge adjacent <insert> elements. Each one is kept separate.
        - Each text node descendant of an element with data-changed attributes must be
          individually wrapped in <insert> with matching attributes.
        
        Args:
            text: Text content to wrap
            change_level: Change level (changed_level0, changed_level1, changed_level2)
            changed_in: Publication ID where change was made
            
        Returns:
            <insert> element
        """
        insert = etree.Element(f"{{{self.ICC_NAMESPACE}}}insert")
        insert.set('data-changed', change_level)
        
        if changed_in or self.publication_id:
            insert.set('data-changed-in', changed_in or self.publication_id)
        
        insert.text = text
        
        return insert
    
    def create_delete_marker(
        self,
        change_level: str = 'changed_level0',
        changed_in: Optional[str] = None,
        revision_by: Optional[str] = None
    ) -> etree._Element:
        """
        Create <delete> element with deletion marker.
        
        Per Section 13.3:
        <delete role="deletion-marker"> is wrapped in <p>.
        
        ATTRIBUTES (both required):
            data-changed="changed_level0|changed_level1|changed_level2"
            data-changed-in="[PUBLICATION_ID]"
        
        Also takes optional: revision-by="ICC"
        
        Args:
            change_level: Change level
            changed_in: Publication ID
            revision_by: Who made the revision (e.g., "ICC")
            
        Returns:
            <p> element containing <delete> marker
        """
        # Create paragraph wrapper
        p = etree.Element(f"{{{self.ICC_NAMESPACE}}}p")
        
        # Create delete marker
        delete = etree.SubElement(p, f"{{{self.ICC_NAMESPACE}}}delete")
        delete.set('role', 'deletion-marker')
        delete.set('data-changed', change_level)
        
        if changed_in or self.publication_id:
            delete.set('data-changed-in', changed_in or self.publication_id)
        
        if revision_by:
            delete.set('revision-by', revision_by)
        
        return p
    
    def wrap_block_insert(
        self,
        mediaobject: etree._Element,
        change_level: str = 'changed_level0',
        changed_in: Optional[str] = None
    ) -> etree._Element:
        """
        Wrap mediaobject in <block-insert>.
        
        Per Section 13.6:
        <block-insert> is used ONLY with:
        - <equation> / <informal-equation>
        - <figure> / <informal-figure>
        
        They wrap <mediaobject> to indicate the content was added.
        
        Args:
            mediaobject: <mediaobject> element to wrap
            change_level: Change level
            changed_in: Publication ID
            
        Returns:
            <block-insert> element
        """
        block_insert = etree.Element(f"{{{self.ICC_NAMESPACE}}}block-insert")
        block_insert.set('data-changed', change_level)
        
        if changed_in or self.publication_id:
            block_insert.set('data-changed-in', changed_in or self.publication_id)
        
        block_insert.append(mediaobject)
        
        return block_insert
    
    def wrap_block_delete(
        self,
        mediaobject: etree._Element,
        change_level: str = 'changed_level0',
        changed_in: Optional[str] = None
    ) -> etree._Element:
        """
        Wrap mediaobject in <block-delete>.
        
        Per Section 13.6:
        <block-delete> is used ONLY with:
        - <equation> / <informal-equation>
        - <figure> / <informal-figure>
        
        They wrap <mediaobject> to indicate the content was deleted.
        
        Args:
            mediaobject: <mediaobject> element to wrap
            change_level: Change level
            changed_in: Publication ID
            
        Returns:
            <block-delete> element
        """
        block_delete = etree.Element(f"{{{self.ICC_NAMESPACE}}}block-delete")
        block_delete.set('data-changed', change_level)
        
        if changed_in or self.publication_id:
            block_delete.set('data-changed-in', changed_in or self.publication_id)
        
        block_delete.append(mediaobject)
        
        return block_delete
    
    def process_changed_class(
        self,
        element: etree._Element,
        parent: etree._Element
    ) -> None:
        """
        Process Gen 1 class="changed_ICC" attribute.
        
        Per Section 13.2:
        Gen 1 class="changed_ICC": wrap each non-whitespace text node descendant
        individually with <insert>.
        
        Args:
            element: Source element with changed_ICC class
            parent: Target parent element in XML 2.0
        """
        # Get all text nodes from element
        for text_node in element.itertext():
            if text_node.strip():  # Only non-whitespace text
                insert = self.wrap_text_insert(text_node)
                parent.append(insert)
    
    def is_deletion_marker_class(self, class_attr: Optional[str]) -> bool:
        """
        Check if class indicates a deletion marker.
        
        Per Section 13.3:
        Gen 1 classes that convert to <delete role="deletion-marker">:
        - class="deletion_marker"
        - class="deletion_marker_paragraph"
        - class="deletion_marker_nonICC"
        - class="deletion_marker_nonICC_[state/city]"
        - class="deletion_marker_nonICC_para"
        
        Args:
            class_attr: Class attribute value
            
        Returns:
            True if deletion marker class
        """
        if not class_attr:
            return False
        
        deletion_classes = [
            'deletion_marker',
            'deletion_marker_paragraph',
            'deletion_marker_nonICC',
            'deletion_marker_nonICC_para',
        ]
        
        # Check for exact matches
        if class_attr in deletion_classes:
            return True
        
        # Check for state/city variations
        if class_attr.startswith('deletion_marker_nonICC_'):
            return True
        
        return False
    
    def should_remove_deleted_content(
        self,
        element: etree._Element,
        publication_type: str = 'i-code'
    ) -> bool:
        """
        Determine if deleted content should be removed.
        
        Per Section 13.4:
        FOR I-CODE PUBLICATIONS ONLY:
            Content marked <del> or class="deleted_ICC" → REMOVE ENTIRELY.
        
        FOR ALL OTHER PUBLICATION TYPES:
            Convert normally.
        
        Args:
            element: Source element
            publication_type: Type of publication ('i-code' or other)
            
        Returns:
            True if content should be removed
        """
        if publication_type.lower() != 'i-code':
            return False
        
        # Check if element is <del> tag
        if element.tag == 'del':
            return True
        
        # Check for deleted_ICC class
        class_attr = element.get('class', '')
        if 'deleted_ICC' in class_attr:
            return True
        
        return False


def wrap_insert(
    text: str,
    publication_id: Optional[str] = None,
    change_level: str = 'changed_level0'
) -> etree._Element:
    """
    Convenience function to wrap text in <insert>.
    
    Args:
        text: Text to wrap
        publication_id: Publication ID
        change_level: Change level
        
    Returns:
        <insert> element
    """
    tracker = ChangeTracker(publication_id)
    return tracker.wrap_text_insert(text, change_level, publication_id)
