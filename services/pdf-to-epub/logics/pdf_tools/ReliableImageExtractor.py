"""
Reliable Image Extractor - Extracts images exactly as they appear in PDF

This module provides a robust solution for extracting images from PDFs without
color inversion issues. Instead of extracting raw embedded image data (which may
be stored inverted, with special color spaces, or with Decode arrays), this
module renders the image region from the page, capturing exactly what would be
displayed in a PDF viewer.

Two extraction methods are available:
1. RENDER mode (default): Renders the image area from the page - 100% reliable
2. HYBRID mode: Tries raw extraction first, falls back to render for problematic images

Vector graphics (line-art, diagrams, charts) are detected via page.cluster_drawings()
and extracted as SVG using page.get_svg_image() for crisp, resolution-independent output.

Author: PDF2EPUB Project
Date: 2026-01-22
"""

import fitz  # PyMuPDF
from PIL import Image
import io
import base64
import re as re_module
from typing import List, Dict, Tuple, Optional
import logging

logger = logging.getLogger(__name__)


class ReliableImageExtractor:
    """
    Extracts images from PDF pages exactly as they appear, without color inversion issues.
    
    The key insight is that PyMuPDF's extract_image() returns the raw stored image data,
    which may be:
    - Stored with inverted colors (Decode array [1,0])
    - Using special color spaces (DeviceN, Separation)
    - Encoded in ways that require PDF-specific decoding
    
    By rendering the image region from the page, we get exactly what a PDF viewer
    would display, with all transformations applied correctly.
    """
    
    def __init__(self, doc: fitz.Document, mode: str = 'render', dpi: int = 150):
        """
        Initialize the extractor.
        
        Args:
            doc: Open PyMuPDF document
            mode: Extraction mode - 'render' (always render) or 'hybrid' (try raw, fallback to render)
            dpi: DPI for rendered images (default: 150, good balance of quality and size)
        """
        self.doc = doc
        self.mode = mode
        self.dpi = dpi
        self.scale = dpi / 72.0  # PDF uses 72 dpi natively
        # Minimum area (in points²) for a vector cluster to be considered a meaningful graphic
        self.min_vector_area = 2500  # ~50x50 pt
        # Minimum number of drawing paths for a cluster to be considered a vector graphic
        self.min_vector_paths = 5
        
    def _detect_vector_graphics(self, page: fitz.Page) -> List[Dict]:
        """
        Detect vector graphics (line-art, diagrams, charts) on a page using
        page.cluster_drawings(). Returns bounding boxes of clustered vector regions
        that are large enough to be meaningful graphics (not decorative lines/borders).
        
        Args:
            page: The PDF page
            
        Returns:
            List of dicts with keys: bbox (fitz.Rect), path_count (int)
        """
        try:
            drawings = page.get_drawings()
            if not drawings:
                return []
            
            clusters = page.cluster_drawings()
            if not clusters:
                return []
            
            page_rect = page.rect
            page_area = page_rect.width * page_rect.height
            
            vector_regions = []
            for cluster_rect in clusters:
                rect = fitz.Rect(cluster_rect)
                
                if rect.is_empty or rect.is_infinite:
                    continue
                    
                area = rect.width * rect.height
                
                # Skip tiny clusters (decorative lines, borders, underlines)
                if area < self.min_vector_area:
                    continue
                
                # Skip if it spans the full page width and is very thin (horizontal rule)
                if rect.width > page_rect.width * 0.85 and rect.height < 10:
                    continue
                    
                # Skip if it spans the full page height and is very thin (vertical rule)
                if rect.height > page_rect.height * 0.85 and rect.width < 10:
                    continue
                
                # Skip if the cluster covers most of the page (background/decorative frame)
                if area > page_area * 0.85:
                    continue
                
                # Count how many drawing paths fall within this cluster
                path_count = 0
                for d in drawings:
                    d_rect = fitz.Rect(d.get('rect', (0, 0, 0, 0)))
                    if not d_rect.is_empty and rect.intersects(d_rect):
                        path_count += 1
                
                # Must have enough paths to be a real graphic (not just a box)
                if path_count < self.min_vector_paths:
                    continue
                
                vector_regions.append({
                    'bbox': rect,
                    'path_count': path_count
                })
            
            return vector_regions
            
        except Exception as e:
            logger.warning(f"Failed to detect vector graphics: {e}")
            return []
    
    def _extract_svg_for_region(self, page: fitz.Page, bbox: fitz.Rect) -> Optional[str]:
        """
        Extract an SVG image for a specific region of the page.
        
        Uses page.get_svg_image(text_as_path=True) on a clipped region by
        temporarily adjusting the page's CropBox.
        
        Args:
            page: The PDF page
            bbox: The bounding box of the region to extract
            
        Returns:
            SVG string, or None on failure
        """
        try:
            # Save original CropBox so we can restore it
            original_cropbox = page.cropbox
            
            # Set CropBox to our target region to clip the SVG output
            page.set_cropbox(bbox)
            
            # Extract SVG for the clipped region
            # text_as_path=True ensures text renders correctly without font dependencies
            svg_data = page.get_svg_image(matrix=fitz.Identity, text_as_path=True)
            
            # Restore CropBox
            page.set_cropbox(original_cropbox)
            
            if svg_data and len(svg_data) > 100:  # minimal validity check
                return svg_data
            
            return None
            
        except Exception as e:
            logger.warning(f"Failed to extract SVG for region {tuple(bbox)}: {e}")
            # Ensure CropBox is always restored
            try:
                page.set_cropbox(original_cropbox)
            except Exception:
                pass
            return None
    
    def _is_region_overlapping_raster_image(self, vector_rect: fitz.Rect, 
                                              raster_bboxes: List[fitz.Rect],
                                              overlap_threshold: float = 0.5) -> bool:
        """
        Check if a vector region significantly overlaps with any raster image region.
        If so, skip SVG extraction (the raster image already covers it).
        
        Args:
            vector_rect: Bounding box of the vector cluster
            raster_bboxes: List of bounding boxes of raster images on the page
            overlap_threshold: Fraction of vector area that must overlap to be considered duplicate
            
        Returns:
            True if the vector region is already covered by a raster image
        """
        vector_area = vector_rect.width * vector_rect.height
        if vector_area <= 0:
            return True
            
        for raster_rect in raster_bboxes:
            intersection = vector_rect & raster_rect
            if not intersection.is_empty:
                overlap_area = intersection.width * intersection.height
                if overlap_area / vector_area > overlap_threshold:
                    return True
        return False
        """
        Group adjacent/overlapping image fragments into unified groups.
        
        PDFs often store a single visual image as multiple fragments (tiles or strips).
        This method detects fragments whose bounding boxes are adjacent or overlapping
        and groups them so they can be rendered as one single image.
        
        Uses a union-find approach: two images belong to the same group if their
        bounding boxes overlap or are within a small tolerance (5pt) of each other.
        
        Args:
            image_entries: List of dicts with 'bbox' (fitz.Rect) and other info
            
        Returns:
            List of groups, where each group is a list of image entry dicts
        """
        if not image_entries:
            return []
        
        n = len(image_entries)
        if n == 1:
            return [image_entries]
        
        # Tolerance in points for considering two images as adjacent
        ADJACENCY_TOLERANCE = 5.0
        
        # Union-Find
        parent = list(range(n))
        
        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        
        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb
        
        # Check each pair of images for adjacency/overlap
        for i in range(n):
            bbox_i = image_entries[i]['bbox']
            # Expand bbox by tolerance for adjacency check
            expanded_i = fitz.Rect(
                bbox_i.x0 - ADJACENCY_TOLERANCE,
                bbox_i.y0 - ADJACENCY_TOLERANCE,
                bbox_i.x1 + ADJACENCY_TOLERANCE,
                bbox_i.y1 + ADJACENCY_TOLERANCE
            )
            for j in range(i + 1, n):
                bbox_j = image_entries[j]['bbox']
                # Two images are adjacent if their expanded bboxes intersect
                if not expanded_i.is_empty and not bbox_j.is_empty:
                    intersection = expanded_i & bbox_j
                    if not intersection.is_empty:
                        union(i, j)
        
        # Collect groups
        groups_map = {}
        for i in range(n):
            root = find(i)
            if root not in groups_map:
                groups_map[root] = []
            groups_map[root].append(image_entries[i])
        
        return list(groups_map.values())
    
    def extract_page_images(self, page_num: int) -> List[Dict]:
        """
        Extract all images from a page with correct colors.
        
        Adjacent/overlapping image fragments are automatically grouped and rendered
        as a single unified image, matching exactly what appears in the PDF.
        
        Vector graphics (diagrams, charts, line-art) are detected via cluster_drawings()
        and extracted as SVG for resolution-independent, crisp output.
        
        Args:
            page_num: Zero-indexed page number
            
        Returns:
            List of image dictionaries with keys:
            - id: Unique image identifier
            - bytes: Image data as bytes (PNG/JPEG for raster, SVG bytes for vector)
            - ext: File extension (png/jpg/svg)
            - base64: Base64 encoded image data
            - bbox: Bounding box (x0, y0, x1, y1) in page coordinates
            - width: Image width in pixels (None for SVG)
            - height: Image height in pixels (None for SVG)
            - display_width: Display width in points
            - display_height: Display height in points
            - xref: PDF object reference (0 for vector graphics)
            - is_vector: True if this is an SVG vector graphic
        """
        page = self.doc[page_num]
        
        # Get all images on the page
        image_list = page.get_images(full=True)
        
        # First pass: collect all valid image entries with their bounding boxes
        raw_entries = []
        for img_index, img_info in enumerate(image_list):
            try:
                xref = img_info[0]
                
                # Get the bounding box of the image on the page
                try:
                    bbox = page.get_image_bbox(img_info)
                except Exception:
                    bbox = None
                    
                if bbox is None or bbox.is_empty or bbox.is_infinite:
                    continue
                
                raw_entries.append({
                    'bbox': bbox,
                    'xref': xref,
                    'img_info': img_info,
                    'img_index': img_index
                })
                
            except Exception as e:
                logger.warning(f"Failed to get bbox for image {img_index} on page {page_num}: {e}")
                continue
        
        if not raw_entries:
            return []
        
        # Group adjacent/overlapping image fragments
        groups = self._group_adjacent_images(raw_entries)
        
        images = []
        group_counter = 0
        
        for group in groups:
            try:
                if len(group) == 1:
                    # Single image — extract normally
                    entry = group[0]
                    bbox = entry['bbox']
                    xref = entry['xref']
                    
                    if self.mode == 'render':
                        image_bytes, image_ext = self._extract_by_rendering(page, bbox, xref)
                    else:
                        image_bytes, image_ext = self._extract_hybrid(page, bbox, xref, entry['img_info'])
                    
                    if image_bytes is None:
                        continue
                    
                    try:
                        with Image.open(io.BytesIO(image_bytes)) as img:
                            width, height = img.size
                    except Exception:
                        width, height = None, None
                    
                    display_width = round(bbox.width)
                    display_height = round(bbox.height)
                    
                    image_id = f"page{page_num}_img{group_counter}.{image_ext}"
                    
                    images.append({
                        'id': image_id,
                        'bytes': image_bytes,
                        'ext': image_ext,
                        'base64': base64.b64encode(image_bytes).decode('utf-8'),
                        'bbox': tuple(bbox),
                        'width': width,
                        'height': height,
                        'display_width': display_width,
                        'display_height': display_height,
                        'xref': xref
                    })
                else:
                    # Multiple fragments — compute combined bounding box and render as one
                    combined_bbox = group[0]['bbox']
                    xrefs = []
                    for entry in group:
                        combined_bbox = combined_bbox | entry['bbox']  # union of rects
                        xrefs.append(entry['xref'])
                    
                    logger.info(
                        f"Page {page_num}: Merging {len(group)} image fragments "
                        f"(xrefs={xrefs}) into single image, "
                        f"combined bbox={tuple(combined_bbox)}"
                    )
                    
                    # Always render the combined region to get the exact visual result
                    image_bytes, image_ext = self._extract_by_rendering(
                        page, combined_bbox, xrefs[0]
                    )
                    
                    if image_bytes is None:
                        continue
                    
                    try:
                        with Image.open(io.BytesIO(image_bytes)) as img:
                            width, height = img.size
                    except Exception:
                        width, height = None, None
                    
                    display_width = round(combined_bbox.width)
                    display_height = round(combined_bbox.height)
                    
                    image_id = f"page{page_num}_img{group_counter}.{image_ext}"
                    
                    # Use the first xref as representative for the group
                    images.append({
                        'id': image_id,
                        'bytes': image_bytes,
                        'ext': image_ext,
                        'base64': base64.b64encode(image_bytes).decode('utf-8'),
                        'bbox': tuple(combined_bbox),
                        'width': width,
                        'height': height,
                        'display_width': display_width,
                        'display_height': display_height,
                        'xref': xrefs[0]
                    })
                
                group_counter += 1
                
            except Exception as e:
                logger.warning(f"Failed to extract image group on page {page_num}: {e}")
                continue
        
        # --- Vector graphics detection and SVG extraction ---
        # Detect vector graphic clusters (diagrams, charts, line-art) that are NOT
        # already covered by raster images.
        try:
            vector_regions = self._detect_vector_graphics(page)
            if vector_regions:
                raster_bboxes = [fitz.Rect(img['bbox']) for img in images]
                
                for vr in vector_regions:
                    vr_bbox = vr['bbox']
                    
                    # Skip if this region is already covered by a raster image
                    if self._is_region_overlapping_raster_image(vr_bbox, raster_bboxes):
                        continue
                    
                    # Try SVG extraction first
                    svg_data = self._extract_svg_for_region(page, vr_bbox)
                    
                    if svg_data:
                        svg_bytes = svg_data.encode('utf-8')
                        image_id = f"page{page_num}_vec{group_counter}.svg"
                        
                        display_width = round(vr_bbox.width)
                        display_height = round(vr_bbox.height)
                        
                        images.append({
                            'id': image_id,
                            'bytes': svg_bytes,
                            'ext': 'svg',
                            'base64': base64.b64encode(svg_bytes).decode('utf-8'),
                            'bbox': tuple(vr_bbox),
                            'width': None,
                            'height': None,
                            'display_width': display_width,
                            'display_height': display_height,
                            'xref': 0,
                            'is_vector': True,
                            'svg_data': svg_data
                        })
                        
                        logger.info(
                            f"Page {page_num}: Extracted vector graphic as SVG, "
                            f"bbox={tuple(vr_bbox)}, paths={vr['path_count']}"
                        )
                        group_counter += 1
                    else:
                        # Fallback: render the vector region as PNG at higher DPI
                        image_bytes, image_ext = self._extract_by_rendering(page, vr_bbox, 0)
                        if image_bytes:
                            image_id = f"page{page_num}_vec{group_counter}.{image_ext}"
                            
                            try:
                                with Image.open(io.BytesIO(image_bytes)) as img_pil:
                                    width, height = img_pil.size
                            except Exception:
                                width, height = None, None
                            
                            images.append({
                                'id': image_id,
                                'bytes': image_bytes,
                                'ext': image_ext,
                                'base64': base64.b64encode(image_bytes).decode('utf-8'),
                                'bbox': tuple(vr_bbox),
                                'width': width,
                                'height': height,
                                'display_width': round(vr_bbox.width),
                                'display_height': round(vr_bbox.height),
                                'xref': 0,
                                'is_vector': True
                            })
                            group_counter += 1
                            
        except Exception as e:
            logger.warning(f"Vector graphics detection failed on page {page_num}: {e}")
        
        # Mark all raster images with is_vector=False
        for img in images:
            if 'is_vector' not in img:
                img['is_vector'] = False
        
        return images

    def _group_adjacent_images(self, raw_entries: List[Dict], gap_tolerance: float = 5.0) -> List[List[Dict]]:
        """
        Group image entries whose bounding boxes overlap or are within
        `gap_tolerance` points of each other.  Returns a list of groups,
        where each group is a list of raw_entry dicts.
        """
        if not raw_entries:
            return []

        # Sort by vertical position, then horizontal
        entries = sorted(raw_entries, key=lambda e: (e['bbox'].y0, e['bbox'].x0))

        groups: List[List[Dict]] = []
        used = [False] * len(entries)

        for i, entry in enumerate(entries):
            if used[i]:
                continue
            group = [entry]
            used[i] = True
            combined = fitz.Rect(entry['bbox'])

            # Keep scanning for entries that overlap / adjoin the growing bbox
            changed = True
            while changed:
                changed = False
                for j in range(len(entries)):
                    if used[j]:
                        continue
                    candidate_bbox = fitz.Rect(entries[j]['bbox'])
                    expanded = fitz.Rect(
                        combined.x0 - gap_tolerance,
                        combined.y0 - gap_tolerance,
                        combined.x1 + gap_tolerance,
                        combined.y1 + gap_tolerance,
                    )
                    if expanded.intersects(candidate_bbox):
                        group.append(entries[j])
                        used[j] = True
                        combined = combined | candidate_bbox
                        changed = True

            groups.append(group)

        return groups
    
    def _extract_by_rendering(self, page: fitz.Page, bbox: fitz.Rect, xref: int) -> Tuple[Optional[bytes], str]:
        """
        Extract image by rendering the page region.
        
        This method renders the portion of the page where the image appears,
        which guarantees the correct colors as they would be displayed.
        
        Args:
            page: The PDF page
            bbox: Bounding box of the image
            xref: Image xref (for logging)
            
        Returns:
            Tuple of (image_bytes, extension) or (None, '') on failure
        """
        try:
            # Create a clip rectangle for just the image area
            clip = bbox
            
            # Create transformation matrix for desired DPI
            mat = fitz.Matrix(self.scale, self.scale)
            
            # Render just the image region
            pixmap = page.get_pixmap(matrix=mat, clip=clip, alpha=False)
            
            # Convert pixmap to PIL Image for consistent encoding
            pil_bytes = pixmap.tobytes("ppm")
            pil_image = Image.open(io.BytesIO(pil_bytes))
            
            # Determine best format based on image content
            # Use JPEG for photographic content, PNG for graphics/text
            output = io.BytesIO()
            
            if self._is_photographic_from_pil(pil_image):
                # Convert to RGB if needed (JPEG doesn't support other modes well)
                if pil_image.mode not in ['RGB', 'L']:
                    pil_image = pil_image.convert('RGB')
                pil_image.save(output, format='JPEG', quality=90)
                ext = "jpeg"
            else:
                pil_image.save(output, format='PNG')
                ext = "png"
            
            image_bytes = output.getvalue()
            
            logger.debug(f"Rendered image xref={xref}, size={pixmap.width}x{pixmap.height}")
            return image_bytes, ext
            
        except Exception as e:
            logger.error(f"Failed to render image xref={xref}: {e}")
            return None, ''
    
    def _is_photographic_from_pil(self, img: Image.Image) -> bool:
        """
        Determine if a PIL image is photographic content (use JPEG) or graphics (use PNG).
        
        Args:
            img: PIL Image
            
        Returns:
            True if content appears photographic
        """
        try:
            # Get unique colors (sample if large)
            width, height = img.size
            sample_img = img
            
            if width * height > 10000:
                # Sample a portion
                sample_img = img.resize((100, 100), Image.LANCZOS)
            
            colors = sample_img.getcolors(maxcolors=5000)
            
            if colors is None:
                # More than 5000 colors - likely photographic
                return True
            
            # If fewer than 256 unique colors, likely graphics
            if len(colors) < 256:
                return False
            
            # Otherwise, consider it photographic
            return True
            
        except Exception:
            # Default to PNG (lossless) if unsure
            return False
    
    def _extract_hybrid(self, page: fitz.Page, bbox: fitz.Rect, xref: int, 
                        img_info: tuple) -> Tuple[Optional[bytes], str]:
        """
        Hybrid extraction: try raw extraction first, fall back to rendering if needed.
        
        This checks for known problematic patterns (Decode array, special colorspaces)
        and uses rendering for those, while using raw extraction for simple cases.
        
        Args:
            page: The PDF page
            bbox: Bounding box of the image
            xref: Image xref
            img_info: Full image info tuple from get_images()
            
        Returns:
            Tuple of (image_bytes, extension) or (None, '') on failure
        """
        # Check if the image has problematic attributes
        needs_render = self._check_needs_render(xref)
        
        if needs_render:
            return self._extract_by_rendering(page, bbox, xref)
        
        # Try raw extraction
        try:
            base_image = self.doc.extract_image(xref)
            if base_image is None:
                return self._extract_by_rendering(page, bbox, xref)
            
            image_bytes = base_image["image"]
            ext = base_image.get("ext", "png")
            
            # Validate the image can be opened
            try:
                with Image.open(io.BytesIO(image_bytes)) as img:
                    # Quick sanity check - if image is extremely dark or bright,
                    # it might be inverted
                    if self._quick_brightness_check(img):
                        # Suspicious brightness, use render instead
                        logger.info(f"Image xref={xref} has suspicious brightness, using render")
                        return self._extract_by_rendering(page, bbox, xref)
            except Exception:
                # Can't validate, try rendering instead
                return self._extract_by_rendering(page, bbox, xref)
            
            return image_bytes, ext
            
        except Exception:
            return self._extract_by_rendering(page, bbox, xref)
    
    def _check_needs_render(self, xref: int) -> bool:
        """
        Check if an image needs to be rendered instead of raw extraction.
        
        This checks for:
        - Decode arrays (color inversion)
        - Special colorspaces (DeviceN, Separation, ICCBased)
        - Mask images
        
        Args:
            xref: Image xref number
            
        Returns:
            True if rendering is needed
        """
        try:
            obj_str = self.doc.xref_object(xref)
            
            # Check for Decode array
            if "/Decode" in obj_str:
                import re
                decode_match = re.search(r'/Decode\s*\[([\d\s\.]+)\]', obj_str)
                if decode_match:
                    values = [float(x) for x in decode_match.group(1).split()]
                    # Check for inversion patterns
                    if len(values) >= 2:
                        # [1 0] or [1.0 0.0] indicates inversion
                        if values[0] > 0.9 and values[1] < 0.1:
                            logger.debug(f"Image xref={xref} has inverted Decode array")
                            return True
            
            # Check for special colorspaces
            special_cs = ['/DeviceN', '/Separation', '/ICCBased', '/Indexed']
            for cs in special_cs:
                if cs in obj_str:
                    logger.debug(f"Image xref={xref} uses {cs} colorspace")
                    return True
            
            # Check for soft mask (transparency)
            if "/SMask" in obj_str:
                logger.debug(f"Image xref={xref} has soft mask")
                return True
            
            # Check for image mask
            if "/ImageMask" in obj_str and "true" in obj_str.lower():
                logger.debug(f"Image xref={xref} is an image mask")
                return True
                
            return False
            
        except Exception as e:
            logger.warning(f"Could not check image xref={xref}: {e}")
            # When in doubt, render
            return True
    
    def _quick_brightness_check(self, img: Image.Image) -> bool:
        """
        Quick check if image has suspicious brightness levels.
        
        Args:
            img: PIL Image
            
        Returns:
            True if brightness is suspicious (possibly inverted)
        """
        try:
            # Convert to grayscale and check mean
            gray = img.convert('L')
            
            # Sample some pixels to check brightness
            import numpy as np
            pixels = np.array(gray)
            mean_val = np.mean(pixels)
            
            # Very dark (< 30) or very bright (> 230) is suspicious
            # for typical document images
            if mean_val < 30 or mean_val > 230:
                return True
            
            # Check the ratio of extreme pixels
            dark_ratio = np.sum(pixels < 30) / pixels.size
            bright_ratio = np.sum(pixels > 230) / pixels.size
            
            # If > 80% of pixels are in extreme range, suspicious
            if dark_ratio > 0.8 or bright_ratio > 0.8:
                return True
            
            return False
            
        except Exception:
            return False
    
    def _is_photographic(self, pixmap: fitz.Pixmap) -> bool:
        """
        Determine if a pixmap is photographic content (use JPEG) or graphics (use PNG).
        
        Args:
            pixmap: The rendered pixmap
            
        Returns:
            True if content appears photographic
        """
        try:
            # Convert to PIL for analysis
            pil_bytes = pixmap.tobytes("ppm")
            img = Image.open(io.BytesIO(pil_bytes))
            
            # Get unique colors (sample if large)
            width, height = img.size
            if width * height > 10000:
                # Sample a portion
                img = img.resize((100, 100), Image.LANCZOS)
            
            colors = img.getcolors(maxcolors=5000)
            
            if colors is None:
                # More than 5000 colors - likely photographic
                return True
            
            # If fewer than 256 unique colors, likely graphics
            if len(colors) < 256:
                return False
            
            # Otherwise, consider it photographic
            return True
            
        except Exception:
            # Default to PNG (lossless) if unsure
            return False


