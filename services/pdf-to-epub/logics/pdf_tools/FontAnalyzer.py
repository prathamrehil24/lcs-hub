"""
FontAnalyzer - Advanced font property extraction and analysis for PDF text.

This module provides comprehensive font analysis capabilities including:
- Font flag decoding (bold, italic, superscript, subscript, monospace)
- Statistical baseline calculation for accurate script detection
- Complete span property extraction with vertical metrics
- Font statistics and styling information

Used by SuperSubScriptDetector for accurate script detection.
"""

from dataclasses import dataclass
from typing import List, Dict, Tuple, Optional
from collections import defaultdict, Counter
import fitz  # PyMuPDF


@dataclass
class FontSpan:
    """Complete font and positioning information for a text span."""
    text: str
    size: float
    font: str
    flags: int
    color: Tuple[int, int, int]  # RGB
    bbox: Tuple[float, float, float, float]  # (x0, y0, x1, y1)
    origin: Tuple[float, float]  # (x, y) baseline position
    ascender: float
    descender: float
    
    # Line context
    line_bbox: Tuple[float, float, float, float]
    line_baseline: float = 0.0  # Calculated statistically
    baseline_deviation: float = 0.0  # Deviation from line baseline
    
    # Computed properties from flags
    is_bold: bool = False
    is_italic: bool = False
    is_monospace: bool = False
    is_superscript_flag: bool = False  # From PDF flags
    is_subscript_flag: bool = False    # From PDF flags
    
    # Final classification (flags + baseline analysis)
    detected_script_type: str = "normal"  # "normal", "superscript", "subscript"
    detection_confidence: float = 0.0  # 0.0-1.0


