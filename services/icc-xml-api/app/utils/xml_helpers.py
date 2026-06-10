"""
XML Helper Utilities

Common XML processing utilities for the conversion pipeline.
"""

from typing import Any, Dict, List, Optional
from lxml import etree

from app.core.logging import get_logger

logger = get_logger(__name__)


def get_element_text(element: etree._Element, default: str = "") -> str:
    """
    Get text content from an element, handling None cases.
    
    Args:
        element: lxml element
        default: Default value if element has no text
        
    Returns:
        Text content or default
    """
    if element is None:
        return default
    
    text = element.text
    return text.strip() if text else default


def get_element_tail(element: etree._Element, default: str = "") -> str:
    """
    Get tail text from an element.
    
    Args:
        element: lxml element
        default: Default value if element has no tail
        
    Returns:
        Tail text or default
    """
    if element is None:
        return default
    
    tail = element.tail
    return tail.strip() if tail else default


def get_all_text(element: etree._Element) -> str:
    """
    Get all text content from element and descendants.
    
    Args:
        element: lxml element
        
    Returns:
        Combined text content
    """
    if element is None:
        return ""
    
    # Use itertext() to get all text from element and descendants
    texts = [text.strip() for text in element.itertext() if text.strip()]
    return " ".join(texts)


def get_classes(element: etree._Element) -> List[str]:
    """
    Get CSS classes from element's class attribute.
    
    Args:
        element: lxml element
        
    Returns:
        List of class names
    """
    if element is None:
        return []
    
    class_attr = element.get("class", "")
    if not class_attr:
        return []
    
    return [cls.strip() for cls in class_attr.split() if cls.strip()]


def has_class(element: etree._Element, class_name: str) -> bool:
    """
    Check if element has a specific CSS class.
    
    Args:
        element: lxml element
        class_name: Class name to check
        
    Returns:
        True if element has the class
    """
    classes = get_classes(element)
    return class_name in classes


def get_attrs_dict(element: etree._Element) -> Dict[str, str]:
    """
    Get all attributes as a dictionary.
    
    Args:
        element: lxml element
        
    Returns:
        Dictionary of attribute name -> value
    """
    if element is None:
        return {}
    
    return dict(element.attrib)


def find_children_by_tag(
    element: etree._Element,
    tag: str,
    recursive: bool = False
) -> List[etree._Element]:
    """
    Find child elements by tag name.
    
    Args:
        element: Parent element
        tag: Tag name to find
        recursive: If True, search descendants; if False, only direct children
        
    Returns:
        List of matching elements
    """
    if element is None:
        return []
    
    if recursive:
        return element.findall(f".//{tag}")
    else:
        return element.findall(f"./{tag}")


def find_children_by_class(
    element: etree._Element,
    class_name: str,
    recursive: bool = False
) -> List[etree._Element]:
    """
    Find child elements by CSS class.
    
    Args:
        element: Parent element
        class_name: Class name to find
        recursive: If True, search descendants; if False, only direct children
        
    Returns:
        List of matching elements
    """
    if element is None:
        return []
    
    # Use XPath to find elements with the class
    prefix = ".//" if recursive else "./"
    xpath = f"{prefix}*[contains(concat(' ', normalize-space(@class), ' '), ' {class_name} ')]"
    
    return element.xpath(xpath)


def is_empty_element(element: etree._Element) -> bool:
    """
    Check if element is empty (no text, no children).
    
    Args:
        element: lxml element
        
    Returns:
        True if element is empty
    """
    if element is None:
        return True
    
    # Check for text content
    if element.text and element.text.strip():
        return False
    
    # Check for children
    if len(element) > 0:
        return False
    
    # Check for tail text
    if element.tail and element.tail.strip():
        return False
    
    return True


def remove_namespace(tag: str) -> str:
    """
    Remove namespace prefix from tag name.
    
    Args:
        tag: Tag name (e.g., "{http://www.w3.org/1999/xhtml}section")
        
    Returns:
        Tag name without namespace (e.g., "section")
    """
    if '}' in tag:
        return tag.split('}', 1)[1]
    return tag


def create_element(
    tag: str,
    text: Optional[str] = None,
    attrib: Optional[Dict[str, str]] = None,
    nsmap: Optional[Dict[str, str]] = None,
) -> etree._Element:
    """
    Create a new XML element.
    
    Args:
        tag: Tag name
        text: Text content
        attrib: Attributes dictionary
        nsmap: Namespace map
        
    Returns:
        New lxml element
    """
    elem = etree.Element(tag, attrib=attrib or {}, nsmap=nsmap)
    if text:
        elem.text = text
    return elem


def extract_title_parts(heading: etree._Element) -> Dict[str, Optional[str]]:
    """
    Extract title parts from a heading element (h1, h2, h3, etc.).
    
    Looks for common patterns:
    - <span class="label">CHAPTER</span>
    - <span class="number">8</span>
    - <span class="chapter_title">TITLE</span>
    
    Args:
        heading: Heading element (h1, h2, h3, etc.)
        
    Returns:
        Dictionary with 'label', 'number', 'title', 'correlated_number'
    """
    parts = {
        'label': None,
        'number': None,
        'title': None,
        'correlated_number': None,
    }
    
    if heading is None:
        return parts
    
    # Look for spans with specific classes
    for span in heading.findall('.//span'):
        classes = get_classes(span)
        text = get_element_text(span)
        
        if not text:
            continue
        
        # Label (CHAPTER, SECTION, etc.)
        if 'label' in classes:
            parts['label'] = text
        
        # Number (8, 801.1, etc.)
        elif 'number' in classes:
            parts['number'] = text
        
        # Title text
        elif any(cls.endswith('_title') for cls in classes):
            parts['title'] = text
        
        # Correlated number (e.g., E802.1)
        elif 'correlated' in classes or 'corr' in classes:
            parts['correlated_number'] = text
    
    # If no title found in spans, use remaining text from heading
    if not parts['title']:
        # Get all text not already captured
        title_text = get_all_text(heading)
        # Remove label and number if present
        if parts['label']:
            title_text = title_text.replace(parts['label'], '')
        if parts['number']:
            title_text = title_text.replace(parts['number'], '')
        
        title_text = title_text.strip()
        if title_text:
            parts['title'] = title_text
    
    return parts


def count_elements(element: etree._Element, tag: Optional[str] = None) -> int:
    """
    Count child elements, optionally filtered by tag.
    
    Args:
        element: Parent element
        tag: Optional tag name to filter by
        
    Returns:
        Number of child elements
    """
    if element is None:
        return 0
    
    if tag:
        return len(element.findall(f".//{tag}"))
    else:
        return len(element)


def get_nesting_level(element: etree._Element) -> int:
    """
    Get nesting level of element (distance from root).
    
    Args:
        element: lxml element
        
    Returns:
        Nesting level (0 for root)
    """
    level = 0
    parent = element.getparent()
    
    while parent is not None:
        level += 1
        parent = parent.getparent()
    
    return level


def pretty_print(element: etree._Element, encoding: str = 'unicode') -> str:
    """
    Pretty-print XML element as string.
    
    Args:
        element: lxml element
        encoding: Output encoding ('unicode' for string, 'utf-8' for bytes)
        
    Returns:
        Formatted XML string
    """
    return etree.tostring(
        element,
        pretty_print=True,
        encoding=encoding,
        xml_declaration=False,
    )