class ImageDataStore:
    """
    Store for extracted images, compatible with existing code.
    
    This class provides a dictionary-like interface for storing image data,
    making it easy to integrate with existing FastPDFProcessor code.
    """
    
    def __init__(self):
        self.images: Dict[str, Dict] = {}
    
    def add(self, image_id: str, image_bytes: bytes, ext: str):
        """Add an image to the store."""
        self.images[image_id] = {
            'bytes': image_bytes,
            'ext': ext,
            'base64': base64.b64encode(image_bytes).decode('utf-8')
        }
    
    def get(self, image_id: str) -> Optional[Dict]:
        """Get an image by ID."""
        return self.images.get(image_id)
    
    def __getitem__(self, image_id: str) -> Dict:
        return self.images[image_id]
    
    def __setitem__(self, image_id: str, value: Dict):
        self.images[image_id] = value
    
    def __contains__(self, image_id: str) -> bool:
        return image_id in self.images
    
    def items(self):
        return self.images.items()
    
    def keys(self):
        return self.images.keys()
    
    def values(self):
        return self.images.values()
    
    def clear(self):
        self.images.clear()
    
    def save_all(self, output_dir: str):
        """Save all images to a directory."""
        import os
        os.makedirs(output_dir, exist_ok=True)
        
        for image_id, image_data in self.images.items():
            output_path = os.path.join(output_dir, image_id)
            with open(output_path, 'wb') as f:
                f.write(image_data['bytes'])
        
        return len(self.images)


