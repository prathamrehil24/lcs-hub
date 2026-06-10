"""
Utility functions package.

Contains helper utilities for XML processing and ID transformation.
"""

from .id_transformer import IDTransformer, transform_id
from .xml_helpers import (
    create_element,
    count_elements,
    extract_title_parts,
    find_children_by_class,
    find_children_by_tag,
    get_all_text,
    get_attrs_dict,
    get_classes,
    get_element_text,
    get_element_tail,
    get_nesting_level,
    has_class,
    is_empty_element,
    pretty_print,
    remove_namespace,
)

__all__ = [
    # ID Transformer
    "IDTransformer",
    "transform_id",
    # XML Helpers
    "create_element",
    "count_elements",
    "extract_title_parts",
    "find_children_by_class",
    "find_children_by_tag",
    "get_all_text",
    "get_attrs_dict",
    "get_classes",
    "get_element_text",
    "get_element_tail",
    "get_nesting_level",
    "has_class",
    "is_empty_element",
    "pretty_print",
    "remove_namespace",
]
