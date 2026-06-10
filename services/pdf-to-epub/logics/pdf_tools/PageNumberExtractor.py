"""
Page Number Extractor for PDF to EPUB Conversion
Extracts actual page numbers from PDF pages (from headers/footers) before they are removed.
Supports various page number formats: Arabic numerals, Roman numerals, custom formats.
"""

import fitz  # PyMuPDF
import logging
import os
import re
from typing import Dict, List, Optional, Tuple
from collections import Counter

logger = logging.getLogger("pdf2epub.processor.page_numbers")


class PageNumberExtractor:
    """
    Extracts actual page numbers that appear on PDF pages.
    Works with YOLO-detected abandon regions (headers/footers) to find page numbers
    before those regions are removed from the content.
    """
    
    # Common page number patterns
    PAGE_NUMBER_PATTERNS = [
        # Simple numbers: "1", "42", "123"
        (r'^\s*(\d+)\s*$', 'arabic'),
        
        # Numbers with decorations: "- 1 -", "• 42 •", "| 123 |"
        (r'^[-–—|·•\s]*(\d+)[-–—|·•\s]*$', 'arabic'),
        
        # Page prefix: "Page 1", "p. 42", "P.123"
        (r'^(?:page|p\.?)\s*(\d+)\s*$', 'arabic'),
        
        # Roman numerals (lowercase): "i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", etc.
        (r'^\s*([ivxlcdm]+)\s*$', 'roman_lower'),
        
        # Roman numerals (uppercase): "I", "II", "III", "IV", "V", etc.
        (r'^\s*([IVXLCDM]+)\s*$', 'roman_upper'),
        
        # Roman with decorations: "- i -", "• III •"
        (r'^[-–—|·•\s]*([ivxlcdm]+)[-–—|·•\s]*$', 'roman_lower'),
        (r'^[-–—|·•\s]*([IVXLCDM]+)[-–—|·•\s]*$', 'roman_upper'),
    ]
    
    def __init__(self, doc: fitz.Document):
        """
        Initialize page number extractor.
        
        Args:
            doc: PyMuPDF document object
        """
        self.doc = doc
        self.page_numbers = {}  # Maps PDF page index -> actual page number string
        self.page_number_format = {}  # Maps PDF page index -> format type

    @staticmethod
    def _resolve_max_workers(total_pages: int) -> int:
        """Choose a bounded worker count that scales with machine size."""
        env_value = os.getenv("PDF2EPUB_PAGE_NUMBER_WORKERS")
        if env_value:
            try:
                return max(1, min(int(env_value), total_pages))
            except ValueError:
                logger.warning("Ignoring invalid PDF2EPUB_PAGE_NUMBER_WORKERS=%s", env_value)

        cpu_count = os.cpu_count() or 4
        if total_pages <= 16:
            return min(total_pages, max(2, cpu_count))
        return min(total_pages, max(4, cpu_count + 2), 16)
    
    def extract_page_number_from_text(self, text: str) -> Optional[Tuple[str, str]]:
        """
        Extract page number from text using pattern matching.
        
        Args:
            text: Text content to search for page number
            
        Returns:
            Tuple of (page_number, format_type) or None if not found
            format_type: 'arabic', 'roman_lower', 'roman_upper'
        """
        text = text.strip()
        
        # Try each pattern
        for pattern, format_type in self.PAGE_NUMBER_PATTERNS:
            match = re.match(pattern, text, re.IGNORECASE if format_type.startswith('roman') else 0)
            if match:
                page_num = match.group(1)
                
                # Validate Roman numerals
                if format_type.startswith('roman'):
                    if self._is_valid_roman(page_num):
                        return (page_num, format_type)
                else:
                    return (page_num, format_type)
        
        return None
    
    def _is_valid_roman(self, text: str) -> bool:
        """
        Validate if text is a valid Roman numeral.
        Prevents false positives like "I" (could be pronoun), "M" (could be initial).
        """
        text_upper = text.upper()
        
        # Must be composed only of valid Roman numeral characters
        if not re.match(r'^[IVXLCDM]+$', text_upper):
            return False
        
        # Single letters are ambiguous (except for specific cases)
        if len(text) == 1:
            # Only accept single letters if they're common page numbers
            return text_upper in ['I', 'V', 'X']
        
        # Try to convert to integer to validate structure
        try:
            self._roman_to_int(text_upper)
            return True
        except ValueError:
            return False
    
    def _roman_to_int(self, roman: str) -> int:
        """Convert Roman numeral to integer."""
        roman_values = {'I': 1, 'V': 5, 'X': 10, 'L': 50, 'C': 100, 'D': 500, 'M': 1000}
        
        roman = roman.upper()
        total = 0
        prev_value = 0
        
        for char in reversed(roman):
            if char not in roman_values:
                raise ValueError(f"Invalid Roman numeral character: {char}")
            
            value = roman_values[char]
            
            if value < prev_value:
                total -= value
            else:
                total += value
            
            prev_value = value
        
        return total
    
    def extract_from_abandon_regions(self, page: fitz.Page, page_num: int, 
                                    yolo_regions: Dict = None) -> Optional[str]:
        """
        Extract page number from abandon regions (headers/footers) detected by YOLO.
        
        Args:
            page: PyMuPDF page object
            page_num: PDF page index (0-based)
            yolo_regions: YOLO-detected regions (from YOLOLayoutDetector)
            
        Returns:
            Actual page number string or None if not found
        """
        page_height = page.rect.height
        page_width = page.rect.width
        
        # Define search regions (header and footer areas)
        search_regions = []
        
        if yolo_regions:
            # Use YOLO-detected abandon regions (headers/footers/page_numbers)
            for region_type in ['header', 'footer', 'page_number']:
                if region_type in yolo_regions:
                    search_regions.extend(yolo_regions[region_type])
        
        # Fallback: use position-based regions if no YOLO regions
        if not search_regions:
            # Top 10% and bottom 10% of page
            search_regions = [
                (0, 0, page_width, page_height * 0.10),  # Header
                (0, page_height * 0.90, page_width, page_height)  # Footer
            ]
        
        # Extract text from search regions
        candidates = []
        
        for region_bbox in search_regions:
            rect = fitz.Rect(region_bbox)
            
            # Get text blocks in this region
            blocks = page.get_text("dict", clip=rect)["blocks"]
            
            for block in blocks:
                if block.get("type") != 0:  # Skip non-text blocks
                    continue
                
                # Extract text from block
                text_parts = []
                for line in block.get("lines", []):
                    line_text = ''.join(span["text"] for span in line["spans"])
                    text_parts.append(line_text.strip())
                
                full_text = ' '.join(text_parts).strip()
                
                if not full_text:
                    continue
                
                # Try to extract page number
                result = self.extract_page_number_from_text(full_text)
                if result:
                    page_num_str, format_type = result
                    
                    # Calculate confidence based on position and size
                    bbox = block["bbox"]
                    y_center = (bbox[1] + bbox[3]) / 2
                    
                    # Prefer page numbers at extreme top or bottom
                    if y_center < page_height * 0.08 or y_center > page_height * 0.92:
                        confidence = 1.0
                    else:
                        confidence = 0.7
                    
                    candidates.append({
                        'page_number': page_num_str,
                        'format': format_type,
                        'confidence': confidence,
                        'text': full_text,
                        'bbox': bbox
                    })
        
        # Select best candidate
        if candidates:
            # Sort by confidence
            candidates.sort(key=lambda x: x['confidence'], reverse=True)
            best = candidates[0]
            
            # Store the page number
            self.page_numbers[page_num] = best['page_number']
            self.page_number_format[page_num] = best['format']
            
            return best['page_number']
        
        return None
    
    def extract_all_page_numbers(self, yolo_detector=None, use_parallel: bool = True, 
                                progress_callback=None) -> Dict[int, str]:
        """
        Extract page numbers from all pages in the document.
        Uses parallel processing for speed while maintaining 100% accuracy.
        
        Args:
            yolo_detector: Optional YOLOLayoutDetector instance for better detection
            use_parallel: If True, use parallel processing (default: True)
            progress_callback: Optional callback function(current, total, message) for progress updates
            
        Returns:
            Dictionary mapping PDF page index -> actual page number string
        """
        from concurrent.futures import ThreadPoolExecutor, as_completed
        import time
        
        total_pages = len(self.doc)
        start_time = time.time()
        
        if not use_parallel or total_pages < 10:
            # Sequential processing for small documents
            return self._extract_sequential(yolo_detector, total_pages, progress_callback)
        
        # Parallel processing for faster extraction
        def extract_single_page(page_num):
            """Extract page number from a single page"""
            try:
                page = self.doc[page_num]
                
                # Get YOLO regions if detector is available
                yolo_regions = None
                if yolo_detector and yolo_detector.model_loaded:
                    yolo_regions = yolo_detector.detect_page_regions(page, page_num)
                
                # Extract page number
                page_number = self.extract_from_abandon_regions(page, page_num, yolo_regions)
                
                if not page_number:
                    # No page number found - use PDF page index as fallback
                    page_number = str(page_num + 1)
                    page_format = 'arabic'
                else:
                    page_format = self.page_number_format.get(page_num, 'arabic')
                
                return page_num, page_number, page_format
            except Exception as e:
                logger.warning("Page number extraction failed for page %s: %s", page_num + 1, e)
                return page_num, str(page_num + 1), 'arabic'
        
        # Process pages in parallel
        max_workers = self._resolve_max_workers(total_pages)
        results = {}
        logger.info(
            "Extracting page numbers for %s pages with %s workers",
            total_pages,
            max_workers,
        )
        
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_page = {executor.submit(extract_single_page, i): i for i in range(total_pages)}
            
            completed = 0
            for future in as_completed(future_to_page):
                page_num, page_number, page_format = future.result()
                results[page_num] = (page_number, page_format)
                completed += 1
                
                # Call progress callback if provided
                if progress_callback:
                    progress_callback(completed, total_pages, f'Extracting page numbers: {completed}/{total_pages}')
        
        # Store results in order
        for page_num in sorted(results.keys()):
            page_number, page_format = results[page_num]
            self.page_numbers[page_num] = page_number
            self.page_number_format[page_num] = page_format
        
        elapsed = time.time() - start_time
        logger.info(
            "Extracted page numbers for %s pages in %.2fs (%.1f pages/s)",
            total_pages,
            elapsed,
            total_pages / elapsed if elapsed > 0 else total_pages,
        )
        
        return self.page_numbers
    
    def _extract_sequential(self, yolo_detector, total_pages: int, progress_callback=None) -> Dict[int, str]:
        """Sequential extraction for small documents or when parallel is disabled"""
        for page_num in range(total_pages):
            page = self.doc[page_num]
            
            # Get YOLO regions if detector is available
            yolo_regions = None
            if yolo_detector and yolo_detector.model_loaded:
                yolo_regions = yolo_detector.detect_page_regions(page, page_num)
            
            # Extract page number
            page_number = self.extract_from_abandon_regions(page, page_num, yolo_regions)
            
            if not page_number:
                # No page number found - use PDF page index as fallback
                self.page_numbers[page_num] = str(page_num + 1)
                self.page_number_format[page_num] = 'arabic'
            
            # Call progress callback if provided
            if progress_callback:
                progress_callback(page_num + 1, total_pages, f'Extracting page numbers: {page_num + 1}/{total_pages}')
        
        return self.page_numbers

    
    def get_page_number(self, page_num: int) -> str:
        """
        Get the actual page number for a PDF page.
        
        Args:
            page_num: PDF page index (0-based)
            
        Returns:
            Actual page number string
        """
        return self.page_numbers.get(page_num, str(page_num + 1))
    
    def get_page_format(self, page_num: int) -> str:
        """
        Get the format type of a page number.
        
        Args:
            page_num: PDF page index (0-based)
            
        Returns:
            Format type: 'arabic', 'roman_lower', 'roman_upper'
        """
        return self.page_number_format.get(page_num, 'arabic')
    
    def generate_epub_page_list(self) -> str:
        """
        Generate EPUB3 page-list navigation for accessibility.
        
        Returns:
            HTML string for page-list nav element
        """
        if not self.page_numbers:
            return ""
        
        # Build page list
        page_list_items = []
        
        for page_num in sorted(self.page_numbers.keys()):
            page_number = self.page_numbers[page_num]
            # Use unique index-based ID for linking
            page_id = f"page-{page_num + 1}"
            
            page_list_items.append(f'    <li><a href="content.xhtml#{page_id}">{page_number}</a></li>')
        
        # Generate page-list nav
        page_list_html = f'''<nav epub:type="page-list" role="doc-pagelist">
  <h2>Page List</h2>
  <ol>
{chr(10).join(page_list_items)}
  </ol>
</nav>'''
        
        return page_list_html
    
    def add_page_anchors_to_html(self, html_content: str, page_num: int) -> str:
        """
        Add page anchor with actual page number to HTML content.
        
        Args:
            html_content: HTML content for the page
            page_num: PDF page index (0-based)
            
        Returns:
            HTML with page anchor added
        """
        page_number = self.get_page_number(page_num)
        # Use unique index-based ID
        page_id = f"page-{page_num + 1}"
        
        # Create page anchor with actual page number in label, but unique ID
        anchor = f'<a id="{page_id}" epub:type="pagebreak" role="doc-pagebreak" aria-label="Page {page_number}"></a>'
        
        # Replace existing anchor if present (handles both index-based and actual page number patterns)
        import re
        html_content = re.sub(
            r'<a id="page-[^"]+"[^>]*></a>',
            anchor,
            html_content,
            count=1
        )
        
        # If no anchor was replaced, add at the beginning
        if anchor not in html_content:
            html_content = anchor + '\n' + html_content
        
        return html_content