def extract_images_reliably(pdf_path: str, page_nums: Optional[List[int]] = None,
                           mode: str = 'render', dpi: int = 150) -> Dict[int, List[Dict]]:
    """
    Convenience function to extract images from a PDF reliably.
    
    Args:
        pdf_path: Path to the PDF file
        page_nums: List of page numbers to process (None = all pages)
        mode: 'render' (always render) or 'hybrid' (try raw first)
        dpi: DPI for rendered images
        
    Returns:
        Dictionary mapping page numbers to lists of image dictionaries
    """
    doc = fitz.open(pdf_path)
    extractor = ReliableImageExtractor(doc, mode=mode, dpi=dpi)
    
    if page_nums is None:
        page_nums = range(len(doc))
    
    results = {}
    for page_num in page_nums:
        images = extractor.extract_page_images(page_num)
        if images:
            results[page_num] = images
    
    doc.close()
    return results


if __name__ == "__main__":
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python ReliableImageExtractor.py <pdf_path> [output_dir]")
        sys.exit(1)
    
    pdf_path = sys.argv[1]
    output_dir = sys.argv[2] if len(sys.argv) > 2 else "extracted_images"
    
    print(f"Extracting images from: {pdf_path}")
    print(f"Output directory: {output_dir}")
    
    results = extract_images_reliably(pdf_path, mode='render', dpi=150)
    
    import os
    os.makedirs(output_dir, exist_ok=True)
    
    total_images = 0
    for page_num, images in results.items():
        print(f"\nPage {page_num + 1}: {len(images)} images")
        for img in images:
            output_path = os.path.join(output_dir, img['id'])
            with open(output_path, 'wb') as f:
                f.write(img['bytes'])
            print(f"  - {img['id']}: {img['width']}x{img['height']} ({img['ext']})")
            total_images += 1
    
    print(f"\nTotal: {total_images} images extracted to {output_dir}")
