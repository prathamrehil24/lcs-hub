"""
Fast PDF Processor using only PyMuPDF for simple documents
Optimized for speed with header/footer removal and basic formatting
Supports YOLO-based layout detection for accurate header/footer removal
Supports YOLO-based semantic tagging for proper document structure
Supports multi-language processing for dehyphenation and word validation
"""

import fitz  # PyMuPDF
import logging
import re
import base64
import os
import threading
import time
from typing import List, Dict, Tuple, Optional
from collections import Counter, defaultdict
from bs4 import BeautifulSoup
from PIL import Image
from .YOLOLayoutDetector import YOLOLayoutDetector
from .YOLOSemanticProcessor import YOLOSemanticProcessor
from .PageNumberExtractor import PageNumberExtractor
from .ReliableImageExtractor import ReliableImageExtractor
from .ParagraphMerger import ParagraphMerger
from .IndentHandler import IndentHandler
from .LanguageSupport import (
    DictionaryManager, 
    is_valid_word as lang_is_valid_word,
    should_dehyphenate as lang_should_dehyphenate,
    dehyphenate_text as lang_dehyphenate_text
)

logger = logging.getLogger("pdf2epub.processor.fastpdf")


def _log_runtime_message(*args, **kwargs):
    """Route legacy print-style diagnostics through the configured logger."""
    sep = kwargs.get("sep", " ")
    message = sep.join(str(arg) for arg in args)
    lower = message.lower().strip()

    if (
        lower.startswith("debug:")
        or lower.startswith("  ->")
        or "para at x=" in lower
        or "top left positions" in lower
        or "right margin detected" in lower
        or "[llm-hint]" in lower
        or "[llm-split]" in lower
        or "[merge]" in lower
        or "[caption]" in lower
        or "[detect]" in lower
        or "[maybe]" in lower
        or "embedding image:" in lower
        or " saved:" in lower
    ):
        level = logging.DEBUG
    elif "[warn]" in lower or "warning" in lower or " missing:" in lower:
        level = logging.WARNING
    elif "error" in lower or "[x]" in lower:
        level = logging.ERROR
    else:
        level = logging.INFO

    logger.log(level, message)


print = _log_runtime_message


class SimpleSectionDetector:
    """
    Lightweight section detector for fast mode.
    Uses a combination of font analysis and multilingual keyword detection
    to reliably identify headings in documents of any language.
    
    PERFORMANCE: Font analysis results are cached for reuse.
    """
    
    def __init__(self, doc: fitz.Document):
        self.doc = doc
        
        # Performance optimization: Cache font analysis results
        self._font_analysis_cache = {}
        
        self.common_font_size, self.common_color = self._find_common_font()
        self.bold_font_names = set()
        self._analyze_fonts()
    
    def _analyze_fonts(self):
        """Analyze fonts used in document to identify bold font names"""
        # Check cache first
        if 'bold_fonts' in self._font_analysis_cache:
            self.bold_font_names = self._font_analysis_cache['bold_fonts']
            return
        
        # Sample first 20 pages for font analysis
        for page in self.doc[:20]:
            blocks = page.get_text("dict")["blocks"]
            for block in blocks:
                if "lines" in block:
                    for line in block["lines"]:
                        for span in line["spans"]:
                            font_name = span.get("font", "").lower()
                            flags = span.get("flags", 0)
                            # Bit 4 (16) indicates bold
                            if flags & 16 or "bold" in font_name or "heavy" in font_name:
                                self.bold_font_names.add(span.get("font", ""))
        
        # Cache the result
        self._font_analysis_cache['bold_fonts'] = self.bold_font_names
    
    def _find_common_font(self) -> Tuple[float, Tuple[int, int, int]]:
        """Find the most common font size and color in the document"""
        # Check cache first
        if 'common_font' in self._font_analysis_cache:
            return self._font_analysis_cache['common_font']
        
        font_sizes = []
        colors = []
        
        # Sample first 10 pages for speed
        for page in self.doc[:10]:
            blocks = page.get_text("dict")["blocks"]
            for block in blocks:
                if "lines" in block:
                    for line in block["lines"]:
                        for span in line["spans"]:
                            font_sizes.append(span["size"])
                            colors.append(self._int_to_rgb(span["color"]))
        
        common_size = Counter(font_sizes).most_common(1)[0][0] if font_sizes else 12
        common_color = Counter(colors).most_common(1)[0][0] if colors else (0, 0, 0)
        
        result = (common_size, common_color)
        # Cache the result
        self._font_analysis_cache['common_font'] = result
        
        return result
    
    @staticmethod
    def _int_to_rgb(color_int: int) -> Tuple[int, int, int]:
        """Convert integer color to RGB tuple"""
        return ((color_int >> 16) & 255, (color_int >> 8) & 255, color_int & 255)
    
    def _is_heading_by_style(self, spans: list, avg_size: float) -> Tuple[bool, int]:
        """
        Check if text is a heading based on font style (bold, size, all-caps).
        Returns (is_heading, level) tuple.
        
        Thresholds are aligned with _detect_block_heading_level to ensure
        consistent heading levels between section splitting and HTML output.
        """
        # Check if text is bold (using font flags or font name)
        is_bold = False
        for span in spans:
            flags = span.get("flags", 0)
            font_name = span.get("font", "").lower()
            # Bit 4 (16) indicates bold, or font name contains bold/heavy
            if flags & 16 or "bold" in font_name or "heavy" in font_name:
                is_bold = True
                break
            
        # Calculate size ratio
        size_ratio = avg_size / self.common_font_size
        
        # LOGIC: Use consistent thresholds aligned with _detect_block_heading_level
        
        # Case 1: Very large (>= 2.0x) - Level 1 heading (e.g., book title, part)
        if size_ratio >= 2.0:
            return True, 1
            
        # Case 2: Large (>= 1.7x) - Level 1 heading (e.g., chapter title)
        if size_ratio >= 1.7:
            return True, 1
        
        # Case 3: Clearly larger (>= 1.5x) - Level 2 heading
        if size_ratio >= 1.5:
            return True, 2
            
        # Case 4: Moderately larger (>= 1.3x) - Level 2 heading (bold helps)
        if size_ratio >= 1.3:
            return True, 2 if is_bold else 3
            
        # Case 5: Slightly larger (>= 1.15x) - Level 3 heading (subheading)
        if size_ratio >= 1.15:
            return True, 3
        
        # Case 6: Bold AND very slightly bigger (> 1.05x) - Level 3 subheading
        if is_bold and size_ratio > 1.05:
            return True, 3
            
        # Case 7: Just Bold (same size) - Level 4 (never a section split point)
        if is_bold:
            return True, 4
            
        return False, 0
    
    def _is_heading_by_content(self, text: str, language=None) -> Tuple[bool, int]:
        """
        Check if text is a heading based on content patterns (multilingual).
        Uses the LanguageSupport module for language-agnostic detection.
        Returns (is_heading, level) tuple.
        """
        from .LanguageSupport import is_likely_heading_by_content, detect_section_type
        
        if not text or len(text) > 150:  # Too long to be a heading
            return False, 0
        
        text = text.strip()
        
        # Skip if multiple sentences (likely paragraph)
        sentences = text.split('.')
        if len(sentences) > 2 and any(len(s.strip()) > 20 for s in sentences):
            return False, 0
        
        # Check if it's all uppercase (common heading style)
        if text.isupper() and len(text) > 3 and len(text.split()) <= 12:
            return True, 2
        
        # Use multilingual content-based detection
        if is_likely_heading_by_content(text, language):
            # Determine level based on section type
            section_type = detect_section_type(text, language)
            if section_type == 'frontmatter':
                return True, 2  # Preface, Introduction, etc.
            elif section_type == 'bodymatter':
                return True, 1  # Chapter, Part, etc.
            elif section_type == 'backmatter':
                return True, 2  # Appendix, Index, etc.
            else:
                return True, 3  # Generic heading
        
        return False, 0

    def detect_headings(self, language=None) -> Dict[int, List[Dict]]:
        """
        Detect headings using a combination of:
        1. Font size analysis (primary method)
        2. Bold/style detection (secondary)
        3. Content patterns (fallback)
        """
        headings = defaultdict(list)
        
        for page_num, page in enumerate(self.doc):
            page_height = page.rect.height
            blocks = page.get_text("dict")["blocks"]
            for block in blocks:
                if "lines" not in block:
                    continue
                
                # Single-line blocks are more likely headings
                is_single_line = len(block["lines"]) == 1
                
                for line in block["lines"]:
                    if not line["spans"]:
                        continue
                    
                    text = ''.join(s["text"] for s in line["spans"]).strip()
                    bbox = block["bbox"] 
                    
                    # Skip empty or very long text
                    if not text or len(text.split()) > 20:
                        continue
                    
                    avg_size = sum(s["size"] for s in line["spans"]) / len(line["spans"])
                    size_ratio = avg_size / self.common_font_size if self.common_font_size else 1.0
                    
                    # Method 1: Semantic-first detection
                    is_content_heading, content_level = self._is_heading_by_content(text, language)
                    
                    is_heading = False
                    level = 6
                    
                    if is_content_heading and content_level in [1, 2]:
                        is_heading = True
                        level = content_level
                    elif size_ratio >= 1.4 and len(text.split()) <= 15:
                        is_heading = True
                        if size_ratio >= 2.0: level = 1
                        elif size_ratio >= 1.7: level = 1
                        elif size_ratio >= 1.4: level = 2
                    else:
                        # Fallback Method 1: Font size/style detection (Precedes content)
                        is_heading_style, level_style = self._is_heading_by_style(line["spans"], avg_size)
                        
                        is_heading = is_heading_style
                        level = level_style
                        
                        # Fallback Method 2: Content-based detection (Fallback)
                        if not is_heading:
                            # Allow content detection if:
                            # A) It is a single line block (standard safe logic)
                            # B) OR it is a strict standalone number/numeral (e.g., "1", "IV")
                            
                            is_strict_number = re.match(r'^(\d+|[IVXLCDMivxlcdm]+)[\.\:\-–—]?$', text.strip()) is not None
                            
                            if is_single_line or is_strict_number:
                                if is_content_heading:
                                    y_center = (bbox[1] + bbox[3]) / 2
                                    in_header_zone = y_center < page_height * 0.15
                                    in_footer_zone = y_center > page_height * 0.85
                                    is_number_like = is_strict_number or re.match(r'^[\dIVXLCDM]+', text)
                                    if is_number_like and (in_header_zone or in_footer_zone):
                                        is_heading = False
                                    else:
                                        is_heading = True
                                        level = content_level
                    
                    if is_heading:
                        headings[page_num].append({
                            'text': text,
                            'level': level,
                            'bbox': block["bbox"],
                            'font_size': avg_size
                        })
                        
                        # Stop processing lines in this block if we found a heading
                        break
        
        return dict(headings)


class FastHeaderFooterDetector:
    """
    Lightweight header/footer detector for fast mode.
    Supports both YOLO-based detection and pattern-based fallback.
    """
    
    def __init__(self, doc: fitz.Document, sample_pages: int = 10, use_yolo: bool = True):
        self.doc = doc
        self.sample_pages = min(sample_pages, len(doc))
        self.header_patterns = {}
        self.footer_patterns = {}
        self.use_yolo = use_yolo
        self.common_font_size = 12.0
        self.detection_mode = "heuristics-only"
        
        # Initialize YOLO detector if requested
        self.yolo_detector = None
        self.yolo_regions_cache = {}  # Cache YOLO detections per page
        self._yolo_cache_lock = threading.Lock()
        
        if use_yolo:
            try:
                self.yolo_detector = YOLOLayoutDetector(confidence_threshold=0.5)
                if self.yolo_detector.model_loaded:
                    print("[OK] YOLO-based header/footer detection enabled")
                    self.detection_mode = "doclayout_yolo+fallback"
                else:
                    print("[WARN] YOLO model not available, using pattern-based detection")
                    self.yolo_detector = None
            except Exception as e:
                print(f"[WARN] Could not initialize YOLO detector: {e}")
                print("  Using pattern-based detection as fallback")
                self.yolo_detector = None
        
        # Always analyze patterns as fallback
        self._analyze_document()
    
    def _normalize_text(self, text: str) -> str:
        """Normalize text for pattern matching"""
        normalized = re.sub(r'\d+', '#NUM#', text)
        normalized = re.sub(r'\b[IVXLCDM]+\b', '#ROM#', normalized)
        return ' '.join(normalized.split()).strip().lower()
    
    def _is_page_number_only(self, text: str) -> bool:
        """Check if text is only a page number"""
        text = text.strip()
        if re.match(r'^\d+$', text):
            return True
        if re.match(r'^[-–—|·•\s]*\d+[-–—|·•\s]*$', text):
            return True
        if re.match(r'^(page|p\.?)\s*\d+$', text, re.IGNORECASE):
            return True
        if re.match(r'^[ivxlcdm]+$', text, re.IGNORECASE):
            return True
        return False
    
    def _analyze_document(self):
        """Analyze document to identify repeating header/footer patterns.
        Uses both text-pattern matching AND positional clustering so that
        variable running headers (e.g. chapter titles that change every page)
        are still detected as headers.
        """
        page_indices = list(range(min(self.sample_pages, len(self.doc))))
        
        all_headers = []
        all_footers = []
        
        # Positional clustering: track (normalized_y_top, normalized_y_bottom) for
        # blocks that appear in the header/footer zone on many pages
        header_zone_blocks = []  # list of (page_num, y_top_pct, y_bottom_pct, text)
        footer_zone_blocks = []
        font_sizes = []
        
        for page_num in page_indices:
            page = self.doc[page_num]
            page_height = page.rect.height
            header_threshold = page_height * 0.12
            footer_threshold = page_height * 0.88
            
            blocks = page.get_text("dict", sort=True)["blocks"]
            
            for block in blocks:
                if block.get("type") != 0:
                    continue
                
                bbox = block["bbox"]
                y_top = bbox[1]
                y_bottom = bbox[3]
                
                text_parts = []
                for line in block.get("lines", []):
                    line_text = ''.join(span["text"] for span in line["spans"])
                    text_parts.append(line_text)
                    for span in line.get("spans", []):
                        size = span.get("size")
                        if size:
                            font_sizes.append(round(float(size), 1))
                
                full_text = ' '.join(text_parts).strip()
                if not full_text or len(full_text) > 120:
                    continue
                
                normalized = self._normalize_text(full_text)
                
                if y_bottom < header_threshold:
                    all_headers.append(normalized)
                    header_zone_blocks.append((
                        page_num,
                        round(y_top / page_height, 3),
                        round(y_bottom / page_height, 3),
                        full_text
                    ))
                elif y_top > footer_threshold:
                    all_footers.append(normalized)
                    footer_zone_blocks.append((
                        page_num,
                        round(y_top / page_height, 3),
                        round(y_bottom / page_height, 3),
                        full_text
                    ))
        
        header_counter = Counter(all_headers)
        footer_counter = Counter(all_footers)
        
        min_occurrences = max(2, int(len(page_indices) * 0.3))
        
        self.header_patterns = {
            pattern: count for pattern, count in header_counter.items()
            if count >= min_occurrences
        }
        
        self.footer_patterns = {
            pattern: count for pattern, count in footer_counter.items()
            if count >= min_occurrences
        }
        
        # Positional clustering: if a block appears in the same vertical zone
        # on >= 30% of sampled pages (regardless of text content), mark that zone
        # as a header/footer zone. This catches variable running headers.
        def _cluster_zones(zone_blocks, total_pages):
            """Group blocks by similar y_top position and count unique pages."""
            from collections import defaultdict
            zone_page_counts = defaultdict(set)  # y_bucket -> set of page_nums
            for page_num, y_top, y_bottom, text in zone_blocks:
                # Bucket by y_top rounded to nearest 2%
                bucket = round(y_top * 50) / 50  # 0.02 resolution
                zone_page_counts[bucket].add(page_num)
            # Return zones that appear on >= 30% of pages
            threshold = max(2, int(total_pages * 0.3))
            return {bucket for bucket, pages in zone_page_counts.items() if len(pages) >= threshold}
        
        self._header_zone_buckets = _cluster_zones(header_zone_blocks, len(page_indices))
        self._footer_zone_buckets = _cluster_zones(footer_zone_blocks, len(page_indices))
        if font_sizes:
            self.common_font_size = Counter(font_sizes).most_common(1)[0][0]
        
        if self._header_zone_buckets:
            print(f"[HF-DETECT] Header zone buckets (y_top): {sorted(self._header_zone_buckets)}")
        if self._footer_zone_buckets:
            print(f"[HF-DETECT] Footer zone buckets (y_top): {sorted(self._footer_zone_buckets)}")

    def _get_spans_for_bbox(self, page: fitz.Page, bbox: Tuple[float, float, float, float]) -> List[dict]:
        """Extract text spans from a bbox for title-preservation checks."""
        try:
            rect = page.rect & fitz.Rect(bbox)
            if rect.is_empty or rect.is_infinite:
                return []
            clipped = page.get_text("dict", clip=rect, sort=True)
        except Exception:
            return []

        spans = []
        for block in clipped.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                spans.extend(line.get("spans", []))
        return spans

    def _looks_like_main_title(self, text: str, bbox: Tuple[float, float, float, float],
                               page_height: float, page: fitz.Page,
                               normalized: str = None) -> bool:
        """
        Protect likely document/chapter titles from heuristic header removal.
        This is intentionally conservative and only applies to top-of-page text.
        """
        if page is None:
            return False

        normalized = normalized or self._normalize_text(text)
        if normalized in self.header_patterns:
            return False
        if self._is_page_number_only(text) or '.indd' in text.lower():
            return False

        x0, y0, x1, y1 = bbox
        if y0 > page_height * 0.22:
            return False

        words = text.split()
        if len(words) < 2 or len(words) > 20 or len(text) < 8 or len(text) > 220:
            return False

        alpha_chars = sum(1 for ch in text if ch.isalpha())
        if alpha_chars < 6:
            return False

        page_width = page.rect.width
        center_x = (x0 + x1) / 2
        centered = abs(center_x - (page_width / 2)) <= page_width * 0.18
        bbox_height = y1 - y0

        spans = self._get_spans_for_bbox(page, bbox)
        if not spans:
            return centered and bbox_height >= page_height * 0.02

        avg_font_size = sum(float(span.get("size", self.common_font_size)) for span in spans) / len(spans)
        max_font_size = max(float(span.get("size", self.common_font_size)) for span in spans)
        is_bold = any(
            (span.get("flags", 0) & 16) or
            ("bold" in span.get("font", "").lower()) or
            ("heavy" in span.get("font", "").lower())
            for span in spans
        )

        uppercase_chars = sum(1 for ch in text if ch.isupper())
        uppercase_ratio = uppercase_chars / max(alpha_chars, 1)
        looks_titlish = uppercase_ratio >= 0.45 or text == text.title() or ':' in text

        large_text = (
            avg_font_size >= max(self.common_font_size * 1.25, self.common_font_size + 1.5) or
            max_font_size >= max(self.common_font_size * 1.35, self.common_font_size + 2.0) or
            bbox_height >= page_height * 0.022
        )

        return large_text and (centered or is_bold or looks_titlish)
    
    def get_yolo_regions(self, page: fitz.Page, page_num: int) -> Dict:
        """
        Get YOLO-detected regions for a page (with caching).
        
        Args:
            page: PyMuPDF page object
            page_num: Page number
            
        Returns:
            Dictionary of detected regions
        """
        with self._yolo_cache_lock:
            if page_num not in self.yolo_regions_cache:
                if self.yolo_detector and self.yolo_detector.model_loaded:
                    self.yolo_regions_cache[page_num] = self.yolo_detector.detect_page_regions(page, page_num)
                else:
                    self.yolo_regions_cache[page_num] = {}
            
            return self.yolo_regions_cache[page_num]
    
    def should_remove(self, text: str, bbox: Tuple[float, float, float, float], 
                     page_height: float, page: fitz.Page = None, page_num: int = 0) -> bool:
        """
        Check if text should be removed as header/footer.
        Uses YOLO detection if available, otherwise falls back to pattern matching.
        
        Args:
            text: Text content
            bbox: Bounding box (x0, y0, x1, y1)
            page_height: Page height in points
            page: PyMuPDF page object (optional, for YOLO detection)
            page_num: Page number (optional, for YOLO detection)
            
        Returns:
            True if text should be removed
        """
        text = text.strip()
        if not text:
            return False
        
        y_top = bbox[1]
        y_bottom = bbox[3]
        text_height = y_bottom - y_top
        text_len = len(text)
        normalized = self._normalize_text(text)
        title_guard = None

        def should_preserve_title():
            nonlocal title_guard
            if title_guard is None:
                title_guard = (
                    y_bottom < page_height * 0.28 and
                    self._looks_like_main_title(text, bbox, page_height, page, normalized=normalized)
                )
            return title_guard
        
        # Early return for very long text (but still check if it's in extreme margins)
        if text_len > 200:
            # Only remove if in very extreme margins (printing artifacts, etc.)
            if y_top > page_height * 0.96 or y_bottom < page_height * 0.04:
                return True
            return False
        
        # Method 1: YOLO-based detection (if available)
        # When YOLO is available, TRUST its decision and return early
        # Only use fallback methods when YOLO is not available
        if self.yolo_detector and self.yolo_detector.model_loaded and page is not None:
            yolo_regions = self.get_yolo_regions(page, page_num)
            
            # Check if YOLO actually detected any regions
            has_detections = any(len(v) > 0 for v in yolo_regions.values()) if yolo_regions else False
            
            if has_detections:
                # Log what regions were detected for debugging
                region_summary = {k: len(v) for k, v in yolo_regions.items() if len(v) > 0}
                print(f"[HF-YOLO] Page {page_num+1}: Detected regions: {region_summary}")
                
                should_remove_yolo = self.yolo_detector.should_remove_text(bbox, yolo_regions, page_height)
                if should_remove_yolo:
                    # YOLO says remove — but YOLO sometimes misclassifies chapter
                    # titles as 'abandon'. Cross-check with position + pattern to confirm.
                    #
                    # RELIABLE removal criteria (ANY of these = real header/footer):
                    #   A) Text is at extreme top (< 10%) or bottom (> 88%) of page
                    #   B) Text is a known repeating pattern across pages
                    #   C) Text is a standalone page number
                    
                    y_top_pct = y_top / page_height
                    y_bottom_pct = y_bottom / page_height
                    
                    at_page_edge = (y_bottom_pct < 0.10 or y_top_pct > 0.88)
                    is_repeating = (normalized in self.header_patterns or normalized in self.footer_patterns)
                    # Page numbers get a wider edge zone (< 12% top or > 85% bottom)
                    # because they sit slightly inside the margin. But they MUST be at
                    # the edge — a standalone "1" at 21% is a chapter number, not a page number.
                    page_num_edge = (y_bottom_pct < 0.12 or y_top_pct > 0.85)
                    is_page_num = self._is_page_number_only(text) and page_num_edge
                    
                    if at_page_edge or is_repeating or is_page_num:
                        # Confirmed header/footer — still check title guard as last resort
                        preserved = should_preserve_title()
                        if not preserved:
                            reason = []
                            if at_page_edge: reason.append("at_edge")
                            if is_repeating: reason.append("repeating_pattern")
                            if is_page_num: reason.append("page_number")
                            print(f"[HF-YOLO] Page {page_num+1}: REMOVING '{text[:50]}' (reason: {', '.join(reason)})")
                        else:
                            print(f"[HF-YOLO] Page {page_num+1}: Preserving title despite removal signal: '{text[:50]}'")
                        return not preserved
                    else:
                        # YOLO said 'abandon' but text is NOT at page edge, NOT repeating,
                        # NOT a page number → likely a misclassified chapter title/number
                        print(f"[HF-YOLO] Page {page_num+1}: PRESERVING '{text[:50]}' (YOLO said abandon but "
                              f"not at edge, not repeating, not page number → likely chapter content)")
                        return False
                else:
                    # YOLO says DON'T remove - trust it and return early
                    return False
            else:
                # YOLO didn't detect any regions - fall back to heuristics
                print(f"[HF-YOLO] Page {page_num+1}: No regions detected, using fallback heuristics for: '{text[:50]}'")
                # Fall through to pattern-based methods below
        
        # Method 2: Pattern-based detection (for repeating headers/footers)
        # Only used as FALLBACK when YOLO is not available
        # Check patterns
        if normalized in self.header_patterns and y_bottom < page_height * 0.12:
            return not should_preserve_title()
        if normalized in self.footer_patterns and y_top > page_height * 0.88:
            return True
        
        # Method 2b: Positional zone clustering (catches variable running headers)
        if y_bottom < page_height * 0.12:
            y_top_pct = y_top / page_height
            bucket = round(y_top_pct * 50) / 50
            if hasattr(self, '_header_zone_buckets') and bucket in self._header_zone_buckets:
                return not should_preserve_title()
        if y_top > page_height * 0.88:
            y_top_pct = y_top / page_height
            bucket = round(y_top_pct * 50) / 50
            if hasattr(self, '_footer_zone_buckets') and bucket in self._footer_zone_buckets:
                return True
        
        # Method 3: Page number detection
        if self._is_page_number_only(text):
            if y_bottom < page_height * 0.10 or y_top > page_height * 0.90:
                return True
        
        # Method 4: Detect InDesign/publishing software markers in footer zones
        # These appear as ".indd" files with timestamps
        if '.indd' in text.lower() or re.search(r'\d{1,2}[/:]\d{2}[/:]\d{2}.*\d{1,2}:\d{2}', text):
            if y_top > page_height * 0.85:
                return True
        
        # Method 5: Detect duplicated text (e.g., "filename.indd 1 filename.indd 1")
        # Common in publishing software footers
        words = text.split()
        if len(words) >= 4:
            half = len(words) // 2
            first_half = ' '.join(words[:half])
            second_half = ' '.join(words[half:half*2] if len(words) >= half*2 else words[half:])
            if first_half == second_half and (y_top > page_height * 0.85 or y_bottom < page_height * 0.12):
                return True
        
        # Method 6: Position-based detection for short text in extreme margins
        # Very short text (≤50 chars) in extreme margins - almost certainly header/footer
        if text_len <= 50:
            if y_bottom < page_height * 0.05 or y_top > page_height * 0.95:
                return not should_preserve_title()
        
        # Method 7: Position-based detection for medium-length text in header/footer zones
        # Medium-length text (≤80 chars) in header/footer zones with small height
        if text_len <= 80 and text_height < page_height * 0.04:  # Small text block
            if y_bottom < page_height * 0.10 or y_top > page_height * 0.90:
                return not should_preserve_title()
        
        # Method 8: Position-based detection for longer text in stricter zones
        # Longer text (≤150 chars) but only in very extreme positions
        if text_len <= 150 and text_height < page_height * 0.05:
            if y_bottom < page_height * 0.06 or y_top > page_height * 0.94:
                return not should_preserve_title()
        
        # Method 9: Detect text that looks like a chapter/title header at the very top
        # Only remove if it matches a known repeating header pattern
        # Previously this removed ANY short text at top 5% which was too aggressive
        if y_top < page_height * 0.04 and text_len <= 40:
            if normalized in self.header_patterns:
                return not should_preserve_title()
        
        # Method 10: Detect text at the extreme bottom (page numbers with decorations)
        if y_top > page_height * 0.95 and text_len <= 30:
            return True
        
        return False


