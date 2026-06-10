"""
YOLO-based Semantic Document Processor
Uses DocLayout-YOLO to detect and properly tag document structure elements
for accurate EPUB HTML generation
"""

import fitz  # PyMuPDF
import os
import threading
from typing import List, Dict, Tuple, Optional
from PIL import Image
import io
from collections import defaultdict

from .model_paths import (
    describe_doclayout_yolo_candidates,
    resolve_doclayout_yolo_weight_path,
)


class YOLOSemanticProcessor:
    """
    Uses DocLayout-YOLO to detect document structure and generate semantic HTML.
    Detects: titles, section headers, paragraphs, lists, tables, figures, captions.
    """
    
    # DocLayout-YOLO class mapping (based on DocStructBench)
    CLASS_MAPPING = {
        0: 'title',           # Main titles
        1: 'plain_text',      # Regular paragraphs
        2: 'abandon',         # Headers/footers to remove
        3: 'figure',          # Images/figures
        4: 'figure_caption',  # Figure captions
        5: 'table',           # Tables
        6: 'table_caption',   # Table captions
        7: 'table_footnote',  # Table footnotes
        8: 'isolate_formula', # Standalone formulas
        9: 'formula_caption', # Formula captions
    }
    
    def __init__(self, model_path: Optional[str] = None, confidence_threshold: float = 0.5,
                 language: str = 'en_US'):
        """
        Initialize YOLO semantic processor.
        
        Args:
            model_path: Path to YOLO model. If None, uses default model.
            confidence_threshold: Minimum confidence for detections (0.0-1.0)
            language: Language code for dehyphenation (e.g., 'en_US', 'it', 'de')
        """
        self.confidence_threshold = confidence_threshold
        self.language = language
        self.model = None
        self.model_loaded = False
        
        # Performance optimization: Cache for YOLO detections
        self._detection_cache = {}
        self._cache_lock = threading.Lock()
        
        # Try to load the model
        try:
            from doclayout_yolo import YOLOv10
            
            local_file = resolve_doclayout_yolo_weight_path(model_path)
            if local_file:
                self.model = YOLOv10(local_file)
                self.model_loaded = True
                print(f"[OK] YOLO Semantic Processor loaded successfully from: {local_file}")
            else:
                allow_download = os.getenv("YOLO_ALLOW_DOWNLOAD", "0").lower() in {"1", "true", "yes", "on"}
                if allow_download:
                    repo = os.getenv("DOCLAYOUT_YOLO_REPO") or os.getenv("YOLO_MODEL_REPO")
                    if repo:
                        print(f"[INFO] Downloading DocLayout-YOLO from HuggingFace repo {repo}...")
                        self.model = YOLOv10.from_pretrained(repo)
                        self.model_loaded = True
                        print(f"[OK] YOLO Semantic Processor loaded successfully from: {repo}")
                    else:
                        print("[WARN] YOLO_ALLOW_DOWNLOAD is enabled, but no repo was provided.")
                        print("  Set DOCLAYOUT_YOLO_REPO or YOLO_MODEL_REPO, or keep using the bundled weights.")
                        self.model_loaded = False
                else:
                    print("[WARN] No valid local DocLayout-YOLO weights found and HF download is disabled.")
                    print(f"  Candidates checked: {describe_doclayout_yolo_candidates(model_path)}")
                    print("  Semantic tagging will use fallback method.")
                    self.model_loaded = False
            
        except ImportError:
            print("[WARN] doclayout_yolo not installed. Semantic tagging will use fallback method.")
            print("  Install with: pip install doclayout-yolo")
            self.model_loaded = False
        except Exception as e:
            print(f"[WARN] Could not load YOLO model: {e}")
            print("  Semantic tagging will use fallback method.")
            self.model_loaded = False
    
    def detect_document_structure(self, page: fitz.Page, page_num: int = 0) -> List[Dict]:
        """
        Detect all document structure elements on a page.
        
        PERFORMANCE: Results are cached to avoid redundant YOLO inference.
        
        Args:
            page: PyMuPDF page object
            page_num: Page number for logging
            
        Returns:
            List of detected elements with structure:
            {
                'type': 'title' | 'section_header' | 'paragraph' | 'list' | 'table' | 'figure' | 'abandon',
                'bbox': (x0, y0, x1, y1),
                'confidence': float,
                'order': int  # Reading order
            }
        """
        # Check cache first for performance (thread-safe)
        with self._cache_lock:
            if page_num in self._detection_cache:
                return self._detection_cache[page_num]
        
        if not self.model_loaded:
            result = self._fallback_detection(page)
            with self._cache_lock:
                self._detection_cache[page_num] = result
            return result
        
        try:
            # Convert PDF page to image
            pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))  # 2x scale for better detection
            img_data = pix.tobytes("png")
            img = Image.open(io.BytesIO(img_data))
            
            # Run YOLO detection
            results = self.model.predict(
                img,
                imgsz=1024,
                conf=self.confidence_threshold,
                device='cpu'  # Use CPU for compatibility
            )
            
            if not results or len(results) == 0:
                with self._cache_lock:
                    self._detection_cache[page_num] = []
                return []
            
            # Get page dimensions for coordinate conversion
            page_width = page.rect.width
            page_height = page.rect.height
            img_width, img_height = img.size
            
            # Scale factors to convert from image coords to PDF coords
            scale_x = page_width / img_width
            scale_y = page_height / img_height
            
            # Process detections
            elements = []
            result = results[0]
            
            if hasattr(result, 'boxes') and result.boxes is not None:
                boxes = result.boxes
                
                for i in range(len(boxes)):
                    # Get box coordinates (in image space)
                    box = boxes.xyxy[i].cpu().numpy()  # [x1, y1, x2, y2]
                    conf = float(boxes.conf[i].cpu().numpy())
                    cls = int(boxes.cls[i].cpu().numpy())
                    
                    # Convert to PDF coordinates
                    x0 = float(box[0]) * scale_x
                    y0 = float(box[1]) * scale_y
                    x1 = float(box[2]) * scale_x
                    y1 = float(box[3]) * scale_y
                    
                    pdf_bbox = (x0, y0, x1, y1)
                    
                    # Get element type
                    element_type = self._classify_element(cls, pdf_bbox, page_height)
                    
                    elements.append({
                        'type': element_type,
                        'bbox': pdf_bbox,
                        'confidence': conf,
                        'class_id': cls,
                        'order': i  # Will be re-sorted by position
                    })
            
            # Sort elements by reading order (top to bottom, left to right)
            elements = self._sort_by_reading_order(elements)
            
            # Cache the result
            with self._cache_lock:
                self._detection_cache[page_num] = elements
            
            return elements
            
        except Exception as e:
            print(f"[WARN] YOLO detection failed for page {page_num + 1}: {e}")
            result = self._fallback_detection(page)
            with self._cache_lock:
                self._detection_cache[page_num] = result
            return result
    
    def _classify_element(self, class_id: int, bbox: Tuple[float, float, float, float], 
                         page_height: float) -> str:
        """
        Classify detected element into semantic type.
        
        Args:
            class_id: YOLO class ID
            bbox: Bounding box (x0, y0, x1, y1)
            page_height: Page height in points
            
        Returns:
            Element type: 'title', 'section_header', 'paragraph', 'list', 'table', 'figure', 'abandon'
        """
        # Get base class name
        base_class = self.CLASS_MAPPING.get(class_id, 'plain_text')
        
        x0, y0, x1, y1 = bbox
        height = y1 - y0
        width = x1 - x0
        
        # Position ratios
        top_ratio = y0 / page_height
        height_ratio = height / page_height
        
        # Classify based on YOLO class and position
        if base_class == 'abandon':
            return 'abandon'  # Headers/footers to remove
        
        elif base_class == 'title':
            # Distinguish between main title and section headers
            if top_ratio < 0.2 and height_ratio > 0.05:
                return 'title'  # Main title (near top, larger)
            else:
                return 'section_header'  # Section header
        
        elif base_class == 'plain_text':
            # Could be paragraph or list - need to check text content later
            return 'paragraph'
        
        elif base_class == 'table':
            return 'table'
        
        elif base_class == 'table_caption':
            return 'table_caption'
        
        elif base_class == 'figure':
            return 'figure'
        
        elif base_class == 'figure_caption':
            return 'figure_caption'
        
        elif base_class in ['isolate_formula', 'formula_caption']:
            return 'formula'
        
        else:
            return 'paragraph'
    
    def _sort_by_reading_order(self, elements: List[Dict]) -> List[Dict]:
        """
        Sort elements by natural reading order (top to bottom, left to right).
        
        Args:
            elements: List of detected elements
            
        Returns:
            Sorted list with updated 'order' field
        """
        # Sort by Y position (top to bottom), then X position (left to right)
        sorted_elements = sorted(elements, key=lambda e: (e['bbox'][1], e['bbox'][0]))
        
        # Update order field
        for i, elem in enumerate(sorted_elements):
            elem['order'] = i
        
        return sorted_elements
    
    def _fallback_detection(self, page: fitz.Page) -> List[Dict]:
        """
        Fallback detection when YOLO is not available.
        Uses PyMuPDF's basic block detection with position-based header/footer identification.
        """
        elements = []
        blocks = page.get_text("dict", sort=True)["blocks"]
        page_height = page.rect.height
        
        # Thresholds for header/footer detection (same as FastHeaderFooterDetector)
        header_threshold = page_height * 0.12
        footer_threshold = page_height * 0.88
        
        for i, block in enumerate(blocks):
            if block.get("type") != 0:  # Skip non-text blocks
                continue
            
            bbox = tuple(block["bbox"])
            y_top = bbox[1]
            y_bottom = bbox[3]
            
            # Extract text to check content
            text_parts = []
            for line in block.get("lines", []):
                line_text = ''.join(span.get("text", "") for span in line.get("spans", []))
                text_parts.append(line_text)
            full_text = ' '.join(text_parts).strip()
            
            # Determine element type based on position
            element_type = 'paragraph'
            
            # Check if this is in header zone
            if y_bottom < header_threshold:
                # Check if it's short text (likely header/page number)
                if len(full_text) <= 100:  # Short text in header zone
                    element_type = 'abandon'
            
            # Check if this is in footer zone
            elif y_top > footer_threshold:
                # Check if it's short text (likely footer/page number)
                if len(full_text) <= 100:  # Short text in footer zone
                    element_type = 'abandon'
            
            elements.append({
                'type': element_type,
                'bbox': bbox,
                'confidence': 1.0,
                'class_id': -1,
                'order': i
            })
        
        return elements
    
    def extract_text_from_region(self, page: fitz.Page, bbox: Tuple[float, float, float, float]) -> str:
        """
        Extract text from a specific region of the page.
        
        Args:
            page: PyMuPDF page object
            bbox: Bounding box (x0, y0, x1, y1)
            
        Returns:
            Extracted text
        """
        # Create a rectangle for the region
        rect = fitz.Rect(bbox)
        
        # Extract text from this region
        text = page.get_text("text", clip=rect)
        
        return text.strip()
    
    def extract_text_with_formatting(self, page: fitz.Page, bbox: Tuple[float, float, float, float],
                                       language: str = 'en_US') -> str:
        """
        Extract text with formatting (bold, italic, etc.) from a region.
        
        Args:
            page: PyMuPDF page object
            bbox: Bounding box (x0, y0, x1, y1)
            language: Language code for dehyphenation
            
        Returns:
            HTML formatted text with dehyphenated words
        """
        from .LanguageSupport import dehyphenate_text
        
        rect = fitz.Rect(bbox)
        blocks = page.get_text("dict", clip=rect)["blocks"]
        
        # Collect all lines as separate items for dehyphenation
        line_parts = []
        
        for block in blocks:
            if block.get("type") != 0:
                continue
            
            for line in block.get("lines", []):
                line_html = []
                
                for span in line.get("spans", []):
                    text = span.get("text", "")
                    if not text:
                        continue
                    
                    flags = span.get("flags", 0)
                    is_bold = flags & 2 ** 4
                    is_italic = flags & 2 ** 1
                    
                    # Apply formatting
                    if is_bold and is_italic:
                        text = f'<strong><em>{text}</em></strong>'
                    elif is_bold:
                        text = f'<strong>{text}</strong>'
                    elif is_italic:
                        text = f'<em>{text}</em>'
                    
                    line_html.append(text)
                
                if line_html:
                    line_parts.append(''.join(line_html))
        
        # Use dehyphenation to properly join lines and handle hyphenated words
        return dehyphenate_text(line_parts, language)
    
    def is_list_item(self, text: str) -> bool:
        """
        Check if text appears to be a list item.
        
        Args:
            text: Text content
            
        Returns:
            True if text is a list item
        """
        import re
        
        text = text.strip()
        
        # Bullet points
        if text.startswith(('•', '◦', '▪', '▫', '–', '—', '*', '-')):
            return True
        
        # Numbered lists
        if re.match(r'^\d+[\.\)]\s', text):
            return True
        
        # Lettered lists
        if re.match(r'^[a-zA-Z][\.\)]\s', text):
            return True
        
        # Roman numerals
        if re.match(r'^[ivxIVX]+[\.\)]\s', text):
            return True
        
        return False
    
    def detect_list_structure(self, elements: List[Dict], page: fitz.Page) -> List[Dict]:
        """
        Detect and group list items from paragraph elements.
        
        Args:
            elements: List of detected elements
            page: PyMuPDF page object
            
        Returns:
            Updated elements list with list items properly tagged
        """
        updated_elements = []
        
        for elem in elements:
            if elem['type'] == 'paragraph':
                # Extract text to check if it's a list item
                text = self.extract_text_from_region(page, elem['bbox'])
                
                if self.is_list_item(text):
                    elem['type'] = 'list_item'
            
            updated_elements.append(elem)
        
        return updated_elements
    
    def generate_semantic_html(self, elements: List[Dict], page: fitz.Page, 
                              page_num: int = 0, page_number_extractor=None) -> str:
        """
        Generate semantic HTML from detected elements.
        
        Args:
            elements: List of detected elements
            page: PyMuPDF page object
            page_num: Page number (0-based index)
            page_number_extractor: Optional PageNumberExtractor for actual page numbers
            
        Returns:
            Semantic HTML string
        """
        html_parts = []
        
        # Get actual page number for accessibility compliance
        if page_number_extractor:
            actual_page_number = page_number_extractor.get_page_number(page_num)
        else:
            actual_page_number = str(page_num + 1)
        
        # Add page anchor with actual page number in ID for EPUB page-list navigation
        html_parts.append(f'<a id="page-{actual_page_number}" epub:type="pagebreak" role="doc-pagebreak" aria-label="Page {actual_page_number}"></a>')
        
        # Track list state
        in_list = False
        list_type = None  # 'ul' or 'ol'
        
        for elem in elements:
            elem_type = elem['type']
            bbox = elem['bbox']
            
            # Skip abandoned elements (headers/footers)
            if elem_type == 'abandon':
                continue
            
            # Extract text with formatting and dehyphenation
            text = self.extract_text_with_formatting(page, bbox, self.language)
            
            if not text:
                continue
            
            # Generate appropriate HTML tag
            if elem_type == 'title':
                # Close any open list
                if in_list:
                    html_parts.append(f'</{list_type}>')
                    in_list = False
                
                html_parts.append(f'<h1 data-page="{actual_page_number}">{text}</h1>')
            
            elif elem_type == 'section_header':
                # Close any open list
                if in_list:
                    html_parts.append(f'</{list_type}>')
                    in_list = False
                
                # Determine heading level based on position/size
                # For now, use h2 for all section headers
                html_parts.append(f'<h2 data-page="{actual_page_number}">{text}</h2>')
            
            elif elem_type == 'paragraph':
                # Close any open list
                if in_list:
                    html_parts.append(f'</{list_type}>')
                    in_list = False
                
                html_parts.append(f'<p data-page="{actual_page_number}">{text}</p>')
            
            elif elem_type == 'list_item':
                # Determine list type from first character
                plain_text = self.extract_text_from_region(page, bbox)
                is_ordered = plain_text.strip()[0].isdigit() if plain_text else False
                current_list_type = 'ol' if is_ordered else 'ul'
                
                # Open new list or continue existing
                if not in_list:
                    html_parts.append(f'<{current_list_type}>')
                    in_list = True
                    list_type = current_list_type
                elif list_type != current_list_type:
                    # List type changed, close old and open new
                    html_parts.append(f'</{list_type}>')
                    html_parts.append(f'<{current_list_type}>')
                    list_type = current_list_type
                
                # Remove list marker from text
                clean_text = self._remove_list_marker(plain_text)
                html_parts.append(f'<li data-page="{actual_page_number}">{clean_text}</li>')
            
            elif elem_type == 'table':
                # Close any open list
                if in_list:
                    html_parts.append(f'</{list_type}>')
                    in_list = False
                
                # For now, mark table region (actual table extraction needs more work)
                html_parts.append(f'<div class="table-region" data-bbox="{bbox}" data-page="{actual_page_number}">')
                html_parts.append(f'<p><em>[Table detected - content extraction in progress]</em></p>')
                html_parts.append('</div>')
            
            elif elem_type == 'table_caption':
                html_parts.append(f'<p class="table-caption" data-page="{actual_page_number}"><em>{text}</em></p>')
            
            elif elem_type == 'figure':
                # Close any open list
                if in_list:
                    html_parts.append(f'</{list_type}>')
                    in_list = False
                
                # Figure will be handled by image extraction
                html_parts.append(f'<figure class="img_container" data-bbox="{bbox}" data-page="{actual_page_number}">')
                html_parts.append(f'<!-- Figure at {bbox} -->')
                html_parts.append('</figure>')
            
            elif elem_type == 'figure_caption':
                html_parts.append(f'<figcaption data-page="{actual_page_number}">{text}</figcaption>')
            
            elif elem_type == 'formula':
                html_parts.append(f'<div class="formula" data-page="{actual_page_number}">{text}</div>')
        
        # Close any open list at the end
        if in_list:
            html_parts.append(f'</{list_type}>')
        
        return '\n'.join(html_parts)
    
    def _remove_list_marker(self, text: str) -> str:
        """Remove list marker from text."""
        import re
        
        text = text.strip()
        
        # Remove bullet points
        text = re.sub(r'^[•◦▪▫–—\*\-]\s*', '', text)
        
        # Remove numbered markers
        text = re.sub(r'^\d+[\.\)]\s*', '', text)
        
        # Remove lettered markers
        text = re.sub(r'^[a-zA-Z][\.\)]\s*', '', text)
        
        # Remove roman numerals
        text = re.sub(r'^[ivxIVX]+[\.\)]\s*', '', text)
        
        return text.strip()