class FontAnalyzer:
    """Analyzes font properties and positioning for accurate text styling detection."""
    
    # Font flag bit masks (PyMuPDF standard)
    FLAG_SUPERSCRIPT = 1
    FLAG_ITALIC = 2
    FLAG_SERIFED = 4
    FLAG_MONOSPACE = 8
    FLAG_BOLD = 16
    FLAG_SUBSCRIPT = 32
    
    def __init__(self, doc: fitz.Document, 
                 baseline_tolerance: float = 2.0,
                 script_threshold_ratio: float = 0.35):
        """
        Initialize FontAnalyzer.
        
        Args:
            doc: PyMuPDF document
            baseline_tolerance: Vertical tolerance (points) for grouping baselines
            script_threshold_ratio: Threshold ratio of font size for script detection
                                   (e.g., 0.35 = 35% deviation from baseline)
        """
        self.doc = doc
        self.baseline_tolerance = baseline_tolerance
        self.script_threshold_ratio = script_threshold_ratio
        self._baseline_cache: Dict[int, Dict[int, float]] = {}  # page_num -> {line_id -> baseline}
    
    @staticmethod
    def decode_font_flags(flags: int) -> Dict[str, bool]:
        """
        Decode font flags integer into readable boolean properties.
        
        Args:
            flags: Font flags integer from PyMuPDF span
            
        Returns:
            Dictionary with boolean flags: bold, italic, monospace, superscript, subscript
        """
        return {
            'bold': bool(flags & FontAnalyzer.FLAG_BOLD),
            'italic': bool(flags & FontAnalyzer.FLAG_ITALIC),
            'monospace': bool(flags & FontAnalyzer.FLAG_MONOSPACE),
            'superscript': bool(flags & FontAnalyzer.FLAG_SUPERSCRIPT),
            'subscript': bool(flags & FontAnalyzer.FLAG_SUBSCRIPT),
            'serifed': bool(flags & FontAnalyzer.FLAG_SERIFED)
        }
    
    @staticmethod
    def _int_to_rgb(color_int: int) -> Tuple[int, int, int]:
        """Convert color integer to RGB tuple."""
        return ((color_int >> 16) & 255, (color_int >> 8) & 255, color_int & 255)
    
    def get_page_text_dict(self, page_num: int) -> dict:
        """Get text dictionary for a page."""
        page = self.doc[page_num]
        return page.get_text("dict")
    
    def extract_all_spans(self, page_num: int, calculate_baselines: bool = True) -> List[FontSpan]:
        """
        Extract all text spans with complete font properties.
        
        Args:
            page_num: Page number to process
            calculate_baselines: Whether to calculate line baselines (slower but more accurate)
            
        Returns:
            List of FontSpan objects with all properties populated
        """
        text_dict = self.get_page_text_dict(page_num)
        font_spans = []
        line_id = 0
        
        # First pass: collect all spans with basic properties
        line_spans_map: Dict[int, List[FontSpan]] = defaultdict(list)
        
        for block in text_dict.get("blocks", []):
            if block.get("type") != 0:  # Skip non-text blocks
                continue
                
            for line in block.get("lines", []):
                line_bbox = line.get("bbox", (0, 0, 0, 0))
                current_line_id = line_id
                
                for span in line.get("spans", []):
                    # Decode flags
                    flags = span.get("flags", 0)
                    flag_props = self.decode_font_flags(flags)
                    
                    # Create FontSpan
                    font_span = FontSpan(
                        text=span.get("text", ""),
                        size=span.get("size", 12.0),
                        font=span.get("font", ""),
                        flags=flags,
                        color=self._int_to_rgb(span.get("color", 0)),
                        bbox=span.get("bbox", (0, 0, 0, 0)),
                        origin=span.get("origin", (0, 0)),
                        ascender=span.get("ascender", 1.0),
                        descender=span.get("descender", -0.2),
                        line_bbox=line_bbox,
                        is_bold=flag_props['bold'],
                        is_italic=flag_props['italic'],
                        is_monospace=flag_props['monospace'],
                        is_superscript_flag=flag_props['superscript'],
                        is_subscript_flag=flag_props['subscript']
                    )
                    
                    font_spans.append(font_span)
                    line_spans_map[current_line_id].append(font_span)
                
                line_id += 1
        
        # Second pass: calculate statistical baselines if requested
        if calculate_baselines:
            self._calculate_line_baselines(page_num, line_spans_map)
            self._classify_scripts(font_spans)
        
        return font_spans
    
    def _calculate_line_baselines(self, page_num: int, line_spans_map: Dict[int, List[FontSpan]]) -> None:
        """
        Calculate statistical baseline for each line using median of span origins.
        
        This is more robust than using a single span's baseline, especially for
        lines with mixed font sizes or multiple fonts.
        
        Args:
            page_num: Page number
            line_spans_map: Mapping of line_id to list of FontSpan objects
        """
        if page_num not in self._baseline_cache:
            self._baseline_cache[page_num] = {}
        
        for line_id, spans in line_spans_map.items():
            if not spans:
                continue
            
            # Collect all origin y-coordinates (baseline positions)
            origin_ys = [span.origin[1] for span in spans if span.text.strip()]
            
            if not origin_ys:
                continue
            
            # Use median for robustness against outliers (super/subscripts)
            # Median is better than mean for this use case
            origin_ys_sorted = sorted(origin_ys)
            n = len(origin_ys_sorted)
            if n % 2 == 0:
                median_baseline = (origin_ys_sorted[n//2 - 1] + origin_ys_sorted[n//2]) / 2
            else:
                median_baseline = origin_ys_sorted[n//2]
            
            # Store baseline and update spans
            self._baseline_cache[page_num][line_id] = median_baseline
            
            for span in spans:
                span.line_baseline = median_baseline
                span.baseline_deviation = span.origin[1] - median_baseline
    
    def _classify_scripts(self, font_spans: List[FontSpan]) -> None:
        """
        Classify each span as normal/superscript/subscript using practical detection.
        
        Uses:
        1. PDF font flags (explicit encoding) - if available
        2. Statistical baseline analysis (visual positioning) - most reliable
        3. Relative font size comparison
        
        PRACTICAL APPROACH:
        - Most PDFs don't set explicit superscript/subscript font flags
        - They just use smaller fonts and adjust vertical position
        - We trust baseline deviation when combined with smaller font size
        - Still filter out common words and overly long text
        
        Args:
            font_spans: List of FontSpan objects to classify (modified in-place)
        """
        # Common words that should never be scripts (even if positioned oddly)
        COMMON_WORDS = {'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for', 
                        'of', 'with', 'by', 'from', 'is', 'are', 'was', 'were', 'be', 'been',
                        'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would', 'should',
                        'can', 'could', 'may', 'might', 'must', 'shall', 'it', 'this', 'that',
                        'these', 'those', 'i', 'you', 'he', 'she', 'we', 'they', 'what', 'which',
                        'who', 'when', 'where', 'why', 'how', 'all', 'each', 'every', 'both',
                        'few', 'more', 'most', 'other', 'some', 'such', 'no', 'nor', 'not',
                        'only', 'own', 'same', 'so', 'than', 'too', 'very', 'just', 'now'}
        
        # Calculate average font size across all spans for relative comparison
        font_sizes = [s.size for s in font_spans if s.text.strip()]
        avg_font_size = sum(font_sizes) / len(font_sizes) if font_sizes else 12.0
        
        # Also find the most common (body text) font size for better comparison
        if font_sizes:
            from collections import Counter
            most_common_size = Counter(font_sizes).most_common(1)[0][0]
        else:
            most_common_size = avg_font_size
        
        for span in font_spans:
            text = span.text.strip()
            if not text:
                span.detected_script_type = "normal"
                span.detection_confidence = 1.0
                continue
            
            # FILTER 1: Skip common words (likely false positives)
            if text.lower() in COMMON_WORDS:
                span.detected_script_type = "normal"
                span.detection_confidence = 1.0
                continue
            
            # FILTER 2: Skip long text (scripts are typically 1-4 characters)
            # Relaxed from 5 to 6 to catch things like "14C" (Carbon-14)
            if len(text) > 6:
                span.detected_script_type = "normal"
                span.detection_confidence = 1.0
                continue
            
            # Calculate relative font size compared to body text
            relative_size = span.size / most_common_size if most_common_size > 0 else 1.0
            
            # FILTER 3: If font is same size as body text, unlikely to be a script
            # Relaxed threshold: scripts are typically 60-85% of body text size
            if relative_size >= 0.90:
                span.detected_script_type = "normal"
                span.detection_confidence = 1.0
                continue
            
            # Calculate threshold based on font size for baseline detection
            threshold = span.size * self.script_threshold_ratio
            
            # Check flag-based detection
            flag_super = span.is_superscript_flag
            flag_sub = span.is_subscript_flag
            
            # Check baseline-based detection
            # Negative deviation = raised (superscript)
            # Positive deviation = lowered (subscript)
            baseline_super = span.baseline_deviation < -threshold
            baseline_sub = span.baseline_deviation > threshold
            
            # Check for strong baseline evidence (deviation is significant)
            strong_baseline_deviation = abs(span.baseline_deviation) > threshold * 1.5
            
            # Is font noticeably smaller than body text?
            is_smaller_font = relative_size <= 0.85
            
            # PRACTICAL CLASSIFICATION:
            # Priority 1: Both flag and baseline agree (highest confidence)
            # Priority 2: Font is smaller AND has significant baseline deviation (common case)
            # Priority 3: Explicit font flag with smaller font (medium confidence)
            # Priority 4: Very strong baseline deviation with smaller font (acceptable)
            
            if flag_super and baseline_super:
                # Both methods agree - highest confidence
                span.detected_script_type = "superscript"
                span.detection_confidence = 1.0
            elif flag_sub and baseline_sub:
                # Both methods agree - highest confidence
                span.detected_script_type = "subscript"
                span.detection_confidence = 1.0
            elif is_smaller_font and baseline_super:
                # Smaller font + raised baseline = superscript (common in most PDFs)
                span.detected_script_type = "superscript"
                span.detection_confidence = 0.90
            elif is_smaller_font and baseline_sub:
                # Smaller font + lowered baseline = subscript (common in most PDFs)
                span.detected_script_type = "subscript"
                span.detection_confidence = 0.90
            elif flag_super and is_smaller_font:
                # Flag says superscript and font is smaller
                span.detected_script_type = "superscript"
                span.detection_confidence = 0.85
            elif flag_sub and is_smaller_font:
                # Flag says subscript and font is smaller
                span.detected_script_type = "subscript"
                span.detection_confidence = 0.85
            elif strong_baseline_deviation and is_smaller_font and span.baseline_deviation < 0:
                # Very strong upward deviation with smaller font
                span.detected_script_type = "superscript"
                span.detection_confidence = 0.80
            elif strong_baseline_deviation and is_smaller_font and span.baseline_deviation > 0:
                # Very strong downward deviation with smaller font
                span.detected_script_type = "subscript"
                span.detection_confidence = 0.80
            else:
                # Not enough evidence - classify as normal
                span.detected_script_type = "normal"
                span.detection_confidence = 1.0
    
    def get_line_baselines(self, page_num: int) -> Dict[int, float]:
        """
        Get calculated baselines for all lines on a page.
        
        Args:
            page_num: Page number
            
        Returns:
            Dictionary mapping line_id to baseline y-coordinate
        """
        if page_num not in self._baseline_cache:
            # Trigger baseline calculation
            self.extract_all_spans(page_num, calculate_baselines=True)
        
        return self._baseline_cache.get(page_num, {})
    
    def get_font_statistics(self, page_num: int) -> Dict:
        """
        Get statistical information about fonts used on a page.
        
        Returns:
            Dictionary with font usage statistics
        """
        spans = self.extract_all_spans(page_num, calculate_baselines=False)
        
        font_sizes = [s.size for s in spans if s.text.strip()]
        fonts = [s.font for s in spans if s.text.strip()]
        colors = [s.color for s in spans if s.text.strip()]
        
        return {
            'total_spans': len(spans),
            'total_text_spans': len([s for s in spans if s.text.strip()]),
            'unique_fonts': len(set(fonts)),
            'most_common_font': Counter(fonts).most_common(1)[0] if fonts else ("", 0),
            'font_size_range': (min(font_sizes), max(font_sizes)) if font_sizes else (0, 0),
            'most_common_size': Counter(font_sizes).most_common(1)[0] if font_sizes else (0, 0),
            'most_common_color': Counter(colors).most_common(1)[0] if colors else ((0,0,0), 0),
            'bold_count': sum(1 for s in spans if s.is_bold),
            'italic_count': sum(1 for s in spans if s.is_italic),
            'superscript_count': sum(1 for s in spans if s.detected_script_type == "superscript"),
            'subscript_count': sum(1 for s in spans if s.detected_script_type == "subscript"),
        }
    
    def get_styled_spans(self, page_num: int, include_normal: bool = False) -> List[FontSpan]:
        """
        Get only spans with special styling (bold, italic, super, sub).
        
        Args:
            page_num: Page number
            include_normal: If True, include normal spans as well
            
        Returns:
            List of FontSpan objects with special styling
        """
        all_spans = self.extract_all_spans(page_num, calculate_baselines=True)
        
        if include_normal:
            return all_spans
        
        styled_spans = [
            span for span in all_spans
            if (span.is_bold or span.is_italic or 
                span.detected_script_type in ["superscript", "subscript"])
        ]
        
        return styled_spans
    
    def analyze_page_scripts(self, page_num: int) -> Dict:
        """
        Detailed analysis of super/subscript usage on a page.
        
        Returns:
            Dictionary with script analysis details
        """
        spans = self.extract_all_spans(page_num, calculate_baselines=True)
        
        superscripts = [s for s in spans if s.detected_script_type == "superscript"]
        subscripts = [s for s in spans if s.detected_script_type == "subscript"]
        
        return {
            'total_superscripts': len(superscripts),
            'total_subscripts': len(subscripts),
            'superscript_texts': [s.text for s in superscripts],
            'subscript_texts': [s.text for s in subscripts],
            'high_confidence_super': len([s for s in superscripts if s.detection_confidence >= 0.9]),
            'high_confidence_sub': len([s for s in subscripts if s.detection_confidence >= 0.9]),
            'flag_only_super': len([s for s in superscripts if s.is_superscript_flag and not (s.baseline_deviation < -s.size * self.script_threshold_ratio)]),
            'flag_only_sub': len([s for s in subscripts if s.is_subscript_flag and not (s.baseline_deviation > s.size * self.script_threshold_ratio)]),
            'baseline_only_super': len([s for s in superscripts if not s.is_superscript_flag and (s.baseline_deviation < -s.size * self.script_threshold_ratio)]),
            'baseline_only_sub': len([s for s in subscripts if not s.is_subscript_flag and (s.baseline_deviation > s.size * self.script_threshold_ratio)])
        }
