"""
ID Transformation Utilities

Transforms XML v1.0 IDs to XML v2.0 format according to ICC standards.

Key transformations:
- P1/P2/P3 (printing) → V1.0/V2.0/V3.0 (version)
- Add volume (_Vo1) if not present
- Preserve structure (Ch, Sec, etc.)

Examples:
    IBC2024P1_Ch08 → IBC2024V1.0_Vo1_Ch08
    IBC2024P2_Ch08_Sec802 → IBC2024V2.0_Vo1_Ch08_Sec802
    IRC2021P1_Pt03_Ch03 → IRC2021V1.0_Vo1_Pt03_Ch03
"""

import re
from typing import Optional

from app.core.logging import get_logger

logger = get_logger(__name__)


class IDTransformer:
    """
    Transforms XML IDs from v1.0 format to v2.0 format.
    
    ICC XML v1.0 uses printing numbers (P1, P2, P3).
    ICC XML v2.0 uses version numbers (V1.0, V2.0, V3.0).
    """
    
    # Pattern: [PREFIX][YEAR]P[PRINTING][SUFFIX][_REST]
    #
    # The ICC publication-id format permits an OPTIONAL printing-suffix tag
    # immediately after the printing digit. The Schematron BC01.00.09 spec
    # lists examples such as Comm, CE, A, CU, ER, RA, U, SC, SU, SUP, UP,
    # PDF, COMM, ES7, R1, S2, V2SUP, NY7 — i.e. arbitrary alphanumeric tags
    # that always START with a letter. We therefore accept any such tag
    # generically rather than maintaining a hard-coded allow-list; whatever
    # tag the source emits is preserved verbatim in the transformed v2.0 ID.
    #
    # Examples:
    #   IBC2024P1_Ch08            (no suffix, with rest)
    #   AISC90220W2019P1_Ch01
    #   IRC2021P1_Vo2_Pt03
    #   AISC90220W2019P1          (bare, no rest)
    #   IPC2021P1Comm             (alpha suffix, no rest)
    #   IECC2021P1CE_Ch01         (alpha suffix, with rest)
    #   IBC2024P1ES7_Ch01         (alphanumeric suffix)
    #   IBC2024P1V2SUP            (mixed-case alphanumeric suffix)
    #
    # Non-greedy abbrev so the LAST 4-digit group before P is taken as year.
    # Suffix begins with a letter to avoid swallowing trailing digits that
    # belong to the printing number, and may include digits afterwards.
    # 'rest' is optional to handle bare IDs.
    ID_PATTERN = re.compile(
        r'^(?P<abbrev>.+?)(?P<year>\d{4})P(?P<printing>\d+)'
        r'(?P<suffix>[A-Za-z][A-Za-z0-9]*)?'
        r'(?:_(?P<rest>.+))?$'
    )

    # Pattern matching IDs that are ALREADY in v2.0 format (e.g. IBC2024V1.0_Vo1_Ch08).
    # Such IDs (often present in scraped source content) must be passed through
    # unchanged without emitting a "does not match expected pattern" warning.
    V2_ID_PATTERN = re.compile(
        r'^.+?\d{4}V\d+(?:\.\d+)?(?:_.+)?$'
    )

    # Pattern to check if volume is already present (at start or after underscore)
    VOLUME_PATTERN = re.compile(r'(?:^|_)Vo\d+')
    
    @classmethod
    def transform(cls, source_id: str) -> str:
        """
        Transform XML v1.0 ID to XML v2.0 format.
        
        Args:
            source_id: Source ID from XML v1.0 (e.g., "IBC2024P1_Ch08")
            
        Returns:
            Transformed ID for XML v2.0 (e.g., "IBC2024V1.0_Vo1_Ch08")
            
        Examples:
            >>> IDTransformer.transform("IBC2024P1_Ch08")
            'IBC2024V1.0_Vo1_Ch08'
            
            >>> IDTransformer.transform("IBC2024P2_Ch08_Sec802")
            'IBC2024V2.0_Vo1_Ch08_Sec802'
            
            >>> IDTransformer.transform("IRC2021P1_Vo2_Pt03")
            'IRC2021V1.0_Vo2_Pt03'
        """
        if not source_id:
            logger.warning("Empty source_id provided to transform()")
            return source_id

        # ID is already in v2.0 format (e.g. scraped pages that ship the V2 ID
        # alongside legacy ones). Return as-is without logging a noisy warning.
        if cls.V2_ID_PATTERN.match(source_id):
            return source_id

        # Try to match the ID pattern
        match = cls.ID_PATTERN.match(source_id)
        
        if not match:
            logger.warning(f"ID '{source_id}' does not match expected pattern")
            return source_id
        
        # Extract components
        abbrev = match.group('abbrev')
        year = match.group('year')
        printing = match.group('printing')
        suffix = match.group('suffix') or ''
        rest = match.group('rest')

        # Convert printing to version (P1 → V1.0, P2 → V2.0, etc.)
        version = f"V{printing}.0"

        # Preserve any post-printing suffix (e.g. "Comm", "CE") immediately
        # after the version token so companion documents keep their identity.
        version_token = f"{version}{suffix}"

        # Check if volume is already present in the rest of the ID
        if rest and cls.VOLUME_PATTERN.search(rest):
            # Volume already present, don't add another
            new_id = f"{abbrev}{year}{version_token}_{rest}"
        elif rest:
            # No volume present, add default _Vo1_
            new_id = f"{abbrev}{year}{version_token}_Vo1_{rest}"
        else:
            # Bare ID with no rest (e.g. AISC90220W2019P1, IPC2021P1Comm)
            new_id = f"{abbrev}{year}{version_token}_Vo1"

        logger.debug(f"Transformed ID: {source_id} → {new_id}")
        return new_id
    
    @classmethod
    def transform_rid(cls, source_rid: str) -> str:
        """
        Transform reference ID (rid attribute).
        
        This is the same as transform() but specifically for rid attributes
        which reference other elements.
        
        Args:
            source_rid: Source rid from XML v1.0
            
        Returns:
            Transformed rid for XML v2.0
        """
        return cls.transform(source_rid)
    
    @classmethod
    def batch_transform(cls, ids: list[str]) -> dict[str, str]:
        """
        Transform multiple IDs at once.
        
        Args:
            ids: List of source IDs
            
        Returns:
            Dictionary mapping source IDs to transformed IDs
        """
        return {source_id: cls.transform(source_id) for source_id in ids}
    
    @classmethod
    def extract_components(cls, source_id: str) -> Optional[dict]:
        """
        Extract components from a source ID.
        
        Args:
            source_id: Source ID from XML v1.0
            
        Returns:
            Dictionary with components or None if pattern doesn't match
            
        Example:
            >>> IDTransformer.extract_components("IBC2024P1_Ch08")
            {'abbrev': 'IBC', 'year': '2024', 'printing': '1', 'rest': 'Ch08'}
        """
        match = cls.ID_PATTERN.match(source_id)
        if not match:
            return None
        
        return {
            'abbrev': match.group('abbrev'),
            'year': match.group('year'),
            'printing': match.group('printing'),
            'suffix': match.group('suffix') or '',
            'rest': match.group('rest'),
        }
    
    @classmethod
    def is_valid_v1_id(cls, source_id: str) -> bool:
        """
        Check if ID matches XML v1.0 format.
        
        Args:
            source_id: ID to check
            
        Returns:
            True if ID matches v1.0 pattern
        """
        return cls.ID_PATTERN.match(source_id) is not None
    
    @classmethod
    def get_version_from_printing(cls, printing: str) -> str:
        """
        Convert printing number to version number.
        
        Args:
            printing: Printing number (e.g., "1", "2", "3")
            
        Returns:
            Version string (e.g., "V1.0", "V2.0", "V3.0")
        """
        return f"V{printing}.0"


# Convenience function for quick transformation
def transform_id(source_id: str) -> str:
    """
    Quick ID transformation function.
    
    Args:
        source_id: Source ID from XML v1.0
        
    Returns:
        Transformed ID for XML v2.0
    """
    return IDTransformer.transform(source_id)
