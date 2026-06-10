"""
LLM Structure Advisor for Fast PDF Processing

Provides structural hints to FastPDFProcessor by analyzing page images
with GPT-4o. The LLM identifies blockquotes, lists, poetry, and
epigraphs that are difficult to detect heuristically.

This is an ADVISORY layer — it provides hints that override the
heuristic-based decisions in FastPDFProcessor, but all text extraction,
font detection, styling, and spacing still come from PyMuPDF.
"""

import os
import json
import base64
import logging
import time
import re
import html as html_module
from typing import Dict, List, Optional, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed

logger = logging.getLogger('pdf2epub.llm_advisor')


class LLMStructureAdvisor:
    """
    Analyzes PDF page images using GPT-4o to provide structural
    classification hints for ambiguous content blocks.
    
    Returns structured JSON with blockquotes, lists, poetry, and
    epigraph regions identified by their vertical position on the page.
    """
    
    # The system prompt for structural analysis
    SYSTEM_PROMPT = (
        "You are a document structure analysis expert. "
        "Be precise, conservative, and abstention-first. "
        "Never hallucinate missing text, symbols, structure, or relationships. "
        "If something is unclear, omit it or return an empty result instead of guessing."
    )
    
    # The user prompt template for page analysis
    ANALYSIS_PROMPT = """Analyze this PDF page image and identify ALL structural elements.

For each distinct text region, classify it as one of:
- **heading_1**: Top-level heading (chapter title, part title) — largest text, often centered
- **heading_2**: Second-level heading (section title) — large text, bold
- **heading_3**: Third-level heading (subsection) — medium text, bold or slightly larger
- **heading_4**: Fourth-level heading (sub-subsection) — same size as body but bold
- **blockquote**: Indented quoted text from another source, usually with different styling
- **epigraph**: A short quotation at the beginning of a chapter/section
- **verse**: Lines of verse or poetry with intentional line breaks
- **list_ordered**: A numbered/lettered list (1., 2., a., b., i., ii.)
- **list_unordered**: A bulleted or dashed list (•, -, *, –)
- **table**: A tabular layout with rows and columns
- **formula**: A mathematical equation, expression or formula usually standing apart from text
- **caption**: A figure or table caption (e.g. "Figure 1:", "Table 2:")
- **footnote**: Footnote text at the bottom of the page, usually smaller font
- **sidebar**: Text in a box, callout, or sidebar separate from main flow
- **code_block**: Monospace/code text block
- **paragraph_break**: A visual paragraph boundary — use this when you see two or more distinct paragraphs that appear to be merged/adjacent with no blank line between them. Mark the y position of the START of each new paragraph (after the first one). This is critical for dialogue, short paragraphs, and indented text blocks.

Return ONLY a JSON object with this EXACT structure (no markdown, no explanation):
{
  "elements": [
    {
      "type": "heading_1|heading_2|heading_3|heading_4|blockquote|epigraph|verse|list_ordered|list_unordered|table|formula|caption|footnote|sidebar|code_block|paragraph_break",
      "y_start_pct": 0.15,
      "y_end_pct": 0.35,
      "text_preview": "first few words of the element...",
      "heading_level": 1
    }
  ]
}

RULES:
1. y_start_pct and y_end_pct are the vertical position as percentage of page height (0.0 = top, 1.0 = bottom)
2. Include ALL non-normal elements — headings, blockquotes, lists, tables, captions, footnotes, sidebars, code
3. Be precise with vertical positions — they will be used to match against extracted text blocks
4. If the page has NO special structural elements, return: {"elements": []}
5. Do NOT include headers, footers, or page numbers in the running header/footer sense
6. For headings: heading_level field is required (1, 2, 3, or 4)
7. A blockquote is indented text quoting another source — NOT just any indented paragraph
8. Footnotes are typically at the very bottom of the page in smaller font, often separated by a line
9. Captions follow images or tables and start with "Figure", "Fig.", "Table", "Plate", etc.
10. For paragraph_break: mark EVERY place where a new paragraph visually starts within what looks like a merged text block. Short lines followed by a new indented or dialogue line are strong signals. y_start_pct should be the top of the NEW paragraph line.
11. Be thorough: near-100% accuracy requires identifying every non-body element.
12. NEVER invent text, labels, or regions that are not clearly visible.
13. If a region is ambiguous, leave it out instead of guessing.
14. text_preview must be copied only from clearly visible text; if unclear, use an empty string."""

    # All valid element types the LLM can return
    VALID_TYPES = frozenset({
        "heading_1", "heading_2", "heading_3", "heading_4",
        "blockquote", "epigraph", "verse",
        "list_ordered", "list_unordered",
        "table", "formula", "caption", "footnote", "sidebar", "code_block",
        "paragraph_break"  # marks where a visual paragraph boundary exists within a merged block
    })

    def __init__(self, api_key: str = None, model: str = "gpt-5-mini",
                 max_workers: int = 10, dpi: int = 200,
                 reasoning_effort: str = "medium", temperature: float = 1.0):
        """
        Initialize the LLM Structure Advisor.
        
        Args:
            api_key: OpenAI API key (falls back to OPENAI_API_KEY env var)
            model: Model to use for analysis (default: gpt-5-mini)
            max_workers: Max parallel API calls
            dpi: DPI for page rendering (lower = faster + cheaper, 100 is enough for structure)
            reasoning_effort: GPT-5 reasoning effort to request (default: minimal)
            temperature: Sampling temperature to use where the model supports it
        """
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        base_url = os.environ.get("OPENAI_BASE_URL")
        if not self.api_key and base_url:
            self.api_key = "dummy-local-key"
            
        self.model = model
        self.max_workers = max_workers
        self.dpi = dpi
        self.reasoning_effort = reasoning_effort
        self.temperature = temperature
        self._cache: Dict[int, Dict] = {}  # page_num -> structure hints
        self._block_semantics_cache: Dict[Tuple, Dict] = {}
        self._reading_order_cache: Dict[Tuple, List[int]] = {}
        self._script_cache: Dict[Tuple, Dict[int, str]] = {}
        self._client = None
        self._consecutive_failures = 0
        self._circuit_breaker_threshold = 3  # disable after N consecutive connection errors
        self._circuit_open = False
        
        if not self.api_key:
            logger.warning("No OpenAI API key provided — LLM structure hints will be disabled")
        else:
            try:
                from openai import OpenAI
                self._client = OpenAI(
                    api_key=self.api_key,
                    max_retries=3,
                    timeout=30.0,
                )
                logger.info(f"LLM Structure Advisor initialized (model={model}, dpi={dpi})")
            except ImportError:
                logger.warning("openai package not installed — LLM structure hints disabled")
            except Exception as e:
                logger.warning(f"Failed to initialize OpenAI client: {e}")
    
    @property
    def is_available(self) -> bool:
        """Check if the advisor is ready to provide hints."""
        return self._client is not None and not self._circuit_open

    def _record_success(self):
        """Reset the consecutive failure counter on a successful API call."""
        self._consecutive_failures = 0

    def _record_failure(self, error):
        """Track consecutive failures and trip the circuit breaker if threshold is reached."""
        self._consecutive_failures += 1
        if self._consecutive_failures >= self._circuit_breaker_threshold and not self._circuit_open:
            self._circuit_open = True
            logger.error(
                f"Circuit breaker OPEN: {self._consecutive_failures} consecutive LLM failures. "
                f"Disabling LLM calls for the rest of this session. Last error: {error}"
            )

    def _supports_temperature(self) -> bool:
        """
        GPT-5 family models with reasoning enabled reject `temperature`.
        Keep the requested value on the instance, but omit it for unsupported combinations.
        """
        model_name = (self.model or "").strip().lower()
        if model_name.startswith("gpt-5.1"):
            return self.reasoning_effort in {"none", ""}
        if model_name.startswith("gpt-5"):
            return False
        return True

    @staticmethod
    def _extract_output_text(response) -> str:
        """Extract plain text from a Chat API response object."""
        try:
            return response.choices[0].message.content.strip()
        except Exception:
            return ""

    def _create_response(self, instructions: str, input_payload, max_output_tokens: int):
        """Call the OpenAI Chat Completions API with the configured reasoning settings."""
        if self._circuit_open:
            raise RuntimeError("Circuit breaker is open — LLM calls disabled")
        
        messages = [{"role": "system", "content": instructions}] + input_payload
        
        kwargs = {
            "model": self.model,
            "messages": messages,
        }
        
        model_name = self.model.strip().lower()
        if model_name.startswith("o1") or model_name.startswith("o3") or model_name.startswith("gpt-5"):
            kwargs["reasoning_effort"] = self.reasoning_effort
            kwargs["max_completion_tokens"] = max_output_tokens
        else:
            kwargs["max_tokens"] = max_output_tokens
            if self._supports_temperature():
                kwargs["temperature"] = self.temperature
                
        try:
            result = self._client.chat.completions.create(**kwargs)
            self._record_success()
            return result
        except Exception as e:
            self._record_failure(e)
            raise

    def _text_input(self, prompt: str):
        """Build a text-only Chat API input payload."""
        return [{
            "role": "user",
            "content": prompt
        }]

    def _image_input(self, prompt: str, image_url: str):
        """Build a text+image Chat API input payload."""
        return [{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": image_url}}
            ]
        }]
    
    def analyze_page(self, doc, page_num: int) -> Dict:
        """
        Analyze a single page and return structural hints.
        
        Args:
            doc: PyMuPDF document object
            page_num: Page index (0-based)
            
        Returns:
            Dictionary with structural hints:
            {
                "elements": [
                    {"type": "blockquote", "y_start_pct": 0.15, "y_end_pct": 0.35, "text_preview": "..."},
                    ...
                ]
            }
        """
        # Check cache first
        if page_num in self._cache:
            return self._cache[page_num]
        
        if not self.is_available:
            return {"elements": []}
        
        try:
            page = doc[page_num]
            
            # Render page to image at lower DPI (structure analysis doesn't need high res)
            pix = page.get_pixmap(dpi=self.dpi)
            img_bytes = pix.tobytes("png")
            base64_image = base64.b64encode(img_bytes).decode('utf-8')
            
            # Call the LLM
            response = self._create_response(
                instructions=self.SYSTEM_PROMPT,
                input_payload=self._image_input(self.ANALYSIS_PROMPT, f"data:image/png;base64,{base64_image}"),
                max_output_tokens=1500
            )
            
            raw_content = self._extract_output_text(response)
            
            # Clean up any markdown wrapping
            if raw_content.startswith("```json"):
                raw_content = raw_content[7:]
            elif raw_content.startswith("```"):
                raw_content = raw_content[3:]
            if raw_content.endswith("```"):
                raw_content = raw_content[:-3]
            raw_content = raw_content.strip()
            
            # Parse JSON
            result = json.loads(raw_content)
            
            # Validate structure
            if "elements" not in result:
                result = {"elements": []}
            
            # Filter out invalid elements
            valid_elements = []
            for elem in result.get("elements", []):
                if all(k in elem for k in ["type", "y_start_pct", "y_end_pct"]):
                    # Validate type
                    if elem["type"] in self.VALID_TYPES:
                        # Validate percentages
                        y_start = float(elem["y_start_pct"])
                        y_end = float(elem["y_end_pct"])
                        if 0 <= y_start <= 1 and 0 <= y_end <= 1 and y_start < y_end:
                            elem["y_start_pct"] = y_start
                            elem["y_end_pct"] = y_end
                            # Normalize heading_level for heading types
                            if elem["type"].startswith("heading_"):
                                try:
                                    elem["heading_level"] = int(elem.get("heading_level", elem["type"][-1]))
                                except (ValueError, TypeError):
                                    elem["heading_level"] = int(elem["type"][-1])
                            valid_elements.append(elem)
            
            result["elements"] = valid_elements
            
            # Cache the result
            self._cache[page_num] = result
            
            if valid_elements:
                logger.info(f"Page {page_num}: LLM found {len(valid_elements)} structural elements: "
                           f"{[e['type'] for e in valid_elements]}")
            
            return result
            
        except json.JSONDecodeError as e:
            logger.warning(f"Page {page_num}: Failed to parse LLM response as JSON: {e}")
            self._cache[page_num] = {"elements": []}
            return {"elements": []}
        except Exception as e:
            logger.warning(f"Page {page_num}: LLM analysis failed: {e}")
            self._cache[page_num] = {"elements": []}
            return {"elements": []}
    
    def analyze_pages_batch(self, doc, page_nums: List[int], 
                           progress_callback=None) -> Dict[int, Dict]:
        """
        Analyze multiple pages in parallel for faster processing.
        
        Args:
            doc: PyMuPDF document object
            page_nums: List of page indices to analyze
            progress_callback: Optional callback(current, total, message)
            
        Returns:
            Dictionary mapping page_num -> structural hints
        """
        if not self.is_available:
            return {p: {"elements": []} for p in page_nums}
        
        results = {}
        total = len(page_nums)
        
        # Filter out already-cached pages
        uncached = [p for p in page_nums if p not in self._cache]
        for p in page_nums:
            if p in self._cache:
                results[p] = self._cache[p]
        
        if not uncached:
            return results
        
        logger.info(f"Analyzing {len(uncached)} pages with LLM (parallel, max_workers={self.max_workers})")
        start_time = time.time()
        
        completed = len(results)
        
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            future_to_page = {
                executor.submit(self.analyze_page, doc, page_num): page_num
                for page_num in uncached
            }
            
            for future in as_completed(future_to_page):
                page_num = future_to_page[future]
                try:
                    result = future.result()
                    results[page_num] = result
                except Exception as e:
                    logger.warning(f"Page {page_num}: Batch analysis failed: {e}")
                    results[page_num] = {"elements": []}
                
                completed += 1
                if progress_callback:
                    progress_callback(completed, total, 
                                    f'Analyzing page structure {completed}/{total}...')
        
        elapsed = time.time() - start_time
        logger.info(f"LLM structure analysis complete: {len(uncached)} pages in {elapsed:.1f}s "
                   f"({elapsed/max(len(uncached),1):.2f}s/page)")
        
        return results
    
    def get_hints_for_block(self, page_num: int, block_bbox: tuple, 
                           page_height: float) -> Optional[Dict]:
        """
        Get the structural hint for a specific text block based on its position.
        
        Args:
            page_num: Page index
            block_bbox: Block bounding box (x0, y0, x1, y1)
            page_height: Page height in points
            
        Returns:
            The matching element hint dict, or None if no hint
        """
        if page_num not in self._cache:
            return None
        
        hints = self._cache[page_num]
        if not hints.get("elements"):
            return None
        
        # Convert block position to percentage
        block_y_start = block_bbox[1] / page_height
        block_y_end = block_bbox[3] / page_height
        block_y_center = (block_y_start + block_y_end) / 2
        
        # Find the best matching element
        best_match = None
        best_overlap = 0
        
        for elem in hints["elements"]:
            elem_y_start = elem["y_start_pct"]
            elem_y_end = elem["y_end_pct"]
            
            # Calculate overlap
            overlap_start = max(block_y_start, elem_y_start)
            overlap_end = min(block_y_end, elem_y_end)
            overlap = max(0, overlap_end - overlap_start)
            
            # Also check if block center falls within element
            center_in_range = elem_y_start <= block_y_center <= elem_y_end
            
            if overlap > 0 or center_in_range:
                # Calculate score: overlap ratio relative to block height
                block_height = max(block_y_end - block_y_start, 0.001)
                overlap_ratio = overlap / block_height
                
                # Bonus for center being in range
                score = overlap_ratio + (0.5 if center_in_range else 0)
                
                if score > best_overlap:
                    best_overlap = score
                    best_match = elem
        
        # Only return if we have a reasonable match (at least 30% overlap or center match)
        if best_match and best_overlap >= 0.3:
            return best_match
        
        return None
    
    def is_blockquote(self, page_num: int, block_bbox: tuple, 
                      page_height: float) -> Optional[bool]:
        """
        Check if a block is identified as a blockquote by the LLM.
        
        Returns:
            True if LLM says blockquote/epigraph
            False if LLM analyzed this region and says it's NOT a blockquote
            None if LLM has no opinion (no hint for this region)
        """
        hint = self.get_hints_for_block(page_num, block_bbox, page_height)
        if hint is None:
            return None  # No opinion
        
        return hint["type"] in ("blockquote", "epigraph")
    
    def get_list_type(self, page_num: int, block_bbox: tuple,
                      page_height: float) -> Optional[str]:
        """
        Check if a block is identified as a list by the LLM.
        
        Returns:
            "ordered" or "unordered" if LLM identifies a list
            None if no list detected
        """
        hint = self.get_hints_for_block(page_num, block_bbox, page_height)
        if hint is None:
            return None
        
        if hint["type"] == "list_ordered":
            return "ordered"
        elif hint["type"] == "list_unordered":
            return "unordered"
        
        return None
    
    def is_verse(self, page_num: int, block_bbox: tuple,
                 page_height: float) -> Optional[bool]:
        """
        Check if a block is identified as verse/poetry by the LLM.
        
        Returns:
            True if LLM says verse/poetry
            None if no opinion
        """
        hint = self.get_hints_for_block(page_num, block_bbox, page_height)
        if hint is None:
            return None
        
        return hint["type"] == "verse"
    
    def get_heading_level(self, page_num: int, block_bbox: tuple,
                          page_height: float) -> Optional[int]:
        """
        Get the heading level for a block if LLM identifies it as a heading.
        
        Returns:
            1-4 if LLM identifies a heading, None otherwise
        """
        hint = self.get_hints_for_block(page_num, block_bbox, page_height)
        if hint is None:
            return None
        if hint["type"].startswith("heading_"):
            return hint.get("heading_level", int(hint["type"][-1]))
        return None

    def is_caption(self, page_num: int, block_bbox: tuple,
                   page_height: float) -> bool:
        """Check if a block is a figure/table caption."""
        hint = self.get_hints_for_block(page_num, block_bbox, page_height)
        if hint is None:
            return False
        return hint["type"] == "caption"

    def is_footnote(self, page_num: int, block_bbox: tuple,
                    page_height: float) -> bool:
        """Check if a block is a footnote."""
        hint = self.get_hints_for_block(page_num, block_bbox, page_height)
        if hint is None:
            return False
        return hint["type"] == "footnote"

    def is_table(self, page_num: int, block_bbox: tuple,
                 page_height: float) -> bool:
        """Check if a block is a table."""
        hint = self.get_hints_for_block(page_num, block_bbox, page_height)
        if hint is None:
            return False
        return hint["type"] == "table"

    def is_formula(self, page_num: int, block_bbox: tuple,
                   page_height: float) -> bool:
        """Check if a block is a formula."""
        hint = self.get_hints_for_block(page_num, block_bbox, page_height)
        if hint is None:
            return False
        return hint["type"] == "formula"

    def is_sidebar(self, page_num: int, block_bbox: tuple,
                   page_height: float) -> bool:
        """Check if a block is a sidebar/callout."""
        hint = self.get_hints_for_block(page_num, block_bbox, page_height)
        if hint is None:
            return False
        return hint["type"] == "sidebar"

    def is_code_block(self, page_num: int, block_bbox: tuple,
                      page_height: float) -> bool:
        """Check if a block is a code block."""
        hint = self.get_hints_for_block(page_num, block_bbox, page_height)
        if hint is None:
            return False
        return hint["type"] == "code_block"

    def get_paragraph_break_lines(self, page_num: int, block_bbox: tuple,
                                   page_height: float, lines: list) -> List[int]:
        """
        Get line indices where new paragraphs start within a merged block,
        using the LLM's paragraph_break hints from the page image analysis.

        Args:
            page_num: Page index
            block_bbox: Block bounding box (x0, y0, x1, y1)
            page_height: Page height in points
            lines: List of PyMuPDF line dicts for this block

        Returns:
            Sorted list of line indices (1-based) where a new paragraph starts.
            Empty list means no splits detected.
        """
        if page_num not in self._cache or not lines:
            return []

        hints = self._cache[page_num]
        break_elements = [e for e in hints.get("elements", []) if e["type"] == "paragraph_break"]
        if not break_elements:
            return []

        # Build a list of (y_center_pct) for each line in the block
        line_y_centers = []
        for line in lines:
            bbox = line.get("bbox")
            if bbox:
                y_center = ((bbox[1] + bbox[3]) / 2) / page_height
            else:
                y_center = None
            line_y_centers.append(y_center)

        split_indices = set()
        for elem in break_elements:
            y_start = elem["y_start_pct"]
            y_end = elem["y_end_pct"]
            # Find the first line whose y_center falls within this break region
            for i, yc in enumerate(line_y_centers):
                if yc is not None and y_start <= yc <= y_end:
                    if i > 0:  # Never split before the first line
                        split_indices.add(i)
                    break

        return sorted(split_indices)

    def classify_block_lines(self, lines_text: List[str], context: str = "") -> List[int]:
        """
        Use LLM (text-only, no image) to identify paragraph break indices within
        a list of text lines from a single PDF block.

        This is a targeted call used when heuristics are uncertain — e.g. for
        indented dialogue blocks where multiple paragraphs are merged.

        Args:
            lines_text: Plain text of each line in the block
            context: Optional surrounding context (e.g. page language hint)

        Returns:
            List of line indices (0-based) where a NEW paragraph starts.
            Index 0 is never returned (it's always the start of the first paragraph).
            Returns empty list if LLM is unavailable or finds no splits.
        """
        if not self.is_available or not lines_text or len(lines_text) < 2:
            return []

        # Build numbered line list for the prompt
        numbered = "\n".join(f"{i}: {t}" for i, t in enumerate(lines_text))

        prompt = (
            "You are given a list of text lines extracted from a PDF. "
            "These lines may belong to one paragraph or multiple paragraphs that were merged together.\n\n"
            "Lines:\n"
            f"{numbered}\n\n"
            "Identify the line indices where a NEW paragraph starts (index 0 is always the first paragraph, never include it).\n"
            "A new paragraph starts when:\n"
            "- The previous line is a short/incomplete line (paragraph ending)\n"
            "- The current line starts a new thought, dialogue, or sentence\n"
            "- There is a clear topic or speaker change\n\n"
            f"{('Context: ' + context) if context else ''}\n\n"
            "Return ONLY a JSON array of integer indices, e.g. [2, 5, 8]. "
            "If all lines belong to one paragraph, return []."
        )

        try:
            response = self._create_response(
                instructions="You are a precise text segmentation assistant.",
                input_payload=self._text_input(prompt),
                max_output_tokens=200
            )
            raw = self._extract_output_text(response)
            # Strip markdown if present
            if raw.startswith("```"):
                raw = raw.split("```")[1].strip()
                if raw.startswith("json"):
                    raw = raw[4:].strip()
            result = json.loads(raw)
            if isinstance(result, list):
                # Validate: only integers > 0 and < len(lines_text)
                valid = sorted(set(
                    int(i) for i in result
                    if isinstance(i, (int, float)) and 0 < int(i) < len(lines_text)
                ))
                logger.debug(f"LLM classify_block_lines: splits at {valid}")
                return valid
        except Exception as e:
            logger.debug(f"classify_block_lines failed: {e}")

        return []

    @staticmethod
    def _strip_code_fences(raw: str) -> str:
        """Remove optional markdown code fences from model output."""
        raw = (raw or "").strip()
        if raw.startswith("```json"):
            raw = raw[7:]
        elif raw.startswith("```html"):
            raw = raw[7:]
        elif raw.startswith("```"):
            raw = raw[3:]
        if raw.endswith("```"):
            raw = raw[:-3]
        return raw.strip()

    @staticmethod
    def _bbox_cache_key(bbox: tuple) -> Tuple[float, float, float, float]:
        return tuple(round(float(v), 1) for v in bbox)

    def _crop_region_base64(self, doc, page_num: int, bbox: tuple, dpi: int = 200, padding: int = 6) -> str:
        """Render a cropped region of a page and return it as base64 PNG."""
        import fitz

        page = doc[page_num]
        rect = fitz.Rect(bbox) + fitz.Rect(-padding, -padding, padding, padding)
        rect = rect.intersect(page.rect)
        pix = page.get_pixmap(clip=rect, dpi=dpi)
        return base64.b64encode(pix.tobytes("png")).decode("utf-8")

    def classify_top_region_role(self, doc, page_num: int, bbox: tuple, text: str,
                                 context: str = "") -> Optional[str]:
        """
        Classify an ambiguous top-of-page block as a title, running header, or body text.
        """
        if not self.is_available or not text or not bbox:
            return None

        cache_key = ("top-region", page_num, self._bbox_cache_key(bbox), text[:200], context[:120])
        if cache_key in self._block_semantics_cache:
            return self._block_semantics_cache[cache_key].get("role")

        try:
            image_b64 = self._crop_region_base64(doc, page_num, bbox, dpi=220, padding=8)
            prompt = (
                "Classify this top-of-page PDF text region.\n\n"
                f"Text:\n{text}\n\n"
                f"{('Context: ' + context + chr(10) + chr(10)) if context else ''}"
                "Choose exactly one role:\n"
                '- "document_title": real title/chapter/section heading that should be preserved\n'
                '- "running_header": repeated page header that should be removed\n'
                '- "body_text": ordinary content near the top that should be preserved\n'
                '- "page_number": standalone folio/page number\n'
                '- "unknown": use this if the crop is ambiguous or unreadable\n\n'
                "Critical rules:\n"
                "1. Do not guess from layout alone if the text is ambiguous.\n"
                "2. Do not invent missing text.\n"
                "3. Prefer unknown over a wrong label.\n\n"
                'Return ONLY JSON like {"role":"document_title","confidence":0.94}.'
            )
            response = self._create_response(
                instructions="You classify document regions and return only valid JSON.",
                input_payload=self._image_input(prompt, f"data:image/png;base64,{image_b64}"),
                max_output_tokens=120
            )
            raw = self._strip_code_fences(self._extract_output_text(response))
            data = json.loads(raw)
            role = data.get("role")
            if role in {"document_title", "running_header", "body_text", "page_number", "unknown"}:
                self._block_semantics_cache[cache_key] = {"role": role}
                return None if role == "unknown" else role
        except Exception as e:
            logger.debug(f"classify_top_region_role failed: {e}")

        self._block_semantics_cache[cache_key] = {"role": None}
        return None

    def classify_block_semantics(self, doc, page_num: int, bbox: tuple,
                                 lines_text: List[str], context: str = "") -> Optional[Dict]:
        """
        Classify an ambiguous text block for indentation/layout semantics.
        """
        if not self.is_available or not bbox or not lines_text:
            return None

        cache_key = (
            "block-semantics",
            page_num,
            self._bbox_cache_key(bbox),
            tuple(t.strip()[:120] for t in lines_text[:12]),
            context[:160]
        )
        if cache_key in self._block_semantics_cache:
            return self._block_semantics_cache[cache_key]

        try:
            image_b64 = self._crop_region_base64(doc, page_num, bbox, dpi=220, padding=8)
            numbered = "\n".join(f"{i}: {t}" for i, t in enumerate(lines_text[:20]))
            prompt = (
                "Classify this PDF block by its layout/indentation semantics.\n\n"
                "Possible kinds:\n"
                '- "paragraph"\n'
                '- "blockquote"\n'
                '- "verse"\n'
                '- "list_ordered"\n'
                '- "list_unordered"\n'
                '- "hanging_indent"\n'
                '- "first_line_indent"\n'
                '- "code_block"\n'
                '- "heading"\n'
                '- "unknown"\n\n'
                f"Lines:\n{numbered}\n\n"
                f"{('Context: ' + context + chr(10) + chr(10)) if context else ''}"
                "Critical rules:\n"
                "1. Classify only what is clearly supported by the crop and lines.\n"
                "2. Never infer missing bullets, numbering, or quote markers.\n"
                "3. Prefer unknown over a wrong structural label.\n\n"
                'Return ONLY JSON like {"kind":"blockquote","confidence":0.91}.'
            )
            response = self._create_response(
                instructions="You classify PDF text blocks and return only valid JSON.",
                input_payload=self._image_input(prompt, f"data:image/png;base64,{image_b64}"),
                max_output_tokens=140
            )
            raw = self._strip_code_fences(self._extract_output_text(response))
            data = json.loads(raw)
            kind = data.get("kind")
            if kind in {
                "paragraph", "blockquote", "verse", "list_ordered", "list_unordered",
                "hanging_indent", "first_line_indent", "code_block", "heading", "unknown"
            }:
                result = {
                    "kind": kind,
                    "confidence": float(data.get("confidence", 0.0) or 0.0)
                }
                self._block_semantics_cache[cache_key] = result
                return None if kind == "unknown" else result
        except Exception as e:
            logger.debug(f"classify_block_semantics failed: {e}")

        self._block_semantics_cache[cache_key] = None
        return None

    def classify_block_indent(self, doc, page_num: int, block_bbox: tuple,
                              lines_text: List[str], x_positions: List[float],
                              context: str = "") -> Optional[Dict]:
        """
        Classify the indentation pattern of a text block using visual + positional data.

        Returns a dict with:
          - indent_type: "first_line_indent" | "block_indent" | "no_indent" | "mixed"
          - paragraph_indices: list of 0-based line indices where new paragraphs start (never 0)
          - confidence: float 0-1

        This allows the caller to decide whether indented lines are just first-line
        indents of normal paragraphs (should NOT get padding-left) vs genuinely
        indented blocks (blockquotes, nested content).
        """
        if not self.is_available or not block_bbox or not lines_text:
            return None

        cache_key = (
            "block-indent",
            page_num,
            self._bbox_cache_key(block_bbox),
            tuple(t.strip()[:100] for t in lines_text[:20]),
            tuple(round(x, 1) for x in x_positions[:20]),
            context[:120]
        )
        if cache_key in self._block_semantics_cache:
            return self._block_semantics_cache[cache_key]

        try:
            image_b64 = self._crop_region_base64(doc, page_num, block_bbox, dpi=220, padding=10)
            numbered = "\n".join(
                f"{i}: (x={x_positions[i]:.1f}pt) {t}"
                for i, t in enumerate(lines_text[:25])
            )
            prompt = (
                "Analyze the indentation pattern of this PDF text block.\n\n"
                "I provide each line with its left-edge x-position in points.\n\n"
                f"Lines:\n{numbered}\n\n"
                f"{('Context: ' + context + chr(10) + chr(10)) if context else ''}"
                "Classify the indent_type as one of:\n"
                '- "first_line_indent": paragraphs where the FIRST line is indented and '
                "subsequent lines are flush left (standard book paragraph style). "
                "Each indented line starts a NEW paragraph.\n"
                '- "block_indent": the ENTIRE block is indented relative to body text '
                "(e.g. blockquote, nested content, extract). ALL lines share the same "
                "left margin which is further right than body text.\n"
                '- "no_indent": all lines start at approximately the same x-position, '
                "no meaningful indentation differences.\n"
                '- "mixed": multiple distinct indent patterns that don\'t fit the above.\n\n'
                "Also return paragraph_indices: 0-based indices where a new paragraph starts "
                "(never include 0). For first_line_indent, each indented line IS a paragraph start.\n\n"
                "########## CRITICAL: AVOID FALSE block_indent ##########\n"
                "The most damaging error is classifying as block_indent when it should be "
                "first_line_indent. block_indent causes the ENTIRE paragraph to shift right "
                "in the output, which looks terrible and wrong.\n\n"
                "RULES (in order of importance):\n"
                "1. DEFAULT ASSUMPTION: In books and documents, first_line_indent is by far "
                "the most common pattern (>90% of cases). Start with this assumption.\n"
                "2. block_indent is EXTREMELY RARE — only use it when you are >95% confident "
                "that ALL lines in the block are genuinely shifted right as a quote/extract. "
                "The indent must be LARGE (>40pt) AND uniform across ALL lines.\n"
                "3. If SOME lines are indented ~10-40pt more than others, and those indented "
                "lines appear to START new paragraphs: this is first_line_indent.\n"
                "4. If ALL lines have the same x-position (within 5pt), use no_indent.\n"
                "5. If you see ALTERNATING indent patterns, it's first_line_indent.\n"
                "6. LOOK AT THE IMAGE to confirm your classification.\n"
                "7. When in doubt between block_indent and first_line_indent, "
                "ALWAYS choose first_line_indent.\n"
                "8. When in doubt between block_indent and no_indent, "
                "ALWAYS choose no_indent.\n\n"
                'Return ONLY JSON: {"indent_type":"first_line_indent","paragraph_indices":[5,12],"confidence":0.92}'
            )
            response = self._create_response(
                instructions="You classify PDF text block indentation and return only valid JSON.",
                input_payload=self._image_input(prompt, f"data:image/png;base64,{image_b64}"),
                max_output_tokens=200
            )
            raw = self._strip_code_fences(self._extract_output_text(response))
            data = json.loads(raw)
            indent_type = data.get("indent_type")
            if indent_type in {"first_line_indent", "block_indent", "no_indent", "mixed"}:
                indices = data.get("paragraph_indices", [])
                if not isinstance(indices, list):
                    indices = []
                indices = sorted(set(
                    int(i) for i in indices
                    if isinstance(i, (int, float)) and 0 < int(i) < len(lines_text)
                ))
                result = {
                    "indent_type": indent_type,
                    "paragraph_indices": indices,
                    "confidence": float(data.get("confidence", 0.0) or 0.0)
                }
                self._block_semantics_cache[cache_key] = result
                return result
        except Exception as e:
            logger.debug(f"classify_block_indent failed: {e}")

        self._block_semantics_cache[cache_key] = None
        return None

    def recover_block_structure(self, doc, page_num: int, bbox: tuple,
                                lines_text: List[str], context: str = "") -> Optional[Dict]:
        """
        Recover paragraph boundaries and layout semantics for an ambiguous block.
        """
        if not self.is_available or not bbox or not lines_text:
            return None

        cache_key = (
            "block-recovery",
            page_num,
            self._bbox_cache_key(bbox),
            tuple(t.strip()[:160] for t in lines_text[:24]),
            context[:200]
        )
        if cache_key in self._block_semantics_cache:
            return self._block_semantics_cache[cache_key]

        try:
            image_b64 = self._crop_region_base64(doc, page_num, bbox, dpi=240, padding=10)
            numbered = "\n".join(f"{i}: {t}" for i, t in enumerate(lines_text[:30]))
            prompt = (
                "Analyze this cropped PDF text block and recover its structure.\n\n"
                "Return the dominant layout kind plus any paragraph starts inside the block.\n\n"
                "Allowed kinds:\n"
                '- "paragraph"\n'
                '- "blockquote"\n'
                '- "verse"\n'
                '- "list_ordered"\n'
                '- "list_unordered"\n'
                '- "hanging_indent"\n'
                '- "first_line_indent"\n'
                '- "code_block"\n'
                '- "heading"\n'
                '- "unknown"\n\n'
                f"Lines:\n{numbered}\n\n"
                f"{('Context: ' + context + chr(10) + chr(10)) if context else ''}"
                "Rules:\n"
                "1. paragraph_starts must contain only 0-based indices where a NEW paragraph starts; never include 0.\n"
                "2. Only split when the visual evidence is clear.\n"
                "3. preserve_line_breaks should be true only for verse, code, or truly line-sensitive layouts.\n"
                "4. Never invent bullets, numbering, or paragraph breaks.\n"
                "5. Prefer unknown over a wrong answer.\n\n"
                'Return ONLY JSON like {"kind":"paragraph","paragraph_starts":[3],"preserve_line_breaks":false,"confidence":0.93}.'
            )
            response = self._create_response(
                instructions="You recover PDF block structure and return only valid JSON.",
                input_payload=self._image_input(prompt, f"data:image/png;base64,{image_b64}"),
                max_output_tokens=220
            )
            raw = self._strip_code_fences(self._extract_output_text(response))
            data = json.loads(raw)
            kind = data.get("kind")
            if kind in {
                "paragraph", "blockquote", "verse", "list_ordered", "list_unordered",
                "hanging_indent", "first_line_indent", "code_block", "heading", "unknown"
            }:
                starts = data.get("paragraph_starts", [])
                if not isinstance(starts, list):
                    starts = []
                starts = sorted(set(
                    int(i) for i in starts
                    if isinstance(i, (int, float)) and 0 < int(i) < len(lines_text)
                ))
                result = {
                    "kind": kind,
                    "paragraph_starts": starts,
                    "preserve_line_breaks": bool(data.get("preserve_line_breaks", False)),
                    "confidence": float(data.get("confidence", 0.0) or 0.0)
                }
                self._block_semantics_cache[cache_key] = result
                return None if kind == "unknown" and not starts else result
        except Exception as e:
            logger.debug(f"recover_block_structure failed: {e}")

        self._block_semantics_cache[cache_key] = None
        return None

    def should_merge_paragraphs(self, previous_text: str, next_text: str,
                                context: str = "") -> Optional[bool]:
        """
        Decide whether two page-boundary fragments belong to the same paragraph.
        """
        if not self.is_available or not previous_text or not next_text:
            return None

        cache_key = (
            "cross-page-merge",
            previous_text[-220:],
            next_text[:220],
            context[:120]
        )
        if cache_key in self._block_semantics_cache:
            return self._block_semantics_cache[cache_key].get("merge")

        try:
            prompt = (
                "Decide whether these two text fragments belong to the SAME paragraph across a PDF page break.\n\n"
                f"Fragment A (end of previous page):\n{previous_text[-500:]}\n\n"
                f"Fragment B (start of next page):\n{next_text[:500]}\n\n"
                f"{('Context: ' + context + chr(10) + chr(10)) if context else ''}"
                "Rules:\n"
                "1. merge=true only if Fragment B clearly continues the same sentence or paragraph.\n"
                "2. merge=false if Fragment B looks like a new paragraph, list item, heading, caption, or separate thought.\n"
                "3. Be conservative. If uncertain, return false.\n\n"
                'Return ONLY JSON like {"merge":true,"confidence":0.91}.'
            )
            response = self._create_response(
                instructions="You judge PDF page-break paragraph continuity and return only valid JSON.",
                input_payload=self._text_input(prompt),
                max_output_tokens=100
            )
            raw = self._strip_code_fences(self._extract_output_text(response))
            data = json.loads(raw)
            merge = data.get("merge")
            if isinstance(merge, bool):
                self._block_semantics_cache[cache_key] = {
                    "merge": merge,
                    "confidence": float(data.get("confidence", 0.0) or 0.0)
                }
                return merge
        except Exception as e:
            logger.debug(f"should_merge_paragraphs failed: {e}")

        self._block_semantics_cache[cache_key] = {"merge": None}
        return None

    def classify_script_spans(self, doc, page_num: int, line_bbox: tuple,
                              candidates: List[Dict], context: str = "") -> Dict[int, str]:
        """
        Review ambiguous inline spans and decide if they should be superscript/subscript.
        Returns a mapping of candidate index -> script type.
        """
        if not self.is_available or not line_bbox or not candidates:
            return {}

        cache_key = (
            "script-review",
            page_num,
            self._bbox_cache_key(line_bbox),
            tuple(
                (
                    int(c.get("index", -1)),
                    c.get("text", "")[:24],
                    round(float(c.get("font_size", 0.0)), 1),
                    c.get("heuristic", "normal")
                )
                for c in candidates
            ),
            context[:120]
        )
        if cache_key in self._script_cache:
            return self._script_cache[cache_key]

        try:
            image_b64 = self._crop_region_base64(doc, page_num, line_bbox, dpi=260, padding=6)
            lines = []
            for candidate in candidates:
                lines.append(
                    f'index={candidate.get("index")} text="{candidate.get("text","")}" '
                    f'font_size={candidate.get("font_size")} heuristic={candidate.get("heuristic","normal")}'
                )
            prompt = (
                "Review the cropped PDF line image and decide which candidate tokens are truly superscript or subscript.\n\n"
                "Candidates:\n"
                + "\n".join(lines)
                + "\n\n"
                + (f"Context: {context}\n\n" if context else "")
                + "Critical rules:\n"
                  "1. Only mark a token if it is definitely superscript or subscript.\n"
                  "2. Do not rewrite the text.\n"
                  "3. If uncertain, omit the token entirely.\n\n"
                + 'Return ONLY JSON like {"scripts":[{"index":3,"script":"superscript"},{"index":5,"script":"subscript"}]}. '
                  'Only include indices that are definitely scripts.'
            )
            response = self._create_response(
                instructions="You inspect PDF line images and return only valid JSON.",
                input_payload=self._image_input(prompt, f"data:image/png;base64,{image_b64}"),
                max_output_tokens=180
            )
            raw = self._strip_code_fences(self._extract_output_text(response))
            data = json.loads(raw)
            results = {}
            for item in data.get("scripts", []):
                idx = item.get("index")
                script = item.get("script")
                if isinstance(idx, int) and script in {"superscript", "subscript"}:
                    results[idx] = script
            self._script_cache[cache_key] = results
            return results
        except Exception as e:
            logger.debug(f"classify_script_spans failed: {e}")

        self._script_cache[cache_key] = {}
        return {}

    def reorder_page_elements(self, doc, page_num: int, elements: List[Dict]) -> List[int]:
        """
        Reorder page elements when heuristics suspect a multi-column or irregular layout.
        Returns a list of element indices in reading order.
        """
        if not self.is_available or len(elements) < 4:
            return []

        compact = []
        for elem in elements[:40]:
            bbox = elem.get("bbox")
            if not bbox:
                continue
            compact.append({
                "index": int(elem.get("index")),
                "type": elem.get("type", "text"),
                "preview": (elem.get("preview") or "")[:90],
                "bbox": [round(float(v), 1) for v in bbox]
            })

        if len(compact) < 4:
            return []

        cache_key = ("reading-order", page_num, tuple(
            (c["index"], c["type"], c["preview"], tuple(c["bbox"])) for c in compact
        ))
        if cache_key in self._reading_order_cache:
            return self._reading_order_cache[cache_key]

        try:
            page = doc[page_num]
            pix = page.get_pixmap(dpi=self.dpi)
            image_b64 = base64.b64encode(pix.tobytes("png")).decode("utf-8")
            prompt = (
                "Determine the natural reading order for these PDF page elements.\n"
                "Use the page image first, and the metadata as anchors.\n"
                "Return every index exactly once.\n"
                "If the order is ambiguous, fall back to the most conservative natural reading order and do not invent missing elements.\n\n"
                f"Elements:\n{json.dumps(compact, ensure_ascii=False)}\n\n"
                'Return ONLY JSON like {"order":[0,1,2,3]}.'
            )
            response = self._create_response(
                instructions="You determine reading order and return only valid JSON.",
                input_payload=self._image_input(prompt, f"data:image/png;base64,{image_b64}"),
                max_output_tokens=220
            )
            raw = self._strip_code_fences(self._extract_output_text(response))
            data = json.loads(raw)
            order = data.get("order", [])
            valid_indices = {c["index"] for c in compact}
            if isinstance(order, list) and set(order) == valid_indices and len(order) == len(valid_indices):
                self._reading_order_cache[cache_key] = order
                return order
        except Exception as e:
            logger.debug(f"reorder_page_elements failed: {e}")

        self._reading_order_cache[cache_key] = []
        return []

    @staticmethod
    def _normalize_formula_text(text: str) -> str:
        """Normalize formula text so formatting tags/entities can be compared safely."""
        text = html_module.unescape(re.sub(r'<[^>]+>', '', text or ''))
        substitutions = {
            '\u2044': '/',
            '\u2212': '-',
            '\u00d7': '*',
            '\u00f7': '/',
            '&frasl;': '/',
        }
        for old, new in substitutions.items():
            text = text.replace(old, new)
        text = re.sub(r'\s+', '', text)
        return text

    def extract_validated_formula_html(self, doc, page_num: int, bbox: tuple,
                                       source_text: str, inline: bool = False) -> str:
        """
        Refine a text-backed formula/canonical chemistry expression into HTML while
        enforcing that the LLM preserves the extracted source text.
        """
        if not self.is_available or not source_text or not bbox:
            return ""

        cache_key = (
            "validated-formula",
            page_num,
            self._bbox_cache_key(bbox),
            source_text[:240],
            inline
        )
        if cache_key in self._block_semantics_cache:
            return self._block_semantics_cache[cache_key].get("html", "")

        try:
            image_b64 = self._crop_region_base64(doc, page_num, bbox, dpi=260, padding=6)
            wrapper = "inline" if inline else "block"
            prompt = (
                "You are refining already-extracted PDF formula text into HTML.\n\n"
                f"Source text (must be preserved exactly, only formatting may change):\n{source_text}\n\n"
                "Rules:\n"
                "1. Do NOT add or remove characters or words.\n"
                "2. Keep the same reading order and symbols.\n"
                "3. Only add HTML formatting such as <sup>, <sub>, <span>, <i>, <b> when needed.\n"
                "4. Use plain HTML only. No markdown.\n"
                f"5. Return a single {wrapper} HTML fragment.\n"
                "6. Never expand abbreviations, infer hidden symbols, or normalize text beyond markup.\n"
                "7. If the source text and image disagree or are unclear, stay faithful to the source text.\n"
            )
            response = self._create_response(
                instructions="You refine math and chemistry notation and return only valid HTML.",
                input_payload=self._image_input(prompt, f"data:image/png;base64,{image_b64}"),
                max_output_tokens=220
            )
            raw = self._strip_code_fences(self._extract_output_text(response))
            if self._normalize_formula_text(raw) == self._normalize_formula_text(source_text):
                self._block_semantics_cache[cache_key] = {"html": raw.strip()}
                return raw.strip()
        except Exception as e:
            logger.debug(f"extract_validated_formula_html failed: {e}")

        self._block_semantics_cache[cache_key] = {"html": ""}
        return ""

    # ─────────────────────────────────────────────────────────────────────
    # Additional LLM-powered classifiers for aggressive reliability mode
    # ─────────────────────────────────────────────────────────────────────

    def classify_header_footer(self, doc, page_num: int, bbox: tuple,
                               text: str, position: str = "unknown",
                               context: str = "") -> Optional[Dict]:
        """
        Decide whether a text block is a header/footer or body content.

        Returns:
          {"role": "header"|"footer"|"page_number"|"body"|"title", "confidence": float}
        """
        if not self.is_available or not text.strip():
            return None

        cache_key = ("hf-classify", page_num, self._bbox_cache_key(bbox), text[:200])
        if cache_key in self._block_semantics_cache:
            return self._block_semantics_cache[cache_key]

        try:
            image_b64 = self._crop_region_base64(doc, page_num, bbox, dpi=180, padding=20)
            prompt = (
                "Classify this text region from a PDF page.\n\n"
                f'Text: "{text[:300]}"\n'
                f"Position on page: {position}\n"
                f"{('Context: ' + context + chr(10)) if context else ''}\n"
                "Classify as one of:\n"
                '- "header": running header — short text that repeats across pages '
                "(author name, book title, chapter title repeated at top). "
                "Usually 1-2 lines at the very top of the page, small font.\n"
                '- "footer": running footer — short text that repeats across pages at the bottom.\n'
                '- "page_number": standalone page number (Arabic or Roman numeral, possibly with decoration like dashes).\n'
                '- "title": document title, chapter title, or section heading (important content that must be kept).\n'
                '- "body": regular body text that should NOT be removed.\n\n'
                "CRITICAL RULES:\n"
                "1. Chapter titles, section headings, dedications, and epigraphs are NEVER headers/footers — classify as title or body.\n"
                "2. Running headers are SHORT (usually < 60 chars), repeat across pages, and appear at extreme top/bottom of the page.\n"
                "3. A page number is just a number (possibly with dashes like '— 42 —' or 'Page 42').\n"
                "4. If text is longer than ~80 characters or contains multiple sentences, it is almost certainly body text.\n"
                "5. When uncertain, classify as body — this prevents accidental content removal.\n\n"
                'Return ONLY JSON: {"role":"body","confidence":0.95}'
            )
            response = self._create_response(
                instructions="You classify PDF text as header/footer/body/title and return only valid JSON.",
                input_payload=self._image_input(prompt, f"data:image/png;base64,{image_b64}"),
                max_output_tokens=100
            )
            raw = self._strip_code_fences(self._extract_output_text(response))
            data = json.loads(raw)
            role = data.get("role")
            if role in {"header", "footer", "page_number", "body", "title"}:
                result = {"role": role, "confidence": float(data.get("confidence", 0.0) or 0.0)}
                self._block_semantics_cache[cache_key] = result
                return result
        except Exception as e:
            logger.debug(f"classify_header_footer failed: {e}")

        self._block_semantics_cache[cache_key] = None
        return None

    def should_dehyphenate(self, line_before: str, line_after: str,
                           language: str = "en_US") -> Optional[bool]:
        """
        Use LLM to decide whether a hyphen at the end of a line is a line-break
        hyphen (remove) or a legitimate compound-word hyphen (keep).

        Returns True → remove hyphen, False → keep hyphen, None → uncertain.
        """
        if not self.is_available or not line_before or not line_after:
            return None

        cache_key = ("dehyphenate", line_before[-120:], line_after[:120], language[:10])
        if cache_key in self._block_semantics_cache:
            cached = self._block_semantics_cache[cache_key]
            return cached.get("remove") if cached else None

        try:
            prompt = (
                f"Language: {language}\n"
                f'Line A (ends with hyphen): "{line_before[-200:]}"\n'
                f'Line B (continues): "{line_after[:200]}"\n\n'
                "Is the hyphen at the end of Line A a line-break hyphen that should be "
                "removed to join the word, or a legitimate compound-word hyphen that "
                "should be kept?\n\n"
                "Rules:\n"
                '1. If the word fragments form a single dictionary word when joined → remove=true\n'
                '2. If it is a compound word like "well-known", "self-aware" → remove=false\n'
                '3. If uncertain, prefer remove=true (most hyphens in PDFs are line-breaks)\n\n'
                'Return ONLY JSON: {"remove":true,"confidence":0.95}'
            )
            response = self._create_response(
                instructions="You judge PDF line-break hyphens and return only valid JSON.",
                input_payload=self._text_input(prompt),
                max_output_tokens=80
            )
            raw = self._strip_code_fences(self._extract_output_text(response))
            data = json.loads(raw)
            remove = data.get("remove")
            if isinstance(remove, bool):
                result = {"remove": remove, "confidence": float(data.get("confidence", 0.0) or 0.0)}
                self._block_semantics_cache[cache_key] = result
                return remove
        except Exception as e:
            logger.debug(f"should_dehyphenate (LLM) failed: {e}")

        self._block_semantics_cache[cache_key] = None
        return None

    def classify_paragraph_style(self, doc, page_num: int, block_bbox: tuple,
                                  text_preview: str, prev_text: str = "",
                                  context: str = "") -> Optional[Dict]:
        """
        Classify whether a paragraph should be styled as:
          - noindent (flush-left, continuation)
          - indent (first-line indent, new paragraph)
          - linespace (space-separated, new section)

        Returns {"style":"indent","confidence":0.9} or None.
        """
        if not self.is_available or not block_bbox:
            return None

        cache_key = (
            "para-style", page_num,
            self._bbox_cache_key(block_bbox),
            text_preview[:100],
            prev_text[-80:]
        )
        if cache_key in self._block_semantics_cache:
            return self._block_semantics_cache[cache_key]

        try:
            image_b64 = self._crop_region_base64(doc, page_num, block_bbox, dpi=180, padding=15)
            prompt = (
                "Classify the paragraph style of this PDF text block.\n\n"
                f'Text: "{text_preview[:300]}"\n'
                f'{("Previous paragraph ends: " + repr(prev_text[-150:]) + chr(10)) if prev_text else ""}'
                f"{('Context: ' + context + chr(10)) if context else ''}\n"
                "Classify as one of:\n"
                '- "indent": paragraph starts with a first-line indent (new paragraph)\n'
                '- "noindent": paragraph is flush left (continuation or no-indent style)\n'
                '- "linespace": paragraph is separated from previous by vertical space\n\n'
                'Return ONLY JSON: {"style":"indent","confidence":0.88}'
            )
            response = self._create_response(
                instructions="You classify PDF paragraph styles and return only valid JSON.",
                input_payload=self._image_input(prompt, f"data:image/png;base64,{image_b64}"),
                max_output_tokens=80
            )
            raw = self._strip_code_fences(self._extract_output_text(response))
            data = json.loads(raw)
            style = data.get("style")
            if style in {"indent", "noindent", "linespace"}:
                result = {"style": style, "confidence": float(data.get("confidence", 0.0) or 0.0)}
                self._block_semantics_cache[cache_key] = result
                return result
        except Exception as e:
            logger.debug(f"classify_paragraph_style failed: {e}")

        self._block_semantics_cache[cache_key] = None
        return None

    def detect_paragraph_breaks_in_block(self, doc, page_num: int, block_bbox: tuple,
                                          lines_text: List[str],
                                          context: str = "") -> Optional[List[int]]:
        """
        Detect ALL paragraph break positions within a single text block.
        More aggressive than recover_block_structure — specifically targets
        paragraph splitting precision.

        Returns list of 0-based line indices where new paragraphs start (never 0),
        or None if unavailable.
        """
        if not self.is_available or not block_bbox or len(lines_text) < 2:
            return None

        cache_key = (
            "para-breaks-block", page_num,
            self._bbox_cache_key(block_bbox),
            tuple(t.strip()[:100] for t in lines_text[:30])
        )
        if cache_key in self._block_semantics_cache:
            cached = self._block_semantics_cache[cache_key]
            return cached.get("breaks") if cached else None

        try:
            image_b64 = self._crop_region_base64(doc, page_num, block_bbox, dpi=220, padding=10)
            numbered = "\n".join(f"{i}: {t}" for i, t in enumerate(lines_text[:35]))
            prompt = (
                "Find ALL paragraph break positions in this PDF text block.\n\n"
                f"Lines:\n{numbered}\n\n"
                f"{('Context: ' + context + chr(10)) if context else ''}"
                "Return the 0-based line indices where a NEW paragraph starts.\n"
                "Never include 0 (the first line always starts a paragraph).\n\n"
                "Signals for a paragraph break:\n"
                "1. Previous line is visually short (doesn't reach right margin)\n"
                "2. Previous line ends with sentence-ending punctuation\n"
                "3. Current line starts with an indent or capital letter\n"
                "4. Topic or speaker change\n"
                "5. Dialogue change (new speaker)\n\n"
                "Be thorough — find EVERY paragraph break. Missing one merges "
                "two paragraphs incorrectly.\n\n"
                'Return ONLY JSON: {"breaks":[3,7,12]}'
            )
            response = self._create_response(
                instructions="You detect paragraph boundaries in PDF blocks and return only valid JSON.",
                input_payload=self._image_input(prompt, f"data:image/png;base64,{image_b64}"),
                max_output_tokens=200
            )
            raw = self._strip_code_fences(self._extract_output_text(response))
            data = json.loads(raw)
            breaks = data.get("breaks", [])
            if not isinstance(breaks, list):
                breaks = []
            breaks = sorted(set(
                int(i) for i in breaks
                if isinstance(i, (int, float)) and 0 < int(i) < len(lines_text)
            ))
            result = {"breaks": breaks}
            self._block_semantics_cache[cache_key] = result
            return breaks
        except Exception as e:
            logger.debug(f"detect_paragraph_breaks_in_block failed: {e}")

        self._block_semantics_cache[cache_key] = None
        return None

    def classify_block_formatting(self, doc, page_num: int, bbox: tuple,
                                  text: str, font_size: float = 0,
                                  common_font_size: float = 12.0,
                                  context: str = "") -> Optional[Dict]:
        """
        Classify the visual formatting of a text block: alignment, relative
        font size, letter-spacing, and any special styling.

        Returns a dict like:
          {
            "alignment": "center"|"right"|"left"|"justify",
            "font_size_class": "normal"|"small"|"large"|"xlarge"|"xsmall",
            "letter_spacing": "normal"|"wide"|"tight",
            "vertical_spacing_before": "normal"|"large"|"xlarge",
            "special": []  # optional list: "allcaps", "smallcaps", "dropcap"
            "confidence": 0.92
          }
        """
        if not self.is_available or not bbox or not text.strip():
            return None

        cache_key = (
            "block-formatting",
            page_num,
            self._bbox_cache_key(bbox),
            text[:200],
            round(font_size, 1),
            round(common_font_size, 1),
        )
        if cache_key in self._block_semantics_cache:
            return self._block_semantics_cache[cache_key]

        try:
            image_b64 = self._crop_region_base64(doc, page_num, bbox, dpi=220, padding=12)
            prompt = (
                "Analyze the visual formatting of this PDF text block.\n\n"
                f'Text: "{text[:400]}"\n'
                f"Font size: {font_size:.1f}pt (body text is {common_font_size:.1f}pt)\n"
                f"{('Context: ' + context + chr(10)) if context else ''}\n"
                "Classify these formatting attributes:\n\n"
                "1. alignment: How is this block aligned on the page?\n"
                '   - "center": text is visually centered (common for titles, dedications, epigraphs, poetry)\n'
                '   - "right": text is right-aligned\n'
                '   - "left": text is left-aligned (flush left, standard body)\n'
                '   - "justify": text is justified (both margins straight)\n\n'
                "2. font_size_class: Relative to body text size:\n"
                '   - "xsmall": much smaller (footnotes, fine print)\n'
                '   - "small": noticeably smaller (captions, notes)\n'
                '   - "normal": same as body text\n'
                '   - "large": noticeably larger (subheadings, emphasis)\n'
                '   - "xlarge": much larger (titles, chapter headers)\n\n'
                "3. letter_spacing: Is there visible letter spacing?\n"
                '   - "wide": extra letter spacing (common in headings, ALL CAPS designs)\n'
                '   - "tight": tighter than normal\n'
                '   - "normal": standard spacing\n\n'
                "4. vertical_spacing_before: Extra space above this block compared to normal paragraphs?\n"
                '   - "normal": standard paragraph spacing\n'
                '   - "large": noticeably more space (section break, new topic)\n'
                '   - "xlarge": very large space (chapter start, title page element)\n\n'
                "5. special: list any that apply:\n"
                '   - "allcaps": all text is uppercase\n'
                '   - "smallcaps": text is in small capitals\n'
                '   - "dropcap": paragraph starts with a drop capital\n'
                '   (return empty list [] if none)\n\n'
                "Rules:\n"
                "1. Look at the IMAGE carefully — text positions show alignment.\n"
                "2. Centered text has roughly equal margins on left and right.\n"
                "3. Only mark wide letter_spacing if it's clearly visible.\n"
                "4. If uncertain about alignment, prefer left or justify.\n\n"
                'Return ONLY JSON: {"alignment":"center","font_size_class":"large","letter_spacing":"wide","vertical_spacing_before":"normal","special":["allcaps"],"confidence":0.91}'
            )
            response = self._create_response(
                instructions="You analyze PDF text formatting and return only valid JSON.",
                input_payload=self._image_input(prompt, f"data:image/png;base64,{image_b64}"),
                max_output_tokens=200
            )
            raw = self._strip_code_fences(self._extract_output_text(response))
            data = json.loads(raw)

            alignment = data.get("alignment", "left")
            if alignment not in {"center", "right", "left", "justify"}:
                alignment = "left"
            font_size_class = data.get("font_size_class", "normal")
            if font_size_class not in {"xsmall", "small", "normal", "large", "xlarge"}:
                font_size_class = "normal"
            letter_spacing = data.get("letter_spacing", "normal")
            if letter_spacing not in {"wide", "tight", "normal"}:
                letter_spacing = "normal"
            vertical_spacing = data.get("vertical_spacing_before", "normal")
            if vertical_spacing not in {"normal", "large", "xlarge"}:
                vertical_spacing = "normal"
            special = data.get("special", [])
            if not isinstance(special, list):
                special = []
            special = [s for s in special if s in {"allcaps", "smallcaps", "dropcap"}]

            result = {
                "alignment": alignment,
                "font_size_class": font_size_class,
                "letter_spacing": letter_spacing,
                "vertical_spacing_before": vertical_spacing,
                "special": special,
                "confidence": float(data.get("confidence", 0.0) or 0.0),
            }
            self._block_semantics_cache[cache_key] = result
            return result
        except Exception as e:
            logger.debug(f"classify_block_formatting failed: {e}")

        self._block_semantics_cache[cache_key] = None
        return None

    def classify_heading_block(self, doc, page_num: int, bbox: tuple,
                                text: str, font_size: float = 0,
                                is_bold: bool = False,
                                context: str = "") -> Optional[Dict]:
        """
        Classify whether a text block is a heading and what level.

        Returns {"is_heading": true, "level": 2, "confidence": 0.93} or None.
        """
        if not self.is_available or not bbox or not text.strip():
            return None

        cache_key = ("heading-classify", page_num, self._bbox_cache_key(bbox), text[:150])
        if cache_key in self._block_semantics_cache:
            return self._block_semantics_cache[cache_key]

        try:
            image_b64 = self._crop_region_base64(doc, page_num, bbox, dpi=200, padding=12)
            prompt = (
                "Is this text block a heading/title in the document?\n\n"
                f'Text: "{text[:250]}"\n'
                f"Font size: {font_size:.1f}pt, Bold: {is_bold}\n"
                f"{('Context: ' + context + chr(10)) if context else ''}\n"
                "Rules:\n"
                "1. Headings include chapter titles, section titles, part titles\n"
                "2. Regular body text is NOT a heading even if bold or large\n"
                "3. Page numbers, headers/footers are NOT headings\n"
                "4. Level 1 = chapter/part title, Level 2 = section, Level 3 = subsection, Level 4 = sub-subsection\n\n"
                'Return ONLY JSON: {"is_heading":true,"level":2,"confidence":0.91}'
            )
            response = self._create_response(
                instructions="You classify PDF text as heading or body and return only valid JSON.",
                input_payload=self._image_input(prompt, f"data:image/png;base64,{image_b64}"),
                max_output_tokens=100
            )
            raw = self._strip_code_fences(self._extract_output_text(response))
            data = json.loads(raw)
            is_heading = data.get("is_heading")
            if isinstance(is_heading, bool):
                result = {
                    "is_heading": is_heading,
                    "level": int(data.get("level", 3)) if is_heading else 0,
                    "confidence": float(data.get("confidence", 0.0) or 0.0)
                }
                self._block_semantics_cache[cache_key] = result
                return result
        except Exception as e:
            logger.debug(f"classify_heading_block failed: {e}")

        self._block_semantics_cache[cache_key] = None
        return None

    def clear_cache(self):
        """Clear the analysis cache."""
        self._cache.clear()
        self._block_semantics_cache.clear()
        self._reading_order_cache.clear()
        self._script_cache.clear()

    def extract_html_for_block(self, doc, page_num: int, bbox: tuple, element_type: str = "table") -> str:
        """
        Crop the block image and feed it to LLM for HTML conversion.
        This provides a precise translation of tables or formulas into semantic HTML.
        
        Args:
            doc: PyMuPDF document object
            page_num: Page index (0-based)
            bbox: Bounding box tuple (x0, y0, x1, y1)
            element_type: Type of the block ("table", "formula", etc.)
            
        Returns:
            HTML string of the element
        """
        if not self.is_available:
            return ""

        try:
            import fitz
            page = doc[page_num]
            # Add small padding to the bounding box
            rect = fitz.Rect(bbox) + fitz.Rect(-5, -5, 5, 5)
            # Ensure rect is within page bounds
            rect = rect.intersect(page.rect)
            
            pix = page.get_pixmap(clip=rect, dpi=200) # Slightly higher DPI for better accuracy on symbols/tables
            img_bytes = pix.tobytes("png")
            base64_image = base64.b64encode(img_bytes).decode('utf-8')
            
            prompt_instruction = ""
            if element_type == "table":
                prompt_instruction = (
                    "Extract this table into semantic HTML <table> markup. "
                    "Copy only clearly visible text. "
                    "Do NOT invent headers, cells, merged values, or missing text. "
                    "If any cell text is unclear, leave it empty rather than guessing. "
                    "Maintain row and column alignments. "
                    "Return only the raw HTML of the table without markdown wrapping. "
                    'If the region is not a readable table, return an empty string.'
                )
            elif element_type == "formula":
                prompt_instruction = (
                    "Extract this mathematical formula into HTML with proper superscripts (<sup>) and subscripts (<sub>) only where clearly visible. "
                    "Do NOT invent symbols, operators, parentheses, or variables. "
                    "If any part is unclear, preserve only what is visible and do not guess. "
                    "Return only the raw HTML without markdown wrapping. "
                    'If the formula is unreadable, return an empty string.'
                )
            else:
                prompt_instruction = (
                    f"Extract this {element_type} into semantic HTML. "
                    "Copy only clearly visible content and never invent missing text. "
                    "If uncertain, return an empty string. "
                    "Return only the raw HTML without markdown wrapping."
                )
            
            response = self._create_response(
                instructions="You are a conservative data and structure extractor. Never hallucinate or guess missing content.",
                input_payload=self._image_input(prompt_instruction, f"data:image/png;base64,{base64_image}"),
                max_output_tokens=2000
            )

            raw_content = self._extract_output_text(response)
            
            if raw_content.startswith("```html"):
                raw_content = raw_content[7:]
            elif raw_content.startswith("```"):
                raw_content = raw_content[3:]
            if raw_content.endswith("```"):
                raw_content = raw_content[:-3]
                
            return raw_content.strip()
            
        except Exception as e:
            logger.warning(f"Failed to extract HTML for {element_type} block on page {page_num}: {e}")
            return ""

    # ------------------------------------------------------------------
    # Aggressive LLM refinement methods
    # ------------------------------------------------------------------

    def refine_block_html(self, doc, page_num: int, block_bbox: tuple,
                          html_paragraphs: List[str],
                          context: str = "") -> Optional[List[str]]:
        """
        Review generated HTML paragraphs for a block and fix CSS classes.

        The LLM receives the cropped block image and each paragraph's HTML.
        It ONLY adjusts ``class`` attributes — text content is never changed.

        Returns a corrected list of HTML strings (same length as input),
        or *None* if unavailable / no corrections needed.
        """
        if not self.is_available or not block_bbox or not html_paragraphs:
            return None

        # Skip tiny blocks (single short paragraph rarely needs fixing)
        if len(html_paragraphs) == 1 and len(html_paragraphs[0]) < 80:
            return None

        cache_key = (
            "refine-block-html",
            page_num,
            self._bbox_cache_key(block_bbox),
            tuple(p[:200] for p in html_paragraphs[:30]),
            context[:200],
        )
        if cache_key in self._block_semantics_cache:
            cached = self._block_semantics_cache[cache_key]
            return cached.get("paragraphs") if cached else None

        try:
            image_b64 = self._crop_region_base64(doc, page_num, block_bbox,
                                                  dpi=220, padding=12)
            numbered = "\n".join(
                f"[{i}] {p}" for i, p in enumerate(html_paragraphs[:30])
            )
            prompt = (
                "Review these HTML paragraphs generated from the PDF block shown in the image.\n"
                "Fix ONLY the CSS class attributes so the EPUB output matches the original PDF formatting.\n\n"
                f"Paragraphs:\n{numbered}\n\n"
                f"{('Context: ' + context + chr(10)) if context else ''}"
                "Available CSS classes (use ONLY these):\n"
                "  indent / noindent — first-line indent vs flush-left\n"
                "  ti-N  — text-indent: N*0.1em  (e.g. ti-12 = 1.2em indent)\n"
                "  pl-N  — padding-left: N*0.1em (block-level left shift — ALMOST NEVER correct for regular paragraphs)\n"
                "  hang-N — hanging indent\n"
                "  text-center / text-right — alignment\n"
                "  fs-xlarge / fs-large / fs-small / fs-xsmall — relative font size\n"
                "  ls-wide / ls-tight — letter spacing\n"
                "  allcaps / small-caps / dropcap — special styling\n"
                "  pt-N — top margin spacing\n\n"
                "########## #1 PRIORITY: FIX pl-N MISUSE ##########\n"
                "The most common and damaging error is pl-N on regular paragraphs.\n"
                "pl-N shifts the ENTIRE paragraph to the right — this looks WRONG for normal text.\n\n"
                "RULES (strictly enforced):\n"
                "1. REMOVE pl-N from ALL regular paragraphs. Replace with ti-N if first-line indent is needed.\n"
                "2. pl-N is ONLY valid inside <blockquote> or for genuinely nested content (very rare).\n"
                "3. If a paragraph has pl-N but the image shows it's a normal paragraph, REMOVE pl-N.\n"
                "4. If the first line of a paragraph is indented in the image, use ti-N.\n"
                "5. Do NOT change text content or add/remove HTML tags.\n"
                "6. Preserve pt-N (spacing) values as-is.\n"
                "7. Look at the IMAGE: if paragraphs are flush with the body text margin, no pl-N.\n\n"
                "Return ONLY a JSON object: {\"paragraphs\":[\"<p class=\\\"noindent pt-0\\\">text...</p>\", ...]}\n"
                "The array must have EXACTLY the same number of elements as the input."
            )
            response = self._create_response(
                instructions="You refine HTML CSS classes to match PDF formatting. Return only valid JSON.",
                input_payload=self._image_input(prompt, f"data:image/png;base64,{image_b64}"),
                max_output_tokens=max(400, len(numbered) + 200),
            )
            raw = self._strip_code_fences(self._extract_output_text(response))
            data = json.loads(raw)
            paragraphs = data.get("paragraphs", [])
            if (isinstance(paragraphs, list)
                    and len(paragraphs) == len(html_paragraphs)):
                # Validate: text content must not have changed
                import re as _re
                ok = True
                for orig, fixed in zip(html_paragraphs, paragraphs):
                    orig_text = _re.sub(r'<[^>]+>', '', orig).strip()
                    fixed_text = _re.sub(r'<[^>]+>', '', fixed).strip()
                    if orig_text != fixed_text:
                        ok = False
                        break
                if ok:
                    self._block_semantics_cache[cache_key] = {"paragraphs": paragraphs}
                    return paragraphs
                else:
                    logger.debug("refine_block_html: text content was mutated — discarding")
        except Exception as e:
            logger.debug(f"refine_block_html failed: {e}")

        self._block_semantics_cache[cache_key] = None
        return None

    def refine_page_html(self, doc, page_num: int,
                         html: str, context: str = "") -> Optional[str]:
        """
        Final quality-assurance pass on a complete page's HTML.

        The LLM receives the full page image and the generated HTML, and
        returns a corrected version where ONLY CSS class attributes have
        been adjusted.  Text content, HTML structure, and tag nesting are
        never modified.

        Returns corrected HTML string, or *None* if no corrections / unavailable.
        """
        if not self.is_available or not html or len(html) < 50:
            return None

        # Truncate to avoid token explosion — keep first ~6000 chars
        truncated = html[:6000]
        is_truncated = len(html) > 6000

        cache_key = (
            "refine-page-html",
            page_num,
            hash(truncated),
            context[:120],
        )
        if cache_key in self._block_semantics_cache:
            cached = self._block_semantics_cache[cache_key]
            return cached.get("html") if cached else None

        try:
            page = doc[page_num]
            pix = page.get_pixmap(dpi=self.dpi)
            image_b64 = base64.b64encode(pix.tobytes("png")).decode("utf-8")

            prompt = (
                "Review this HTML generated from the PDF page shown in the image.\n"
                "Fix ONLY the CSS classes on <p>, <h1>-<h6>, <blockquote>, and semantic elements\n"
                "so the EPUB output faithfully reproduces the original PDF formatting.\n\n"
                f"HTML:\n{truncated}\n"
                f"{'(truncated)' if is_truncated else ''}\n\n"
                f"{('Context: ' + context + chr(10)) if context else ''}"
                "####### HIGHEST PRIORITY — PARAGRAPH INDENT FIXES #######\n"
                "The #1 problem is paragraphs incorrectly shifted to the RIGHT.\n"
                "This happens when pl-N (padding-left) is used instead of ti-N (text-indent).\n\n"
                "RULE: pl-N shifts the ENTIRE paragraph right. It should ONLY be used for:\n"
                "  - Content inside <blockquote> tags\n"
                "  - Genuinely nested/indented blocks (very rare)\n"
                "For NORMAL paragraphs with first-line indent, use ti-N (text-indent) instead.\n"
                "For paragraphs with NO indent, use class 'noindent' with NO pl-N or ti-N.\n\n"
                "Look at the PDF image carefully:\n"
                "- If a paragraph's LEFT EDGE is aligned with the body text margin, it must NOT have pl-N.\n"
                "- If only the FIRST LINE is indented, use ti-N (NOT pl-N).\n"
                "- If the paragraph appears shifted right compared to body text, check if it's a blockquote.\n"
                "  If not, remove pl-N.\n\n"
                "OTHER FIXES to look for:\n"
                "1. Missing text-center or text-right on visually centered/right-aligned text.\n"
                "2. Wrong font-size classes (fs-large, fs-small, etc.).\n"
                "3. Paragraphs incorrectly wrapped in <blockquote> that are just indented paragraphs.\n"
                "4. Missing indent class where the PDF shows first-line indent.\n\n"
                "RULES:\n"
                "- Do NOT change any text content, HTML structure, or tag nesting.\n"
                "- Return the COMPLETE (possibly truncated) HTML with fixed classes.\n"
                "- If no fixes are needed, return the HTML unchanged.\n"
                "- Only return the HTML, no explanation or markdown wrapping.\n"
            )
            response = self._create_response(
                instructions="You fix CSS classes in EPUB HTML to match PDF formatting. Return only raw HTML.",
                input_payload=self._image_input(prompt, f"data:image/png;base64,{image_b64}"),
                max_output_tokens=max(800, int(len(truncated) * 1.1)),
            )
            raw = self._strip_code_fences(self._extract_output_text(response))

            # Basic validation: the result should be roughly the same length
            # and contain the same number of <p and <h tags
            import re as _re
            orig_p_count = len(_re.findall(r'<(?:p|h[1-6])\b', truncated))
            new_p_count = len(_re.findall(r'<(?:p|h[1-6])\b', raw))
            if abs(orig_p_count - new_p_count) <= 1 and len(raw) > len(truncated) * 0.5:
                # Verify text content not mutated
                orig_text = _re.sub(r'<[^>]+>', '', truncated).strip()
                new_text = _re.sub(r'<[^>]+>', '', raw).strip()
                # Allow small differences (whitespace normalization)
                if abs(len(orig_text) - len(new_text)) < max(20, len(orig_text) * 0.02):
                    if is_truncated:
                        # Replace only the first portion, keep the rest
                        final = raw + html[6000:]
                    else:
                        final = raw
                    self._block_semantics_cache[cache_key] = {"html": final}
                    return final

        except Exception as e:
            logger.debug(f"refine_page_html failed: {e}")

        self._block_semantics_cache[cache_key] = None
        return None