class FastPDFProcessor:
    """
    Fast PDF processor using only PyMuPDF for simple documents.
    Optimized for speed with basic formatting and header/footer removal.
    Supports multi-language processing for dehyphenation.
    """
    
    # Default language for backward compatibility
    DEFAULT_LANGUAGE = 'en_US'
    
    def _is_valid_word(self, word: str) -> Optional[bool]:
        """
        Check if a word is valid using the configured language dictionary.
        Falls back to basic heuristics if dictionary is not available.
        
        Args:
            word: Word to check
            
        Returns:
            True if word is valid, False if invalid, None if unknown (no dictionary)
        """
        return lang_is_valid_word(word, self.language)
    
    def _should_dehyphenate(self, word_before_hyphen: str, word_after_hyphen: str) -> bool:
        """
        Determine if a hyphen should be removed based on context and language.
        Uses dictionary heuristics first, then LLM for ambiguous cases.
        """
        heuristic_result = lang_should_dehyphenate(word_before_hyphen, word_after_hyphen, self.language)
        
        # Use LLM for a second opinion on ambiguous cases
        if self.llm_advisor and self.llm_advisor.is_available:
            line_before = f"...{word_before_hyphen}-"
            line_after = f"{word_after_hyphen}..."
            llm_result = self.llm_advisor.should_dehyphenate(
                line_before, line_after, language=self.language
            )
            if llm_result is not None:
                if llm_result != heuristic_result:
                    print(f"  [LLM-DEHYPH] Override: '{word_before_hyphen}-{word_after_hyphen}' "
                          f"heuristic={'remove' if heuristic_result else 'keep'} -> "
                          f"LLM={'remove' if llm_result else 'keep'}")
                return llm_result
        
        return heuristic_result
    
    def _dehyphenate_text(self, text_parts: List[str]) -> str:
        """
        Join text parts while intelligently removing hyphens that split words across lines.
        Uses the LanguageSupport module for language-aware dehyphenation.
        
        Args:
            text_parts: List of text strings from different lines
            
        Returns:
            Joined text with intelligent dehyphenation applied
        """
        return lang_dehyphenate_text(text_parts, self.language)
    
    def _merge_hyphenated_paragraphs(self, html_parts: List[str]) -> List[str]:
        """
        Merge paragraphs where one ends with a hyphenated word and the next continues the word.
        
        This handles cases where PyMuPDF splits a paragraph into multiple blocks,
        leaving hyphenated words incomplete at block boundaries.
        
        For example:
        - Block 1 ends with: "una strana tre-"
        - Block 2 starts with: "pidazione che..."
        - Result: Merged to "una strana trepidazione che..."
        
        Args:
            html_parts: List of HTML strings (paragraph elements)
            
        Returns:
            List of HTML strings with hyphenated words merged across paragraphs
        """
        from .LanguageSupport import (
            _ends_with_hyphen, _starts_with_letter, _strip_html_tags,
            should_dehyphenate, HYPHENS
        )
        import re
        
        if len(html_parts) < 2:
            return html_parts
        
        result = []
        i = 0
        
        while i < len(html_parts):
            current = html_parts[i]
            
            # Skip non-paragraph elements (headings, page anchors, etc.)
            if not current.strip().startswith('<p'):
                result.append(current)
                i += 1
                continue
            
            # Check if this paragraph ends with a hyphen
            # Extract the text content from the paragraph
            p_match = re.search(r'<p[^>]*>(.*?)</p>', current, re.DOTALL)
            if not p_match:
                result.append(current)
                i += 1
                continue
            
            p_content = p_match.group(1)
            has_hyphen, text_content, trailing_tags = _ends_with_hyphen(p_content)
            
            # If this paragraph ends with a hyphen and there's a next paragraph
            if has_hyphen and i < len(html_parts) - 1:
                next_html = html_parts[i + 1]
                
                # Check if next element is also a paragraph
                if next_html.strip().startswith('<p'):
                    next_match = re.search(r'<p[^>]*>(.*?)</p>', next_html, re.DOTALL)
                    if next_match:
                        next_content = next_match.group(1)
                        starts_letter, leading_tags, next_text = _starts_with_letter(next_content)
                        
                        if starts_letter and next_text:
                            # Get the word parts for dehyphenation decision
                            pure_text_before = _strip_html_tags(text_content)
                            pure_text_after = _strip_html_tags(next_text)
                            
                            # Get the last word before hyphen
                            words_before = pure_text_before.rstrip().split()
                            if words_before:
                                # The last word ends with hyphen
                                last_word = words_before[-1]
                                if last_word.endswith(HYPHENS):
                                    word_before_hyphen = last_word[:-1]  # Remove hyphen
                                    
                                    # Get the first word after
                                    words_after = pure_text_after.lstrip().split()
                                    if words_after:
                                        word_after_hyphen = words_after[0]
                                        
                                        # Check if we should dehyphenate (uses LLM when available)
                                        if self._should_dehyphenate(word_before_hyphen, word_after_hyphen):
                                            # MERGE the paragraphs!
                                            print(f"[MERGE] Merging '{word_before_hyphen}-' + '{word_after_hyphen}' = '{word_before_hyphen}{word_after_hyphen}'")
                                            
                                            # Remove the hyphen from the end of current content
                                            # text_content has trailing tags already separated,
                                            # so only remove the hyphen character itself
                                            merged_content = None
                                            for h in HYPHENS:
                                                if text_content.rstrip().endswith(h):
                                                    # Remove just the hyphen, re-add trailing tags
                                                    merged_content = text_content.rstrip()[:-len(h)] + trailing_tags
                                                    break
                                            if merged_content is None:
                                                # Hyphen is embedded in the content (rare)
                                                stripped = text_content.rstrip()
                                                for h in HYPHENS:
                                                    if h in stripped:
                                                        last_h_idx = stripped.rfind(h)
                                                        if last_h_idx >= len(stripped) - 10:
                                                            merged_content = stripped[:last_h_idx] + stripped[last_h_idx+1:] + trailing_tags
                                                            break
                                                if merged_content is None:
                                                    merged_content = text_content + trailing_tags
                                            
                                            # Combine with next paragraph content (without duplication)
                                            # The merged content should be: current (sans hyphen) + space + next content
                                            merged_content = merged_content + next_content
                                            
                                            # Rebuild the paragraph with same attributes as current
                                            p_attrs = re.search(r'<p([^>]*)>', current).group(1)
                                            merged_p = f'<p{p_attrs}>{merged_content}</p>'
                                            
                                            result.append(merged_p)
                                            i += 2  # Skip both paragraphs
                                            continue
            
            result.append(current)
            i += 1
        
        return result
    
    def _split_paragraph_groups(self, paragraph_content: List[str], group_lines: List[dict]) -> List[List[str]]:
        """
        Split a group of lines into multiple paragraphs when clear paragraph breaks are detected.
        
        Uses multiple signals to detect paragraph breaks:
        1. Previous line is SHORT (doesn't fill the full line width) - key indicator of paragraph end
        2. Previous line ends with sentence-ending punctuation
        3. Next line starts with a capital letter
        
        This is more conservative than just checking sentence endings, because
        multiple sentences within the same paragraph also end with periods.
        
        Args:
            paragraph_content: List of formatted line strings
            group_lines: Original line dictionaries (for width analysis)
            
        Returns:
            List of paragraph content lists (each inner list is one paragraph)
        """
        from .LanguageSupport import _strip_html_tags
        
        if len(paragraph_content) < 2:
            return [paragraph_content]
        
        # Calculate typical line length in this block (character-based)
        line_lengths = []
        for line_text in paragraph_content:
            pure_text = _strip_html_tags(line_text)
            if len(pure_text.strip()) > 10:  # Ignore very short lines
                line_lengths.append(len(pure_text))
        
        if not line_lengths:
            return [paragraph_content]
        
        # Use the 75th percentile length as "typical full line length"
        # This is more robust than median when many lines are short (dialogue blocks)
        sorted_lengths = sorted(line_lengths)
        p75_idx = int(len(sorted_lengths) * 0.75)
        typical_length = sorted_lengths[p75_idx]
        
        # A line is "short" if it's less than 75% of the typical full line length
        short_threshold = typical_length * 0.75
        
        # --- Geometric (bbox-based) short-line detection ---
        # ALWAYS prefer the document-level right margin as reference.
        # This is critical for blocks where all lines are similarly short
        # (e.g., multiple single-line paragraphs in one block) — using per-block
        # statistics would fail to detect any line as "short".
        geo_right_ref = getattr(self, 'right_margin_normal', None)
        if geo_right_ref is None:
            # Fallback: compute from the group itself
            right_edges = []
            for gl in group_lines:
                if isinstance(gl, dict) and gl.get("spans"):
                    last_span = gl["spans"][-1]
                    right_edges.append(last_span["bbox"][2])
            geo_right_ref = max(right_edges) if right_edges else 0
        
        # Sentence-ending punctuation
        SENTENCE_ENDINGS = set('.!?\u00bb\u201d\u201c\u2019\u2018))\u3002\uff01\uff1f')
        

        # Calculate typical line spacing for vertical gap detection
        line_gaps = []
        for j in range(1, len(group_lines)):
            prev_bbox = group_lines[j-1].get("bbox", [0, 0, 0, 0]) if isinstance(group_lines[j-1], dict) else None
            curr_bbox = group_lines[j].get("bbox", [0, 0, 0, 0]) if isinstance(group_lines[j], dict) else None
            if prev_bbox and curr_bbox:
                gap = curr_bbox[1] - prev_bbox[3]  # top of current - bottom of previous
                if gap > 0:
                    line_gaps.append(gap)
        
        # Typical line spacing (median of gaps)
        typical_gap = 0
        if line_gaps:
            sorted_gaps = sorted(line_gaps)
            typical_gap = sorted_gaps[len(sorted_gaps) // 2]
        
        result = []
        current_paragraph = [paragraph_content[0]]
        
        for i in range(1, len(paragraph_content)):
            prev_line = paragraph_content[i - 1]
            curr_line = paragraph_content[i]
            
            # Get pure text for analysis
            prev_text = _strip_html_tags(prev_line).rstrip()
            curr_text = _strip_html_tags(curr_line).lstrip()
            
            # Check for vertical gap between lines (significant gap = paragraph break)
            has_vertical_gap = False
            if i < len(group_lines) and isinstance(group_lines[i], dict) and isinstance(group_lines[i-1], dict):
                prev_bbox = group_lines[i-1].get("bbox", [0, 0, 0, 0])
                curr_bbox = group_lines[i].get("bbox", [0, 0, 0, 0])
                gap = curr_bbox[1] - prev_bbox[3]
                # A gap that's > 1.5x the typical line spacing indicates a paragraph break
                if typical_gap > 0 and gap > typical_gap * 1.5:
                    has_vertical_gap = True
            
            # Check conditions for paragraph break
            # 1. Previous line ends with sentence punctuation
            ends_sentence = prev_text and prev_text[-1] in SENTENCE_ENDINGS
            
            # 2. Previous line is SHORT (doesn't fill the width) - KEY INDICATOR
            #    Use both character-count AND geometric (bbox) shortness.
            prev_is_short = len(prev_text) < short_threshold
            
            # Geometric short-line check (PRIMARY signal for single-line paragraphs):
            # Use the DOCUMENT-LEVEL right margin, NOT block-local statistics.
            # This catches single-line paragraphs that are all similarly short —
            # character-count threshold would miss them because the block's own
            # percentile is also short.
            prev_is_geo_short = False
            if geo_right_ref > 0:
                prev_idx = i - 1
                if prev_idx < len(group_lines) and isinstance(group_lines[prev_idx], dict):
                    prev_gl = group_lines[prev_idx]
                    if prev_gl.get("spans"):
                        prev_right_x = prev_gl["spans"][-1]["bbox"][2]
                        if prev_right_x < geo_right_ref * 0.85:
                            prev_is_geo_short = True
                            prev_is_short = True  # Also set the combined flag
            
            # 3. Next line starts with a capital letter OR a quote/dialogue opener
            starts_capital = bool(curr_text and (
                curr_text[0].isupper() or
                curr_text[0] in '\u00ab\u201c\u2018\u2039\u300c\u300e\u201e\u201a«"\'\u2014\u2013—–'
            ))
            
            # Split conditions:
            # A) Short line + sentence ending + capital start (original logic)
            # B) Significant vertical gap + sentence ending (gap-based split)
            # C) Geometrically short line + sentence ending + capital start
            #    (catches single-line paragraphs that don't fill the text area)
            should_split = False
            
            if ends_sentence and prev_is_short and starts_capital:
                should_split = True
            elif has_vertical_gap and ends_sentence:
                should_split = True
            elif ends_sentence and prev_is_geo_short and starts_capital:
                # Geometric shortness is a strong signal even when char-count
                # threshold doesn't flag it (all lines similarly short)
                should_split = True
            
            if should_split:
                # Additional check: if previous line ends with quote marks, check the actual punctuation
                prev_stripped = prev_text.rstrip('"\u00bb\u201d\u201c\u2019\u2018)').rstrip()
                if prev_stripped and prev_stripped[-1] not in SENTENCE_ENDINGS:
                    if prev_stripped[-1].islower():
                        current_paragraph.append(curr_line)
                        continue
                
                # ABBREVIATION CHECK
                last_word = prev_stripped.split()[-1].lower() if prev_stripped else ""
                common_abbrevs = {
                    # English
                    'mr.', 'mrs.', 'ms.', 'dr.', 'prof.', 'st.', 'capt.', 'gen.', 'sen.', 'rep.', 'gov.', 'jr.', 'sr.', 'inc.', 'ltd.', 'co.', 'corp.', 'est.',
                    # Italian
                    'sig.', 'sig.ra', 'dott.', 'dot.', 'dr.', 'prof.', 'avv.', 'ing.', 'arch.', 'geom.', 'rag.', 'cav.', 'don', 'mons.', 's.', 's.a.', 's.r.l.', 's.p.a.', 'pag.', 'p.', 'vol.', 'n.', 'art.', 'cap.',
                    # Generic
                    'vs.', 'v.', 'cf.', 'e.g.', 'i.e.', 'etc.', 'et al.'
                }
                
                if last_word in common_abbrevs:
                    current_paragraph.append(curr_line)
                    continue
                
                # This looks like a true paragraph break
                result.append(current_paragraph)
                current_paragraph = [curr_line]
            else:
                current_paragraph.append(curr_line)
        
        # Don't forget the last paragraph
        if current_paragraph:
            result.append(current_paragraph)
        
        # === LLM VERIFICATION & ENHANCEMENT ===
        # Use LLM to verify and improve paragraph splits.
        # - If heuristics found no splits, use image-based LLM detection
        # - If heuristics found splits, use LLM to verify (may find more splits)
        if (len(paragraph_content) >= 2 and
                hasattr(self, 'llm_advisor') and self.llm_advisor and
                self.llm_advisor.is_available):
            from .LanguageSupport import _strip_html_tags
            plain_lines = [_strip_html_tags(t).strip() for t in paragraph_content]
            
            # Try image-based paragraph break detection first (most reliable)
            llm_image_breaks = None
            if (hasattr(self, '_current_page_num') and hasattr(self, 'doc') and
                    len(group_lines) >= 2):
                # Build bbox from group_lines
                all_bboxes = [gl.get("bbox") for gl in group_lines
                              if isinstance(gl, dict) and gl.get("bbox")]
                if all_bboxes:
                    block_bbox = (
                        min(b[0] for b in all_bboxes),
                        min(b[1] for b in all_bboxes),
                        max(b[2] for b in all_bboxes),
                        max(b[3] for b in all_bboxes)
                    )
                    llm_image_breaks = self.llm_advisor.detect_paragraph_breaks_in_block(
                        self.doc, self._current_page_num, block_bbox, plain_lines,
                        context=f"language={getattr(self, 'language', '')}"
                    )
            
            # Fall back to text-only LLM if image-based didn't return results
            if llm_image_breaks is None:
                has_candidate = False
                for li in range(len(plain_lines) - 1):
                    if plain_lines[li] and plain_lines[li][-1] in SENTENCE_ENDINGS:
                        if len(plain_lines[li]) < short_threshold:
                            has_candidate = True
                            break
                        if (geo_right_ref > 0 and li < len(group_lines) and
                                isinstance(group_lines[li], dict) and group_lines[li].get("spans")):
                            rx = group_lines[li]["spans"][-1]["bbox"][2]
                            if rx < geo_right_ref * 0.85:
                                has_candidate = True
                                break
                if has_candidate:
                    lang_hint = getattr(self, 'language', '')
                    split_indices = self.llm_advisor.classify_block_lines(plain_lines, context=lang_hint)
                    if split_indices:
                        llm_image_breaks = split_indices
            
            # Apply LLM breaks if they provide more splits than heuristics
            if llm_image_breaks:
                llm_split_set = set(llm_image_breaks)
                # Rebuild result using LLM splits
                llm_result = []
                current_paragraph = []
                for i, line in enumerate(paragraph_content):
                    if i in llm_split_set and current_paragraph:
                        llm_result.append(current_paragraph)
                        current_paragraph = [line]
                    else:
                        current_paragraph.append(line)
                if current_paragraph:
                    llm_result.append(current_paragraph)
                # Use LLM result if it found MORE splits (more granular = better)
                if len(llm_result) > len(result):
                    result = llm_result
                    print(f"  [LLM-SPLIT] Paragraph split at lines {sorted(llm_split_set)} by LLM")
        
        return result
    
    def __init__(self, pdf_path: str, remove_headers_footers: bool = True, use_yolo: bool = True, 
                 use_semantic_tagging: bool = False, extract_page_numbers: bool = True,
                 progress_callback=None, cancellation_callback=None, session_id: str = None, language: str = 'en_US',
                 use_llm_hints: bool = False, api_key: str = None):
        """
        Initialize the fast PDF processor.
        
        Args:
            pdf_path: Path to the PDF file
            remove_headers_footers: Whether to remove headers and footers
            use_yolo: Whether to use YOLO-based layout detection for header/footer removal
            use_semantic_tagging: Whether to use YOLO for semantic structure detection
                                  (titles, headers, lists, tables, etc.)
                                  DEFAULT: False (opt-in feature to preserve backward compatibility)
            extract_page_numbers: Whether to extract actual page numbers from pages
                                 DEFAULT: True (extracts from headers/footers before removal)
            progress_callback: Optional callback function(current, total, message) for progress updates
            cancellation_callback: Optional callback function() that returns True if processing should be cancelled
            session_id: Optional session ID for image path generation
            language: Language code for dehyphenation (e.g., 'en_US', 'fr_FR', 'de_DE')
                     DEFAULT: 'en_US' (English)
            use_llm_hints: Whether to use LLM-based structure hints for better blockquote/list detection
                          DEFAULT: False (opt-in feature)
            api_key: OpenAI API key for LLM hints (falls back to OPENAI_API_KEY env var)
        """
        self.pdf_path = pdf_path
        self.doc = fitz.open(pdf_path)
        self.remove_headers_footers = remove_headers_footers
        self.use_yolo = use_yolo
        self.use_semantic_tagging = use_semantic_tagging
        self.extract_page_numbers = extract_page_numbers
        self.progress_callback = progress_callback
        self.cancellation_callback = cancellation_callback
        self.session_id = session_id
        
        # Set language for dehyphenation (normalize the code)
        self.language = DictionaryManager.normalize_language_code(language)
        print(f"[INFO] Language set to: {self.language}")
        
        # Report initialization progress
        if progress_callback:
            progress_callback(0, 100, 'Initializing PDF processor...')
        
        # Performance optimization: Cache for YOLO detections and font analysis
        self._yolo_detection_cache = {}
        self._font_cache = {}
        self._page_structure_cache = {}
        
        # Thread-safety: Lock for shared mutable state during parallel processing
        self._images_data_lock = threading.Lock()
        self._page_cache_lock = threading.Lock()
        
        # Thread-local storage for per-page state during parallel processing
        self._thread_local = threading.local()
        
        # Page text cache: avoid redundant page.get_text("dict") calls
        # (this is the most expensive PyMuPDF operation)
        self._page_text_cache = {}
        self._page_text_cache_lock = threading.Lock()
        
        self.section_detector = SimpleSectionDetector(self.doc)
        
        # Analyze font families for CSS mapping and optional embedding
        self._analyze_font_families()
        
        self.header_footer_detector = FastHeaderFooterDetector(
            self.doc, 
            use_yolo=use_yolo
        ) if remove_headers_footers else None
        self.header_footer_strategy = (
            self.header_footer_detector.detection_mode
            if self.header_footer_detector else "disabled"
        )
        if self.header_footer_detector:
            print(f"[INFO] Header/footer detection strategy: {self.header_footer_strategy}")
        
        # Initialize semantic processor if requested
        self.semantic_processor = None
        if use_semantic_tagging:
            try:
                self.semantic_processor = YOLOSemanticProcessor(
                    confidence_threshold=0.5,
                    language=self.language
                )
                if self.semantic_processor.model_loaded:
                    print("[OK] YOLO Semantic Tagging enabled for proper document structure")
                else:
                    print("[WARN] YOLO Semantic Tagging not available, using basic formatting")
                    self.semantic_processor = None
            except Exception as e:
                print(f"[WARN] Could not initialize semantic processor: {e}")
                self.semantic_processor = None
        
        # Initialize page number extractor if requested
        self.page_number_extractor = None
        if extract_page_numbers:
            if progress_callback:
                progress_callback(5, 100, 'Extracting page numbers...')
            
            self.page_number_extractor = PageNumberExtractor(self.doc)
            # Extract page numbers using parallel processing for speed (100% accuracy)
            yolo_detector = self.header_footer_detector.yolo_detector if self.header_footer_detector else None
            
            # Create a wrapper callback that scales progress from 5-15%
            def page_num_progress(current, total, message):
                if progress_callback:
                    percentage = 5 + int((current / total) * 10)  # 5% to 15%
                    progress_callback(percentage, 100, message)
            
            self.page_number_extractor.extract_all_page_numbers(
                yolo_detector, 
                use_parallel=True,
                progress_callback=page_num_progress
            )
        
        if progress_callback:
            progress_callback(15, 100, 'Analyzing document structure...')
        
        self.images_data = {}
        
        # Initialize reliable image extractor (renders images exactly as they appear in PDF)
        # This eliminates all color inversion issues by rendering the actual page region
        self.image_extractor = ReliableImageExtractor(self.doc, mode='render', dpi=150)
        
        # Analyze document to find common left margins
        self.left_margin_normal, self.left_margin_indent = self._analyze_left_margins()
        
        # Analyze document to find typical right margin
        self.right_margin_normal = self._analyze_right_margin()
        
        # Initialize paragraph merger for cross-page paragraph merging
        # Uses YOLO semantic processor if available for better accuracy
        # Pass language for proper dehyphenation
        self.paragraph_merger = ParagraphMerger(
            semantic_processor=self.semantic_processor,
            language=self.language,
            page_number_extractor=self.page_number_extractor
        )
        
        # Initialize indent handler for proper indent detection and formatting
        self.indent_handler = IndentHandler(tolerance=5.0)
        
        # Initialize LLM Structure Advisor for smart structural hints
        self.llm_advisor = None
        self.use_llm_hints = use_llm_hints
        self.__current_page_hints = None  # Hints for the page currently being processed
        self.__current_page_num = 0
        self.__current_page_links = []
        
        if use_llm_hints:
            try:
                from .LLMStructureAdvisor import LLMStructureAdvisor
                llm_model = os.getenv("PDF2EPUB_LLM_MODEL", "gpt-5-mini").strip() or "gpt-5-mini"
                llm_dpi = 180
                llm_workers = 10
                try:
                    llm_dpi = max(120, int(os.getenv("PDF2EPUB_LLM_DPI", "180")))
                except ValueError:
                    logger.warning("Ignoring invalid PDF2EPUB_LLM_DPI=%s", os.getenv("PDF2EPUB_LLM_DPI"))
                try:
                    llm_workers = max(1, int(os.getenv("PDF2EPUB_LLM_MAX_WORKERS", "10")))
                except ValueError:
                    logger.warning("Ignoring invalid PDF2EPUB_LLM_MAX_WORKERS=%s", os.getenv("PDF2EPUB_LLM_MAX_WORKERS"))
                self.llm_advisor = LLMStructureAdvisor(
                    api_key=api_key,
                    model=llm_model,
                    max_workers=llm_workers,
                    dpi=llm_dpi,
                    reasoning_effort="minimal",
                    temperature=1.0
                )
                if self.llm_advisor.is_available:
                    print(f"[OK] LLM Structure Advisor enabled (model={llm_model}, dpi={llm_dpi})")
                else:
                    print("[WARN] LLM Structure Advisor not available (missing API key)")
                    self.llm_advisor = None
            except Exception as e:
                print(f"[WARN] Could not initialize LLM Structure Advisor: {e}")
                self.llm_advisor = None

        if self.paragraph_merger:
            self.paragraph_merger.llm_advisor = self.llm_advisor
        
        if progress_callback:
            progress_callback(20, 100, 'Ready to process pages...')

    def _resolve_parallel_workers(self, total_pages: int, purpose: str = "general", requested: int = None) -> int:
        """Choose a bounded worker count tuned for mixed PyMuPDF and I/O work."""
        if total_pages <= 0:
            return 1

        if requested is not None:
            return max(1, min(requested, total_pages))

        env_value = os.getenv("PDF2EPUB_MAX_WORKERS")
        if env_value:
            try:
                return max(1, min(int(env_value), total_pages))
            except ValueError:
                logger.warning("Ignoring invalid PDF2EPUB_MAX_WORKERS=%s", env_value)

        cpu_count = os.cpu_count() or 4
        if purpose == "io":
            return min(total_pages, max(4, cpu_count * 2), 16)
        if total_pages <= 8:
            return min(total_pages, max(2, cpu_count))
        return min(total_pages, max(4, cpu_count + 2), 16)

    @staticmethod
    def _resolve_prefetch_window(total_pages: int, max_workers: int) -> int:
        """Keep enough work queued to stay busy without exploding memory."""
        return min(total_pages, max(max_workers * 6, 24), 160)
    
    # -------------------------------------------------------------------------
    # Thread-safe properties for per-page state
    # During parallel processing, each thread stores its own page state
    # in thread-local storage. These properties read from thread-local first,
    # falling back to the instance-level backing store for sequential mode.
    # -------------------------------------------------------------------------
    @property
    def _current_page_num(self):
        return getattr(self._thread_local, '_current_page_num', self.__current_page_num)
    
    @_current_page_num.setter
    def _current_page_num(self, value):
        self.__current_page_num = value
        self._thread_local._current_page_num = value
    
    @property
    def _current_page_hints(self):
        return getattr(self._thread_local, '_current_page_hints', self.__current_page_hints)
    
    @_current_page_hints.setter
    def _current_page_hints(self, value):
        self.__current_page_hints = value
        self._thread_local._current_page_hints = value
    
    @property
    def _current_page_links(self):
        return getattr(self._thread_local, '_current_page_links', self.__current_page_links)
    
    @_current_page_links.setter
    def _current_page_links(self, value):
        self.__current_page_links = value
        self._thread_local._current_page_links = value
    
    def _get_page_text_dict(self, page_num: int, page: 'fitz.Page' = None) -> dict:
        """
        Get page text dict with caching to avoid redundant PyMuPDF calls.
        
        page.get_text("dict") is the most expensive PyMuPDF operation.
        This caches the result so multiple methods can reuse it for the same page.
        
        Args:
            page_num: Page number (0-based)
            page: Optional pre-fetched page object
            
        Returns:
            Dict result from page.get_text("dict", sort=True)
        """
        with self._page_text_cache_lock:
            if page_num in self._page_text_cache:
                return self._page_text_cache[page_num]
        
        if page is None:
            page = self.doc[page_num]
        
        result = page.get_text("dict", sort=True)
        
        with self._page_text_cache_lock:
            self._page_text_cache[page_num] = result
        
        return result
    
    def _clear_page_text_cache(self, page_num: int = None):
        """Clear page text cache (specific page or all)."""
        with self._page_text_cache_lock:
            if page_num is not None:
                self._page_text_cache.pop(page_num, None)
            else:
                self._page_text_cache.clear()

    @staticmethod
    def _get_plain_line_text(line: dict) -> str:
        """Extract plain text from a line."""
        return ''.join(span.get("text", "") for span in line.get("spans", []))

    @staticmethod
    def _get_line_bbox(line: dict) -> Optional[Tuple[float, float, float, float]]:
        """Get a combined bbox for a line from its spans."""
        spans = line.get("spans", [])
        if not spans:
            return None
        x0_vals, y0_vals, x1_vals, y1_vals = [], [], [], []
        for span in spans:
            bbox = span.get("bbox")
            if bbox and len(bbox) == 4:
                x0_vals.append(bbox[0])
                y0_vals.append(bbox[1])
                x1_vals.append(bbox[2])
                y1_vals.append(bbox[3])
        if not x0_vals:
            return None
        return (min(x0_vals), min(y0_vals), max(x1_vals), max(y1_vals))

    @staticmethod
    def _text_looks_formula_like(text: str) -> bool:
        """Detect standalone formula/chemistry-like text conservatively."""
        text = (text or "").strip()
        if not text or len(text) > 180:
            return False

        operator_count = sum(text.count(ch) for ch in "=+-/*^()[]{}<>")
        fraction_like = bool(re.search(r'(?<!\w)\d+\s*/\s*\d+(?!\w)', text))
        chem_like = bool(re.search(r'\b(?:[A-Z][a-z]?\d*){2,}[+\-]?\b', text))
        math_like = bool(re.search(r'[A-Za-z]\s*=\s*', text)) or bool(re.search(r'[A-Za-z0-9\)\]]\s*/\s*[A-Za-z0-9\(\[]', text))
        scriptish = bool(re.search(r'[A-Za-z][0-9]+', text)) or bool(re.search(r'[0-9]+[A-Za-z]', text))
        greek_like = bool(re.search(r'[α-ωΑ-ΩμΔΣΠλβγθ]', text))

        return (
            operator_count >= 2 or
            fraction_like or
            chem_like or
            math_like or
            (scriptish and (operator_count >= 1 or greek_like))
        )

    def _refine_formula_like_line_with_llm(self, line: dict) -> Optional[str]:
        """
        Refine a text-backed formula/chemistry line using the LLM, but only if
        the output preserves the extracted source text exactly after normalization.
        """
        if not (self.llm_advisor and self.llm_advisor.is_available):
            return None

        source_text = self._get_plain_line_text(line).strip()
        if not self._text_looks_formula_like(source_text):
            return None

        bbox = self._get_line_bbox(line)
        if not bbox:
            return None

        refined_html = self.llm_advisor.extract_validated_formula_html(
            self.doc,
            self._current_page_num,
            bbox,
            source_text,
            inline=True
        )
        return refined_html or None

    def _should_use_llm_reading_order(self, elements: List[Dict], page: fitz.Page) -> bool:
        """
        Detect likely multi-column or irregular page layout before asking the LLM
        to arbitrate reading order.
        """
        if not self.llm_advisor or not self.llm_advisor.is_available:
            return False

        page_width = page.rect.width
        text_candidates = []
        for element in elements:
            if element.get('type') != 'text':
                continue
            block = element.get('data', {})
            preview = ' '.join(
                ''.join(span.get("text", "") for span in line.get("spans", []))
                for line in block.get("lines", [])[:2]
            ).strip()
            if len(preview) < 20:
                continue
            bbox = element.get('bbox')
            if not bbox:
                continue
            text_candidates.append((bbox, preview))

        if len(text_candidates) < 4:
            return False

        left = [item for item in text_candidates if item[0][0] < page_width * 0.45]
        right = [item for item in text_candidates if item[0][0] > page_width * 0.55]
        x_positions = sorted(item[0][0] for item in text_candidates)
        cluster_count = 0
        if x_positions:
            cluster_count = 1
            anchor = x_positions[0]
            for pos in x_positions[1:]:
                if pos - anchor > page_width * 0.08:
                    cluster_count += 1
                    anchor = pos

        overlapping_rows = 0
        for left_bbox, _ in left[:6]:
            for right_bbox, _ in right[:6]:
                if abs(left_bbox[1] - right_bbox[1]) < page.rect.height * 0.10:
                    overlapping_rows += 1
                    break

        if len(left) >= 2 and len(right) >= 2 and overlapping_rows >= 1:
            return True

        widths = [bbox[2] - bbox[0] for bbox, _ in text_candidates]
        narrow_blocks = sum(1 for width in widths if width < page_width * 0.42)
        x_spread = x_positions[-1] - x_positions[0] if len(x_positions) >= 2 else 0

        return (
            cluster_count >= 3 or
            (cluster_count >= 2 and x_spread > page_width * 0.22 and narrow_blocks >= 2)
        )

    @staticmethod
    def _is_text_block_inside_image(text_bbox: tuple, image_rects: List[fitz.Rect],
                                     overlap_threshold: float = 0.6) -> bool:
        """
        Check if a text block is substantially inside any image region.
        
        Used for text deduplication: when a vector graphic or raster image contains
        embedded text, the same text may also be extracted as a separate text block.
        This method detects such overlaps so we can skip the duplicate text.
        
        Args:
            text_bbox: Bounding box of the text block (x0, y0, x1, y1)
            image_rects: List of fitz.Rect bounding boxes of images on the page
            overlap_threshold: Fraction of the text block area that must be inside
                              an image to be considered a duplicate (default 0.6)
        
        Returns:
            True if the text block is substantially inside an image region
        """
        text_rect = fitz.Rect(text_bbox)
        text_area = text_rect.width * text_rect.height
        if text_area <= 0:
            return False
        
        for img_rect in image_rects:
            intersection = text_rect & img_rect
            if not intersection.is_empty:
                overlap_area = intersection.width * intersection.height
                if overlap_area / text_area > overlap_threshold:
                    return True
        return False

    def _apply_llm_reading_order(self, page_num: int, page: fitz.Page, elements: List[Dict]) -> List[Dict]:
        """Ask the LLM to reorder page elements when layout looks multi-column."""
        if not self._should_use_llm_reading_order(elements, page):
            return elements

        candidates = []
        for idx, element in enumerate(elements):
            preview = ""
            if element.get("type") == "text":
                block = element.get("data", {})
                preview = ' '.join(
                    ''.join(span.get("text", "") for span in line.get("spans", []))
                    for line in block.get("lines", [])[:2]
                ).strip()
            else:
                preview = "[image]"
            candidates.append({
                "index": idx,
                "type": element.get("type", "text"),
                "preview": preview,
                "bbox": element.get("bbox"),
            })

        order = self.llm_advisor.reorder_page_elements(self.doc, page_num, candidates)
        if not order or len(order) != len(elements):
            return elements

        try:
            reordered = [elements[i] for i in order]
            print(f"  [LLM-HINT] Reading order adjusted for page {page_num}")
            return reordered
        except Exception:
            return elements

    def _should_preserve_top_block_with_llm(self, page_num: int, bbox: Tuple[float, float, float, float],
                                            text: str, page: fitz.Page) -> bool:
        """Use the LLM to protect ambiguous top-of-page blocks from over-removal."""
        if not (self.llm_advisor and self.llm_advisor.is_available and self.header_footer_detector):
            return False
        if not text or not bbox:
            return False

        page_height = page.rect.height
        if bbox[3] > page_height * 0.20:
            return False

        normalized = self.header_footer_detector._normalize_text(text)
        if normalized in self.header_footer_detector.header_patterns:
            return False
        if self.header_footer_detector._is_page_number_only(text):
            return False

        role = self.llm_advisor.classify_top_region_role(
            self.doc,
            page_num,
            bbox,
            text,
            context="Classify only if this top region is ambiguous between title and running header."
        )
        if role in {"document_title", "body_text"}:
            print(f"  [LLM-HINT] Preserving top block on page {page_num} as {role}")
            return True
        return False

    def _get_llm_script_overrides_for_line(self, line: dict, line_baseline: float) -> Dict[int, str]:
        """Use the LLM to review only ambiguous script candidates on a line."""
        if not (self.llm_advisor and self.llm_advisor.is_available):
            return {}

        spans = line.get("spans", [])
        if len(spans) < 2:
            return {}

        common_size = 12.0
        if hasattr(self, 'section_detector') and self.section_detector:
            common_size = float(self.section_detector.common_font_size or 12.0)

        full_line_text = self._get_plain_line_text(line).strip()
        if not full_line_text or len(full_line_text) > 140:
            return {}

        candidates = []
        for idx, span in enumerate(spans):
            text = span.get("text", "").strip()
            if not text:
                continue

            font_size = float(span.get("size", 12.0))
            heuristic = self._detect_script_from_baseline(span, line_baseline)
            flags_script = bool(span.get("flags", 0) & 1)
            short_token = len(text) <= 3
            smallish = font_size < max(common_size * 0.9, 10.0)
            mathish = any(ch.isdigit() for ch in text) or any(ch in "+-=()[]{}" for ch in text)

            if heuristic != 'normal' or flags_script or (smallish and (short_token or mathish)):
                candidates.append({
                    "index": idx,
                    "text": text,
                    "font_size": font_size,
                    "heuristic": heuristic
                })

        if not candidates or len(candidates) > 8:
            return {}

        line_bbox = self._get_line_bbox(line)
        if not line_bbox:
            return {}

        return self.llm_advisor.classify_script_spans(
            self.doc,
            self._current_page_num,
            line_bbox,
            candidates,
            context=f"line={full_line_text[:120]}"
        )

    def _classify_block_indent_with_llm(self, block: dict) -> Optional[Dict]:
        """
        Use LLM to classify the indent pattern of a whole text block.
        Returns dict with indent_type, paragraph_indices, confidence or None.
        """
        if not (self.llm_advisor and self.llm_advisor.is_available):
            return None

        lines = block.get("lines", [])
        if len(lines) < 2:
            return None

        block_bbox = block.get("bbox")
        if not block_bbox:
            return None

        # Collect plain text and x-positions for each line
        plain_lines = []
        x_positions = []
        for line in lines:
            text = ''.join(s.get("text", "") for s in line.get("spans", [])).strip()
            x0 = line["spans"][0]["bbox"][0] if line.get("spans") else 0.0
            plain_lines.append(text)
            x_positions.append(x0)

        if len([t for t in plain_lines if t]) < 2:
            return None

        return self.llm_advisor.classify_block_indent(
            self.doc,
            self._current_page_num,
            block_bbox,
            plain_lines,
            x_positions,
            context=f"left_margin_normal={self.left_margin_normal:.1f}; language={getattr(self, 'language', '')}"
        )

    def _classify_group_semantics_with_llm(self, group_lines: List[dict], group_type: str) -> Optional[Dict]:
        """Classify ambiguous group semantics using the LLM."""
        if not (self.llm_advisor and self.llm_advisor.is_available) or len(group_lines) < 2:
            return None

        group_bbox = self._get_group_bbox(group_lines)
        if not group_bbox:
            return None

        plain_lines = [self._get_plain_line_text(line).strip() for line in group_lines]
        plain_lines = [line for line in plain_lines if line]
        if len(plain_lines) < 2:
            return None

        return self.llm_advisor.classify_block_semantics(
            self.doc,
            self._current_page_num,
            group_bbox,
            plain_lines,
            context=f"group_type={group_type}"
        )

    def _recover_group_structure_with_llm(self, group_lines: List[dict], group_type: str) -> Optional[Dict]:
        """Recover paragraph starts and dominant layout kind for an ambiguous group."""
        if not (self.llm_advisor and self.llm_advisor.is_available) or len(group_lines) < 2:
            return None

        group_bbox = self._get_group_bbox(group_lines)
        if not group_bbox:
            return None

        plain_lines = [self._get_plain_line_text(line).strip() for line in group_lines]
        plain_lines = [line for line in plain_lines if line]
        if len(plain_lines) < 2:
            return None

        return self.llm_advisor.recover_block_structure(
            self.doc,
            self._current_page_num,
            group_bbox,
            plain_lines,
            context=f"group_type={group_type}; language={getattr(self, 'language', '')}"
        )

    @staticmethod
    def _build_paragraph_groups_from_split_indices(paragraph_content: List[str],
                                                  split_indices: List[int]) -> List[List[str]]:
        """Split a sequence of lines into paragraph groups using 0-based split indices."""
        if not paragraph_content:
            return []
        if not split_indices:
            return [paragraph_content]

        normalized = sorted(set(
            int(i) for i in split_indices
            if 0 < int(i) < len(paragraph_content)
        ))
        if not normalized:
            return [paragraph_content]

        groups = []
        current = []
        split_set = set(normalized)
        for idx, line_text in enumerate(paragraph_content):
            if idx in split_set and current:
                groups.append(current)
                current = [line_text]
            else:
                current.append(line_text)
        if current:
            groups.append(current)
        return groups

    def _merge_forced_paragraph_splits(self, paragraph_content: List[str], group_lines: List[dict],
                                       forced_indices: List[int]) -> List[List[str]]:
        """Combine heuristic paragraph grouping with explicit split indices from the LLM."""
        heuristic_groups = self._split_paragraph_groups(paragraph_content, group_lines)
        normalized = sorted(set(
            int(i) for i in (forced_indices or [])
            if 0 < int(i) < len(paragraph_content)
        ))
        if not normalized:
            return heuristic_groups

        forced_groups = self._build_paragraph_groups_from_split_indices(paragraph_content, normalized)
        if len(forced_groups) <= len(heuristic_groups):
            return heuristic_groups
        return forced_groups
    
    def close(self):
        """Close the PDF document and clean up resources"""
        if self.llm_advisor:
            self.llm_advisor.clear_cache()
        # Clear all caches to free memory
        self._page_text_cache.clear()
        self._page_structure_cache.clear()
        self._yolo_detection_cache.clear()
        self._font_cache.clear()
        if self.doc:
            self.doc.close()
    
    # ── Font-family classification & analysis ────────────────────────────

    # Keywords used to classify a PDF font name into a generic CSS family.
    _SANS_KEYWORDS = (
        "arial", "helvetic", "futura", "gothic", "sans", "calibri", "verdana",
        "tahoma", "trebuchet", "segoe", "roboto", "opensans", "open sans",
        "lato", "nunito", "poppins", "inter", "avenir", "gill", "optima",
        "frutiger", "univers", "myriad", "lucida",
    )
    _MONO_KEYWORDS = (
        "mono", "courier", "consol", "code", "typewriter", "menlo", "fira code",
        "source code", "inconsolat", "jetbrains",
    )
    _SERIF_KEYWORDS = (
        "times", "garamond", "minion", "palatino", "baskervill", "georgia",
        "cambria", "bookman", "century", "caslon", "bodoni", "didot",
        "sabon", "bembo", "merriweather", "playfair", "lora", "noto serif",
        "literata", "source serif", "charter",
    )
    _DECORATIVE_KEYWORDS = (
        "comic", "papyrus", "impact", "brush", "script", "handwrit",
        "cursive", "fantasy", "display", "ornament",
    )

    @staticmethod
    def _classify_font_family(font_name: str) -> str:
        """
        Classify a PDF font name into a generic CSS font-family category.

        Returns one of: 'serif', 'sans-serif', 'monospace', 'cursive', 'fantasy'.
        Falls back to checking the serifed flag bit when keywords fail.
        """
        name = font_name.lower().replace("-", "").replace("_", "").replace(" ", "")

        if any(k.replace(" ", "") in name for k in FastPDFProcessor._MONO_KEYWORDS):
            return "monospace"
        if any(k.replace(" ", "") in name for k in FastPDFProcessor._SANS_KEYWORDS):
            return "sans-serif"
        if any(k.replace(" ", "") in name for k in FastPDFProcessor._DECORATIVE_KEYWORDS):
            return "cursive"
        if any(k.replace(" ", "") in name for k in FastPDFProcessor._SERIF_KEYWORDS):
            return "serif"
        # Unable to determine from name alone – caller can use flags as fallback
        return ""

    @staticmethod
    def _classify_font_weight(font_name: str) -> str:
        """Return a CSS font-weight value parsed from the font name."""
        name = font_name.lower()
        if any(w in name for w in ("ultrabold", "extrabold", "black", "heavy")):
            return "900"
        if "semibold" in name or "demibold" in name:
            return "600"
        if "medium" in name and "bold" not in name:
            return "500"
        if any(w in name for w in ("ultralight", "hairline")):
            return "100"
        if any(w in name for w in ("extralight", "thin")):
            return "200"
        if "light" in name:
            return "300"
        # bold/normal handled by existing flag detection
        return ""

    def _analyze_font_families(self):
        """
        Analyze fonts across the document and determine:
        - dominant (body) font family category
        - per-font-name → CSS family mapping
        - font xrefs for potential embedding
        """
        font_name_counts: Counter = Counter()
        font_flags_map: Dict[str, int] = {}  # font_name → flags (sample)

        # Sample first 20 pages
        for page in self.doc[:20]:
            blocks = page.get_text("dict", flags=11)["blocks"]
            for block in blocks:
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        fname = span.get("font", "")
                        text = span.get("text", "").strip()
                        if not fname or not text:
                            continue
                        font_name_counts[fname] += len(text)
                        if fname not in font_flags_map:
                            font_flags_map[fname] = span.get("flags", 0)

        # Build classification map: font_name → css family
        self._font_family_map: Dict[str, str] = {}
        for fname in font_name_counts:
            css_family = self._classify_font_family(fname)
            if not css_family:
                # Fallback: use serifed flag (bit 2)
                flags = font_flags_map.get(fname, 0)
                css_family = "serif" if (flags & 4) else "sans-serif"
            self._font_family_map[fname] = css_family

        # Determine dominant body font family (by character count)
        family_counts: Counter = Counter()
        for fname, count in font_name_counts.items():
            family_counts[self._font_family_map[fname]] += count

        self._body_font_family = family_counts.most_common(1)[0][0] if family_counts else "serif"
        print(f"[INFO] Body font family detected: {self._body_font_family}")
        if len(family_counts) > 1:
            print(f"[INFO] Font families found: {dict(family_counts.most_common())}")

        # Build font xref map for embedding: font_name → (xref, ext, subtype, data)
        self._font_xref_map: Dict[str, tuple] = {}
        try:
            for page_num in range(min(5, len(self.doc))):
                page = self.doc[page_num]
                font_list = page.get_fonts(full=False)
                for xref, ext, subtype, name, *_ in font_list:
                    if name and name not in self._font_xref_map and xref > 0:
                        self._font_xref_map[name] = (xref, ext, subtype)
        except Exception as e:
            print(f"[WARN] Font xref extraction failed: {e}")

    def _get_font_css_class(self, font_name: str) -> str:
        """
        Return a CSS class for the span's font family, but ONLY if it differs
        from the document's dominant body font. Returns '' if same as body.
        """
        if not hasattr(self, '_font_family_map'):
            return ""
        family = self._font_family_map.get(font_name, "")
        if not family or family == self._body_font_family:
            return ""
        # Map to short class names
        cls_map = {
            "serif": "font-serif",
            "sans-serif": "font-sans",
            "monospace": "font-mono",
            "cursive": "font-cursive",
            "fantasy": "font-fantasy",
        }
        return cls_map.get(family, "")

    def _get_font_weight_class(self, font_name: str) -> str:
        """Return a CSS class for non-standard font weight (light, semibold, etc.)."""
        weight = self._classify_font_weight(font_name)
        if weight:
            return f"fw-{weight}"
        return ""

    def extract_embeddable_fonts(self) -> List[Dict]:
        """
        Extract font binaries from the PDF that can be embedded in an EPUB.
        
        Returns a list of dicts: {name, data, ext, media_type, css_family, css_weight, css_style}
        """
        if not hasattr(self, '_font_xref_map'):
            return []

        embedded_fonts = []
        seen_names = set()

        for font_name, (xref, ext, subtype) in self._font_xref_map.items():
            if font_name in seen_names:
                continue
            try:
                # extract_font returns (basename, ext, subtype, content)
                basename, font_ext, font_subtype, font_data = self.doc.extract_font(xref)
                if not font_data or len(font_data) < 100:
                    continue  # Skip empty or stub fonts

                # Determine file extension and media type
                font_ext_lower = (font_ext or ext or "").lower().strip(".")
                if font_ext_lower in ("ttf", "truetype"):
                    file_ext = "ttf"
                    media_type = "font/ttf"
                elif font_ext_lower in ("otf", "opentype", "cff"):
                    file_ext = "otf"
                    media_type = "font/otf"
                elif font_ext_lower in ("woff",):
                    file_ext = "woff"
                    media_type = "font/woff"
                elif font_ext_lower in ("woff2",):
                    file_ext = "woff2"
                    media_type = "font/woff2"
                else:
                    # Type1, CIDFont, etc. – not embeddable in EPUB
                    continue

                # Classify this font
                css_family = self._font_family_map.get(font_name, "serif")
                name_lower = font_name.lower()
                flags_sample = 0
                for pg in self.doc[:5]:
                    for f in pg.get_fonts():
                        if f[3] == font_name:
                            # Try to get flags from spans
                            break

                is_bold = "bold" in name_lower or "heavy" in name_lower or "black" in name_lower
                is_italic = "italic" in name_lower or "oblique" in name_lower
                css_weight = "bold" if is_bold else self._classify_font_weight(font_name) or "normal"
                css_style = "italic" if is_italic else "normal"

                # Clean the font name for use as CSS font-family
                # Remove style suffixes to get the base family name
                clean_name = font_name
                for suffix in ("-Bold", "-Italic", "-BoldItalic", "-Light", "-Medium",
                               "-SemiBold", "-Regular", "-Oblique", "Bold", "Italic",
                               "Regular", "Light", "Medium", "SemiBold"):
                    clean_name = clean_name.replace(suffix, "")
                clean_name = clean_name.rstrip("-").rstrip(",").strip()
                if not clean_name:
                    clean_name = font_name

                embedded_fonts.append({
                    "name": font_name,
                    "clean_name": clean_name,
                    "data": font_data,
                    "ext": file_ext,
                    "media_type": media_type,
                    "css_family": css_family,
                    "css_weight": css_weight,
                    "css_style": css_style,
                })
                seen_names.add(font_name)
                print(f"[FONT] Extracted: {font_name} ({file_ext}, {css_family}, weight={css_weight}, style={css_style})")

            except Exception as e:
                print(f"[WARN] Could not extract font '{font_name}': {e}")
                continue

        return embedded_fonts

    def _analyze_left_margins(self) -> Tuple[float, float]:
        """
        Analyze the document to find common left margin positions.
        Returns (normal_margin, indent_margin) in points.
        
        Logic:
        - Normal margin: The MOST COMMON starting position (where most paragraphs start)
        - Indent margin: Any position significantly to the RIGHT of normal margin
        
        For small documents (1-5 pages), all lines are sampled (not just first
        lines of blocks) and positions are clustered with a 3pt tolerance so that
        the statistical approach still works with limited data.
        """
        left_positions = []
        
        # Sample first 20 pages or all pages if less
        sample_size = min(20, len(self.doc))
        is_small_doc = sample_size <= 5
        
        for page_num in range(sample_size):
            page = self.doc[page_num]
            blocks = page.get_text("dict", sort=True)["blocks"]
            
            for block in blocks:
                if block.get("type") != 0:  # Skip non-text blocks
                    continue
                
                lines_to_check = []
                if is_small_doc:
                    # For small documents, sample ALL lines to get enough data
                    lines_to_check = block.get("lines", [])
                else:
                    # For larger documents, first line per block is sufficient
                    if block.get("lines") and len(block["lines"]) > 0:
                        lines_to_check = [block["lines"][0]]
                
                for line in lines_to_check:
                    if line.get("spans") and len(line["spans"]) > 0:
                        first_span = line["spans"][0]
                        x0 = first_span["bbox"][0]
                        
                        # Only consider reasonable positions (not in margins)
                        if 10 < x0 < 200:  # Reasonable text area
                            left_positions.append(round(x0, 1))
        
        if not left_positions:
            # Fallback defaults
            print("WARNING: No left positions found, using defaults")
            return (72.0, 108.0)  # 1 inch normal, 1.5 inch indent
        
        # Cluster nearby positions (within 3pt) so that minor variations
        # (e.g. 71.8 vs 72.1) don't split the count.  This is especially
        # important for small documents where every data point matters.
        cluster_tolerance = 3.0
        sorted_positions = sorted(left_positions)
        clusters = []  # list of (representative_pos, count)
        current_cluster = [sorted_positions[0]]
        
        for pos in sorted_positions[1:]:
            if pos - current_cluster[0] <= cluster_tolerance:
                current_cluster.append(pos)
            else:
                # Use the median of the cluster as representative
                mid = current_cluster[len(current_cluster) // 2]
                clusters.append((mid, len(current_cluster)))
                current_cluster = [pos]
        # Flush last cluster
        mid = current_cluster[len(current_cluster) // 2]
        clusters.append((mid, len(current_cluster)))
        
        # Sort clusters by count descending
        clusters.sort(key=lambda c: c[1], reverse=True)
        
        # Debug: Print top 5 clusters
        print(f"DEBUG: Top left position clusters: {clusters[:5]}")
        
        # The MOST COMMON cluster is the normal margin
        normal_margin = clusters[0][0]
        normal_count = clusters[0][1]
        
        # Find indent margin: look for a cluster to the RIGHT of normal margin
        indent_margin = None
        indent_count = 0
        
        # For small docs, accept any cluster with at least 1 occurrence
        min_indent_occurrences = 1 if is_small_doc else max(2, int(len(left_positions) * 0.05))
        
        for pos, count in clusters:
            if pos > normal_margin + 20:  # At least 20pt to the right
                if count >= min_indent_occurrences:
                    indent_margin = pos
                    indent_count = count
                    break
        
        # If no indent position found, create one at normal + 36pt (0.5 inch)
        if indent_margin is None:
            indent_margin = normal_margin + 36.0
            print(f"DEBUG: No indent position found - Normal: {normal_margin}pt ({normal_count} times), "
                  f"Indent: {indent_margin}pt (calculated)")
        else:
            print(f"DEBUG: Margins detected - Normal: {normal_margin}pt ({normal_count} times), "
                  f"Indent: {indent_margin}pt ({indent_count} times)")
        
        return (normal_margin, indent_margin)
    
    def _analyze_right_margin(self) -> float:
        """
        Analyze the document to find the typical right margin position.
        Returns the most common rightmost x-position where body text ends.
        
        This is used for blockquote detection - blockquotes often end earlier
        (have right margin indentation) compared to normal body text.
        """
        right_positions = []
        
        # Sample first 20 pages or all pages if less
        sample_size = min(20, len(self.doc))
        
        for page_num in range(sample_size):
            page = self.doc[page_num]
            page_width = page.rect.width
            blocks = page.get_text("dict", sort=True)["blocks"]
            
            for block in blocks:
                if block.get("type") != 0:  # Skip non-text blocks
                    continue
                
                # Get all lines in the block
                for line in block.get("lines", []):
                    if not line.get("spans"):
                        continue
                    
                    # Get the rightmost position of the last span
                    last_span = line["spans"][-1]
                    right_x = last_span["bbox"][2]
                    
                    # Only consider positions that are well-justified (not short lines)
                    # A line that extends past 70% of page width is likely body text
                    if right_x > page_width * 0.70:
                        right_positions.append(round(right_x, 1))
        
        if not right_positions:
            # Fallback: assume 85% of page width
            if len(self.doc) > 0:
                return self.doc[0].rect.width * 0.85
            return 612 * 0.85  # US Letter default
        
        # Find the most common right position (mode)
        position_counts = Counter(right_positions)
        
        # Get the average of top 5 most common positions (they might vary slightly)
        top_positions = position_counts.most_common(5)
        if top_positions:
            weighted_sum = sum(pos * count for pos, count in top_positions)
            total_count = sum(count for _, count in top_positions)
            normal_right = weighted_sum / total_count
        else:
            normal_right = position_counts.most_common(1)[0][0]
        
        print(f"DEBUG: Right margin detected at {normal_right:.1f}pt")
        
        return normal_right
    
    def _detect_paragraph_style(self, block: dict, prev_block: dict = None) -> str:
        """
        Detect paragraph style based on left margin position and spacing.
        Returns: 'noindent', 'indent', or 'linespace'
        
        Logic:
        - noindent: Paragraph starts at the normal (most common) left margin
        - indent: Paragraph starts to the RIGHT of the normal margin
        - linespace: Paragraph has significant vertical gap from previous block
        """
        if not block.get("lines"):
            return 'noindent'
        
        first_line = block["lines"][0]
        if not first_line.get("spans"):
            return 'noindent'
        
        # Get first span position
        first_span = first_line["spans"][0]
        x0 = first_span["bbox"][0]
        
        # Adaptive tolerance: at least 40% of the distance to the indent margin,
        # clamped to [8pt, 25pt]. Prevents tiny jitter from triggering indent.
        margin_gap = abs(self.left_margin_indent - self.left_margin_normal)
        tolerance = max(8.0, min(25.0, margin_gap * 0.40))
        
        # Check spacing from previous block first (for linespace detection)
        if prev_block:
            prev_bbox = prev_block.get("bbox", [0, 0, 0, 0])
            curr_bbox = block.get("bbox", [0, 0, 0, 0])
            vertical_gap = curr_bbox[1] - prev_bbox[3]
            
            # Dynamic threshold: 1.5x the document's common font size
            # (hardcoded 18pt was wrong for non-12pt documents)
            common_size = 12
            if hasattr(self, 'section_detector') and self.section_detector:
                common_size = self.section_detector.common_font_size or 12
            linespace_threshold = common_size * 1.5
            
            if vertical_gap > linespace_threshold:
                # Debug first few
                if hasattr(self, '_debug_count') and self._debug_count < 3:
                    print(f"  -> linespace (gap: {vertical_gap:.1f}pt, threshold: {linespace_threshold:.1f}pt)")
                    self._debug_count += 1
                return 'linespace'
        
        # Determine indent based on position relative to normal margin
        result = 'noindent'
        
        # If paragraph starts at normal margin (within tolerance) → noindent
        if abs(x0 - self.left_margin_normal) < tolerance:
            result = 'noindent'
        # If paragraph starts to the RIGHT of normal margin → indent
        elif x0 > self.left_margin_normal + tolerance:
            result = 'indent'
        # If paragraph starts to the LEFT of normal margin → noindent (edge case)
        else:
            result = 'noindent'
        
        # LLM override for paragraph style classification
        if self.llm_advisor and self.llm_advisor.is_available:
            text_preview = ''.join(
                span["text"] for line in block.get("lines", []) for span in line.get("spans", [])
            )[:200]
            prev_text = ''
            if prev_block and prev_block.get("lines"):
                prev_text = ''.join(
                    span["text"] for line in prev_block.get("lines", []) for span in line.get("spans", [])
                )[-150:]
            llm_style = self.llm_advisor.classify_paragraph_style(
                self.doc, self._current_page_num, block.get("bbox", (0,0,0,0)),
                text_preview, prev_text=prev_text
            )
            if llm_style and llm_style.get("confidence", 0) >= 0.45:
                llm_result = llm_style["style"]
                if llm_result != result:
                    if hasattr(self, '_debug_count') and self._debug_count < 10:
                        print(f"  [LLM-STYLE] Override: {result} -> {llm_result} "
                              f"(conf={llm_style['confidence']:.2f})")
                result = llm_result
        
        # Debug first few paragraphs
        if not hasattr(self, '_debug_count'):
            self._debug_count = 0
        
        if self._debug_count < 10:
            text_preview = ''.join(span["text"] for line in block.get("lines", []) for span in line.get("spans", []))[:40]
            offset = x0 - self.left_margin_normal
            print(f"  Para at x={x0:.1f}pt (offset: {offset:+.1f}pt): '{text_preview}...' -> {result}")
            if self._debug_count == 0:
                print(f"    (normal={self.left_margin_normal:.1f}pt, indent={self.left_margin_indent:.1f}pt, tolerance={tolerance}pt)")
            self._debug_count += 1
        
        return result
    
    def _is_small_caps(self, span: dict) -> bool:
        """
        Detect if text is in small caps.
        Small caps: uppercase text rendered at a smaller size than the body font,
        OR a font explicitly named with "smallcap" / "sc" in its name.
        """
        text = span.get("text", "")
        size = span.get("size", 12)
        font_name = span.get("font", "").lower()
        flags = span.get("flags", 0)
        
        # Explicit small-caps font name
        if "smallcap" in font_name or "small-cap" in font_name or font_name.endswith("sc"):
            return True
        
        # Must be all uppercase to be small caps
        if not text.strip() or not text.strip().isupper():
            return False
        
        # Must be shorter than the common body font size
        common_size = 12
        if hasattr(self, 'section_detector') and self.section_detector:
            common_size = self.section_detector.common_font_size or 12
        
        # Small caps are typically 65–85% of the body font size
        size_ratio = size / common_size if common_size > 0 else 1.0
        if 0.60 <= size_ratio <= 0.88 and len(text.strip()) > 1:
            return True
        
        return False
    
    def _extract_text_with_formatting(self, page_num: int, images: List[Dict] = None) -> str:
        """
        Extract text from page with formatting preserved.
        Returns HTML with proper tags for bold, italic, small caps, superscript, subscript, etc.
        Uses baseline analysis for accurate super/subscript detection.
        
        If semantic tagging is enabled, uses YOLO to detect document structure
        (titles, headers, lists, tables) for proper semantic HTML.
        
        Args:
            page_num: Page number
            images: Optional list of extracted images to interleave with text
        """
        page = self.doc[page_num]
        page_height = page.rect.height
        
        # Store current page state (thread-safe via properties backed by thread-local storage)
        self._current_page_num = page_num
        
        # Load LLM structure hints for this page (if available)
        # These hints are used by _is_blockquote_style and _process_mixed_indent_block
        if self.llm_advisor and self.llm_advisor.is_available:
            self._current_page_hints = self.llm_advisor.analyze_page(self.doc, page_num)
        else:
            self._current_page_hints = None
        
        # Extract link annotations from this page for use in _get_formatted_line_text
        self._current_page_links = self._extract_page_links(page)
        
        # Add page anchor with actual page number - ID uses the unique index-based page number
        if self.page_number_extractor:
            page_number = self.page_number_extractor.get_page_number(page_num)
            # Use unique index-based page number in ID for proper splitting and linking
            page_id = f"page-{page_num + 1}"
            html_parts = [f'<a id="{page_id}" epub:type="pagebreak" role="doc-pagebreak" aria-label="Page {page_number}"></a>']
        else:
            # Fallback to index-based page number if extractor not available
            page_id = f"page-{page_num + 1}"
            html_parts = [f'<a id="{page_id}" epub:type="pagebreak" role="doc-pagebreak" aria-label="Page {page_num + 1}"></a>']
        
        # Use YOLO semantic processor if available
        if self.semantic_processor and self.semantic_processor.model_loaded:
            return self._extract_with_semantic_tagging(page, page_num, html_parts)
        
        # Combine text blocks and images for interleaved processing
        elements = []
        
        # 1. Collect image bounding boxes for text deduplication
        # Text blocks that significantly overlap with image/vector regions are excluded
        # to prevent the same content from appearing both as an image and as separate text.
        image_rects = []
        if images:
            for img in images:
                if img.get('bbox'):
                    image_rects.append(fitz.Rect(img['bbox']))
        
        # 2. Text blocks - use cached page text dict to avoid redundant PyMuPDF calls
        page_dict = self._get_page_text_dict(page_num, page)
        text_blocks = page_dict["blocks"]
        for block in text_blocks:
            if block.get("type") == 0:  # Text blocks
                # Check if this text block is substantially inside an image region
                if image_rects and self._is_text_block_inside_image(block['bbox'], image_rects):
                    continue  # Skip - text is part of the image content
                elements.append({'type': 'text', 'bbox': block['bbox'], 'data': block})
        
        # 3. Images (if provided)
        if images:
            for img in images:
                if img.get('bbox'):
                    elements.append({'type': 'image', 'bbox': img['bbox'], 'data': img})
        
        # Sort elements by vertical position (y0) to ensure reading order
        elements.sort(key=lambda x: x['bbox'][1])
        elements = self._apply_llm_reading_order(page_num, page, elements)
        
        prev_block = None
        
        # Debug counter for scripts
        if not hasattr(self, '_script_debug_count'):
            self._script_debug_count = 0
            
        for element in elements:
            bbox = element['bbox']
            
            # Handle Image Elements
            if element['type'] == 'image':
                img = element['data']
                xref = img.get('xref')
                width = img.get('display_width') or img.get('width', 0)
                height = img.get('display_height') or img.get('height', 0)
                img_id = img.get('id')
                
                # Check if we have image data
                if not img_id or img_id not in self.images_data:
                    print(f"  ⚠️  WARNING: Image {img_id} not found in images_data, skipping")
                    continue
                    
                img_data = self.images_data[img_id]
                
                # Construct Image Source
                is_vector = img.get('is_vector', False)
                img_ext = img_data.get('ext', 'png')
                
                if self.session_id:
                     # Reference the saved image file
                     # Update path to be relative for EPUB generation later
                     img_src = f"/extracted_assets/{self.session_id}/images/{img_id}"
                     print(f"  ✓ Embedding {'vector' if is_vector else 'raster'} image: {img_id} (file path mode)")
                else:
                     # Fallback to base64 if no session_id
                     if img_ext == 'svg':
                         img_src = f"data:image/svg+xml;base64,{img_data['base64']}"
                     else:
                         img_src = f"data:image/{img_ext};base64,{img_data['base64']}"
                     print(f"  ✓ Embedding {'vector' if is_vector else 'raster'} image: {img_id} (base64 mode)")
                
                # Create HTML for Image
                # Note: Removed data-xref to force app.py to use path-based embedding (local_images)
                # instead of xref-based deduplication. This ensures unique rendered images are used.
                figure_html = f'<figure class="img_container" data-page="{page_num}">'
                figure_html += f'<div class="image">'
                
                if is_vector and img_ext == 'svg' and not self.session_id:
                    # For SVG, embed inline for best quality when no session path
                    svg_data = img.get('svg_data', '')
                    if svg_data:
                        # Add width/height constraints to the SVG
                        figure_html += f'<div class="vector-image" style="max-width:{width}px;">'
                        figure_html += svg_data
                        figure_html += '</div>'
                    else:
                        img_attrs = f'src="{img_src}" alt="Image from page {page_num + 1}" data-image-id="{img_id}"'
                        if width:
                            img_attrs += f' width="{width}"'
                        if height:
                            img_attrs += f' height="{height}"'
                        figure_html += f'<img {img_attrs}>'
                else:
                    img_attrs = f'src="{img_src}" alt="Image from page {page_num + 1}" data-image-id="{img_id}"'
                    if width:
                        img_attrs += f' width="{width}"'
                    if height:
                        img_attrs += f' height="{height}"'
                    figure_html += f'<img {img_attrs}>'
                    
                figure_html += '</div></figure>'
                
                html_parts.append(figure_html)
                
                # Update prev_block for gap calculation of next text block
                # Treat image as a block with bbox
                prev_block = {'bbox': bbox} 
                continue
            
            # Handle Text Elements
            block = element['data']
            
            # Extract text
            text_parts = []
            for line in block.get("lines", []):
                line_text = ''.join(span["text"] for span in line["spans"])
                text_parts.append(line_text)
            
            full_text = self._dehyphenate_text(text_parts)
            preserve_top_block = self._should_preserve_top_block_with_llm(
                page_num, bbox, full_text, page
            )
            
            # Skip if should be removed as header/footer (pass page and page_num for YOLO detection)
            if self.header_footer_detector and not preserve_top_block and self.header_footer_detector.should_remove(
                full_text, bbox, page_height, page=page, page_num=page_num
            ):
                # LLM second opinion: verify the removal decision
                if self.llm_advisor and self.llm_advisor.is_available and len(full_text.strip()) > 5:
                    y_pct = bbox[1] / page_height
                    position = "top" if y_pct < 0.15 else ("bottom" if y_pct > 0.85 else "middle")
                    llm_hf = self.llm_advisor.classify_header_footer(
                        self.doc, page_num, bbox, full_text, position=position
                    )
                    if llm_hf and llm_hf.get("confidence", 0) >= 0.7:
                        role = llm_hf["role"]
                        if role in ("body", "title"):
                            # LLM says it's body/title — DON'T remove
                            print(f"  [LLM-HF] Page {page_num+1}: PRESERVING '{full_text[:50]}' "
                                  f"(heuristic said remove, LLM says {role})")
                        else:
                            continue  # LLM confirms removal
                    else:
                        continue  # LLM unavailable or low confidence, trust heuristic
                else:
                    continue
            
            # === PROACTIVE LLM header/footer scan ===
            # Heuristics / YOLO said "keep", but the block sits in a header/footer zone.
            # Ask the LLM to catch headers/footers that heuristics missed.
            if (not preserve_top_block and
                    self.llm_advisor and self.llm_advisor.is_available and
                    full_text.strip() and len(full_text.strip()) <= 150):
                y_top_pct = bbox[1] / page_height
                y_bottom_pct = bbox[3] / page_height
                # Wider zones: top 15% or bottom 15% of the page
                in_header_zone = y_bottom_pct < 0.15
                in_footer_zone = y_top_pct > 0.85
                # Strict page-number zone for very short text (≤ 10 chars)
                is_short = len(full_text.strip()) <= 10
                in_pn_zone = is_short and (y_bottom_pct < 0.10 or y_top_pct > 0.90)
                if in_header_zone or in_footer_zone or in_pn_zone:
                    position = "top" if (in_header_zone or (in_pn_zone and y_bottom_pct < 0.5)) else "bottom"
                    llm_hf_proactive = self.llm_advisor.classify_header_footer(
                        self.doc, page_num, bbox, full_text, position=position,
                        context="Heuristic/YOLO did NOT flag this block for removal. Verify if it is a running header, running footer, or page number that should be removed."
                    )
                    if llm_hf_proactive and llm_hf_proactive.get("confidence", 0) >= 0.78:
                        role = llm_hf_proactive["role"]
                        if role in ("header", "footer", "page_number"):
                            print(f"  [LLM-HF-PROACTIVE] Page {page_num+1}: REMOVING '{full_text[:50]}' "
                                  f"(heuristic missed, LLM says {role} conf={llm_hf_proactive['confidence']:.2f})")
                            continue  # Remove it
            
            if not full_text:
                continue
            
            # Check if this block is a heading
            heading_level = self._detect_block_heading_level(block)
            
            # LLM heading override: if LLM identified a heading level for this block, use it
            if self.llm_advisor and self._current_page_hints:
                llm_heading_level = self.llm_advisor.get_heading_level(
                    page_num, bbox, page_height
                )
                if llm_heading_level is not None:
                    # LLM is authoritative for heading detection
                    heading_level = llm_heading_level
                    print(f"  [LLM-HINT] Heading h{heading_level} confirmed by LLM for page {page_num}")
                elif heading_level > 0:
                    # Heuristic says heading but LLM has no opinion — keep heuristic
                    pass
            
            # Calculate gap from previous block
            gap_class = "pt-0"
            if prev_block and prev_block.get('bbox'):
                raw_gap = block["bbox"][1] - prev_block["bbox"][3]
                
                # Normalize: subtract the equivalent CSS spacing that line-height adds.
                # With line-height: 1.6 each element gets (1.6-1)/2 = 0.3 × font_size
                # extra padding on each side.  Between two adjacent elements that is
                # 0.6 × font_size of "free" visual gap, plus the natural line leading.
                # Multiplying by ~1.6 accounts for all of this so the resulting pt-X
                # value represents ONLY the *extra* spacing beyond what CSS already
                # provides via line-height.
                common_size = 12  # default
                if hasattr(self, 'section_detector') and self.section_detector:
                    common_size = self.section_detector.common_font_size or 12
                
                effective_gap = max(0, raw_gap - common_size * 1.6)
                gap_val = min(150, max(0, round(effective_gap)))
                gap_class = f"pt-{gap_val}"

            # Compute formatting CSS classes (alignment, font-size, letter-spacing)
            fmt_classes = self._get_formatting_css_classes(block, page.rect.width)
            
            if heading_level > 0:
                # This is a heading - use proper h tag
                heading_html = self._format_heading_block(block, heading_level, page_num, gap_class, fmt_classes)
                html_parts.append(heading_html)
            else:
                # Check LLM hints for special block types before regular paragraph processing
                special_handled = False
                if self.llm_advisor and self._current_page_hints:
                    actual_page = self.get_page_number(page_num)
                    
                    # Caption detection
                    if self.llm_advisor.is_caption(page_num, bbox, page_height):
                        caption_content = self._get_formatted_block_text(block)
                        html_parts.append(f'<figcaption class="{gap_class} {fmt_classes}" data-page="{actual_page}">{caption_content}</figcaption>')
                        print(f"  [LLM-HINT] Caption detected on page {page_num}")
                        special_handled = True
                    
                    # Footnote detection
                    elif self.llm_advisor.is_footnote(page_num, bbox, page_height):
                        footnote_content = self._get_formatted_block_text(block)
                        html_parts.append(f'<aside class="footnote {gap_class} {fmt_classes}" epub:type="footnote" data-page="{actual_page}">{footnote_content}</aside>')
                        print(f"  [LLM-HINT] Footnote detected on page {page_num}")
                        special_handled = True
                    
                    # Table detection — extract via LLM or wrap raw text in a <table> placeholder
                    elif self.llm_advisor.is_table(page_num, bbox, page_height):
                        table_html = self.llm_advisor.extract_html_for_block(self.doc, page_num, bbox, "table")
                        if table_html:
                            html_parts.append(f'<div class="table-block {gap_class} {fmt_classes}" data-page="{actual_page}">{table_html}</div>')
                        else:
                            table_content = self._get_formatted_block_text(block)
                            html_parts.append(f'<div class="table-block {gap_class} {fmt_classes}" data-page="{actual_page}">{table_content}</div>')
                        print(f"  [LLM-HINT] Table detected and processed on page {page_num}")
                        special_handled = True

                    # Formula detection — extract via LLM
                    elif self.llm_advisor.is_formula(page_num, bbox, page_height):
                        formula_html = self.llm_advisor.extract_validated_formula_html(
                            self.doc,
                            page_num,
                            bbox,
                            full_text,
                            inline=False
                        )
                        if formula_html:
                            html_parts.append(f'<div class="formula-block {gap_class} {fmt_classes}" data-page="{actual_page}">{formula_html}</div>')
                        else:
                            formula_content = self._get_formatted_block_text(block)
                            html_parts.append(f'<div class="formula-block {gap_class} {fmt_classes}" data-page="{actual_page}">{formula_content}</div>')
                        print(f"  [LLM-HINT] Formula detected and processed on page {page_num}")
                        special_handled = True
                    
                    # Sidebar detection
                    elif self.llm_advisor.is_sidebar(page_num, bbox, page_height):
                        sidebar_content = self._get_formatted_block_text(block)
                        html_parts.append(f'<aside class="sidebar {gap_class} {fmt_classes}" data-page="{actual_page}">{sidebar_content}</aside>')
                        print(f"  [LLM-HINT] Sidebar detected on page {page_num}")
                        special_handled = True
                    
                    # Code block detection
                    elif self.llm_advisor.is_code_block(page_num, bbox, page_height):
                        # Preserve raw text for code blocks (no formatting merging)
                        raw_lines = []
                        for line in block.get("lines", []):
                            raw_lines.append(''.join(s["text"] for s in line.get("spans", [])))
                        code_content = '\n'.join(raw_lines)
                        import html as _html
                        html_parts.append(f'<pre class="{gap_class}" data-page="{actual_page}"><code>{_html.escape(code_content)}</code></pre>')
                        print(f"  [LLM-HINT] Code block detected on page {page_num}")
                        special_handled = True
                
                if not special_handled:
                    # Caption detection via regex (zero-cost, no LLM needed)
                    # Runs even when LLM is not available
                    if not special_handled:
                        caption_pattern = re.match(
                            r'^(Figure|Fig\.|Table|Tbl\.|Plate|Chart|Diagram|Exhibit|Appendix|Annex|Illustration)\s*[\d\.]+',
                            full_text, re.IGNORECASE
                        )
                        if caption_pattern:
                            actual_page = self.get_page_number(page_num)
                            caption_content = self._get_formatted_block_text(block)
                            html_parts.append(f'<figcaption class="{gap_class}" data-page="{actual_page}">{caption_content}</figcaption>')
                            print(f"  [CAPTION] Regex-detected caption on page {page_num}: {full_text[:60]}")
                            special_handled = True
                    
                    # Regular paragraph processing
                    if not special_handled:
                        # Detect paragraph style
                        para_class = self._detect_paragraph_style(block, prev_block)
                        
                        # Check if this block has varying line indentation (poetry, hanging indent, etc.)
                        has_line_indents = self._block_has_line_indents(block)
                        
                        if has_line_indents:
                            # Handle line-by-line with preserved indentation
                            block_html = self._format_block_with_line_indents(block, para_class, gap_class, fmt_classes)
                            html_parts.append(block_html)
                        else:
                            # Process potentially mixed paragraphs (e.g. normal text merged with indented blockquotes)
                            # This splits the block into separate paragraphs if indentation structure changes
                            self._process_mixed_indent_block(block, html_parts, gap_class, fmt_classes)
            
            prev_block = block
        
        # Post-process to merge hyphenated words that span across blocks
        html_parts = self._merge_hyphenated_paragraphs(html_parts)
        
        # Post-process to merge adjacent <a> tags with same href across lines/blocks
        # This handles links whose annotation spans multiple lines on the same page
        html_parts = [self._merge_adjacent_link_tags(part) for part in html_parts]
        
        # === DETERMINISTIC INDENT SANITIZATION ===
        # Strip pl-N from all <p> tags NOT inside <blockquote>.
        # pl-N (padding-left) shifts the ENTIRE paragraph right, which is almost
        # never correct for normal book paragraphs. Convert to ti-N (text-indent)
        # for first-line indent, or remove entirely.
        html_parts = [self._sanitize_paragraph_indent(p) for p in html_parts]

        # === LLM PAGE-LEVEL REFINEMENT ===
        # Final quality pass: send the complete page HTML + page image to the LLM
        # to fix any remaining CSS class issues across the entire page.
        combined_html = '\n'.join(html_parts)
        if self.llm_advisor and self.llm_advisor.is_available:
            refined_html = self.llm_advisor.refine_page_html(
                self.doc, page_num, combined_html,
                context=f"language={getattr(self, 'language', '')}; "
                        f"left_margin_normal={self.left_margin_normal:.1f}pt; "
                        f"right_margin_normal={getattr(self, 'right_margin_normal', 0):.1f}pt"
            )
            if refined_html:
                print(f"  [LLM-REFINE-PAGE] Page {page_num}: CSS classes refined by LLM")
                combined_html = refined_html

        # === FINAL DETERMINISTIC SAFETY NET ===
        # Run indent sanitization one more time AFTER LLM refinement in case
        # the LLM introduced or preserved any pl-N on regular paragraphs.
        combined_html = self._sanitize_all_paragraph_indents(combined_html)
        
        return combined_html
    
    def _detect_block_heading_level(self, block: dict) -> int:
        """
        Detect if a block is a heading and return its level (1-6).
        Returns 0 if the block is not a heading.
        
        Uses ALIGNED detection logic with SimpleSectionDetector._is_heading_by_style
        to ensure consistent heading levels between section splitting and HTML output.
        """
        if "lines" not in block:
            return 0
        
        lines = block.get("lines", [])
        
        # Headings typically have 1-2 lines max
        if len(lines) > 2:
            return 0
        
        # Get text from first line
        if not lines or not lines[0].get("spans"):
            return 0
        
        first_line = lines[0]
        spans = first_line["spans"]
        text = ''.join(s["text"] for s in spans).strip()
        
        # Skip empty or very long text (likely not a heading)
        if not text:
            return 0
        
        word_count = len(text.split())
        if word_count > 15:  # Too many words for a heading
            return 0
        
        # Calculate average font size
        avg_size = sum(s["size"] for s in spans) / len(spans)
        
        # Get common font size from section detector if available
        if hasattr(self, 'section_detector') and self.section_detector:
            common_size = self.section_detector.common_font_size
        else:
            common_size = 12  # Fallback default
        
        # Calculate size ratio
        size_ratio = avg_size / common_size
        
        # Check for bold text
        is_bold = False
        for span in spans:
            flags = span.get("flags", 0)
            font_name = span.get("font", "").lower()
            if flags & 16 or "bold" in font_name or "heavy" in font_name:
                is_bold = True
                break
        
        # ALIGNED thresholds with _is_heading_by_style:
        # >= 2.0x  → Level 1 (book title, part)
        # >= 1.7x  → Level 1 (chapter title)  
        # >= 1.5x  → Level 2
        # >= 1.3x  → Level 2 (bold) or Level 3 (not bold)
        # >= 1.15x → Level 3 (subheading)
        # Bold + > 1.05x → Level 3
        # Just bold → Level 4
        
        if size_ratio >= 2.0:
            return 1
        elif size_ratio >= 1.7:
            return 1
        elif size_ratio >= 1.5:
            return 2
        elif size_ratio >= 1.3:
            return 2 if is_bold else 3
        elif size_ratio >= 1.15:
            return 3
        
        # Bold text with slightly larger size
        if is_bold and size_ratio > 1.05 and word_count <= 10:
            return 3
        
        # Just bold (same size) - Level 4 subheading
        if is_bold and word_count <= 10:
            return 4
        
        # Check for all-caps text (common heading style)
        if text.isupper() and len(text) > 3 and word_count <= 12:
            return 3  # Medium heading level
        
        # Content-based detection for multilingual headings
        # Import here to avoid circular dependency at module load
        from .LanguageSupport import is_likely_heading_by_content, detect_section_type
        
        if is_likely_heading_by_content(text):
            section_type = detect_section_type(text)
            if section_type == 'bodymatter':
                return 1  # Chapter, Part, etc.
            elif section_type in ('frontmatter', 'backmatter'):
                return 2  # Preface, Appendix, etc.
            else:
                return 3  # Generic heading
        
        # LLM classification: for short single-line blocks that heuristics can't classify,
        # use direct LLM heading classification with the block image
        if (word_count <= 12 and len(lines) <= 2 and
                hasattr(self, 'llm_advisor') and self.llm_advisor and
                self.llm_advisor.is_available and hasattr(self, '_current_page_num')):
            block_bbox = block.get("bbox")
            if block_bbox:
                # First check page-level hints (cached, cheaper)
                page_height = self.doc[self._current_page_num].rect.height
                if self._current_page_hints:
                    llm_level = self.llm_advisor.get_heading_level(
                        self._current_page_num, block_bbox, page_height
                    )
                    if llm_level is not None:
                        return llm_level
                
                # Direct block-level LLM classification (more precise)
                llm_heading = self.llm_advisor.classify_heading_block(
                    self.doc, self._current_page_num, block_bbox, text,
                    font_size=avg_size, is_bold=is_bold,
                    context=f"size_ratio={size_ratio:.2f}, common_size={common_size:.1f}"
                )
                if llm_heading and llm_heading.get("confidence", 0) >= 0.55:
                    if llm_heading["is_heading"]:
                        level = llm_heading.get("level", 3)
                        print(f"  [LLM-HEADING] Detected h{level}: '{text[:50]}' (conf={llm_heading['confidence']:.2f})")
                        return max(1, min(6, level))
                    # LLM says NOT a heading — trust it
        
        return 0  # Not a heading
    
    def _format_heading_block(self, block: dict, level: int, page_num: int, gap_class: str = "pt-0", fmt_classes: str = "") -> str:
        """
        Format a heading block with proper h1-h6 tags.
        
        Args:
            block: The PyMuPDF text block dictionary
            level: Heading level (1-6)
            page_num: Current page number for data attribute
            gap_class: CSS class for top spacing
            fmt_classes: CSS classes for formatting (alignment, font-size, etc.)
            
        Returns:
            HTML string with proper heading tag
        """
        lines = block.get("lines", [])
        if not lines:
            return ""
        
        # Get formatted text from the first line (or all lines for multi-line headings)
        content_parts = []
        for line in lines[:2]:  # Max 2 lines for a heading
            line_text = self._get_formatted_line_text(line)
            content_parts.append(line_text)
        
        content = ' '.join(content_parts).strip()
        
        # Clean up excessive whitespace
        content = ' '.join(content.split())
        
        # Get actual page number for data attribute
        actual_page = self.get_page_number(page_num)
        
        # Ensure level is within valid range
        level = max(1, min(6, level))
        
        all_classes = f"{gap_class} {fmt_classes}".strip()
        return f'<h{level} class="{all_classes}" data-page="{actual_page}">{content}</h{level}>'

    def _get_formatted_block_text(self, block: dict) -> str:
        """
        Get fully formatted HTML text for all lines in a block.
        Used for captions, footnotes, sidebars, and other special blocks.
        """
        parts = []
        for line in block.get("lines", []):
            parts.append(self._get_formatted_line_text(line))
        return ' '.join(p for p in parts if p).strip()

    def _block_has_line_indents(self, block: dict) -> bool:
        """
        Check if a block has lines with varying indentation levels.
        Returns True ONLY for poetry, hanging indents, etc. - NOT for normal paragraphs.
        
        This should be VERY conservative to avoid breaking normal paragraph flow.
        """
        if not block.get("lines") or len(block["lines"]) < 2:
            return False
        
        line_positions = []
        for line in block["lines"]:
            if line.get("spans") and len(line["spans"]) > 0:
                first_span = line["spans"][0]
                x0 = first_span["bbox"][0]
                line_positions.append(round(x0, 1))
        
        if len(line_positions) < 2:
            return False
        
        # Check if there's variation in line positions
        min_pos = min(line_positions)
        max_pos = max(line_positions)
        variation = max_pos - min_pos
        
        # VERY STRICT: Only treat as line-indent if variation is HUGE (>30pt = ~0.4 inches)
        # This is to avoid breaking normal paragraphs that have minor alignment variations
        if variation < 30.0:
            return False
        
        # Check if we have multiple distinct indent levels (not just 2)
        from collections import Counter
        pos_counts = Counter(line_positions)
        unique_positions = len(pos_counts)
        
        # If only 2 positions, check if it's just first-line indent
        if unique_positions == 2:
            # If one position appears only once (likely first line), it's normal paragraph
            counts = list(pos_counts.values())
            if 1 in counts:
                return False
            
            # If most lines (>85%) are at the same position, it's a normal paragraph
            most_common_count = pos_counts.most_common(1)[0][1]
            if most_common_count > len(line_positions) * 0.85:
                return False
        
        # Additional check: Look at the actual text content
        # If lines are long (>50 chars), it's likely a normal paragraph, not poetry
        total_text_length = 0
        for line in block["lines"]:
            line_text = ''.join(span.get("text", "") for span in line.get("spans", []))
            total_text_length += len(line_text)
        
        avg_line_length = total_text_length / len(block["lines"])
        
        # If average line length > 50 characters, it's likely a normal paragraph
        if avg_line_length > 50:
            return False
        
        # If we get here, it's likely poetry or special formatting
        return True
    
    # ── Deterministic indent sanitization ────────────────────────────────
    _PL_RE = re.compile(r'\bpl-(\d+)\b')

    def _sanitize_paragraph_indent(self, html_fragment: str) -> str:
        """
        Sanitize a single HTML fragment (one element).
        If it's a <p> tag (NOT inside <blockquote>) with pl-N, convert to ti-N.

        pl-N (padding-left) shifts the ENTIRE paragraph to the right, which is
        wrong for normal first-line-indented paragraphs. ti-N (text-indent) only
        indents the first line — correct for book paragraphs.

        pl-N is preserved ONLY for:
        - Elements inside <blockquote>
        - <pre>/<code> blocks
        - Elements that also have line-indent class (verse/poetry)
        """
        if '<blockquote' in html_fragment or '<pre' in html_fragment:
            return html_fragment
        if 'line-indent' in html_fragment:
            return html_fragment
        # Only target <p> tags
        if not html_fragment.strip().startswith('<p '):
            return html_fragment

        m = self._PL_RE.search(html_fragment)
        if not m:
            return html_fragment

        pl_val = int(m.group(1))
        # Already has ti-N? Just remove pl-N
        if re.search(r'\bti-\d+\b', html_fragment):
            return self._PL_RE.sub('', html_fragment)

        # Convert pl-N → ti-N for modest indents (typical first-line indent < 4em = pl-40)
        if pl_val <= 40:
            return self._PL_RE.sub(f'ti-{pl_val}', html_fragment)

        # Large pl-N (> 4em): likely a genuine block indent (blockquote-like). Keep it.
        return html_fragment

    def _sanitize_all_paragraph_indents(self, html: str) -> str:
        """
        Run indent sanitization across complete page HTML.
        Handles <p> tags that are NOT wrapped in <blockquote>.
        """
        # Quick exit if no pl- classes present
        if 'pl-' not in html:
            return html

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, 'html.parser')
        changed = False

        for p_tag in soup.find_all('p'):
            # Skip if inside blockquote
            if p_tag.find_parent('blockquote'):
                continue
            classes = p_tag.get('class', [])
            if not classes:
                continue
            # Find pl-N classes
            pl_classes = [c for c in classes if c.startswith('pl-') and c[3:].isdigit()]
            if not pl_classes:
                continue
            # Skip line-indent (verse/poetry)
            if 'line-indent' in classes:
                continue

            for pl_cls in pl_classes:
                pl_val = int(pl_cls[3:])
                has_ti = any(c.startswith('ti-') and c[3:].isdigit() for c in classes)

                if has_ti:
                    # Already has text-indent; just remove padding-left
                    classes.remove(pl_cls)
                    changed = True
                elif pl_val <= 40:
                    # Convert pl-N → ti-N
                    idx = classes.index(pl_cls)
                    classes[idx] = f'ti-{pl_val}'
                    changed = True
                # pl_val > 40: genuine block indent, keep it

            p_tag['class'] = classes

        if changed:
            print(f"  [INDENT-SANITIZE] Stripped pl-N from regular paragraphs")
            return str(soup)
        return html

    def _get_indent_suffix(self, em_val: float) -> str:
        """Helper to get class suffix from em value (1.2 -> 12)"""
        # Round to nearest 0.1
        val_int = int(round(em_val * 10))
        # Clamp to 0-100 (0 to 10em)
        val_int = max(0, min(100, val_int))
        return str(val_int)

    def _format_block_with_line_indents(self, block: dict, para_class: str, top_margin_class: str = "pt-0", fmt_classes: str = "") -> str:
        """
        Format a block where lines have different indentation levels.
        Each line becomes a separate <p> tag with CSS padding-left for indent.
        Text within each paragraph is fully reflowable.
        """
        if not block.get("lines"):
            return ""
        
        # Find the leftmost position (base position)
        base_position = float('inf')
        for line in block["lines"]:
            if line.get("spans") and len(line["spans"]) > 0:
                first_span = line["spans"][0]
                x0 = first_span["bbox"][0]
                base_position = min(base_position, x0)
        
        # Format each line as a separate <p> with its own indent
        paragraphs = []
        
        for line in block.get("lines", []):
            if not line.get("spans"):
                continue
            
            # Get line's starting position
            first_span = line["spans"][0]
            line_x0 = first_span["bbox"][0]
            
            # Calculate indent in em (assuming 12pt = 1em)
            indent_offset = line_x0 - base_position
            indent_em = indent_offset / 12.0
            
            # Get formatted text using helper
            line_text = self._get_formatted_line_text(line)
            if not line_text:
                continue
                
            # Get actual page number for data attribute
            page_number = self.get_page_number(self._current_page_num)
            
            # Create a separate <p> for each line with CSS indent styling
            # Apply top_margin_class only to the first paragraph
            margin_class = top_margin_class if not paragraphs else "pt-0"
            
            if indent_em > 0.2:  # Significant indent
                suffix = self._get_indent_suffix(indent_em)
                # Use padding-left class, and maybe ti-0
                paragraphs.append(f'<p class="line-indent {margin_class} pl-{suffix} ti-0 {fmt_classes}" data-page="{page_number}">{line_text}</p>')
            else:
                # No indent
                paragraphs.append(f'<p class="line-indent {margin_class} ti-0 {fmt_classes}" data-page="{page_number}">{line_text}</p>')
        
        # Return all paragraphs joined together
        return '\n'.join(paragraphs)
    
    def _is_line_indented(self, line: dict) -> bool:
        """
        Check if line is significantly indented compared to normal margin.
        Uses an adaptive tolerance based on the gap between normal and indent margins
        to avoid over-sensitive triggering when margins vary slightly across pages.
        """
        if not line.get("spans"):
            return False
        # Get first span's x0
        x0 = line["spans"][0]["bbox"][0]
        # Adaptive tolerance: at least 40% of the distance to the indent margin,
        # clamped to [8pt, 25pt]. This prevents tiny margin jitter (3-6pt) from
        # triggering false indent classification.
        margin_gap = abs(self.left_margin_indent - self.left_margin_normal)
        tolerance = max(8.0, min(25.0, margin_gap * 0.40))
        return x0 > self.left_margin_normal + tolerance
    
    def _extract_page_links(self, page) -> list:
        """
        Extract link annotations from a PDF page.
        
        Returns a list of dicts with 'uri' and 'bbox' (fitz.Rect) for each
        external URI link on the page.
        """
        links = []
        try:
            for link in page.get_links():
                # Only handle URI links (external URLs)
                if link.get("kind") == 2 and link.get("uri"):  # LINK_URI = 2
                    uri = link["uri"]
                    rect = fitz.Rect(link["from"])
                    links.append({"uri": uri, "bbox": rect})
        except Exception:
            pass  # Gracefully handle any link extraction errors
        return links
    
    def _get_link_for_span(self, span: dict) -> str:
        """
        Check if a text span should be wrapped in an <a> tag.
        
        Uses two strategies:
        1. Check if span's bounding box overlaps with any PDF link annotation
        2. Detect plain-text URLs/emails via regex pattern matching
        
        Args:
            span: PyMuPDF span dictionary with 'bbox' and 'text'
            
        Returns:
            URL string if span is a link, empty string otherwise
        """
        import html as html_module
        
        text = span.get("text", "").strip()
        span_bbox = span.get("bbox")
        
        # Strategy 1: Check PDF link annotations (bounding box overlap)
        if span_bbox and hasattr(self, '_current_page_links'):
            span_rect = fitz.Rect(span_bbox)
            for link in self._current_page_links:
                link_rect = link["bbox"]
                # Check if span significantly overlaps with the link annotation
                intersection = span_rect & link_rect  # fitz.Rect intersection
                if not intersection.is_empty:
                    overlap_ratio = intersection.get_area() / max(span_rect.get_area(), 1)
                    if overlap_ratio > 0.3:  # At least 30% overlap
                        return html_module.escape(link["uri"])
        
        # Strategy 2: Detect plain-text URLs and emails
        if text:
            # URL pattern: http(s)://, www., ftp://
            url_pattern = re.compile(
                r'^(https?://[^\s<>\"]+|www\.[^\s<>\"]+|ftp://[^\s<>\"]+)$',
                re.IGNORECASE
            )
            # Email pattern
            email_pattern = re.compile(
                r'^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$'
            )
            
            if url_pattern.match(text):
                url = text if text.startswith(('http://', 'https://', 'ftp://')) else f'https://{text}'
                return html_module.escape(url)
            elif email_pattern.match(text):
                return html_module.escape(f'mailto:{text}')
        
        return ""

    def _merge_adjacent_link_tags(self, html: str) -> str:
        """
        Merge adjacent <a> tags that share the same href into a single <a> tag.
        
        This handles links that span multiple spans, lines, or even pages in a PDF.
        PDF link annotations cover a rectangular area, and when text under that area
        spans multiple lines/spans, each piece gets its own <a> tag. This method
        merges them back into a single link.
        
        Handles patterns like:
        - <a href="X">text1</a><a href="X">text2</a>  → <a href="X">text1text2</a>
        - <a href="X">text1</a> <a href="X">text2</a> → <a href="X">text1 text2</a>
        - <a href="X">text1</a>\n<a href="X">text2</a> → <a href="X">text1 text2</a>
        
        Args:
            html: HTML string potentially containing adjacent <a> tags
            
        Returns:
            HTML with adjacent same-href <a> tags merged
        """
        if '<a ' not in html:
            return html
        
        # Pattern to match: </a> followed by optional whitespace/newlines, then <a> with same href
        # We use a loop because merging two tags might create a new adjacency
        changed = True
        while changed:
            changed = False
            # Match: <a href="URL">content1</a> [whitespace] <a href="same URL">content2</a>
            pattern = re.compile(
                r'(<a\s+href="([^"]+)"[^>]*>)(.*?)</a>'
                r'(\s*)'
                r'<a\s+href="\2"[^>]*>(.*?)</a>',
                re.DOTALL
            )
            match = pattern.search(html)
            if match:
                opening_tag = match.group(1)  # <a href="..."> 
                content1 = match.group(3)
                whitespace = match.group(4)
                content2 = match.group(5)
                
                # Join content with a space if there was whitespace between tags
                # (which usually means they were on separate lines)
                separator = ' ' if whitespace.strip() == '' and whitespace else ''
                merged = f'{opening_tag}{content1}{separator}{content2}</a>'
                
                html = html[:match.start()] + merged + html[match.end():]
                changed = True
        
        return html

    def _get_formatted_line_text(self, line: dict) -> str:
        """Helper to format a single line content from spans"""
        formula_override = self._refine_formula_like_line_with_llm(line)
        if formula_override:
            return formula_override

        # Calculate baseline for this line
        line_baseline = self._calculate_line_baseline(line)
        llm_script_overrides = self._get_llm_script_overrides_for_line(line, line_baseline)
        
        # Get common font size and color for comparison
        common_size = 12
        common_color = (0, 0, 0)
        if hasattr(self, 'section_detector') and self.section_detector:
            common_size = self.section_detector.common_font_size or 12
            common_color = self.section_detector.common_color or (0, 0, 0)
        
        line_content = []
        for span_idx, span in enumerate(line.get("spans", [])):
            text = span.get("text", "")
            if not text:
                continue
            
            flags = span.get("flags", 0)
            font_name = span.get("font", "").lower()
            font_size = span.get("size", 12)
            color_int = span.get("color", 0)
            
            # PyMuPDF flag bits:
            # bit 0 (1)  = superscript
            # bit 1 (2)  = italic
            # bit 2 (4)  = serifed (not useful for styling)
            # bit 3 (8)  = monospaced
            # bit 4 (16) = bold
            # bit 5 (32) = underline (not always set by PyMuPDF — check font name too)
            is_bold = bool(flags & 16) or "bold" in font_name or "heavy" in font_name or "black" in font_name
            is_italic = bool(flags & 2) or "italic" in font_name or "oblique" in font_name
            is_monospace = bool(flags & 8) or any(m in font_name for m in ("mono", "courier", "consol", "code", "typewriter"))
            is_underline = bool(flags & 32)
            is_strikethrough = "strike" in font_name or "strikeout" in font_name
            is_small_cap = self._is_small_caps(span)
            
            # Detect non-black text color (for colored text spans)
            span_color = SimpleSectionDetector._int_to_rgb(color_int)
            is_colored = span_color != common_color and span_color != (0, 0, 0)
            
            # Detect super/subscript using baseline analysis
            script_type = self._detect_script_from_baseline(span, line_baseline)
            if span_idx in llm_script_overrides:
                script_type = llm_script_overrides[span_idx]
            
            # Apply formatting tags — build from innermost to outermost
            import html as _html_mod
            formatted_text = _html_mod.escape(text)
            
            # Innermost: script tags
            if script_type == 'superscript':
                formatted_text = f'<sup>{formatted_text}</sup>'
            elif script_type == 'subscript':
                formatted_text = f'<sub>{formatted_text}</sub>'
            
            # Small caps
            if is_small_cap:
                formatted_text = f'<span class="small-caps">{formatted_text}</span>'
            
            # Monospace / code
            if is_monospace:
                formatted_text = f'<code>{formatted_text}</code>'
            
            # Strikethrough
            if is_strikethrough:
                formatted_text = f'<s>{formatted_text}</s>'
            
            # Underline
            if is_underline:
                formatted_text = f'<u>{formatted_text}</u>'
            
            # Bold / italic (outermost text-level formatting)
            if is_bold and is_italic:
                formatted_text = f'<strong><em>{formatted_text}</em></strong>'
            elif is_bold:
                formatted_text = f'<strong>{formatted_text}</strong>'
            elif is_italic:
                formatted_text = f'<em>{formatted_text}</em>'
            
            # Font family — only when it differs from the document body font
            font_family_class = self._get_font_css_class(span.get("font", ""))
            font_weight_class = self._get_font_weight_class(span.get("font", ""))
            font_classes = " ".join(filter(None, [font_family_class, font_weight_class]))
            if font_classes and not is_monospace:  # monospace already handled by <code>
                formatted_text = f'<span class="{font_classes}">{formatted_text}</span>'
            
            # Non-default text color
            if is_colored:
                r, g, b = span_color
                formatted_text = f'<span style="color:rgb({r},{g},{b})">{formatted_text}</span>'
            
            # Wrap in <a> tag if this span is a link (annotation-based or URL pattern)
            link_url = self._get_link_for_span(span)
            if link_url:
                formatted_text = f'<a href="{link_url}" target="_blank" rel="noopener noreferrer">{formatted_text}</a>'
            
            line_content.append(formatted_text)
            
        result = ''.join(line_content)
        
        # Merge adjacent <a> tags with same href (spans within same line sharing a link annotation)
        result = self._merge_adjacent_link_tags(result)
        
        return result

    def _process_mixed_indent_block(self, block: dict, html_parts: list, top_margin_class: str = "pt-0", fmt_classes: str = ""):
        """
        Process a block of text that may contain mixed indentation levels.
        Splits the block into separate paragraphs if indentation structure changes,
        separating blockquotes/indented paragraphs from normal text.
        """
        if not block.get("lines"):
            return
            
        lines = block["lines"]

        # === LLM-based indent classification (runs BEFORE heuristic grouping) ===
        # If the LLM identifies the block as using first-line indent, we override
        # the heuristic so indented first-lines are NOT classified as 'indent' groups
        # (which would incorrectly add padding-left to the whole paragraph).
        llm_indent_result = self._classify_block_indent_with_llm(block)
        llm_says_first_line_indent = False
        llm_says_no_indent = False
        llm_paragraph_indices = set()
        if llm_indent_result:
            indent_type = llm_indent_result.get("indent_type")
            confidence = float(llm_indent_result.get("confidence", 0.0) or 0.0)
            if indent_type == "first_line_indent" and confidence >= 0.35:
                llm_says_first_line_indent = True
                llm_paragraph_indices = set(llm_indent_result.get("paragraph_indices", []))
                print(f"  [LLM-INDENT] Block classified as first_line_indent (conf={confidence:.2f}), "
                      f"para starts at {sorted(llm_paragraph_indices)}")
            elif indent_type == "no_indent" and confidence >= 0.40:
                # LLM is confident there's no indent — treat everything as normal
                llm_says_no_indent = True
                llm_says_first_line_indent = True  # same effect: no indent groups
                print(f"  [LLM-INDENT] Block classified as no_indent (conf={confidence:.2f})")
            elif indent_type == "mixed" and confidence >= 0.45:
                # Mixed — let heuristics handle, but also collect paragraph indices
                llm_paragraph_indices = set(llm_indent_result.get("paragraph_indices", []))
                print(f"  [LLM-INDENT] Block classified as mixed (conf={confidence:.2f})")

        # Also check block semantics: if the LLM says this is a "paragraph" or
        # "first_line_indent", override indent grouping even when classify_block_indent
        # returned low confidence or failed.
        if not llm_says_first_line_indent and not llm_says_no_indent:
            llm_semantics = self._classify_group_semantics_with_llm(lines, "full_block")
            if llm_semantics:
                kind = llm_semantics.get("kind")
                sem_conf = float(llm_semantics.get("confidence", 0) or 0)
                if kind in ("paragraph", "first_line_indent") and sem_conf >= 0.40:
                    llm_says_first_line_indent = True
                    print(f"  [LLM-SEMANTICS] Block is '{kind}' (conf={sem_conf:.2f}) — disabling indent grouping")

        # Pre-calculate indent status for all lines
        line_indent_status = [self._is_line_indented(line) for line in lines]
        # Keep original indent status before any override (for applying ti-X later)
        original_line_indent_status = list(line_indent_status)

        # If LLM says first_line_indent, override: treat all indented lines as
        # starting a normal paragraph (not as indent blocks)
        if llm_says_first_line_indent:
            # All lines become 'normal' — indented lines just start new paragraphs
            line_indent_status = [False] * len(lines)
        
        groups = []
        current_group_lines = []
        current_type = None  # 'normal' or 'indent'
        
        i = 0
        while i < len(lines):
            is_indented = line_indent_status[i]
            line = lines[i]
            
            if not current_group_lines:
                # Start new group processing
                current_group_lines.append(line)
                
                if is_indented:
                    # Could be Start of Indent Block OR First Line of Normal Para
                    # Check next line to disambiguate
                    next_is_normal = False
                    if i + 1 < len(lines):
                        if not line_indent_status[i+1]:
                            next_is_normal = True
                    
                    if next_is_normal:
                        # Indented line followed by normal line -> First Line Indent of Normal Para
                        current_type = 'normal'
                    else:
                        # Indented line followed by Indented line (or End of Block) -> Indent Block
                        current_type = 'indent'
                else:
                    # Normal line -> Normal Para
                    current_type = 'normal'
                
                i += 1
                continue
            
            # Check if we should continue the current group or split
            should_split = False
            
            if current_type == 'normal':
                if is_indented:
                    # Encountered Indented line while in Normal Para.
                    # ALWAYS implies a new start (either New Para or Indent Block).
                    should_split = True
            
            elif current_type == 'indent':
                if not is_indented:
                    # Encountered Normal line while in Indent Block.
                    # End of Indent Block.
                    should_split = True
                else:
                    # Still indented — but check if previous line ended a sentence.
                    # If so, this is a NEW paragraph starting at the indent level,
                    # not a continuation of the same indented block.
                    prev_line = current_group_lines[-1]
                    prev_text = ''.join(s.get("text", "") for s in prev_line.get("spans", [])).rstrip()
                    if prev_text and prev_text[-1] in '.!?\u3002\uff01\uff1f\u00bb\u201d\u2019':
                        # Check for abbreviations that end with period
                        last_word = prev_text.split()[-1].lower() if prev_text.split() else ""
                        _abbrevs = {
                            'mr.', 'mrs.', 'ms.', 'dr.', 'prof.', 'st.', 'jr.', 'sr.',
                            'inc.', 'ltd.', 'co.', 'corp.', 'vs.', 'v.', 'cf.',
                            'e.g.', 'i.e.', 'etc.', 'et al.', 'sig.', 'dott.',
                            'avv.', 'ing.', 'arch.', 'pag.', 'p.', 'vol.', 'n.', 'art.',
                        }
                        if last_word not in _abbrevs:
                            curr_text = ''.join(s.get("text", "") for s in line.get("spans", [])).lstrip()
                            if curr_text and (curr_text[0].isupper() or curr_text[0] in '\u00ab\u201c\u2018\u2039\u300c\u300e\u201e\u201a'):
                                # Also verify via geometry: prev line should be SHORT
                                # (not reaching the right margin), confirming paragraph end.
                                _geo_short = True  # default: trust punctuation
                                right_ref = getattr(self, 'right_margin_normal', None)
                                if right_ref and prev_line.get("spans"):
                                    prev_right_x = prev_line["spans"][-1]["bbox"][2]
                                    if prev_right_x >= right_ref * 0.90:
                                        # Line fills most of the width — the sentence
                                        # ending is mid-paragraph, NOT a paragraph break.
                                        _geo_short = False
                                if _geo_short:
                                    should_split = True
            
            if should_split:
                groups.append((current_type, current_group_lines))
                # Start new group processing from this line (don't increment i yet)
                current_group_lines = []
                current_type = None
            else:
                current_group_lines.append(line)
                i += 1
        
        # Append final group
        if current_group_lines:
            groups.append((current_type, current_group_lines))
        
        # --- Post-process: reconnect orphaned normal lines ---
        # When an 'indent' group's last line doesn't end with sentence punctuation
        # and the next group is 'normal', the last indented line is actually the
        # first-line-indent start of the next paragraph. Move it over.
        SENTENCE_ENDERS_PP = set('.!?\u3002\uff01\uff1f:;\u00bb\u201d\u2019')
        fixed_groups = []
        gi = 0
        while gi < len(groups):
            g_type, g_lines = groups[gi]
            if g_type == 'indent' and gi + 1 < len(groups):
                next_type, next_lines = groups[gi + 1]
                if next_type == 'normal':
                    # Check if last line of indent group continues (no sentence end)
                    last_text = ''.join(
                        s.get("text", "") for s in g_lines[-1].get("spans", [])
                    ).rstrip()
                    if last_text and last_text[-1] not in SENTENCE_ENDERS_PP:
                        # Move last line from indent group to become the first-line
                        # indent of the normal group
                        moved_line = g_lines.pop()
                        next_lines.insert(0, moved_line)
                        if g_lines:
                            fixed_groups.append((g_type, g_lines))
                        groups[gi + 1] = ('normal', next_lines)
                        gi += 1
                        continue
            fixed_groups.append((g_type, g_lines))
            gi += 1
        groups = fixed_groups
        
        # Get actual page number for data attribute
        page_number = self.get_page_number(self._current_page_num)
        
        # Extract the gap value from top_margin_class (e.g., 'pt-25' → 25.0)
        prev_gap = 0.0
        if top_margin_class.startswith('pt-'):
            try:
                prev_gap = float(top_margin_class[3:])
            except (ValueError, IndexError):
                prev_gap = 0.0
        
        # Generate HTML for groups using IndentHandler
        for idx, (group_type, group_lines) in enumerate(groups):
            # Determine CSS class
            css_class = 'indent' if group_type == 'indent' else 'noindent'
            
            # Check for blockquote - use gap for first group only
            # since subsequent groups are within the same block
            is_blockquote = False
            is_list = None  # None, "ordered", or "unordered"
            llm_group_kind = None
            if group_type == 'indent':
                group_gap = prev_gap if idx == 0 else 0.0
                is_blockquote = self._is_blockquote_style(group_lines, prev_block_gap=group_gap)
                
                # Check if LLM identifies this as a list
                if self.llm_advisor and self._current_page_hints and not is_blockquote:
                    group_bbox = self._get_group_bbox(group_lines)
                    if group_bbox:
                        page_height = self.doc[self._current_page_num].rect.height
                        is_list = self.llm_advisor.get_list_type(
                            self._current_page_num, group_bbox, page_height
                        )
                        if is_list:
                            print(f"  [LLM-HINT] List ({is_list}) detected by LLM for page {self._current_page_num}")

            llm_group_semantics = self._classify_group_semantics_with_llm(group_lines, group_type)
            if llm_group_semantics:
                llm_group_kind = llm_group_semantics.get("kind")
                if llm_group_kind == "blockquote":
                    is_blockquote = True
                elif llm_group_kind == "list_ordered":
                    is_list = "ordered"
                elif llm_group_kind == "list_unordered":
                    is_list = "unordered"

            llm_group_recovery = self._recover_group_structure_with_llm(group_lines, group_type)
            llm_forced_split_indices = set()
            llm_preserve_line_breaks = False
            if llm_group_recovery:
                recovery_kind = llm_group_recovery.get("kind")
                recovery_confidence = float(llm_group_recovery.get("confidence", 0.0) or 0.0)
                if recovery_kind and (llm_group_kind is None or recovery_confidence >= 0.55):
                    llm_group_kind = recovery_kind
                llm_forced_split_indices.update(llm_group_recovery.get("paragraph_starts", []) or [])
                llm_preserve_line_breaks = bool(llm_group_recovery.get("preserve_line_breaks", False))
                if llm_group_kind == "blockquote":
                    is_blockquote = True
                elif llm_group_kind == "list_ordered":
                    is_list = "ordered"
                elif llm_group_kind == "list_unordered":
                    is_list = "unordered"
            
            # Get formatted text for each line
            paragraph_content = []
            for line in group_lines:
                paragraph_content.append(self._get_formatted_line_text(line))
            
            # Capture current html parts for this group to check for blockquote wrapping later
            group_html_parts = []
            
            # Use IndentHandler to detect and format indents
            indent_pattern = self.indent_handler.detect_indent_pattern(group_lines)
            if llm_group_kind == "hanging_indent" and indent_pattern['type'] == 'none':
                indent_pattern = {
                    'type': 'hanging',
                    'body_indent': max(self._get_group_left_indent(group_lines), 12.0)
                }
            elif llm_group_kind == "first_line_indent" and indent_pattern['type'] == 'none':
                indent_pattern = {
                    'type': 'first-line',
                    'first_line_indent': max(abs(self.left_margin_indent - self.left_margin_normal), 12.0)
                }
            
            # Determine if this is the first group (for top margin)
            is_first_group = (groups.index((group_type, group_lines)) == 0)
            p_margin = top_margin_class if is_first_group else "pt-0"

            if llm_group_kind == "code_block":
                import html as _html_mod
                raw_lines = [self._get_plain_line_text(line) for line in group_lines]
                code_content = '\n'.join(raw_lines).strip()
                if code_content:
                    group_html_parts.append(
                        f'<pre class="{p_margin}" data-page="{page_number}"><code>{_html_mod.escape(code_content)}</code></pre>'
                    )

            elif llm_group_kind == "verse" or llm_preserve_line_breaks:
                verse_html = self._format_block_with_line_indents(
                    {"lines": group_lines},
                    css_class,
                    p_margin,
                    fmt_classes
                )
                if verse_html:
                    group_html_parts.append(verse_html)

            elif indent_pattern['type'] == 'none':
                # No special indentation within the group.
                # For 'indent' groups: all lines are at the same indented x position.
                # For 'normal' groups: check for paragraph breaks within the group.
                if group_type == 'indent' and not is_blockquote:
                    # Calculate the actual left indent amount
                    left_indent_pt = self._get_group_left_indent(group_lines)
                    
                    typical_first_line_indent = abs(self.left_margin_indent - self.left_margin_normal)
                    # AGGRESSIVE: treat nearly all indents as first-line indent.
                    # Block indent (pl-N) is ONLY for genuinely nested content
                    # (blockquotes, legal extracts) with indent >= 50pt.
                    # Almost all indents in books are first-line paragraph indents.
                    is_first_line_indent = (
                        llm_group_kind == "first_line_indent"
                        or llm_group_kind == "paragraph"
                        or (left_indent_pt > 3.0 and typical_first_line_indent > 3.0
                            and abs(left_indent_pt - typical_first_line_indent) < 25.0)
                        or (left_indent_pt > 3.0 and left_indent_pt < 50.0
                            and llm_group_kind not in ("blockquote", "code_block", "block_indent"))
                    )
                    is_plain_paragraph = (llm_group_kind == "paragraph")
                    
                    # Check LLM page-image hints for paragraph breaks within this group
                    llm_split_indices = set()
                    if self.llm_advisor and self._current_page_hints:
                        group_bbox = self._get_group_bbox(group_lines)
                        if group_bbox:
                            page_height = self.doc[self._current_page_num].rect.height
                            llm_split_indices = set(self.llm_advisor.get_paragraph_break_lines(
                                self._current_page_num, group_bbox, page_height, group_lines
                            ))
                    
                    llm_split_indices.update(llm_forced_split_indices)
                    # Use classify_block_indent paragraph indices for all indent groups
                    if llm_paragraph_indices:
                        llm_split_indices.update(llm_paragraph_indices)
                    para_groups = self._merge_forced_paragraph_splits(
                        paragraph_content,
                        group_lines,
                        sorted(llm_split_indices)
                    )
                    if llm_split_indices and len(para_groups) > 1:
                        print(f"  [LLM-SPLIT] Indent group split at lines {sorted(llm_split_indices)}")
                    
                    for sub_idx, para_lines in enumerate(para_groups):
                        content = self._dehyphenate_text(para_lines)
                        content = content.replace('  ', ' ')
                        p_margin = top_margin_class if (is_first_group and sub_idx == 0) else "pt-0"
                        if is_first_line_indent or is_plain_paragraph:
                            # First-line indent OR plain paragraph: use text-indent, NOT padding-left
                            if left_indent_pt > 3.0 and not is_plain_paragraph:
                                indent_em = left_indent_pt / 12.0
                                ti_suffix = self._get_indent_suffix(indent_em)
                                group_html_parts.append(f'<p class="noindent {p_margin} ti-{ti_suffix} {fmt_classes}" data-page="{page_number}">{content}</p>')
                            else:
                                group_html_parts.append(f'<p class="noindent {p_margin} {fmt_classes}" data-page="{page_number}">{content}</p>')
                        elif left_indent_pt >= 50.0:
                            # Genuine block indent (blockquote-like): significantly larger than first-line
                            # Only applies at >= 50pt to avoid false positives
                            indent_em = left_indent_pt / 12.0
                            suffix = self._get_indent_suffix(indent_em)
                            group_html_parts.append(f'<p class="noindent {p_margin} pl-{suffix} {fmt_classes}" data-page="{page_number}">{content}</p>')
                        else:
                            # Modest indent but not identified as first-line: use ti-N not pl-N
                            if left_indent_pt > 3.0:
                                indent_em = left_indent_pt / 12.0
                                ti_suffix = self._get_indent_suffix(indent_em)
                                group_html_parts.append(f'<p class="noindent {p_margin} ti-{ti_suffix} {fmt_classes}" data-page="{page_number}">{content}</p>')
                            else:
                                group_html_parts.append(f'<p class="noindent {p_margin} {fmt_classes}" data-page="{page_number}">{content}</p>')
                else:
                    # Normal group: check for paragraph breaks
                    page_hint_splits = set()
                    if self.llm_advisor and self._current_page_hints:
                        group_bbox = self._get_group_bbox(group_lines)
                        if group_bbox:
                            page_height = self.doc[self._current_page_num].rect.height
                            page_hint_splits = set(self.llm_advisor.get_paragraph_break_lines(
                                self._current_page_num, group_bbox, page_height, group_lines
                            ))
                    page_hint_splits.update(llm_forced_split_indices)
                    # Also use LLM indent paragraph indices for splitting
                    if llm_says_first_line_indent and llm_paragraph_indices:
                        page_hint_splits.update(llm_paragraph_indices)
                    para_groups = self._merge_forced_paragraph_splits(
                        paragraph_content,
                        group_lines,
                        sorted(page_hint_splits)
                    )
                    if page_hint_splits and len(para_groups) > 1:
                        print(f"  [LLM-SPLIT] Normal group split at lines {sorted(page_hint_splits)}")

                    # Calculate the first-line indent size for ti-X (from PDF geometry)
                    fi_indent_pt = abs(self.left_margin_indent - self.left_margin_normal)
                    if fi_indent_pt < 5.0:
                        fi_indent_pt = 0.0

                    # Track which line index starts each sub-paragraph
                    line_cursor = 0
                    for sub_idx, para_lines in enumerate(para_groups):
                        content = self._dehyphenate_text(para_lines)
                        content = content.replace('  ', ' ')
                        p_margin = top_margin_class if (is_first_group and sub_idx == 0) else "pt-0"

                        # Check if first line of this sub-paragraph was originally indented
                        # (only relevant when LLM overrode grouping to first_line_indent)
                        first_line_was_indented = (
                            llm_says_first_line_indent
                            and line_cursor < len(original_line_indent_status)
                            and original_line_indent_status[line_cursor]
                            and fi_indent_pt > 0
                        )
                        if first_line_was_indented:
                            ti_suffix = self._get_indent_suffix(fi_indent_pt / 12.0)
                            group_html_parts.append(f'<p class="noindent {p_margin} ti-{ti_suffix} {fmt_classes}" data-page="{page_number}">{content}</p>')
                        else:
                            group_html_parts.append(f'<p class="{css_class} {p_margin} {fmt_classes}" data-page="{page_number}">{content}</p>')
                        line_cursor += len(para_lines)
            
            elif indent_pattern['type'] == 'first-line':
                # First-line indent detected within the group.
                # For a 'normal' group: use ti-X class (first-line text-indent only).
                # For an 'indent' group: the whole block is already indented; apply
                # pl-X for the block indent AND ti-X for the extra first-line indent.
                indent_em = indent_pattern['first_line_indent'] / 12.0
                suffix = self._get_indent_suffix(indent_em)
                para_groups = self._merge_forced_paragraph_splits(
                    paragraph_content,
                    group_lines,
                    sorted(llm_forced_split_indices)
                )
                for sub_idx, para_lines in enumerate(para_groups):
                    content = self._dehyphenate_text(para_lines)
                    content = content.replace('  ', ' ')
                    p_margin = top_margin_class if (is_first_group and sub_idx == 0) else "pt-0"

                    if group_type == 'indent' and not is_blockquote:
                        # Block is indented + first line has extra indent
                        # Only apply pl-X for genuine large block indents (≥50pt)
                        left_indent_pt = self._get_group_left_indent(group_lines)
                        if left_indent_pt >= 50.0 and llm_group_kind not in ("paragraph", "first_line_indent"):
                            pl_suffix = self._get_indent_suffix(left_indent_pt / 12.0)
                            group_html_parts.append(f'<p class="noindent {p_margin} pl-{pl_suffix} ti-{suffix} {fmt_classes}" data-page="{page_number}">{content}</p>')
                        else:
                            group_html_parts.append(f'<p class="noindent {p_margin} ti-{suffix} {fmt_classes}" data-page="{page_number}">{content}</p>')
                    else:
                        group_html_parts.append(f'<p class="{css_class} {p_margin} ti-{suffix} {fmt_classes}" data-page="{page_number}">{content}</p>')
            
            elif indent_pattern['type'] == 'hanging':
                # Hanging indent - use CSS class .hang-X
                indent_em = indent_pattern['body_indent'] / 12.0
                suffix = self._get_indent_suffix(indent_em)
                para_groups = self._merge_forced_paragraph_splits(
                    paragraph_content,
                    group_lines,
                    sorted(llm_forced_split_indices)
                )
                for sub_idx, para_lines in enumerate(para_groups):
                    content = self._dehyphenate_text(para_lines)
                    content = content.replace('  ', ' ')
                    p_margin = top_margin_class if (is_first_group and sub_idx == 0) else "pt-0"
                    group_html_parts.append(f'<p class="{css_class} {p_margin} hang-{suffix} {fmt_classes}" data-page="{page_number}">{content}</p>')
            
            elif indent_pattern['type'] == 'mixed':
                # Mixed indents - handle line by line with proper breaks (as separate paragraphs now)
                p_margin = top_margin_class if is_first_group else "pt-0"
                
                mixed_parts = self._format_mixed_indent_as_paragraphs(
                    group_lines, paragraph_content, indent_pattern, css_class, p_margin, page_number, fmt_classes
                )
                
                group_html_parts.extend(mixed_parts)
            
            else:
                # Fallback - also check for paragraph breaks
                para_groups = self._merge_forced_paragraph_splits(
                    paragraph_content,
                    group_lines,
                    sorted(llm_forced_split_indices)
                )
                
                for sub_idx, para_lines in enumerate(para_groups):
                    content = self._dehyphenate_text(para_lines)
                    content = content.replace('  ', ' ')
                    
                    p_margin = top_margin_class if (is_first_group and sub_idx == 0) else "pt-0"
                    
                    group_html_parts.append(f'<p class="{css_class} {p_margin} {fmt_classes}" data-page="{page_number}">{content}</p>')
        
            # === LLM per-group refinement: fix CSS classes (pl-N → ti-N, etc.) ===
            if group_html_parts and not is_blockquote and not is_list:
                group_html_parts = self._refine_group_html_with_llm(group_lines, group_html_parts)

            # Add to main html parts, wrapping in blockquote, list, or plain
            if is_blockquote and group_html_parts:
                combined_inner = '\n'.join(group_html_parts)
                # Remove margin class from inner paragraphs to allow blockquote margin to rule?
                # Actually blockquote usually has its own margins. 
                # But we want to preserve the gap calculation (p_margin).
                # We can apply the p_margin class to the blockquote itself!
                
                # Extract the top margin class from the first paragraph
                import re
                first_p_match = re.search(r'class="[^"]*(pt-\d+)[^"]*"', group_html_parts[0])
                bq_margin = "pt-0"
                if first_p_match:
                    bq_margin = first_p_match.group(1)
                    # Remove it from the paragraph to avoid double spacing? 
                    # Or keep it. If blockquote has default margins, it might add up.
                    # CSS often gives blockquote 1em margin. 
                    # Our css has .pt-X { margin-top: X !important }.
                    # If we put it on blockquote, it overrides blockquote's margin-top.
                
                html_parts.append(f'<blockquote class="{bq_margin}" data-page="{page_number}">\n{combined_inner}\n</blockquote>')
            elif is_list and group_html_parts:
                # LLM identified this as a list — wrap each paragraph as <li>
                list_tag = "ol" if is_list == "ordered" else "ul"
                list_items = []
                for p_html in group_html_parts:
                    # Convert <p> to <li>, preserving the content
                    import re
                    li_content = re.sub(r'<p[^>]*>(.*?)</p>', r'<li>\1</li>', p_html, flags=re.DOTALL)
                    list_items.append(li_content)
                combined_list = '\n'.join(list_items)
                
                # Get margin from first element
                first_p_match = re.search(r'class="[^"]*(pt-\d+)[^"]*"', group_html_parts[0])
                list_margin = "pt-0"
                if first_p_match:
                    list_margin = first_p_match.group(1)
                
                html_parts.append(f'<{list_tag} class="{list_margin}" data-page="{page_number}">\n{combined_list}\n</{list_tag}>')
            else:
                html_parts.extend(group_html_parts)
    
    def _refine_group_html_with_llm(self, group_lines: List[dict],
                                     group_html_parts: List[str]) -> List[str]:
        """
        Post-process a group's generated HTML paragraphs using the LLM
        to fix CSS class issues (especially pl-N vs ti-N for indentation).

        Returns the corrected list of HTML paragraphs.
        """
        if (not self.llm_advisor or not self.llm_advisor.is_available
                or not group_html_parts or len(group_html_parts) < 1):
            return group_html_parts

        group_bbox = self._get_group_bbox(group_lines)
        if not group_bbox:
            return group_html_parts

        refined = self.llm_advisor.refine_block_html(
            self.doc,
            self._current_page_num,
            group_bbox,
            group_html_parts,
            context=f"language={getattr(self, 'language', '')}; "
                    f"left_margin_normal={self.left_margin_normal:.1f}pt"
        )
        if refined:
            print(f"  [LLM-REFINE] Block CSS classes refined on page {self._current_page_num}")
            return refined
        return group_html_parts
    
    def _is_blockquote_style(self, lines: List[dict], prev_block_gap: float = 0, next_block_gap: float = 0) -> bool:
        """
        Check if a group of lines looks like a blockquote using a scoring system.
        
        When LLM structure hints are available, the LLM's opinion takes priority
        over the heuristic scoring system.
        
        Block quotes in PDFs typically have:
        1. Indented left margin (already established if we're calling this)
        2. Indented right margin (lines end earlier than body text)
        3. Smaller font size than body text
        4. Italic styling
        5. Extra vertical spacing before/after
        
        Uses a scoring system where multiple weak signals can combine to indicate a blockquote.
        """
        if not lines:
            return False
        
        # === LLM HINT CHECK (takes priority over heuristic scoring) ===
        if self.llm_advisor and self._current_page_hints and hasattr(self, '_current_page_num'):
            # Get the bounding box of the group of lines
            group_bbox = self._get_group_bbox(lines)
            if group_bbox:
                page_height = self.doc[self._current_page_num].rect.height
                llm_opinion = self.llm_advisor.is_blockquote(
                    self._current_page_num, group_bbox, page_height
                )
                if llm_opinion is True:
                    print(f"  [LLM-HINT] Blockquote confirmed by LLM for page {self._current_page_num}")
                    return True
                elif llm_opinion is False:
                    # LLM analyzed this region and says NOT a blockquote — raise threshold significantly
                    _blockquote_threshold = 8
                else:
                    _blockquote_threshold = 5
        else:
            _blockquote_threshold = 5
        
        # Get common font size from section detector if available
        common_size = 12
        if hasattr(self, 'section_detector') and self.section_detector:
            common_size = self.section_detector.common_font_size
        
        # Initialize scoring
        blockquote_score = 0
        
        # === SIGNAL 1: Font Size Analysis ===
        total_size = 0
        total_chars = 0
        italic_chars = 0
        
        for line in lines:
            for span in line.get("spans", []):
                text = span.get("text", "")
                if not text.strip():
                    continue
                
                size = span.get("size", 12)
                flags = span.get("flags", 0)
                length = len(text)
                
                total_size += size * length
                total_chars += length
                
                # Bit 1 is italic
                if flags & 2:
                    italic_chars += length
        
        if total_chars == 0:
            return False
        
        avg_size = total_size / total_chars
        italic_ratio = italic_chars / total_chars
        
        # Score for smaller font size
        size_ratio = avg_size / common_size if common_size > 0 else 1.0
        if size_ratio < 0.85:  # Clearly smaller (< 85%)
            blockquote_score += 2
        elif size_ratio < 0.92:  # Noticeably smaller (< 92%)
            blockquote_score += 1
        
        # === SIGNAL 2: Italic Style ===
        if italic_ratio > 0.8:  # Mostly italic (> 80%)
            blockquote_score += 2
        elif italic_ratio > 0.5:  # Majority italic (> 50%)
            blockquote_score += 1
        
        # === SIGNAL 3: Right Margin Indentation ===
        # Check if lines end earlier than normal body text would
        right_margin_score = self._analyze_right_margin_indent(lines)
        blockquote_score += right_margin_score
        
        # === SIGNAL 4: Vertical Spacing (extra space before/after) ===
        # Normal line spacing is typically 12-16pt
        # Blockquotes often have 18-30pt spacing around them
        if prev_block_gap > 20:  # Significant gap before
            blockquote_score += 1
        if next_block_gap > 20:  # Significant gap after
            blockquote_score += 1
        if prev_block_gap > 20 and next_block_gap > 20:  # Both gaps
            blockquote_score += 1  # Extra point for both
        
        # === SIGNAL 5: Left Margin Indentation Amount ===
        # Already established that this is indented, but check HOW MUCH
        left_indent = self._get_group_left_indent(lines)
        if left_indent > 30:  # Significant indent (> 30pt, roughly 0.4 inches)
            blockquote_score += 2
        elif left_indent > 20:  # Moderate indent (> 20pt)
            blockquote_score += 1
        
        # === SIGNAL 6: Dialogue / Quote markers (strong negative signal) ===
        # Lines starting with dialogue markers (« » " ' —) are almost certainly
        # dialogue paragraphs, NOT blockquotes. Penalize heavily.
        dialogue_starters = ('\u00ab', '\u2018', '\u201c', '\u2039', '\u300c', '\u300e',
                             '\u201e', '\u201a', '«', '"', "'", '\u2014', '\u2013', '—', '–')
        first_line_text = ''
        if lines and lines[0].get('spans'):
            first_line_text = ''.join(s.get('text', '') for s in lines[0]['spans']).lstrip()
        if first_line_text and first_line_text[0] in dialogue_starters:
            blockquote_score -= 3  # Strong negative: dialogue, not blockquote
        
        # === DECISION ===
        # Threshold: need at least 5 points (or 8 if LLM disagrees) to be considered a blockquote
        return blockquote_score >= _blockquote_threshold
    
    def _analyze_right_margin_indent(self, lines: List[dict]) -> int:
        """
        Analyze if lines have right margin indentation (end earlier than body text).
        
        Returns a score:
        - 0: No right indentation
        - 1: Slight right indentation
        - 2: Clear right indentation
        - 3: Strong right indentation (both margins clearly indented)
        """
        if not lines:
            return 0
        
        # Use the analyzed right margin from document, or fall back to 85% of page width
        if hasattr(self, 'right_margin_normal') and self.right_margin_normal:
            typical_right_margin = self.right_margin_normal
        else:
            # Fallback: calculate from page width
            page_width = 612.0  # Default US Letter width
            if hasattr(self, 'doc') and self.doc and len(self.doc) > 0:
                page_width = self.doc[0].rect.width
            typical_right_margin = page_width * 0.85
        
        # Get right edge positions for all lines
        right_positions = []
        for line in lines:
            if not line.get("spans"):
                continue
            # Get the rightmost position of the last span
            last_span = line["spans"][-1]
            right_x = last_span["bbox"][2]
            right_positions.append(right_x)
        
        if not right_positions:
            return 0
        
        # Calculate average right position
        avg_right = sum(right_positions) / len(right_positions)
        max_right = max(right_positions)
        
        # How much shorter are these lines compared to typical body text?
        right_indent = typical_right_margin - max_right
        
        # Score based on right indentation
        if right_indent > 50:  # Strong right indent (> 50pt)
            return 3
        elif right_indent > 30:  # Clear right indent (> 30pt)
            return 2
        elif right_indent > 15:  # Slight right indent (> 15pt)
            return 1
        
        return 0
    
    def _get_group_left_indent(self, lines: List[dict]) -> float:
        """
        Get the left indentation amount for a group of lines.
        Returns the difference between the group's left margin and the document's normal margin.
        """
        if not lines:
            return 0.0
        
        # Get leftmost position in the group
        left_positions = []
        for line in lines:
            if line.get("spans") and len(line["spans"]) > 0:
                left_x = line["spans"][0]["bbox"][0]
                left_positions.append(left_x)
        
        if not left_positions:
            return 0.0
        
        min_left = min(left_positions)
        
        # Compare to normal margin
        if hasattr(self, 'left_margin_normal'):
            return min_left - self.left_margin_normal
        
        return 0.0

    def _get_group_bbox(self, lines: List[dict]) -> Optional[Tuple[float, float, float, float]]:
        """
        Get the bounding box (x0, y0, x1, y1) for a group of lines.
        Used for matching against LLM structure hints.
        
        Returns:
            Tuple (x0, y0, x1, y1) or None if no valid positions found
        """
        if not lines:
            return None
        
        x0_vals = []
        y0_vals = []
        x1_vals = []
        y1_vals = []
        
        for line in lines:
            if line.get("spans") and len(line["spans"]) > 0:
                # First span for left edge
                first_span = line["spans"][0]
                x0_vals.append(first_span["bbox"][0])
                y0_vals.append(first_span["bbox"][1])
                
                # Last span for right edge
                last_span = line["spans"][-1]
                x1_vals.append(last_span["bbox"][2])
                y1_vals.append(last_span["bbox"][3])
        
        if not x0_vals:
            return None
        
        return (min(x0_vals), min(y0_vals), max(x1_vals), max(y1_vals))

    def _format_mixed_indent_as_paragraphs(self, lines: List[dict], line_texts: List[str],
                                       pattern: Dict, css_class: str, top_margin_class: str, page_number: str, fmt_classes: str = "") -> List[str]:
        """
        Format paragraph with mixed indentation (some lines indented mid-paragraph).
        Returns a LIST of paragraph strings to avoid using <br> tags.
        """
        body_x = pattern['body_x']
        x_positions = pattern['x_positions']
        tolerance = self.indent_handler.tolerance
        
        # Group consecutive lines with same indent level
        groups = []
        current_group = []
        current_indent = 0
        
        for i, text in enumerate(line_texts):
            line_x = x_positions[i]
            line_indent = line_x - body_x
            
            # Check if indent changed significantly
            if current_group and abs(line_indent - current_indent) > tolerance:
                # Save current group and start new one
                groups.append((current_indent, current_group))
                current_group = [text]
                current_indent = line_indent
            else:
                current_group.append(text)
                current_indent = line_indent
        
        # Add final group
        if current_group:
            groups.append((current_indent, current_group))
        
        # Format groups as separate paragraphs
        result_parts = []
        for idx, (indent, group_texts) in enumerate(groups):
            # Dehyphenate within group
            group_content = self._dehyphenate_text(group_texts)
            group_content = group_content.replace('  ', ' ')
            
            # Apply margin only to the first group
            p_margin = top_margin_class if idx == 0 else "pt-0"
            
            style_class = ""
            if abs(indent) > tolerance:
                indent_em = abs(indent) / 12.0
                suffix = self._get_indent_suffix(indent_em)
                
                if indent > 0:
                     # Use ti-N (text-indent) instead of pl-N (padding-left)
                     # to avoid shifting entire paragraph right
                     style_class = f'ti-{suffix}'
                else:
                     style_class = f'ml-neg-{suffix}'
            
            result_parts.append(f'<p class="{css_class} {p_margin} {style_class} {fmt_classes}" data-page="{page_number}">{group_content}</p>')
            
        return result_parts

    def _extract_with_semantic_tagging(self, page: fitz.Page, page_num: int, 
                                      html_parts: List[str]) -> str:
        """
        Extract text using YOLO semantic tagging for proper document structure.
        
        Args:
            page: PyMuPDF page object
            page_num: Page number
            html_parts: List to append HTML parts to (with page anchor already added)
            
        Returns:
            Complete HTML string
        """
        page_height = page.rect.height
        
        # Detect document structure using YOLO
        elements = self.semantic_processor.detect_document_structure(page, page_num)
        
        # Apply header/footer filtering to elements before semantic processing
        # This ensures headers/footers are removed even if YOLO doesn't classify them as 'abandon'
        if self.header_footer_detector:
            filtered_elements = []
            for elem in elements:
                bbox = elem.get('bbox')
                if not bbox:
                    filtered_elements.append(elem)
                    continue
                
                # Extract text from bbox to check against header/footer patterns
                rect = page.rect & fitz.Rect(bbox)  # Clip to page bounds
                text = page.get_text("text", clip=rect).strip()
                
                # Check if this element should be removed as header/footer
                if text and self.header_footer_detector.should_remove(
                    text, bbox, page_height, page=page, page_num=page_num
                ):
                    # Skip this element - it's a header or footer
                    continue
                
                filtered_elements.append(elem)
            
            elements = filtered_elements
        
        # Detect list items
        elements = self.semantic_processor.detect_list_structure(elements, page)
        
        # Generate semantic HTML
        semantic_html = self.semantic_processor.generate_semantic_html(
            elements, page, page_num, self.page_number_extractor
        )
        
        html_parts.append(semantic_html)
        
        return '\n'.join(html_parts)

    # ------------------------------------------------------------------
    # Block-level formatting detection (alignment, font-size, spacing)
    # ------------------------------------------------------------------

    def _detect_block_alignment(self, block: dict, page_width: float) -> str:
        """
        Detect text alignment of a block using geometric analysis of line positions.

        Returns: 'left', 'center', 'right', or 'justify'
        """
        lines = block.get("lines", [])
        if not lines:
            return "left"

        # Collect left-edge and right-edge x positions for each line
        lefts = []
        rights = []
        for line in lines:
            spans = line.get("spans", [])
            if not spans:
                continue
            lefts.append(spans[0]["bbox"][0])
            rights.append(spans[-1]["bbox"][2])

        if not lefts:
            return "left"

        n = len(lefts)

        # Variance of left edges and right edges
        left_var = max(lefts) - min(lefts)
        right_var = max(rights) - min(rights)

        # Average positions
        avg_left = sum(lefts) / n
        avg_right = sum(rights) / n
        avg_center = (avg_left + avg_right) / 2.0
        page_center = page_width / 2.0

        # For single-line blocks, use position relative to page
        if n == 1:
            center_offset = abs(avg_center - page_center)
            left_margin = avg_left
            right_margin = page_width - avg_right
            margin_diff = abs(left_margin - right_margin)

            # Centered if margins are roughly equal and text doesn't fill the line
            text_width = avg_right - avg_left
            if text_width < page_width * 0.75 and margin_diff < page_width * 0.08:
                return "center"
            if left_margin > page_width * 0.5:
                return "right"
            return "left"

        # Multi-line blocks
        # Justify: both left and right edges are consistent (small variance)
        if left_var < 8 and right_var < 12:
            return "justify"

        # Center: left edges vary but centers are consistent
        centers = [(l + r) / 2.0 for l, r in zip(lefts, rights)]
        center_var = max(centers) - min(centers)
        if center_var < 10 and left_var > 8:
            return "center"

        # Right: right edges consistent, left edges vary
        if right_var < 8 and left_var > 15:
            return "right"

        # Default: left-aligned or justified
        if left_var < 8:
            return "left"

        return "left"

    def _get_block_font_size_class(self, block: dict) -> str:
        """
        Determine the relative font-size class for a block compared to the body text.

        Returns: 'xsmall', 'small', 'normal', 'large', 'xlarge'
        """
        lines = block.get("lines", [])
        if not lines:
            return "normal"

        common_size = 12.0
        if hasattr(self, 'section_detector') and self.section_detector:
            common_size = self.section_detector.common_font_size or 12.0

        total_size = 0.0
        total_chars = 0
        for line in lines:
            for span in line.get("spans", []):
                text = span.get("text", "")
                if not text.strip():
                    continue
                sz = span.get("size", common_size)
                length = len(text)
                total_size += sz * length
                total_chars += length

        if total_chars == 0:
            return "normal"

        avg_size = total_size / total_chars
        ratio = avg_size / common_size

        if ratio >= 1.8:
            return "xlarge"
        if ratio >= 1.25:
            return "large"
        if ratio <= 0.72:
            return "xsmall"
        if ratio <= 0.88:
            return "small"
        return "normal"

    def _detect_block_letter_spacing(self, block: dict) -> str:
        """
        Heuristic: detect if a block uses wide letter spacing.
        Checks the ratio of total text width to character count.

        Returns: 'normal', 'wide', or 'tight'
        """
        lines = block.get("lines", [])
        if not lines:
            return "normal"

        total_width = 0.0
        total_chars = 0
        avg_font_size = 0.0
        font_size_sum = 0.0
        for line in lines:
            for span in line.get("spans", []):
                text = span.get("text", "")
                stripped = text.strip()
                if not stripped:
                    continue
                bbox = span.get("bbox")
                if bbox and len(bbox) == 4:
                    span_width = bbox[2] - bbox[0]
                    char_count = len(stripped)
                    total_width += span_width
                    total_chars += char_count
                    font_size_sum += span.get("size", 12) * char_count

        if total_chars < 3:
            return "normal"

        avg_font_size = font_size_sum / total_chars
        avg_char_width = total_width / total_chars

        # Typical char width is ~0.5-0.6 of font size for proportional fonts
        # Wide letter spacing pushes this above 0.75
        ratio = avg_char_width / avg_font_size if avg_font_size > 0 else 0.5
        if ratio > 0.80:
            return "wide"
        if ratio < 0.35:
            return "tight"
        return "normal"

    def _classify_block_formatting_with_llm(self, block: dict, page_width: float) -> Optional[Dict]:
        """
        Use LLM to classify the visual formatting of a text block.
        Combines geometric heuristics with LLM vision for reliable results.

        Returns a dict with alignment, font_size_class, letter_spacing, etc.
        """
        if not (self.llm_advisor and self.llm_advisor.is_available):
            return None

        block_bbox = block.get("bbox")
        if not block_bbox:
            return None

        text = ''.join(
            span["text"] for line in block.get("lines", []) for span in line.get("spans", [])
        )[:400]
        if not text.strip():
            return None

        # Get font metrics
        avg_font_size = 12.0
        total_sz = 0.0
        total_ch = 0
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                t = span.get("text", "")
                if t.strip():
                    total_sz += span.get("size", 12) * len(t)
                    total_ch += len(t)
        if total_ch:
            avg_font_size = total_sz / total_ch

        common_size = 12.0
        if hasattr(self, 'section_detector') and self.section_detector:
            common_size = self.section_detector.common_font_size or 12.0

        return self.llm_advisor.classify_block_formatting(
            self.doc,
            self._current_page_num,
            block_bbox,
            text,
            font_size=avg_font_size,
            common_font_size=common_size,
            context=f"page_width={page_width:.0f}pt"
        )

    def _get_formatting_css_classes(self, block: dict, page_width: float) -> str:
        """
        Get CSS classes for a block's formatting (alignment, font-size, letter-spacing).
        Uses LLM when available, falls back to geometric heuristics.

        Returns a space-separated string of CSS classes (may be empty).
        """
        classes = []

        # --- Geometric heuristics first (fast, free) ---
        geo_alignment = self._detect_block_alignment(block, page_width)
        geo_font_size = self._get_block_font_size_class(block)
        geo_letter_spacing = self._detect_block_letter_spacing(block)

        # --- LLM override (expensive, more accurate) ---
        llm_fmt = self._classify_block_formatting_with_llm(block, page_width)

        alignment = geo_alignment
        font_size_cls = geo_font_size
        letter_spacing = geo_letter_spacing
        specials = []

        if llm_fmt and llm_fmt.get("confidence", 0) >= 0.55:
            alignment = llm_fmt.get("alignment", alignment)
            font_size_cls = llm_fmt.get("font_size_class", font_size_cls)
            letter_spacing = llm_fmt.get("letter_spacing", letter_spacing)
            specials = llm_fmt.get("special", [])

            if alignment != geo_alignment:
                print(f"  [LLM-FMT] Alignment override: {geo_alignment} -> {alignment}")
            if font_size_cls != geo_font_size:
                print(f"  [LLM-FMT] Font-size override: {geo_font_size} -> {font_size_cls}")
        elif llm_fmt is None:
            # No LLM — trust geometry but be conservative about center
            # Only apply center if geometric detection is confident
            pass

        # Build CSS classes
        if alignment == "center":
            classes.append("text-center")
        elif alignment == "right":
            classes.append("text-right")
        # left and justify are defaults, no class needed

        if font_size_cls == "xlarge":
            classes.append("fs-xlarge")
        elif font_size_cls == "large":
            classes.append("fs-large")
        elif font_size_cls == "small":
            classes.append("fs-small")
        elif font_size_cls == "xsmall":
            classes.append("fs-xsmall")

        if letter_spacing == "wide":
            classes.append("ls-wide")
        elif letter_spacing == "tight":
            classes.append("ls-tight")

        if "allcaps" in specials:
            classes.append("allcaps")
        if "smallcaps" in specials:
            classes.append("small-caps")
        if "dropcap" in specials:
            classes.append("dropcap")

        return " ".join(classes)

    def _calculate_line_baseline(self, line: dict) -> float:
        """
        Calculate the baseline position for a line of text.
        The baseline is the bottom position of normal-sized text (excluding scripts).
        
        Args:
            line: Line dictionary from PyMuPDF
            
        Returns:
            Baseline Y position in points
        """
        if not line.get("spans"):
            return 0.0
        
        # Collect bottom positions and font sizes
        span_data = []
        for span in line["spans"]:
            bbox = span.get("bbox", [0, 0, 0, 0])
            y_bottom = bbox[3]
            font_size = span.get("size", 12)
            span_data.append((y_bottom, font_size))
        
        if not span_data:
            return 0.0
        
        # Filter: only consider spans with "normal" font size (>= 10pt)
        # This excludes super/subscripts from baseline calculation
        normal_spans = [(y, size) for y, size in span_data if size >= 10]
        
        if not normal_spans:
            # If all text is small, use all spans
            normal_spans = span_data
        
        # Get bottom positions of normal-sized text
        baselines = [y for y, size in normal_spans]
        
        if not baselines:
            return 0.0
        
        # Return the median (most common baseline)
        baselines.sort()
        mid = len(baselines) // 2
        if len(baselines) % 2 == 0:
            return (baselines[mid - 1] + baselines[mid]) / 2
        else:
            return baselines[mid]
    
    def _detect_script_from_baseline(self, span: dict, line_baseline: float) -> str:
        """
        Detect if text is superscript or subscript based on baseline position AND font size.
        
        Args:
            span: Span dictionary from PyMuPDF
            line_baseline: The baseline position of the line
            
        Returns:
            'superscript', 'subscript', or 'normal'
        """
        bbox = span.get("bbox", [0, 0, 0, 0])
        span_bottom = bbox[3]
        span_top = bbox[1]
        span_height = bbox[3] - bbox[1]
        font_size = span.get("size", 12)
        text = span.get("text", "").strip()
        
        # Skip empty text
        if not text:
            return 'normal'
        
        # Calculate vertical offset from baseline
        offset = line_baseline - span_bottom
        
        # CRITICAL: True super/subscripts must be SMALLER than normal text
        # Typical super/subscripts are 60-80% of normal text size
        # If font size is >= 10pt, it's likely normal text, not a script
        if font_size >= 10:
            return 'normal'
        
        # For small text (< 10pt), check position
        # Threshold: if offset is more than 30% of font size, it's a script
        threshold = font_size * 0.3
        
        # Superscript: span bottom is significantly above the baseline
        if offset > threshold:
            return 'superscript'
        
        # Subscript: span bottom is significantly below the baseline
        if offset < -threshold:
            return 'subscript'
        
        # Additional check: if text is very small and positioned differently
        # This catches edge cases where baseline might not be perfectly calculated
        if font_size < 8:  # Very small text
            # Check if it's a single character or short text (typical for scripts)
            if len(text) <= 3:
                # If there's any significant offset, it's likely a script
                if abs(offset) > font_size * 0.15:
                    return 'superscript' if offset > 0 else 'subscript'
        
        return 'normal'
    
    def extract_images(self, page_num: int) -> List[Dict]:
        """
        Extract images from a page with correct colors.
        
        Uses ReliableImageExtractor which renders images directly from the page,
        ensuring they appear exactly as they would in a PDF viewer. This eliminates
        all color inversion issues that occur with raw image extraction.
        
        PERFORMANCE: Results are cached to avoid redundant extraction.
        
        Args:
            page_num: Zero-indexed page number
            
        Returns:
            List of image dictionaries with keys: id, bbox, xref, width, height,
            display_width, display_height
        """
        # Check cache first for performance (thread-safe)
        cache_key = f"images_{page_num}"
        with self._page_cache_lock:
            if cache_key in self._page_structure_cache:
                return self._page_structure_cache[cache_key]
        
        # Use reliable extractor to get images exactly as they appear in PDF
        extracted_images = self.image_extractor.extract_page_images(page_num)
        
        # Store in images_data for later saving (thread-safe)
        with self._images_data_lock:
            for img in extracted_images:
                self.images_data[img['id']] = {
                    'bytes': img['bytes'],
                    'ext': img['ext'],
                    'base64': img['base64']
                }
        
        # Cache the result (thread-safe)
        with self._page_cache_lock:
            self._page_structure_cache[cache_key] = extracted_images
        
        return extracted_images
    
    def extract_images_batch(self, page_nums: List[int]) -> Dict[int, List[Dict]]:
        """
        Extract images from multiple pages in batch for better performance.
        
        PERFORMANCE OPTIMIZATION: Batch processing reduces overhead and can be parallelized.
        
        Args:
            page_nums: List of page numbers to extract images from
            
        Returns:
            Dictionary mapping page_num -> list of image dictionaries
        """
        from concurrent.futures import ThreadPoolExecutor

        results = {}
        max_workers = self._resolve_parallel_workers(len(page_nums), purpose="io")

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_page = {
                executor.submit(self.extract_images, page_num): page_num
                for page_num in page_nums
            }

            for future in future_to_page:
                page_num = future_to_page[future]
                try:
                    results[page_num] = future.result()
                except Exception as e:
                    logger.warning("Image extraction failed for page %s: %s", page_num, e)
                    results[page_num] = []

        return results
    
    def _detect_color_inversion(self, img: 'Image.Image') -> bool:
        """
        Detect if an image has inverted colors (negative) using robust computer vision techniques.
        
        This method uses multiple advanced techniques:
        1. Edge detection to find content
        2. Local contrast analysis
        3. Background vs foreground brightness comparison
        4. Otsu's thresholding for automatic threshold detection
        5. Connected components analysis
        
        Args:
            img: PIL Image object
            
        Returns:
            True if image appears to be color-inverted (negative)
        """
        try:
            import cv2
            import numpy as np
            
            # Convert PIL to OpenCV format
            img_array = np.array(img)
            
            # Convert to grayscale if needed
            if len(img_array.shape) == 3:
                if img_array.shape[2] == 4:  # RGBA
                    gray = cv2.cvtColor(img_array, cv2.COLOR_RGBA2GRAY)
                else:  # RGB
                    gray = cv2.cvtColor(img_array, cv2.COLOR_RGB2GRAY)
            else:
                gray = img_array
            
            # Skip very small images (likely icons or decorations)
            h, w = gray.shape
            if h * w < 1000:  # Less than ~32x32 pixels
                return False
            
            # METHOD 1: Otsu's Thresholding + Background Detection
            # Otsu's method automatically finds the optimal threshold
            # For normal images: background is bright (255), foreground is dark (0)
            # For inverted images: background is dark (0), foreground is bright (255)
            
            _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            
            # Count white and black pixels in binary image
            white_pixels = np.sum(binary == 255)
            black_pixels = np.sum(binary == 0)
            total_pixels = white_pixels + black_pixels
            
            white_ratio = white_pixels / total_pixels
            black_ratio = black_pixels / total_pixels
            
            # Calculate mean brightness of original image
            mean_brightness = np.mean(gray)
            
            # METHOD 2: Edge Detection + Brightness Analysis
            # Edges should be dark-to-light transitions in normal images
            # In inverted images, edges are light-to-dark
            
            # Apply Gaussian blur to reduce noise
            blurred = cv2.GaussianBlur(gray, (5, 5), 0)
            
            # Detect edges using Canny
            edges = cv2.Canny(blurred, 50, 150)
            
            # Get brightness of pixels near edges
            kernel = np.ones((3, 3), np.uint8)
            edge_dilated = cv2.dilate(edges, kernel, iterations=1)
            edge_pixels = gray[edge_dilated > 0]
            
            if len(edge_pixels) > 0:
                edge_mean = np.mean(edge_pixels)
            else:
                edge_mean = mean_brightness
            
            # METHOD 3: Corner Detection
            # Corners/features should be darker than background in normal images
            corners = cv2.goodFeaturesToTrack(gray, maxCorners=100, qualityLevel=0.01, minDistance=10)
            
            if corners is not None and len(corners) > 10:
                corner_brightness = []
                for corner in corners:
                    x, y = corner.ravel()
                    x, y = int(x), int(y)
                    if 0 <= y < h and 0 <= x < w:
                        corner_brightness.append(gray[y, x])
                
                if corner_brightness:
                    corner_mean = np.mean(corner_brightness)
                else:
                    corner_mean = mean_brightness
            else:
                corner_mean = mean_brightness
            
            # METHOD 4: Local Binary Pattern Analysis
            # Check if the image has more dark-on-light or light-on-dark patterns
            
            # Sample multiple regions
            sample_size = min(50, h // 4, w // 4)
            if sample_size < 10:
                sample_size = min(h, w) // 2
            
            dark_on_light_count = 0
            light_on_dark_count = 0
            
            # Sample 20 random regions
            np.random.seed(42)  # For reproducibility
            for _ in range(min(20, (h // sample_size) * (w // sample_size))):
                y = np.random.randint(0, max(1, h - sample_size))
                x = np.random.randint(0, max(1, w - sample_size))
                
                region = gray[y:y+sample_size, x:x+sample_size]
                if region.size == 0:
                    continue
                
                region_mean = np.mean(region)
                region_std = np.std(region)
                
                # Skip uniform regions
                if region_std < 10:
                    continue
                
                # Count dark and bright pixels
                dark_pixels_region = np.sum(region < region_mean)
                bright_pixels_region = np.sum(region >= region_mean)
                
                # Determine pattern
                if region_mean > 128:  # Light background
                    if dark_pixels_region > bright_pixels_region * 0.3:
                        dark_on_light_count += 1
                else:  # Dark background
                    if bright_pixels_region > dark_pixels_region * 0.3:
                        light_on_dark_count += 1
            
            # SCORING SYSTEM
            inversion_score = 0
            reasons = []
            
            # Score 1: Overall brightness (most reliable)
            if mean_brightness < 50:
                inversion_score += 3
                reasons.append(f"extreme_dark(mean={mean_brightness:.1f})")
            elif mean_brightness < 70:
                inversion_score += 2
                reasons.append(f"very_dark(mean={mean_brightness:.1f})")
            elif mean_brightness > 220:
                inversion_score += 3
                reasons.append(f"extreme_bright(mean={mean_brightness:.1f})")
            elif mean_brightness > 200:
                inversion_score += 2
                reasons.append(f"very_bright(mean={mean_brightness:.1f})")
            
            # Score 2: Binary threshold analysis
            # Normal images: more white (background) than black (text/content)
            # Inverted images: more black (background) than white (text/content)
            if black_ratio > 0.75 and mean_brightness < 100:
                inversion_score += 2
                reasons.append(f"black_dominant={black_ratio:.2%}")
            elif white_ratio > 0.75 and mean_brightness > 180:
                inversion_score += 2
                reasons.append(f"white_dominant={white_ratio:.2%}")
            
            # Score 3: Edge brightness
            # In normal images, edges are darker than average
            # In inverted images, edges are brighter than average
            if edge_mean < mean_brightness - 20:
                # Edges darker than average = normal
                inversion_score -= 1
                reasons.append(f"edges_normal")
            elif edge_mean > mean_brightness + 20:
                # Edges brighter than average = inverted
                inversion_score += 1
                reasons.append(f"edges_bright")
            
            # Score 4: Corner/feature brightness
            # Features should be darker than background in normal images
            if corner_mean < mean_brightness - 30:
                # Features darker = normal
                inversion_score -= 1
                reasons.append(f"features_normal")
            elif corner_mean > mean_brightness + 30:
                # Features brighter = inverted
                inversion_score += 1
                reasons.append(f"features_bright")
            
            # Score 5: Pattern analysis
            if dark_on_light_count > light_on_dark_count * 2:
                # More dark-on-light patterns = normal
                inversion_score -= 1
                reasons.append(f"pattern_normal({dark_on_light_count}vs{light_on_dark_count})")
            elif light_on_dark_count > dark_on_light_count * 2:
                # More light-on-dark patterns = inverted
                inversion_score += 2
                reasons.append(f"pattern_inverted({light_on_dark_count}vs{dark_on_light_count})")
            
            # Score 6: Histogram analysis
            hist = cv2.calcHist([gray], [0], None, [256], [0, 256])
            hist = hist.flatten()
            
            # Find peaks in histogram
            dark_peak = np.sum(hist[0:50])
            mid_peak = np.sum(hist[100:156])
            bright_peak = np.sum(hist[206:256])
            
            total_hist = np.sum(hist)
            dark_peak_ratio = dark_peak / total_hist
            bright_peak_ratio = bright_peak / total_hist
            
            if dark_peak_ratio > 0.60:
                inversion_score += 2
                reasons.append(f"dark_peak={dark_peak_ratio:.2%}")
            elif bright_peak_ratio > 0.60:
                inversion_score += 2
                reasons.append(f"bright_peak={bright_peak_ratio:.2%}")
            
            # DECISION LOGIC
            # High confidence: score >= 5
            # Medium confidence: score >= 4
            # Low confidence: score >= 3
            # Normal: score < 3
            
            # Additional safety check for mid-range brightness (70-180)
            # Require higher confidence score to avoid false positives
            if 70 <= mean_brightness <= 180:
                # Mid-range brightness - be more conservative
                # Only invert if we have strong evidence (score >= 5)
                # OR if we have medium evidence (score >= 4) AND strong supporting signals
                if inversion_score >= 5:
                    is_inverted = True
                elif inversion_score >= 4:
                    # Check for strong supporting signals
                    has_strong_support = (
                        'edges_bright' in reasons and 'features_bright' in reasons
                    ) or (
                        'pattern_inverted' in str(reasons) and 'dark_peak' in str(reasons)
                    )
                    is_inverted = has_strong_support
                else:
                    is_inverted = False
            else:
                # Extreme brightness range - use standard threshold
                is_inverted = inversion_score >= 3
            
            if is_inverted and reasons:
                print(f"    [DETECT] Inversion score={inversion_score}, signals: {', '.join(reasons)}")
            elif inversion_score >= 2:
                print(f"    [MAYBE] Low confidence score={inversion_score}, signals: {', '.join(reasons)}")
            
            return is_inverted
            
        except Exception as e:
            # If OpenCV analysis fails, fall back to simple brightness check
            print(f"    [WARN] CV detection failed: {e}, using fallback")
            try:
                import numpy as np
                pixels = np.array(img.convert('L'))
                mean_brightness = np.mean(pixels)
                
                # Simple fallback: very dark or very bright = inverted
                return mean_brightness < 40 or mean_brightness > 220
            except:
                return False
    
    def _fix_image_orientation(self, image_bytes: bytes, image_ext: str, page: fitz.Page, xref: int) -> bytes:
        """
        Fix inverted images (color inversion, not orientation).
        Some PDFs store images with inverted colors (like a negative) and use the Decode array
        to tell the viewer to invert them back. We need to detect and fix this.
        
        Args:
            image_bytes: Original image bytes
            image_ext: Image extension (png, jpg, etc.)
            page: PyMuPDF page object
            xref: Image xref number
            
        Returns:
            Corrected image bytes
        """
        try:
            from PIL import Image, ImageOps
            import io
            
            # Load image with PIL
            img = Image.open(io.BytesIO(image_bytes))
            
            # Check EXIF orientation tag (for JPEG images)
            if image_ext.lower() in ['jpg', 'jpeg']:
                try:
                    # Auto-orient based on EXIF data
                    img = ImageOps.exif_transpose(img)
                except:
                    pass
            
            # Check for color inversion in the PDF's Decode array
            needs_color_inversion = False
            
            try:
                # Get the image object from PDF
                img_obj = self.doc.xref_object(xref)
                
                # Check for Decode array which indicates color inversion
                if "/Decode" in img_obj:
                    # Decode array format:
                    # For grayscale: [1 0] means colors are inverted (white->black, black->white)
                    # For RGB: [1 0 1 0 1 0] means all channels inverted
                    # Normal would be [0 1] or [0 1 0 1 0 1]
                    
                    decode_match = re.search(r'/Decode\s*\[([\d\s\.]+)\]', img_obj)
                    if decode_match:
                        decode_values = [float(x) for x in decode_match.group(1).split()]
                        
                        # Check if colors are inverted
                        # Pattern: first value = 1, second value = 0 indicates inversion
                        if len(decode_values) >= 2:
                            # For grayscale or first channel of RGB
                            if decode_values[0] == 1.0 and decode_values[1] == 0.0:
                                needs_color_inversion = True
                                print(f"  [INVERT] Color inversion detected in Decode array: {decode_values}")
                        
                        # Additional check for RGB - all channels should be inverted
                        if len(decode_values) == 6:
                            # Check if all three channels are inverted [1 0 1 0 1 0]
                            if (decode_values[0] == 1.0 and decode_values[1] == 0.0 and
                                decode_values[2] == 1.0 and decode_values[3] == 0.0 and
                                decode_values[4] == 1.0 and decode_values[5] == 0.0):
                                needs_color_inversion = True
                                print(f"  [INVERT] RGB color inversion detected: {decode_values}")
                else:
                    # No Decode array - check if image looks inverted using pixel analysis
                    # This catches images that are stored inverted without metadata
                    needs_color_inversion = self._detect_color_inversion(img)
                    if needs_color_inversion:
                        print(f"  [INVERT] Color inversion detected via pixel analysis (xref={xref})")
                
            except Exception as e:
                print(f"  Warning: Could not check Decode array: {e}")
            
            # Apply color inversion if needed
            if needs_color_inversion:
                # Invert the image colors (like a negative)
                # ImageOps.invert only works with RGB and L modes
                # Convert to appropriate mode first
                original_mode = img.mode
                
                if img.mode not in ['RGB', 'L']:
                    # Convert to RGB for inversion
                    if img.mode in ['RGBA', 'LA']:
                        # Preserve alpha channel
                        if img.mode == 'RGBA':
                            # Split RGBA
                            r, g, b, a = img.split()
                            rgb = Image.merge('RGB', (r, g, b))
                            rgb_inverted = ImageOps.invert(rgb)
                            r_inv, g_inv, b_inv = rgb_inverted.split()
                            img = Image.merge('RGBA', (r_inv, g_inv, b_inv, a))
                        else:  # LA
                            l, a = img.split()
                            l_inverted = ImageOps.invert(l)
                            img = Image.merge('LA', (l_inverted, a))
                    elif img.mode == 'CMYK':
                        # Convert CMYK to RGB, invert, keep as RGB
                        img = img.convert('RGB')
                        img = ImageOps.invert(img)
                    elif img.mode in ['P', '1']:
                        # Convert palette/binary to RGB
                        img = img.convert('RGB')
                        img = ImageOps.invert(img)
                    else:
                        # For any other mode, try converting to RGB
                        img = img.convert('RGB')
                        img = ImageOps.invert(img)
                else:
                    # RGB or L mode - direct inversion
                    img = ImageOps.invert(img)
                
                print(f"  [OK] Applied color inversion (xref={xref}, mode={original_mode})")
            
            # Save corrected image back to bytes
            output = io.BytesIO()
            
            # Preserve format and quality
            if image_ext.lower() in ['jpg', 'jpeg']:
                # Convert to RGB if needed (JPEG doesn't support some modes)
                if img.mode not in ['RGB', 'L']:
                    img = img.convert('RGB')
                img.save(output, format='JPEG', quality=95)
            elif image_ext.lower() == 'png':
                img.save(output, format='PNG')
            else:
                img.save(output, format=image_ext.upper())
            
            return output.getvalue()
            
        except Exception as e:
            # If correction fails, return original image
            print(f"  Warning: Could not fix image colors (xref={xref}): {e}")
            import traceback
            traceback.print_exc()
            return image_bytes

    
    def save_images(self, output_dir: str):
        """Save extracted images to directory using parallel I/O for speed."""
        from concurrent.futures import ThreadPoolExecutor, as_completed

        os.makedirs(output_dir, exist_ok=True)

        items = list(self.images_data.items())
        if not items:
            return

        def _save_one(image_id_data):
            image_id, image_data = image_id_data
            output_path = os.path.join(output_dir, image_id)
            with open(output_path, 'wb') as f:
                f.write(image_data['bytes'])

        max_workers = self._resolve_parallel_workers(len(items), purpose="io")
        saved_count = 0
        failed_count = 0
        total_bytes = sum(len(image_data['bytes']) for _, image_data in items)
        start_time = time.time()

        logger.info(
            "Saving %s extracted images to %s with %s workers",
            len(items),
            output_dir,
            max_workers,
        )

        if len(items) > 4:
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = [executor.submit(_save_one, item) for item in items]
                for future in as_completed(futures):
                    try:
                        future.result()
                        saved_count += 1
                    except Exception as e:
                        failed_count += 1
                        logger.warning("Failed to save extracted image: %s", e)
        else:
            for item in items:
                try:
                    _save_one(item)
                    saved_count += 1
                except Exception as e:
                    failed_count += 1
                    logger.warning("Failed to save extracted image: %s", e)

        elapsed = time.time() - start_time
        logger.info(
            "Saved %s/%s images in %.2fs (%.1f MB written)%s",
            saved_count,
            len(items),
            elapsed,
            total_bytes / (1024 * 1024),
            f", failures={failed_count}" if failed_count else "",
        )
    
    def convert_page_to_html(self, page_num: int, extract_images: bool = True) -> str:
        """
        Convert a single page to HTML.
        
        Args:
            page_num: Page number to convert
            extract_images: Whether to extract and embed images
        """
        # Extract images first if requested
        images = []
        if extract_images:
            images = self.extract_images(page_num)
            
        # Extract text with formatting, weaving in the images
        html_content = self._extract_text_with_formatting(page_num, images)
        
        # Wrap in section
        wrapped_html = f'''
<section>
    {html_content}
</section>
'''
        
        return wrapped_html
    
    def convert_pages_to_html(self, start_page: int = 0, end_page: int = None, 
                             extract_images: bool = True, merge_paragraphs: bool = True,
                             use_parallel: bool = True, max_workers: int = None) -> str:
        """
        Convert multiple pages to HTML with intelligent paragraph merging.
        
        This method processes multiple pages and merges paragraphs that are split
        across page boundaries, ensuring proper paragraph structure in the output.
        
        PERFORMANCE: Supports parallel processing for faster conversion of large PDFs.
        
        Args:
            start_page: Starting page number (0-based, inclusive)
            end_page: Ending page number (0-based, exclusive). None = all pages
            extract_images: Whether to extract and embed images
            merge_paragraphs: Whether to merge paragraphs across page boundaries
            use_parallel: Whether to use parallel processing (default: True for speed)
            max_workers: Maximum number of parallel workers (None = auto-detect CPU count)
            
        Returns:
            Combined HTML with properly merged paragraphs
            
        Raises:
            Exception: If processing is cancelled via cancellation_callback
        """
        if end_page is None:
            end_page = len(self.doc)
        
        # Validate page range
        start_page = max(0, start_page)
        end_page = min(len(self.doc), end_page)
        
        if start_page >= end_page:
            return ""
        
        total_pages = end_page - start_page
        
        # Pre-analyze all pages with LLM for structural hints (if enabled)
        # This batch call processes all pages in parallel, caching results
        # so individual page processing can access hints without waiting
        if self.llm_advisor and self.llm_advisor.is_available:
            if self.progress_callback:
                self.progress_callback(0, total_pages, 'Analyzing page structure with LLM...')
            
            page_nums = list(range(start_page, end_page))
            self.llm_advisor.analyze_pages_batch(
                self.doc, page_nums,
                progress_callback=self.progress_callback
            )
            
            if self.progress_callback:
                self.progress_callback(0, total_pages, 'Starting page conversion...')
        
        # Use parallel processing for documents with >5 pages if enabled
        # (Parallel path includes pre-caching and batch image extraction)
        if use_parallel and total_pages > 3:
            page_htmls = self._convert_pages_parallel(
                start_page, end_page, extract_images, max_workers
            )
        else:
            # Sequential processing for small documents or when parallel is disabled
            page_htmls = self._convert_pages_sequential(
                start_page, end_page, extract_images
            )
        
        # Check for cancellation before merging
        if self.cancellation_callback and self.cancellation_callback():
            raise Exception("Processing cancelled by user")
        
        # Merge paragraphs across pages if requested
        if merge_paragraphs and len(page_htmls) > 1:
            if self.progress_callback:
                # Report that we're at the merging stage (use total as current to indicate completion of page processing)
                self.progress_callback(total_pages, total_pages, 'Merging paragraphs across pages...')
            
            merged_html = self.paragraph_merger.merge_pages_html(page_htmls, self.doc)
        else:
            # Just concatenate without merging
            merged_html = '\n'.join(page_htmls)
        
        # Post-process to merge adjacent <a> tags that may have been split across pages
        merged_html = self._merge_adjacent_link_tags(merged_html)
        
        # Wrap in section
        wrapped_html = f'''
<section>
    {merged_html}
</section>
'''
        
        # Don't report 100% here - let the calling code handle final completion
        # This avoids conflicts with app.py's progress mapping (20-90%)
        
        return wrapped_html
    
    def _convert_pages_sequential(self, start_page: int, end_page: int, 
                                  extract_images: bool) -> list:
        """
        Convert pages sequentially (original method).
        
        PERFORMANCE: Clears per-page caches after processing to manage memory.
        
        Args:
            start_page: Starting page number
            end_page: Ending page number
            extract_images: Whether to extract images
            
        Returns:
            List of HTML strings, one per page
        """
        page_htmls = []
        total = end_page - start_page
        start_time = time.time()
        
        for page_num in range(start_page, end_page):
            # Check for cancellation
            if self.cancellation_callback and self.cancellation_callback():
                raise Exception("Processing cancelled by user")
            
            # Report progress if callback available
            current = page_num - start_page + 1
            if self.progress_callback:
                elapsed = time.time() - start_time
                rate = current / elapsed if elapsed > 0 else 0
                eta = (total - current) / rate if rate > 0 else 0
                self.progress_callback(current, total, 
                    f'Processing page {current}/{total} ({rate:.1f} pages/s, ETA {eta:.0f}s)...')
            
            # Extract images first if requested
            images = []
            if extract_images:
                images = self.extract_images(page_num)
            
            # Extract text with formatting and interleaved images
            html_content = self._extract_text_with_formatting(page_num, images)
            
            page_htmls.append(html_content)
            
            # Clear page text cache for this page to free memory
            # (we won't need the raw text dict again)
            self._clear_page_text_cache(page_num)
        
        elapsed = time.time() - start_time
        logger.info(
            "Converted %s pages sequentially in %.2fs (%.1f pages/s)",
            total,
            elapsed,
            total / elapsed if elapsed > 0 else total,
        )
        
        return page_htmls
    
    def _convert_pages_parallel(self, start_page: int, end_page: int, 
                               extract_images: bool, max_workers: int = None) -> list:
        """
        Convert pages in parallel for faster processing.
        
        PERFORMANCE OPTIMIZATION: Process multiple pages concurrently using threads.
        This can provide 2-4x speedup on multi-core systems.
        
        Strategy:
        1. Process pages directly in parallel chunks
        2. Let per-page caches populate naturally during the worker pass
        3. Clear chunk-local caches after each chunk for memory management
        
        Args:
            start_page: Starting page number
            end_page: Ending page number
            extract_images: Whether to extract images
            max_workers: Maximum number of parallel workers
            
        Returns:
            List of HTML strings, one per page (in correct order)
        """
        from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
        
        total = end_page - start_page
        page_htmls = [None] * total  # Pre-allocate list to maintain order
        completed = 0
        start_time = time.time()

        max_workers = self._resolve_parallel_workers(total, purpose="general", requested=max_workers)
        prefetch_window = self._resolve_prefetch_window(total, max_workers)

        logger.info(
            "Converting %s pages in parallel with %s workers (window=%s)",
            total,
            max_workers,
            prefetch_window,
        )

        next_page = start_page
        future_to_page = {}

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            while next_page < end_page and len(future_to_page) < prefetch_window:
                future_to_page[executor.submit(self._process_single_page, next_page, extract_images)] = next_page
                next_page += 1

            while future_to_page:
                if self.cancellation_callback and self.cancellation_callback():
                    executor.shutdown(wait=False, cancel_futures=True)
                    raise Exception("Processing cancelled by user")

                done, _ = wait(future_to_page, return_when=FIRST_COMPLETED)
                for future in done:
                    page_num = future_to_page.pop(future)
                    try:
                        page_htmls[page_num - start_page] = future.result()
                    except Exception as e:
                        logger.exception("Error processing page %s", page_num)
                        page_htmls[page_num - start_page] = f"<!-- Error processing page {page_num}: {e} -->"
                    finally:
                        completed += 1
                        self._clear_page_text_cache(page_num)

                    if self.progress_callback:
                        elapsed = time.time() - start_time
                        rate = completed / elapsed if elapsed > 0 else 0
                        eta = (total - completed) / rate if rate > 0 else 0
                        self.progress_callback(
                            completed,
                            total,
                            f'Processing pages in parallel: {completed}/{total} ({rate:.1f} pages/s, ETA {eta:.0f}s)...'
                        )

                    while next_page < end_page and len(future_to_page) < prefetch_window:
                        future_to_page[executor.submit(self._process_single_page, next_page, extract_images)] = next_page
                        next_page += 1

        total_elapsed = time.time() - start_time
        logger.info(
            "Parallel conversion complete for %s pages in %.2fs (%.1f pages/s)",
            total,
            total_elapsed,
            total / total_elapsed if total_elapsed > 0 else total,
        )
        
        return page_htmls
    
    def _process_single_page(self, page_num: int, extract_images: bool) -> str:
        """
        Process a single page (thread-safe method for parallel processing).
        
        Uses thread-local storage for per-page state to ensure thread safety.
        Image extraction and page text caching are handled by the caller.
        
        Args:
            page_num: Page number to process
            extract_images: Whether to extract images
            
        Returns:
            HTML content for the page
        """
        # Extract images (will use cache if pre-extracted by batch)
        images = []
        if extract_images:
            images = self.extract_images(page_num)
        
        # Extract text with formatting and interleaved images
        # (_extract_text_with_formatting uses thread-local storage for safety)
        html_content = self._extract_text_with_formatting(page_num, images)
        
        return html_content

    
    def _inject_images_into_html(self, html_content: str, page_num: int, images: List[Dict]) -> str:
        """Inject images into HTML at appropriate positions"""
        if not images:
            return html_content
        
        soup = BeautifulSoup(html_content, 'html.parser')
        page = self.doc[page_num]
        page_height = page.rect.height
        
        # Sort images by Y position
        sorted_images = sorted(
            [img for img in images if img.get('bbox')],
            key=lambda x: x['bbox'][1] if x.get('bbox') else 0
        )
        
        for img in sorted_images:
            bbox = img.get('bbox')
            if not bbox:
                continue
            
            img_y_top = bbox[1]
            xref = img.get('xref')
            width = img.get('display_width') or img.get('width', 0)
            height = img.get('display_height') or img.get('height', 0)
            
            # Create figure element
            figure = soup.new_tag('figure', attrs={
                'class': 'img_container',
                'data-xref': str(xref),
                'data-page': str(page_num)
            })
            
            img_wrapper = soup.new_tag('div', attrs={'class': 'image'})
            
            # Create img tag
            img_id = img.get('id')
            if img_id and img_id in self.images_data:
                img_data = self.images_data[img_id]
                
                # Use file path instead of base64 for cleaner HTML and to ensure color-corrected images are used
                if self.session_id:
                    # Reference the saved image file
                    img_src = f"/extracted_assets/{self.session_id}/images/{img_id}"
                else:
                    # Fallback to base64 if no session_id
                    img_src = f"data:image/{img_data['ext']};base64,{img_data['base64']}"
                
                img_tag = soup.new_tag('img', attrs={
                    'src': img_src,
                    'alt': f'Image from page {page_num + 1}',
                    'data-xref': str(xref),
                    'data-image-id': img_id  # Store image ID for EPUB generation
                })
                if width:
                    img_tag['width'] = str(width)
                if height:
                    img_tag['height'] = str(height)
                
                img_wrapper.append(img_tag)
                figure.append(img_wrapper)
                
                # Find insertion point (after closest paragraph above image)
                all_paragraphs = soup.find_all('p')
                if all_paragraphs:
                    # Insert after last paragraph (simple heuristic)
                    all_paragraphs[-1].insert_after(figure)
                else:
                    soup.append(figure)
        
        return str(soup)
    
    def get_page_list_nav(self) -> str:
        """
        Generate EPUB3 page-list navigation for accessibility.
        
        Returns:
            HTML string for page-list nav element, or empty string if no page numbers extracted
        """
        if self.page_number_extractor:
            return self.page_number_extractor.generate_epub_page_list()
        return ""
    
    def get_page_number(self, page_num: int) -> str:
        """
        Get the actual page number for a PDF page.
        
        Args:
            page_num: PDF page index (0-based)
            
        Returns:
            Actual page number string
        """
        if self.page_number_extractor:
            return self.page_number_extractor.get_page_number(page_num)
        return str(page_num + 1)
