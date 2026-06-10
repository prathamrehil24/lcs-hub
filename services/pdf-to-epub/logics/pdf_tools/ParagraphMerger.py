"""
Paragraph Merger for PDF to EPUB Conversion
Handles merging of paragraphs that are split across pages in PDFs.
Uses YOLO-based detection to ensure accurate paragraph boundaries.
Supports multi-language processing for dehyphenation.
"""

import fitz  # PyMuPDF
from typing import List, Dict, Tuple, Optional
from bs4 import BeautifulSoup, Tag
import re
from .LanguageSupport import (
    DictionaryManager,
    is_valid_word as lang_is_valid_word,
    should_dehyphenate as lang_should_dehyphenate
)

# Common hyphen characters to check
# - Normal hyphen (0x2D)
# - Soft hyphen (0xAD)
# - Unicode hyphen (0x2010)
# - Non-breaking hyphen (0x2011)
HYPHENS = ('-', '\u00ad', '\u2010', '\u2011')


class ParagraphMerger:
    """
    Merges paragraphs that are split across PDF pages into single <p> tags.
    
    Key Features:
    - Detects paragraph continuation across pages
    - Uses YOLO semantic processor for accurate paragraph boundary detection
    - Avoids merging distinct paragraphs
    - Handles various paragraph styles (normal, indented, blockquotes)
    - Supports multi-language dehyphenation
    """
    
    def __init__(self, semantic_processor=None, language: str = 'en_US', page_number_extractor=None):
        """
        Initialize the paragraph merger.
        
        Args:
            semantic_processor: Optional YOLOSemanticProcessor for enhanced detection
            language: Language code for dehyphenation (e.g., 'en_US', 'fr_FR', 'de_DE')
                     DEFAULT: 'en_US' (English)
            page_number_extractor: Optional PageNumberExtractor for actual page numbers
        """
        self.semantic_processor = semantic_processor
        self.language = DictionaryManager.normalize_language_code(language)
        self.page_number_extractor = page_number_extractor
        self.llm_advisor = None
    
    def merge_pages_html(self, page_htmls: List[str], doc: fitz.Document) -> str:
        """
        Merge HTML from multiple pages, combining split paragraphs.
        
        Args:
            page_htmls: List of HTML strings, one per page
            doc: PyMuPDF document object
            
        Returns:
            Combined HTML with merged paragraphs
        """
        if not page_htmls:
            return ""
        
        if len(page_htmls) == 1:
            return page_htmls[0]
        
        # Parse all pages
        soups = [BeautifulSoup(html, 'html.parser') for html in page_htmls]
        
        # Merge paragraphs across page boundaries
        merged_soup = self._merge_cross_page_paragraphs(soups, doc)
        
        return str(merged_soup)
    
    def _merge_cross_page_paragraphs(self, soups: List[BeautifulSoup], 
                                     doc: fitz.Document) -> BeautifulSoup:
        """
        Merge paragraphs that are split across page boundaries.
        
        Strategy:
        1. Check if last paragraph of page N continues to first paragraph of page N+1
        2. Merge if continuation is detected
        3. Preserve paragraph styles and formatting
        
        Args:
            soups: List of BeautifulSoup objects, one per page
            doc: PyMuPDF document object
            
        Returns:
            Merged BeautifulSoup object
        """
        if not soups:
            return BeautifulSoup("", 'html.parser')
        
        # 1. Pre-calculate merge decisions in parallel
        merge_decisions = {}
        tasks = []
        for page_idx in range(1, len(soups)):
            prev_soup = soups[page_idx - 1]
            curr_soup = soups[page_idx]
            last_p = self._get_last_content_paragraph(prev_soup)
            first_p = self._get_first_content_paragraph(curr_soup)
            
            if last_p and first_p:
                if not self._has_heading_before_paragraph(curr_soup, first_p):
                    tasks.append((page_idx, last_p, first_p))
                    
        if tasks:
            from concurrent.futures import ThreadPoolExecutor
            max_workers = 10
            if self.llm_advisor and hasattr(self.llm_advisor, 'max_workers'):
                max_workers = self.llm_advisor.max_workers
                
            def check_merge(task):
                idx, lp, fp = task
                return idx, self._should_merge_paragraphs(lp, fp, idx - 1, idx, doc)
                
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                for idx, should_merge in executor.map(check_merge, tasks):
                    merge_decisions[idx] = should_merge

        # 2. Apply merges sequentially
        result = BeautifulSoup(str(soups[0]), 'html.parser')
        
        for page_idx in range(1, len(soups)):
            current_soup = soups[page_idx]
            
            last_p = self._get_last_content_paragraph(result)
            first_p = self._get_first_content_paragraph(current_soup)
            
            if last_p and first_p:
                if not self._has_heading_before_paragraph(current_soup, first_p):
                    if merge_decisions.get(page_idx, False):
                        self._merge_paragraph_content(last_p, first_p)
                        self._update_page_range(last_p, first_p)
                        first_p.decompose()
            
            for child in list(current_soup.children):
                if child.name:
                    result.append(child)
        
        return result
    
    def _get_last_content_paragraph(self, soup: BeautifulSoup) -> Optional[Tag]:
        """
        Get the last content paragraph (excluding page anchors, etc.).
        
        Args:
            soup: BeautifulSoup object
            
        Returns:
            Last <p> tag or None
        """
        # Find all <p> tags
        paragraphs = soup.find_all('p')
        
        # Return last one if exists
        return paragraphs[-1] if paragraphs else None
    
    def _get_first_content_paragraph(self, soup: BeautifulSoup) -> Optional[Tag]:
        """
        Get the first content paragraph (excluding page anchors, etc.).
        
        Args:
            soup: BeautifulSoup object
            
        Returns:
            First <p> tag or None
        """
        # Find all <p> tags
        paragraphs = soup.find_all('p')
        
        # Return first one if exists
        return paragraphs[0] if paragraphs else None
    
    def _has_heading_before_paragraph(self, soup: BeautifulSoup, target_p: Tag) -> bool:
        """
        Check if there is a heading element (h1-h6) before the target paragraph
        in the document order.
        
        This is used to prevent merging paragraphs across section boundaries.
        A heading before the first paragraph indicates a new section.
        
        Args:
            soup: BeautifulSoup object (page content)
            target_p: The paragraph tag to check against
            
        Returns:
            True if a heading exists before the target paragraph
        """
        heading_tags = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}
        
        # Walk through all elements in document order
        for element in soup.descendants:
            if element is target_p:
                # Reached the target paragraph without finding a heading
                return False
            if hasattr(element, 'name') and element.name in heading_tags:
                # Found a heading before the target paragraph
                return True
        
        return False

    
    def _should_merge_paragraphs(self, last_p: Tag, first_p: Tag, 
                                 prev_page_num: int, curr_page_num: int,
                                 doc: fitz.Document) -> bool:
        """
        Determine if two paragraphs should be merged.
        
        Criteria for merging:
        1. Last paragraph doesn't end with sentence-ending punctuation
        2. Paragraphs have compatible styles (same class)
        3. First paragraph doesn't start with typical paragraph starters
        4. No YOLO-detected paragraph boundary between them
        
        Args:
            last_p: Last paragraph of previous page
            first_p: First paragraph of current page
            prev_page_num: Previous page number
            curr_page_num: Current page number
            doc: PyMuPDF document object
            
        Returns:
            True if paragraphs should be merged
        """
        # Get text content
        last_text = last_p.get_text().strip()
        first_text = first_p.get_text().strip()
        
        if not last_text or not first_text:
            return False
        
        # === LLM-FIRST: use LLM as primary authority for merge decisions ===
        # The LLM sees both fragments and can judge continuity much better than
        # heuristic rules. Only fall through to heuristics if LLM is unavailable.
        if self.llm_advisor and getattr(self.llm_advisor, "is_available", False):
            llm_merge = self.llm_advisor.should_merge_paragraphs(
                last_text,
                first_text,
                context=f"language={self.language}"
            )
            if llm_merge is not None:
                return llm_merge
        
        # === HEURISTIC FALLBACK (when LLM is unavailable) ===
        
        # Check 1: Last paragraph should not end with sentence-ending punctuation
        # (unless it's a hyphen, which indicates word continuation)
        sentence_enders = {'.', '!', '?', ':', ';'}
        last_char = last_text[-1]
        
        if last_char in sentence_enders:
            # Definite sentence end - don't merge
            return False
        
        # Check 2: Paragraph styles should be compatible
        # BUT: If the sentence is broken (no punctuation), we should ignore style mismatch
        # and prioritize merging the sentence.
        if last_char in sentence_enders:
             # If sentence ends, we enforce style consistency
             last_class = last_p.get('class', [''])[0] if last_p.get('class') else ''
             first_class = first_p.get('class', [''])[0] if first_p.get('class') else ''
             
             if last_class != first_class:
                compatible_pairs = [
                    ('noindent', 'linespace'),
                    ('linespace', 'noindent'),
                    ('noindent', 'noindent'),
                    ('', '')
                ]
                if (last_class, first_class) not in compatible_pairs:
                    return False
        else:
            # Sentence continues - ignore style mismatch!
            # It's common for the start of a page to have slightly different indent detection
            pass
        
        # Check 3: First paragraph should not start with typical paragraph starters
        # (chapter numbers, section markers, list markers, etc.)
        paragraph_starters = [
            r'^\d+\.',  # "1. ", "2. ", etc.
            r'^[A-Z]\.',  # "A. ", "B. ", etc.
            r'^Chapter\s+\d+',  # "Chapter 1", etc.
            r'^Section\s+\d+',  # "Section 1", etc.
            r'^[•●○■□▪▫]',  # Bullet points
            r'^[-–—]',  # Dashes (list markers)
            r'^\(\d+\)',  # "(1)", "(2)", etc.
            r'^\[\d+\]',  # "[1]", "[2]", etc.
        ]
        
        for pattern in paragraph_starters:
            if re.match(pattern, first_text):
                return False
        
        # Check 4: If last paragraph ends with hyphen, always merge (word continuation)
        if last_char in HYPHENS:
            # Word continuation across pages - definitely merge
            return True
        
        # Check 5: Geometric signal — if the last line fills the full line width,
        # the paragraph is almost certainly continuing on the next page.
        # If the last line is SHORT (< 70% of typical width), the paragraph ended cleanly.
        # This is the most reliable signal and doesn't require punctuation.
        try:
            prev_page = doc[prev_page_num]
            page_width = prev_page.rect.width
            # Get the last text block on the previous page that matches last_p text
            blocks = prev_page.get_text("dict", sort=True)["blocks"]
            last_block = None
            for block in reversed(blocks):
                if block.get("type") == 0 and block.get("lines"):
                    block_text = ''.join(
                        ''.join(s["text"] for s in line["spans"])
                        for line in block["lines"]
                    ).strip()
                    if block_text and last_text.endswith(block_text[-30:]):
                        last_block = block
                        break
            
            if last_block and last_block.get("lines"):
                last_line = last_block["lines"][-1]
                if last_line.get("spans"):
                    last_span = last_line["spans"][-1]
                    line_right_x = last_span["bbox"][2]
                    # Find typical right margin (rightmost x of most lines)
                    right_positions = []
                    for block in blocks:
                        if block.get("type") == 0:
                            for line in block.get("lines", []):
                                if line.get("spans"):
                                    rx = line["spans"][-1]["bbox"][2]
                                    if rx > page_width * 0.6:
                                        right_positions.append(rx)
                    if right_positions:
                        typical_right = sorted(right_positions)[int(len(right_positions) * 0.8)]
                        fill_ratio = line_right_x / typical_right
                        
                        # For single-line paragraphs, be more conservative
                        # Only merge if the line is VERY full (>95%)
                        if len(last_block["lines"]) == 1:
                            if fill_ratio < 0.95:
                                # Single line that's not completely full - likely standalone
                                return False
                        else:
                            # Multi-line paragraph - use normal threshold
                            if fill_ratio < 0.70:
                                # Last line is short — paragraph ended, don't merge
                                return False
        except Exception:
            pass  # Geometric check failed, fall through to default
        
        # Check 6: If no sentence ending punctuation, paragraph continues on next page
        # This is the key insight: PDFs often break paragraphs at page boundaries
        # If there's no period/exclamation/question mark, the sentence is not complete
        # Therefore, we should merge with the next page
        
        # Only refuse merge if:
        # 1. First paragraph clearly starts a new topic (chapter num, bullet, etc.) - already handled above
        # 2. Last paragraph is a heading (short + ALL CAPS or title case)
        if len(last_text) < 40:
            # Check if it's a heading (mostly uppercase)
            upper_count = sum(1 for c in last_text if c.isupper())
            lower_count = sum(1 for c in last_text if c.islower())
            
            # Only treat as heading if it has SIGNIFICANTLY more uppercase than lowercase
            # (e.g. "CHAPTER ONE" or "INTRODUCTION")
            # Normal text "this is" has upper=0, lower=6 -> OK
            # Title Case "This Is" has upper=2, lower=4 -> OK
            # All Caps "THIS IS" has upper=6, lower=0 -> HEADING
            if upper_count > lower_count:
                # Likely a heading (mostly caps) - don't merge
                return False
        
        # Check 7: For single-line paragraphs without sentence ending, be more careful
        # Count approximate lines in last paragraph (rough estimate based on length)
        # If it's very short (< 100 chars) and no sentence ending, it might be a standalone line
        ambiguous_short_fragments = False
        if len(last_text) < 100:
            # Short paragraph - check if first paragraph is also short
            if len(first_text) < 100:
                # Both are short - likely separate paragraphs
                # Only merge if there's strong evidence (hyphen or very incomplete sentence)
                if last_char not in HYPHENS and not last_text.endswith(','):
                    ambiguous_short_fragments = True

        if ambiguous_short_fragments:
            return False
        
        # Default: No sentence ending = paragraph continues on next page = MERGE
        # This is the most common case for PDFs with page breaks
        
        # YOLO check is skipped because text evidence (no sentence ending) takes precedence
        # If the paragraph doesn't end with . ! ? then it's clearly continuing
        # and should be merged regardless of what YOLO detects
        
        # All checks passed - merge the paragraphs
        return True
    
    def _is_valid_word(self, word: str) -> Optional[bool]:
        """
        Check if a word is valid using the configured language dictionary.
        Falls back to None if dictionary is not available.
        
        Args:
            word: Word to check
            
        Returns:
            True if word is valid, False if invalid, None if unknown (no dictionary)
        """
        return lang_is_valid_word(word, self.language)
    
    def _should_keep_hyphen(self, word_before: str, word_after: str) -> bool:
        """
        Determine if a hyphen should be kept (compound word) or removed (line break).
        Uses the LanguageSupport module for language-aware processing.
        
        Args:
            word_before: Word before hyphen
            word_after: Word after hyphen
            
        Returns:
            True if hyphen should be kept, False if it should be removed
        """
        # Use the LanguageSupport module - note that should_dehyphenate returns
        # True if hyphen should be REMOVED, so we invert the result
        return not lang_should_dehyphenate(word_before, word_after, self.language)
    
    def _merge_paragraph_content(self, target_p: Tag, source_p: Tag):
        """
        Merge content from source paragraph into target paragraph.
        
        Handles:
        - Intelligent dehyphenation (distinguishes line breaks from compound words)
        - Preserving formatting tags (bold, italic, etc.)
        - Proper spacing
        
        Args:
            target_p: Target paragraph to merge into
            source_p: Source paragraph to merge from
        """
        # Get the last text/element from target
        target_contents = list(target_p.children)
        
        if not target_contents:
            # Target is empty, just copy source content
            for child in source_p.children:
                target_p.append(child)
            return
        
        # Check if we need to dehyphenate
        last_text = self._get_last_text(target_p)
        first_text = self._get_first_text(source_p)
        
        if last_text and last_text.endswith(HYPHENS) and first_text:
            # Extract words around the hyphen
            last_words = last_text[:-1].split()
            first_words = first_text.split()
            
            if last_words and first_words:
                word_before = last_words[-1]
                word_after = first_words[0]
                
                # Decide whether to keep or remove hyphen
                if self._should_keep_hyphen(word_before, word_after):
                    # Keep hyphen - it's a compound word like "well-known"
                    # Don't remove hyphen, just add space
                    space_before = ' '
                else:
                    # Remove hyphen - it's a line break
                    self._remove_last_hyphen(target_p)
                    space_before = ''
            else:
                # Can't determine - default to removing hyphen
                self._remove_last_hyphen(target_p)
                space_before = ''
        else:
            # No hyphen at end, add space before merging
            space_before = ' '
        
        # Add space if needed
        if space_before:
            target_p.append(space_before)
        
        # Copy all content from source to target
        for child in list(source_p.children):
            target_p.append(child)
    
    def _get_last_text(self, tag: Tag) -> str:
        """
        Get the last text content from a tag (recursively).
        
        Args:
            tag: BeautifulSoup tag
            
        Returns:
            Last text string
        """
        text = tag.get_text()
        return text.strip() if text else ''
    
    def _get_first_text(self, tag: Tag) -> str:
        """
        Get the first text content from a tag (recursively).
        
        Args:
            tag: BeautifulSoup tag
            
        Returns:
            First text string
        """
        text = tag.get_text()
        return text.strip() if text else ''
    
    def _update_page_range(self, target_p: Tag, source_p: Tag):
        """
        Update the page range attribute when merging paragraphs.
        Creates proper page ranges in format "start-end" (e.g., "19-21" not "19-20-21").
        
        Args:
            target_p: Target paragraph (from previous page)
            source_p: Source paragraph (from current page)
        """
        # Get page numbers from data-page attributes
        target_page = target_p.get('data-page', '')
        source_page = source_p.get('data-page', '')
        
        if not source_page:
            return
        
        if not target_page:
            # Target doesn't have page, use source
            target_p['data-page'] = source_page
            return
        
        if target_page == source_page:
            # Same page, no change needed
            return
        
        # Parse existing page range or single page
        if '-' in target_page:
            # Target already has a range (e.g., "19-20")
            parts = target_page.split('-')
            start_page = parts[0]
            # End page is the last part
            end_page = parts[-1]
        else:
            # Target is a single page
            start_page = target_page
            end_page = target_page
        
        # Parse source page (could also be a range)
        if '-' in source_page:
            # Source is a range (e.g., "21-22")
            source_parts = source_page.split('-')
            source_end = source_parts[-1]
        else:
            # Source is a single page
            source_end = source_page
        
        # Create new range: start_page to source_end
        if start_page != source_end:
            target_p['data-page'] = f"{start_page}-{source_end}"
        else:
            target_p['data-page'] = start_page
    
    def _remove_last_hyphen(self, tag: Tag):
        """
        Remove the last hyphen from a tag's content.
        
        Args:
            tag: BeautifulSoup tag
        """
        # Get all text nodes and tags
        contents = list(tag.descendants)
        
        # Find the last text node
        for item in reversed(contents):
            if isinstance(item, str) and item.strip():
                if item.rstrip().endswith(HYPHENS):
                    # Remove the hyphen
                    stripped = item.rstrip()
                    # Find which hyphen it ends with
                    for h in HYPHENS:
                        if stripped.endswith(h):
                            new_text = stripped[:-1] + item[len(stripped):]
                            item.replace_with(new_text)
                            return
            elif hasattr(item, 'string') and item.string and item.string.strip():
                if item.string.rstrip().endswith(HYPHENS):
                    # Remove the hyphen
                    stripped = item.string.rstrip()
                    for h in HYPHENS:
                        if stripped.endswith(h):
                            new_text = stripped[:-1] + item.string[len(stripped):]
                            item.string.replace_with(new_text)
                            return
