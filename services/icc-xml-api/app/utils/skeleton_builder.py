"""
ICC XML 2.0 Skeleton Builder

Builds the canonical ICC XML 2.0 document skeleton according to ICC_XML2_Agent_Standard.md.
This module creates the required structure:
    <publication>
        <volume>
            <metadata> (REQUIRED)
            <titlegroup> (REQUIRED)
            <frontmatter> (REQUIRED)
                <copyright-page>
                <preface>
                <section>
            <body> (REQUIRED)
                <level-1 role="chapter">
            <backmatter> (CONDITIONAL)

All elements follow the ICC standard exactly.
"""

from typing import Dict, Any, Optional, List
from datetime import datetime
from lxml import etree

from app.core.logging import get_logger

logger = get_logger(__name__)


class SkeletonBuilder:
    """
    Builds ICC XML 2.0 document skeleton.
    
    Creates the required structure following ICC_XML2_Agent_Standard.md Section 3.
    """
    
    # ICC XML 2.0 Schema Namespace
    ICC_NAMESPACE = "https://schema.iccsafe.org/book/schema/1.0"
    
    # Required namespaces per standard Section 2
    NAMESPACES = {
        None: ICC_NAMESPACE,  # Default namespace
        'xsi': 'http://www.w3.org/2001/XMLSchema-instance',
        'm': 'http://www.w3.org/1998/Math/MathML',
    }
    
    # Schema location
    SCHEMA_LOCATION = "https://schema.iccsafe.org/book/schema/1.0 ../../SchemaDevelopment/Schema2.0/schema/icc-schema.xsd"
    
    # Current schema and schematron versions (per standard Section 2.1)
    DEFAULT_SCHEMA_VERSION = "1.31"
    DEFAULT_SCHEMATRON_VERSION = "BC01.00.09"
    
    def __init__(self):
        """Initialize skeleton builder."""
        pass
    
    def create_publication_root(
        self,
        publication_id: str,
        schema_version: Optional[str] = None,
        schematron_version: Optional[str] = None
    ) -> etree._Element:
        """
        Create <publication> root element with required namespaces and schema info.
        
        Per standard Section 2:
        - xmlns="https://schema.iccsafe.org/book/schema/1.0"
        - xmlns:xsi, xmlns:m, etc.
        - schema-version, schematron-version attributes
        - xsi:schemaLocation
        
        Args:
            publication_id: Publication ID (e.g., "IBC2024V1.0")
            schema_version: Override default schema version
            schematron_version: Override default schematron version
            
        Returns:
            Root <publication> element
        """
        # Create root element with namespace
        nsmap = self.NAMESPACES.copy()
        root = etree.Element(
            f"{{{self.ICC_NAMESPACE}}}publication",
            nsmap=nsmap
        )
        
        # Set required attributes per Section 2
        root.set('id', publication_id)
        root.set('schema-version', schema_version or self.DEFAULT_SCHEMA_VERSION)
        root.set('schematron-version', schematron_version or self.DEFAULT_SCHEMATRON_VERSION)
        root.set(f'{{{self.NAMESPACES["xsi"]}}}schemaLocation', self.SCHEMA_LOCATION)
        
        logger.debug(f"Created <publication> root with id={publication_id}")
        return root
    
    def create_volume(
        self,
        parent: etree._Element,
        volume_id: str
    ) -> etree._Element:
        """
        Create <volume> element under <publication>.
        
        Per standard Section 4.2:
        Volume ID format: [PUBLICATION_ID]_Vo[N]
        Example: IBC2024V1.0_Vo1
        
        Args:
            parent: Parent <publication> element
            volume_id: Volume ID (e.g., "IBC2024V1.0_Vo1")
            
        Returns:
            <volume> element
        """
        volume = etree.SubElement(parent, f"{{{self.ICC_NAMESPACE}}}volume")
        volume.set('id', volume_id)
        
        logger.debug(f"Created <volume> with id={volume_id}")
        return volume
    
    def create_metadata(
        self,
        parent: etree._Element,
        metadata: Dict[str, str]
    ) -> etree._Element:
        """
        Create <metadata> section with required meta tags.
        
        Per standard Section 5:
        - schematron-ruleset MUST be first
        - All required meta tags must be present
        - Specific order is enforced
        
        Required meta tags:
        - schematron-ruleset (MUST BE FIRST)
        - title, edition, parent-document
        - publication-id, publication-abbrev
        - year, version
        - output-type (optional)
        - origin, date-origin
        - modified-by (optional), date-updated (optional)
        
        Args:
            parent: Parent <volume> element
            metadata: Dictionary of metadata key-value pairs
            
        Returns:
            <metadata> element
        """
        metadata_elem = etree.SubElement(parent, f"{{{self.ICC_NAMESPACE}}}metadata")
        
        # Define required order per Section 5.1
        required_order = [
            'schematron-ruleset',  # MUST BE FIRST
            'title',
            'edition',
            'parent-document',
            'publication-id',
            'publication-abbrev',
            'year',
            'version',
            'output-type',  # optional
            'date-origin',
            'origin',
            'modified-by',  # optional
            'date-updated',  # optional
        ]
        
        # Add meta tags in required order
        for meta_name in required_order:
            if meta_name in metadata and metadata[meta_name]:
                meta = etree.SubElement(metadata_elem, f"{{{self.ICC_NAMESPACE}}}meta")
                meta.set('name', meta_name)
                meta.text = metadata[meta_name]
                logger.debug(f"Added <meta name='{meta_name}'>{metadata[meta_name]}</meta>")
        
        logger.debug("Created <metadata> section")
        return metadata_elem
    
    def create_titlegroup(
        self,
        parent: etree._Element,
        title: str,
        label: Optional[str] = None,
        number: Optional[str] = None,
        committee_desig: Optional[str] = None,
        correlated: Optional[str] = None
    ) -> etree._Element:
        """
        Create <titlegroup> with proper structure.
        
        Per standard Section 6.4:
        <titlegroup>
            <label>...</label>           [if present]
            <number>...</number>         [if present]
            <committee-desig>...</committee-desig>  [if present]
            <correlated>...</correlated> [if present]
            <title>...</title>           [required]
        </titlegroup>
        
        Args:
            parent: Parent element
            title: Title text (required)
            label: Label text (e.g., "Chapter")
            number: Number text (e.g., "8")
            committee_desig: Committee designation (e.g., "[BG]")
            correlated: Correlated number for dual-numbered items
            
        Returns:
            <titlegroup> element
        """
        titlegroup = etree.SubElement(parent, f"{{{self.ICC_NAMESPACE}}}titlegroup")
        
        # Add elements in required order
        if label:
            label_elem = etree.SubElement(titlegroup, f"{{{self.ICC_NAMESPACE}}}label")
            label_elem.text = label
        
        if number:
            number_elem = etree.SubElement(titlegroup, f"{{{self.ICC_NAMESPACE}}}number")
            number_elem.text = number
        
        if committee_desig:
            committee_elem = etree.SubElement(titlegroup, f"{{{self.ICC_NAMESPACE}}}committee-desig")
            committee_elem.text = committee_desig
        
        if correlated:
            corr_elem = etree.SubElement(titlegroup, f"{{{self.ICC_NAMESPACE}}}correlated")
            corr_elem.text = correlated
        
        # Title is always present
        title_elem = etree.SubElement(titlegroup, f"{{{self.ICC_NAMESPACE}}}title")
        title_elem.text = title
        
        logger.debug(f"Created <titlegroup> with title='{title}'")
        return titlegroup
    
    def create_frontmatter(
        self,
        parent: etree._Element,
        frontmatter_id: str
    ) -> etree._Element:
        """
        Create <frontmatter> element.
        
        Per standard Section 7:
        <frontmatter> contains:
        - <copyright-page> (REQUIRED)
        - <preface> (CONDITIONAL)
        - <section> elements (CONDITIONAL)
        
        Args:
            parent: Parent <volume> element
            frontmatter_id: Frontmatter ID
            
        Returns:
            <frontmatter> element
        """
        frontmatter = etree.SubElement(parent, f"{{{self.ICC_NAMESPACE}}}frontmatter")
        frontmatter.set('id', frontmatter_id)
        
        logger.debug(f"Created <frontmatter> with id={frontmatter_id}")
        return frontmatter
    
    def create_copyright_page(
        self,
        parent: etree._Element,
        copyright_info: Optional[Dict[str, Any]] = None
    ) -> etree._Element:
        """
        Create <copyright-page> with proper structure.
        
        Per standard Section 7.2:
        <copyright-page>
            <titlegroup>...</titlegroup>
            <isbn role="soft-cover">...</isbn>
            <isbn role="loose-leaf">...</isbn>
            <copyright holder="...">
                <copyright-statement>...</copyright-statement>
            </copyright>
            <publication-history>...</publication-history>
            <printing-location>...</printing-location>
        </copyright-page>
        
        Args:
            parent: Parent <frontmatter> element
            copyright_info: Dictionary with copyright information
            
        Returns:
            <copyright-page> element
        """
        copyright_page = etree.SubElement(parent, f"{{{self.ICC_NAMESPACE}}}copyright-page")
        
        if copyright_info:
            # Add titlegroup if provided
            if 'title' in copyright_info:
                self.create_titlegroup(
                    copyright_page,
                    title=copyright_info.get('title', ''),
                    number=copyright_info.get('number')
                )
            
            # Add ISBN entries
            if 'isbns' in copyright_info:
                for isbn_data in copyright_info['isbns']:
                    isbn = etree.SubElement(copyright_page, f"{{{self.ICC_NAMESPACE}}}isbn")
                    isbn.set('role', isbn_data.get('role', 'soft-cover'))
                    isbn.text = isbn_data.get('value', '')
            
            # Add copyright statement
            if 'copyright_statement' in copyright_info:
                copyright_elem = etree.SubElement(copyright_page, f"{{{self.ICC_NAMESPACE}}}copyright")
                if 'holder' in copyright_info:
                    copyright_elem.set('holder', copyright_info['holder'])
                
                stmt = etree.SubElement(copyright_elem, f"{{{self.ICC_NAMESPACE}}}copyright-statement")
                stmt.text = copyright_info['copyright_statement']
        
        logger.debug("Created <copyright-page>")
        return copyright_page
    
    def create_body(
        self,
        parent: etree._Element
    ) -> etree._Element:
        """
        Create <body> element for main content.
        
        Per standard Section 3:
        <body> contains all main content including chapters.
        
        Args:
            parent: Parent <volume> element
            
        Returns:
            <body> element
        """
        body = etree.SubElement(parent, f"{{{self.ICC_NAMESPACE}}}body")
        
        logger.debug("Created <body> element")
        return body
    
    def create_backmatter(
        self,
        parent: etree._Element,
        backmatter_id: str
    ) -> etree._Element:
        """
        Create <backmatter> element.
        
        Per standard Section 3:
        <backmatter> is CONDITIONAL and contains:
        - <level-1 role="errata">
        - <index>
        - <references>
        
        Args:
            parent: Parent <volume> element
            backmatter_id: Backmatter ID
            
        Returns:
            <backmatter> element
        """
        backmatter = etree.SubElement(parent, f"{{{self.ICC_NAMESPACE}}}backmatter")
        backmatter.set('id', backmatter_id)
        
        logger.debug(f"Created <backmatter> with id={backmatter_id}")
        return backmatter
    
    def build_complete_skeleton(
        self,
        publication_id: str,
        volume_number: int = 1,
        metadata: Optional[Dict[str, str]] = None,
        volume_title: Optional[str] = None
    ) -> etree._Element:
        """
        Build complete ICC XML 2.0 document skeleton.
        
        Creates the full structure ready for content population:
        <publication>
            <volume>
                <metadata>
                <titlegroup>
                <frontmatter>
                    <copyright-page>
                <body>
        
        Args:
            publication_id: Publication ID (e.g., "IBC2024V1.0")
            volume_number: Volume number (default 1)
            metadata: Metadata dictionary
            volume_title: Volume title text
            
        Returns:
            Root <publication> element with complete skeleton
        """
        logger.info(f"Building complete XML 2.0 skeleton for {publication_id}")
        
        # Create root publication element
        root = self.create_publication_root(publication_id)
        
        # Create volume
        volume_id = f"{publication_id}_Vo{volume_number}"
        volume = self.create_volume(root, volume_id)
        
        # Create metadata section
        if metadata:
            self.create_metadata(volume, metadata)
        
        # Create volume titlegroup
        if volume_title:
            self.create_titlegroup(volume, volume_title)
        
        # Create frontmatter (copyright-page placeholder added by transformer)
        frontmatter_id = f"{volume_id}_Fm"
        self.create_frontmatter(volume, frontmatter_id)

        # NOTE: <body> is NOT a child of <volume> per the XSD.
        # <level-1> elements are added directly to <volume> by the transformer.

        logger.info("Complete skeleton built successfully")
        return root
