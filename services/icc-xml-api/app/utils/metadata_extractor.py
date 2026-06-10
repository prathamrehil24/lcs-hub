"""
Metadata Extractor for ICC XML Conversions

Extracts and generates metadata required for ICC XML 2.0 documents.
Per ICC_XML2_Agent_Standard.md Section 5.
"""

import re
from typing import Dict, Optional, Any
from datetime import datetime
from lxml import etree

from app.core.logging import get_logger

logger = get_logger(__name__)


class MetadataExtractor:
    """
    Extracts metadata from XML v1.0 source for XML v2.0 conversion.
    
    Per standard Section 5:
    - schematron-ruleset (from publication type)
    - title, edition (from source)
    - parent-document, publication-id (derived)
    - publication-abbrev, year (from source or ID)
    - version (derived)
    - origin, date-origin (generated)
    """
    
    # Schematron ruleset mapping per Section 5.2
    SCHEMATRON_RULESETS = {
        'i-code': 'I-Code',
        'spanish-i-code': 'I-Code',
        'state-code': 'Custom State',
        'local-code': 'Custom Local',
        'commentary': 'Commentary',
        'standard': 'Standards',
        'resource': 'Resource',
    }
    
    def __init__(self):
        """Initialize metadata extractor."""
        pass
    
    def extract_from_source(
        self,
        root: etree._Element,
        source_file_name: Optional[str] = None
    ) -> Dict[str, str]:
        """
        Extract metadata from XML v1.0 source document.
        
        Args:
            root: Root element of source XML
            source_file_name: Original filename for ID extraction
            
        Returns:
            Dictionary of metadata key-value pairs
        """
        logger.info("Extracting metadata from source XML")
        
        metadata = {}
        
        # Extract publication ID from root element or filename
        pub_id = self._extract_publication_id(root, source_file_name)
        if pub_id:
            metadata['publication-id'] = pub_id
            logger.debug(f"Publication ID: {pub_id}")
        
        # Extract or derive other metadata
        metadata['title'] = self._extract_title(root)
        metadata['edition'] = self._extract_edition(root)
        metadata['publication-abbrev'] = self._extract_abbreviation(root, pub_id)
        metadata['year'] = self._extract_year(root, pub_id)
        metadata['version'] = self._extract_version(root, pub_id)
        
        # Derive parent document (always V1.0 per Section 5.1)
        if pub_id:
            metadata['parent-document'] = self._derive_parent_document(pub_id)
        
        # Determine schematron ruleset
        metadata['schematron-ruleset'] = self._determine_schematron_ruleset(root, pub_id)
        
        # Set origin and dates
        metadata['origin'] = 'DCL'  # Default origin
        metadata['date-origin'] = datetime.now().strftime('%Y-%m-%d')
        metadata['date-updated'] = datetime.now().strftime('%Y-%m-%d')
        metadata['modified-by'] = 'DCL'
        metadata['output-type'] = 'DCP/Evolve'
        
        logger.info(f"Extracted metadata: {len(metadata)} fields")
        return metadata
    
    def _extract_publication_id(
        self,
        root: etree._Element,
        source_file_name: Optional[str] = None
    ) -> Optional[str]:
        """
        Extract or derive publication ID.
        
        Looks for:
        1. id attribute on root element
        2. Filename pattern
        3. Meta tags in head
        
        Per Section 4.1: Format is [ABBREVIATION][YEAR]V[VERSION]
        Example: IBC2024V1.0
        
        Args:
            root: Root element
            source_file_name: Original filename
            
        Returns:
            Publication ID or None
        """
        # Try root id attribute
        if root.get('id'):
            return root.get('id')
        
        # Try to extract from filename
        if source_file_name:
            # Pattern: AISC90220W2019P1 or similar
            match = re.search(r'([A-Z]+\d+[A-Z]?\d+(?:P|V)\d+)', source_file_name)
            if match:
                pub_id = match.group(1)
                # Convert P notation to V notation per standard Section 4.1
                pub_id = pub_id.replace('P1', 'V1.0').replace('P2', 'V2.0')
                return pub_id
        
        # Try to find in metadata elements (use local-name() to avoid namespace issues)
        meta_elems = root.xpath('//*[local-name()="meta"][@name="publication-id"]')
        if meta_elems:
            return meta_elems[0].text

        logger.warning("Could not extract publication ID")
        return None
    
    def _extract_title(self, root: etree._Element) -> str:
        """
        Extract publication title from source.
        
        Looks for:
        1. <title> in <head>
        2. First <h1> in document
        3. Meta title tag
        
        Args:
            root: Root element
            
        Returns:
            Title text or empty string
        """
        # Try head/title (namespace-agnostic)
        title_elems = root.xpath(
            '//*[local-name()="head"]/*[local-name()="title"] | //*[local-name()="title"]'
        )
        if title_elems:
            title_text = title_elems[0].text or ''
            title_text = title_text.strip()
            if title_text:
                return title_text

        # Try first h1
        h1_elems = root.xpath('//*[local-name()="h1"]')
        if h1_elems:
            title_text = ''.join(h1_elems[0].itertext()).strip()
            if title_text:
                return title_text

        # Try meta title
        meta_title = root.xpath('//*[local-name()="meta"][@name="title"]')
        if meta_title and meta_title[0].text:
            return meta_title[0].text.strip()
        
        logger.warning("Could not extract title")
        return "Untitled Document"
    
    def _extract_edition(self, root: etree._Element) -> str:
        """
        Extract edition information.
        
        Args:
            root: Root element
            
        Returns:
            Edition string (e.g., "2024 Edition")
        """
        # Try meta edition tag
        meta_edition = root.xpath('//*[local-name()="meta"][@name="edition"]')
        if meta_edition and meta_edition[0].text:
            return meta_edition[0].text.strip()
        
        # Try to derive from title
        title = self._extract_title(root)
        year_match = re.search(r'(20\d{2})', title)
        if year_match:
            year = year_match.group(1)
            return f"{year} Edition"
        
        return "First Edition"
    
    def _extract_abbreviation(
        self,
        root: etree._Element,
        pub_id: Optional[str] = None
    ) -> str:
        """
        Extract publication abbreviation.
        
        Examples: IBC, IMC, IPC, AISC
        
        Args:
            root: Root element
            pub_id: Publication ID
            
        Returns:
            Abbreviation string
        """
        # Try meta tag
        meta_abbrev = root.xpath('//*[local-name()="meta"][@name="publication-abbrev"]')
        if meta_abbrev and meta_abbrev[0].text:
            return meta_abbrev[0].text.strip()
        
        # Extract from publication ID
        if pub_id:
            match = re.match(r'([A-Z]+)', pub_id)
            if match:
                return match.group(1)
        
        logger.warning("Could not extract abbreviation")
        return "UNK"
    
    def _extract_year(
        self,
        root: etree._Element,
        pub_id: Optional[str] = None
    ) -> str:
        """
        Extract publication year.
        
        Args:
            root: Root element
            pub_id: Publication ID
            
        Returns:
            Year as string (e.g., "2024")
        """
        # Try meta tag
        meta_year = root.xpath('//*[local-name()="meta"][@name="year"]')
        if meta_year and meta_year[0].text:
            return meta_year[0].text.strip()
        
        # Extract from publication ID
        if pub_id:
            year_match = re.search(r'(20\d{2})', pub_id)
            if year_match:
                return year_match.group(1)
        
        # Extract from title
        title = self._extract_title(root)
        year_match = re.search(r'(20\d{2})', title)
        if year_match:
            return year_match.group(1)
        
        return str(datetime.now().year)
    
    def _extract_version(
        self,
        root: etree._Element,
        pub_id: Optional[str] = None
    ) -> str:
        """
        Extract version string.
        
        Format: "Version X.Y" (e.g., "Version 1.0")
        
        Args:
            root: Root element
            pub_id: Publication ID
            
        Returns:
            Version string
        """
        # Try meta tag
        meta_version = root.xpath('//*[local-name()="meta"][@name="version"]')
        if meta_version and meta_version[0].text:
            return meta_version[0].text.strip()
        
        # Extract from publication ID
        if pub_id:
            version_match = re.search(r'V(\d+\.\d+)', pub_id)
            if version_match:
                return f"Version {version_match.group(1)}"
            
            # Handle P notation (convert to V)
            p_match = re.search(r'P(\d+)', pub_id)
            if p_match:
                p_num = int(p_match.group(1))
                return f"Version {p_num}.0"
        
        return "Version 1.0"
    
    def _derive_parent_document(self, pub_id: str) -> str:
        """
        Derive parent document ID.
        
        Per Section 5.1:
        parent-document is always the base V1.0 version.
        Example: IBC2024V2.0 → IBC2024V1.0
        
        Args:
            pub_id: Publication ID
            
        Returns:
            Parent document ID
        """
        # Replace version with V1.0
        parent = re.sub(r'V\d+\.\d+', 'V1.0', pub_id)
        return parent
    
    def _determine_schematron_ruleset(
        self,
        root: etree._Element,
        pub_id: Optional[str] = None
    ) -> str:
        """
        Determine schematron ruleset based on publication type.
        
        Per Section 5.2:
        - I-Code: All I-Codes and Spanish I-Codes
        - Custom State: State codes
        - Custom Local: Local/city codes
        - Commentary: Commentaries
        - Standards: Standards
        - Resource: Resources
        
        Args:
            root: Root element
            pub_id: Publication ID
            
        Returns:
            Schematron ruleset value
        """
        # Check for meta tag first
        meta_ruleset = root.xpath('//*[local-name()="meta"][@name="schematron-ruleset"]')
        if meta_ruleset and meta_ruleset[0].text:
            return meta_ruleset[0].text.strip()
        
        # Determine from publication ID
        if pub_id:
            # I-Codes start with I (IBC, IMC, IPC, etc.)
            if pub_id.startswith('I') and pub_id[1].isupper():
                return 'I-Code'
            
            # AISC and similar are Standards
            if pub_id.startswith(('AISC', 'ASCE', 'ASTM', 'AWS')):
                return 'Standards'
        
        # Check title for indicators
        title = self._extract_title(root).lower()
        if 'commentary' in title:
            return 'Commentary'
        if 'international' in title and 'code' in title:
            return 'I-Code'
        
        # Default to I-Code for safety
        return 'I-Code'
    
    def generate_volume_title(
        self,
        root: etree._Element,
        metadata: Dict[str, str]
    ) -> str:
        """
        Generate volume title from metadata.
        
        Per Section 5.1:
        Volume titlegroup takes title from source XML 1.0 ONLY.
        
        Args:
            root: Root element
            metadata: Extracted metadata
            
        Returns:
            Volume title
        """
        # Use the extracted title
        return metadata.get('title', self._extract_title(root))
