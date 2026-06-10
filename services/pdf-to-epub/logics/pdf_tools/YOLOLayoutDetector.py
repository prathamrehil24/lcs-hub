"""
YOLO-based Layout Detector for PDF Header/Footer Detection
Uses DocLayout-YOLO model to detect document structure elements
"""

import fitz  # PyMuPDF
import os
from typing import List, Dict, Tuple, Optional
from PIL import Image
import io

from .model_paths import (
    describe_doclayout_yolo_candidates,
    resolve_doclayout_yolo_weight_path,
)


class YOLOLayoutDetector:
    """
    Uses DocLayout-YOLO model to detect document layout elements.
    Specifically identifies headers, footers, and main content regions.
    """
    
    def __init__(self, model_path: Optional[str] = None, confidence_threshold: float = 0.5):
        """
        Initialize YOLO layout detector.
        
        Args:
            model_path: Path to YOLO model. If None, uses default model.
            confidence_threshold: Minimum confidence for detections (0.0-1.0)
        """
        self.confidence_threshold = confidence_threshold
        self.model = None
        self.model_loaded = False
        
        # Try to load the model
        try:
            from doclayout_yolo import YOLOv10

            local_file = resolve_doclayout_yolo_weight_path(model_path)
            if local_file:
                self.model = YOLOv10(local_file)
                print(f"[OK] Using local YOLO weights from {local_file}")
            else:
                allow_download = os.getenv("YOLO_ALLOW_DOWNLOAD", "0").lower() in {"1", "true", "yes", "on"}
                if allow_download:
                    repo = os.getenv("DOCLAYOUT_YOLO_REPO") or os.getenv("YOLO_MODEL_REPO")
                    if repo:
                        print(f"[INFO] Downloading DocLayout-YOLO from HuggingFace repo {repo}...")
                        self.model = YOLOv10.from_pretrained(repo)
                        print("[OK] Downloaded and loaded YOLO model")
                    else:
                        print("[WARN] YOLO_ALLOW_DOWNLOAD is enabled, but no repo was provided.")
                        print("  Set DOCLAYOUT_YOLO_REPO or YOLO_MODEL_REPO, or keep using the bundled weights.")
                        self.model_loaded = False
                        return
                else:
                    print("[WARN] No valid local DocLayout-YOLO weights found and HF download is disabled.")
                    print(f"  Candidates checked: {describe_doclayout_yolo_candidates(model_path)}")
                    print("  Header/footer detection will use fallback method.")
                    self.model_loaded = False
                    return
            
            self.model_loaded = True
            
        except ImportError:
            print("[WARN] doclayout_yolo not installed. Header/footer detection will use fallback method.")
            print("  Install with: pip install doclayout-yolo")
            self.model_loaded = False
        except Exception as e:
            print(f"[WARN] Could not load YOLO model: {e}")
            print("  Header/footer detection will use fallback method.")
            self.model_loaded = False

    @staticmethod
    def _normalize_class_name(class_name: str) -> str:
        """Normalize model class names for safer downstream matching."""
        return (class_name or 'unknown').strip().lower().replace('-', '_').replace(' ', '_')
    
    def detect_page_regions(self, page: fitz.Page, page_num: int = 0) -> Dict[str, List[Tuple[float, float, float, float]]]:
        """
        Detect layout regions on a PDF page using YOLO.
        
        Args:
            page: PyMuPDF page object
            page_num: Page number for logging
            
        Returns:
            Dictionary with keys: 'header', 'footer', 'main_content', 'page_number'
            Each value is a list of bounding boxes (x0, y0, x1, y1) in PDF coordinates
        """
        if not self.model_loaded:
            return self._fallback_detection(page)
        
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
            
            # Parse results
            regions = {
                'header': [],
                'footer': [],
                'main_content': [],
                'page_number': [],
                'title': [],
                'text': []
            }
            
            if not results or len(results) == 0:
                return regions
            
            # Get page dimensions for coordinate conversion
            page_width = page.rect.width
            page_height = page.rect.height
            img_width, img_height = img.size
            
            # Scale factors to convert from image coords to PDF coords
            scale_x = page_width / img_width
            scale_y = page_height / img_height
            
            # Process detections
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
                    
                    # Map class to region type
                    # DocLayout-YOLO classes (approximate mapping):
                    # 0: title, 1: text, 2: figure, 3: table, etc.
                    # We need to infer header/footer from position
                    
                    # Get class name if available
                    class_name = self._get_class_name(cls, result)
                    
                    # Classify based on position and class
                    region_type = self._classify_region(pdf_bbox, page_height, class_name)
                    
                    # Debug logging - print ALL detections for troubleshooting
                    top_ratio = pdf_bbox[1] / page_height
                    height_ratio = (pdf_bbox[3] - pdf_bbox[1]) / page_height
                    print(f"[YOLO-DETECT] Page {page_num+1}: class='{class_name}' pos=(top={top_ratio:.1%}, h={height_ratio:.1%}) → type='{region_type}'")
                    
                    if region_type in regions:
                        regions[region_type].append(pdf_bbox)
            
            return regions
            
        except Exception as e:
            print(f"[WARN] YOLO detection failed for page {page_num + 1}: {e}")
            return self._fallback_detection(page)
    
    def _get_class_name(self, cls: int, result) -> str:
        """Get class name from class index."""
        try:
            if hasattr(result, 'names') and result.names:
                return result.names.get(cls, 'unknown').lower()
        except:
            pass
        return 'unknown'
    
    def _classify_region(self, bbox: Tuple[float, float, float, float], 
                        page_height: float, class_name: str) -> str:
        """
        Classify a detected region as header, footer, or main content.
        
        Args:
            bbox: Bounding box (x0, y0, x1, y1)
            page_height: Page height in points
            class_name: Detected class name
            
        Returns:
            Region type: 'header', 'footer', 'main_content', 'page_number', etc.
        """
        x0, y0, x1, y1 = bbox
        class_name = self._normalize_class_name(class_name)
        
        # Calculate vertical position ratios
        top_ratio = y0 / page_height
        bottom_ratio = y1 / page_height
        center_ratio = ((y0 + y1) / 2) / page_height
        height_ratio = (y1 - y0) / page_height
        
        # SIMPLE STRATEGY: ONLY remove content explicitly marked as 'abandon' by YOLO
        # Everything else is preserved as content
        
        # 1. YOLO says 'abandon' → mark for removal (position verification done in FastPDFProcessor)
        if class_name == 'abandon':
            print(f"  → [CLASSIFY] 'abandon' → marking as header/footer candidate")
            return 'header' if center_ratio < 0.5 else 'footer'
        
        # 2. Everything else is preserved - classify for semantic purposes only
        if class_name == 'title':
            print(f"  → [CLASSIFY] 'title' → PRESERVED")
            return 'title'
        
        if class_name == 'text':
            print(f"  → [CLASSIFY] 'text' → PRESERVED as main_content")
            return 'main_content'
        
        # All other classes (including 'header', 'footer') are preserved
        # YOLO may label chapter titles as 'header' - we preserve them
        print(f"  → [CLASSIFY] '{class_name}' → PRESERVED as main_content (not 'abandon')")
        return 'main_content'
    
    def _fallback_detection(self, page: fitz.Page) -> Dict[str, List[Tuple[float, float, float, float]]]:
        """
        Fallback detection when YOLO is not available.
        Uses simple position-based heuristics.
        """
        page_height = page.rect.height
        page_width = page.rect.width
        
        # Define header and footer regions (simple rectangles)
        header_bbox = (0, 0, page_width, page_height * 0.12)
        footer_bbox = (0, page_height * 0.88, page_width, page_height)
        
        return {
            'header': [header_bbox],
            'footer': [footer_bbox],
            'main_content': [],
            'page_number': [],
            'title': [],
            'text': []
        }
    
    def should_remove_text(self, text_bbox: Tuple[float, float, float, float],
                          detected_regions: Dict[str, List[Tuple[float, float, float, float]]],
                          page_height: float) -> bool:
        """
        Determine if a text block should be removed based on detected regions.
        
        Args:
            text_bbox: Text bounding box (x0, y0, x1, y1)
            detected_regions: Regions detected by YOLO
            page_height: Page height in points
            
        Returns:
            True if text should be removed (is in header/footer/page_number region)
        """
        tx0, ty0, tx1, ty1 = text_bbox
        text_center_y = (ty0 + ty1) / 2
        
        # Titles are always preserved, even if they sit in the top margin band.
        for title_bbox in detected_regions.get('title', []):
            if self._boxes_overlap(text_bbox, title_bbox, threshold=0.3):
                return False

        # Check if text overlaps with header regions
        for hx0, hy0, hx1, hy1 in detected_regions.get('header', []):
            if self._boxes_overlap(text_bbox, (hx0, hy0, hx1, hy1)):
                return True
        
        # Check if text overlaps with footer regions
        for fx0, fy0, fx1, fy1 in detected_regions.get('footer', []):
            if self._boxes_overlap(text_bbox, (fx0, fy0, fx1, fy1)):
                return True
        
        # Check if text overlaps with page number regions
        for px0, py0, px1, py1 in detected_regions.get('page_number', []):
            if self._boxes_overlap(text_bbox, (px0, py0, px1, py1)):
                return True
        
        return False
    
    def _boxes_overlap(self, box1: Tuple[float, float, float, float],
                      box2: Tuple[float, float, float, float],
                      threshold: float = 0.5) -> bool:
        """
        Check if two bounding boxes overlap significantly.
        
        Args:
            box1, box2: Bounding boxes (x0, y0, x1, y1)
            threshold: Minimum overlap ratio to consider as overlap
            
        Returns:
            True if boxes overlap significantly
        """
        x0_1, y0_1, x1_1, y1_1 = box1
        x0_2, y0_2, x1_2, y1_2 = box2
        
        # Calculate intersection
        x0_i = max(x0_1, x0_2)
        y0_i = max(y0_1, y0_2)
        x1_i = min(x1_1, x1_2)
        y1_i = min(y1_1, y1_2)
        
        if x1_i <= x0_i or y1_i <= y0_i:
            return False  # No intersection
        
        # Calculate areas
        intersection_area = (x1_i - x0_i) * (y1_i - y0_i)
        box1_area = (x1_1 - x0_1) * (y1_1 - y0_1)
        
        if box1_area == 0:
            return False
        
        # Calculate overlap ratio
        overlap_ratio = intersection_area / box1_area
        
        return overlap_ratio >= threshold
