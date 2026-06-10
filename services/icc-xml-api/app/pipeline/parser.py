"""
XML Parser Module

Stage 1 of the conversion pipeline: Parse XML v1.0 files.

Responsibilities:
- Load and parse XML v1.0 files using lxml
- Validate XML syntax
- Handle namespaces
- Extract basic structure
"""

import re
from pathlib import Path
from typing import Optional, Union

from lxml import etree

from app.core.logging import get_logger
from app.utils.xml_helpers import remove_namespace

logger = get_logger(__name__)


class XMLParserError(Exception):
    """Exception raised when XML parsing fails."""
    pass


class XMLParser:
    """
    XML v1.0 parser using lxml.
    
    Parses ICC XML v1.0 files and returns an lxml ElementTree.
    """
    
    # Common XML v1.0 namespaces
    XHTML_NAMESPACE = "http://www.w3.org/1999/xhtml"
    
    NAMESPACES = {
        'xhtml': XHTML_NAMESPACE,
        'xml': 'http://www.w3.org/XML/1998/namespace',
    }
    
    def __init__(self, remove_blank_text: bool = True):
        """
        Initialize parser.
        
        Args:
            remove_blank_text: If True, remove insignificant whitespace
        """
        self.remove_blank_text = remove_blank_text
        self.parser = etree.XMLParser(
            remove_blank_text=remove_blank_text,
            remove_comments=True,
            remove_pis=True,  # Remove processing instructions
            recover=False,  # Don't try to recover from errors
        )
    
    def parse(
        self,
        source: Union[str, Path, bytes],
    ) -> etree._ElementTree:
        """
        Parse XML from file path, string, or bytes.
        
        Args:
            source: XML file path, XML string, or XML bytes
            
        Returns:
            lxml ElementTree
            
        Raises:
            XMLParserError: If parsing fails
        """
        try:
            if isinstance(source, (str, Path)):
                source_path = Path(source)
                
                # Check if it's a file path
                if source_path.exists() and source_path.is_file():
                    logger.info(f"Parsing XML file: {source_path}")
                    return self._parse_file(source_path)
                else:
                    # Treat as XML string
                    logger.info("Parsing XML from string")
                    return self._parse_string(str(source))
            
            elif isinstance(source, bytes):
                logger.info("Parsing XML from bytes")
                return self._parse_bytes(source)
            
            else:
                raise XMLParserError(
                    f"Unsupported source type: {type(source)}"
                )
        
        except etree.XMLSyntaxError as e:
            logger.error(f"XML syntax error: {e}")
            raise XMLParserError(f"XML syntax error: {e}") from e
        
        except Exception as e:
            logger.error(f"Unexpected error parsing XML: {e}")
            raise XMLParserError(f"Failed to parse XML: {e}") from e
    
    # Matches xmlns:schemaLocation="..." or xmlns:schemaLocation='...'
    # These are invalid namespace declarations found in some ICC v1.0 files
    # (the value contains spaces so it is not a valid URI).
    _BAD_XMLNS_SCHEMA_LOCATION = re.compile(
        rb'''xmlns:schemaLocation\s*=\s*(?:"[^"]*"|'[^']*')'''
    )

    def _sanitize_bytes(self, data: bytes) -> bytes:
        """Remove malformed xmlns:schemaLocation declarations before parsing."""
        cleaned = self._BAD_XMLNS_SCHEMA_LOCATION.sub(b'', data)
        if cleaned != data:
            logger.info(
                "Stripped invalid xmlns:schemaLocation attribute from XML before parsing"
            )
        return cleaned

    def _parse_file(self, file_path: Path) -> etree._ElementTree:
        """Parse XML from file."""
        with open(file_path, 'rb') as f:
            raw = f.read()
        return etree.fromstring(self._sanitize_bytes(raw), self.parser).getroottree()

    def _parse_string(self, xml_string: str) -> etree._ElementTree:
        """Parse XML from string."""
        return etree.fromstring(
            self._sanitize_bytes(xml_string.encode('utf-8')),
            self.parser
        ).getroottree()

    def _parse_bytes(self, xml_bytes: bytes) -> etree._ElementTree:
        """Parse XML from bytes."""
        return etree.fromstring(self._sanitize_bytes(xml_bytes), self.parser).getroottree()
    
    def validate_structure(self, tree: etree._ElementTree) -> bool:
        """
        Validate basic XML v1.0 structure.
        
        Args:
            tree: Parsed XML tree
            
        Returns:
            True if structure is valid
            
        Raises:
            XMLParserError: If structure is invalid
        """
        root = tree.getroot()
        
        # Check root element exists
        if root is None:
            raise XMLParserError("No root element found")
        
        # Log root element info
        root_tag = remove_namespace(root.tag)
        logger.info(f"Root element: {root_tag}")
        
        # Check for common v1.0 root elements
        expected_roots = [
            'html',
            'iccxml',
            'publication',
            'book',
            'chapter',
        ]
        
        if root_tag not in expected_roots:
            logger.warning(
                f"Unexpected root element '{root_tag}'. "
                f"Expected one of: {expected_roots}"
            )
        
        # Count elements
        element_count = len(list(root.iter()))
        logger.info(f"Total elements in document: {element_count}")
        
        if element_count == 0:
            raise XMLParserError("Document contains no elements")
        
        return True
    
    def get_statistics(self, tree: etree._ElementTree) -> dict:
        """
        Get statistics about the parsed XML.
        
        Args:
            tree: Parsed XML tree
            
        Returns:
            Dictionary with statistics
        """
        root = tree.getroot()
        
        # Count elements by tag
        tag_counts = {}
        for elem in root.iter():
            tag = remove_namespace(elem.tag)
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
        
        # Count total elements
        total_elements = len(list(root.iter()))
        
        # Count elements with IDs
        elements_with_id = len([
            elem for elem in root.iter()
            if elem.get('id')
        ])
        
        # Count images
        img_elements = len(list(root.iter('img'))) + len(list(root.iter('image')))
        
        # Count tables
        table_elements = len(list(root.iter('table')))
        
        # Count lists
        ul_elements = len(list(root.iter('ul')))
        ol_elements = len(list(root.iter('ol')))
        
        stats = {
            'total_elements': total_elements,
            'elements_with_id': elements_with_id,
            'unique_tags': len(tag_counts),
            'images': img_elements,
            'tables': table_elements,
            'unordered_lists': ul_elements,
            'ordered_lists': ol_elements,
            'tag_counts': tag_counts,
        }
        
        logger.info(f"XML statistics: {stats}")
        return stats
    
    def extract_metadata(self, tree: etree._ElementTree) -> dict:
        """
        Extract metadata from XML document.
        
        Args:
            tree: Parsed XML tree
            
        Returns:
            Dictionary with metadata
        """
        root = tree.getroot()
        metadata = {}
        
        # Try to extract publication info from root attributes
        if root.get('id'):
            metadata['root_id'] = root.get('id')
        
        # Also check body element for ID (common in HTML-based XML)
        body = root.find('.//{http://www.w3.org/1999/xhtml}body')
        if body is None:
            body = root.find('.//body')
        if body is not None and body.get('id'):
            metadata['root_id'] = body.get('id')
        
        # Look for meta elements (with and without namespace)
        for meta in root.findall('.//{http://www.w3.org/1999/xhtml}meta'):
            name = meta.get('name')
            content = meta.get('content')
            if name and content:
                metadata[name] = content
        
        for meta in root.findall('.//meta'):
            name = meta.get('name')
            content = meta.get('content')
            if name and content:
                metadata[name] = content
        
        # Look for title elements (with and without namespace)
        titles = root.findall('.//{http://www.w3.org/1999/xhtml}title')
        if not titles:
            titles = root.findall('.//title')
        if titles and titles[0].text:
            metadata['title'] = titles[0].text
        
        logger.debug(f"Extracted metadata: {metadata}")
        return metadata
    
    @classmethod
    def parse_file(
        cls,
        file_path: Union[str, Path],
    ) -> etree._ElementTree:
        """
        Convenience method to parse a file.
        
        Args:
            file_path: Path to XML file
            
        Returns:
            Parsed XML tree
        """
        parser = cls()
        return parser.parse(file_path)
    
    @classmethod
    def parse_string(cls, xml_string: str) -> etree._ElementTree:
        """
        Convenience method to parse a string.
        
        Args:
            xml_string: XML as string
            
        Returns:
            Parsed XML tree
        """
        parser = cls()
        return parser.parse(xml_string)


def parse_xml(source: Union[str, Path, bytes]) -> etree._ElementTree:
    """
    Quick function to parse XML.
    
    Args:
        source: XML file path, string, or bytes
        
    Returns:
        Parsed XML tree
    """
    parser = XMLParser()
    tree = parser.parse(source)
    parser.validate_structure(tree)
    return tree
