"""
SemanticPDFProcessor - Original PDF to HTML converter with semantic structure
"""
import fitz  # PyMuPDF
from bs4 import BeautifulSoup
import re


class SectionDetector:
    """Detects document sections and headings based on font properties"""
    
    def __init__(self, doc):
        self.doc = doc
        self.font_sizes = self._analyze_font_sizes()
        
    def _analyze_font_sizes(self):
        """Analyze font sizes used in the document"""
        font_sizes = {}
        for page_num in range(len(self.doc)):
            page = self.doc[page_num]
            blocks = page.get_text("dict")["blocks"]
            for block in blocks:
                if block.get("type") == 0:  # Text block
                    for line in block.get("lines", []):
                        for span in line.get("spans", []):
                            size = round(span.get("size", 0), 1)
                            if size > 0:
                                font_sizes[size] = font_sizes.get(size, 0) + 1
        return font_sizes
    
    def detect_headings(self):
        """Detect headings in the document based on font size"""
        if not self.font_sizes:
            return {}
        
        # Get average font size
        total_chars = sum(self.font_sizes.values())
        avg_size = sum(size * count for size, count in self.font_sizes.items()) / total_chars if total_chars > 0 else 12
        
        # Headings are typically larger than average
        heading_threshold = avg_size * 1.2
        
        headings_by_page = {}
        for page_num in range(len(self.doc)):
            page = self.doc[page_num]
            blocks = page.get_text("dict")["blocks"]
            page_headings = []
            
            for block in blocks:
                if block.get("type") == 0:  # Text block
                    for line in block.get("lines", []):
                        for span in line.get("spans", []):
                            size = round(span.get("size", 0), 1)
                            text = span.get("text", "").strip()
                            
                            if size >= heading_threshold and len(text) > 2:
                                # Determine heading level based on size
                                if size >= avg_size * 1.8:
                                    level = 1
                                elif size >= avg_size * 1.5:
                                    level = 2
                                else:
                                    level = 3
                                
                                page_headings.append({
                                    'text': text,
                                    'level': level,
                                    'size': size
                                })
            
            if page_headings:
                headings_by_page[page_num] = page_headings
        
        return headings_by_page


class PDFToSemanticHTML:
    """Convert PDF to semantic HTML"""
    
    def __init__(self, pdf_path):
        self.pdf_path = pdf_path
        self.doc = fitz.open(pdf_path)
        self.section_detector = SectionDetector(self.doc)
    
    def convert_page_to_html(self, page_num):
        """Convert a single page to HTML"""
        page = self.doc[page_num]
        
        # Get text with formatting
        blocks = page.get_text("dict")["blocks"]
        html_parts = []
        
        for block in blocks:
            if block.get("type") == 0:  # Text block
                block_html = self._process_text_block(block)
                if block_html:
                    html_parts.append(block_html)
        
        return '\n'.join(html_parts)
    
    def _process_text_block(self, block):
        """Process a text block and return HTML"""
        lines = block.get("lines", [])
        if not lines:
            return ""
        
        # Get average font size for this block
        sizes = []
        for line in lines:
            for span in line.get("spans", []):
                sizes.append(span.get("size", 12))
        
        avg_size = sum(sizes) / len(sizes) if sizes else 12
        
        # Combine text from all lines
        text_parts = []
        for line in lines:
            for span in line.get("spans", []):
                text = span.get("text", "")
                if text:
                    text_parts.append(text)
        
        text = ' '.join(text_parts).strip()
        if not text:
            return ""
        
        # Determine if this is a heading
        if avg_size > 14:
            if avg_size > 20:
                return f'<h1>{text}</h1>'
            elif avg_size > 16:
                return f'<h2>{text}</h2>'
            else:
                return f'<h3>{text}</h3>'
        else:
            return f'<p>{text}</p>'
    
    def close(self):
        """Close the PDF document"""
        if self.doc:
            self.doc.close()
            self.doc = None
"""
SemanticPDFProcessor - Original PDF to HTML converter with semantic structure
"""
import fitz  # PyMuPDF
from bs4 import BeautifulSoup
import re


class SectionDetector:
    """Detects document sections and headings based on font properties"""
    
    def __init__(self, doc):
        self.doc = doc
        self.font_sizes = self._analyze_font_sizes()
        
    def _analyze_font_sizes(self):
        """Analyze font sizes used in the document"""
        font_sizes = {}
        for page_num in range(len(self.doc)):
            page = self.doc[page_num]
            blocks = page.get_text("dict")["blocks"]
            for block in blocks:
                if block.get("type") == 0:  # Text block
                    for line in block.get("lines", []):
                        for span in line.get("spans", []):
                            size = round(span.get("size", 0), 1)
                            if size > 0:
                                font_sizes[size] = font_sizes.get(size, 0) + 1
        return font_sizes
    
    def detect_headings(self):
        """Detect headings in the document based on font size"""
        if not self.font_sizes:
            return {}
        
        # Get average font size
        total_chars = sum(self.font_sizes.values())
        avg_size = sum(size * count for size, count in self.font_sizes.items()) / total_chars if total_chars > 0 else 12
        
        # Headings are typically larger than average
        heading_threshold = avg_size * 1.2
        
        headings_by_page = {}
        for page_num in range(len(self.doc)):
            page = self.doc[page_num]
            blocks = page.get_text("dict")["blocks"]
            page_headings = []
            
            for block in blocks:
                if block.get("type") == 0:  # Text block
                    for line in block.get("lines", []):
                        for span in line.get("spans", []):
                            size = round(span.get("size", 0), 1)
                            text = span.get("text", "").strip()
                            
                            if size >= heading_threshold and len(text) > 2:
                                # Determine heading level based on size
                                if size >= avg_size * 1.8:
                                    level = 1
                                elif size >= avg_size * 1.5:
                                    level = 2
                                else:
                                    level = 3
                                
                                page_headings.append({
                                    'text': text,
                                    'level': level,
                                    'size': size
                                })
            
            if page_headings:
                headings_by_page[page_num] = page_headings
        
        return headings_by_page


class PDFToSemanticHTML:
    """Convert PDF to semantic HTML"""
    
    def __init__(self, pdf_path):
        self.pdf_path = pdf_path
        self.doc = fitz.open(pdf_path)
        self.section_detector = SectionDetector(self.doc)
    
    def convert_page_to_html(self, page_num):
        """Convert a single page to HTML"""
        page = self.doc[page_num]
        
        # Get text with formatting
        blocks = page.get_text("dict")["blocks"]
        html_parts = []
        
        for block in blocks:
            if block.get("type") == 0:  # Text block
                block_html = self._process_text_block(block)
                if block_html:
                    html_parts.append(block_html)
        
        return '\n'.join(html_parts)
    
    def _process_text_block(self, block):
        """Process a text block and return HTML"""
        lines = block.get("lines", [])
        if not lines:
            return ""
        
        # Get average font size for this block
        sizes = []
        for line in lines:
            for span in line.get("spans", []):
                sizes.append(span.get("size", 12))
        
        avg_size = sum(sizes) / len(sizes) if sizes else 12
        
        # Combine text from all lines
        text_parts = []
        for line in lines:
            for span in line.get("spans", []):
                text = span.get("text", "")
                if text:
                    text_parts.append(text)
        
        text = ' '.join(text_parts).strip()
        if not text:
            return ""
        
        # Determine if this is a heading
        if avg_size > 14:
            if avg_size > 20:
                return f'<h1>{text}</h1>'
            elif avg_size > 16:
                return f'<h2>{text}</h2>'
            else:
                return f'<h3>{text}</h3>'
        else:
            return f'<p>{text}</p>'
    
    def close(self):
        """Close the PDF document"""
        if self.doc:
            self.doc.close()
            self.doc = None
