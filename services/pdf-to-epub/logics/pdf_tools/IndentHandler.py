"""
Indent Handler for PDF to EPUB Conversion
Handles various types of indentation in paragraphs:
- First-line indents
- Hanging indents
- Mid-paragraph indented lines
"""

from typing import List, Dict, Tuple
from bs4 import BeautifulSoup


class IndentHandler:
    """
    Handles detection and formatting of indented text within paragraphs.
    
    Supports:
    - First-line indents (traditional paragraph style)
    - Hanging indents (first line less indented than rest)
    - Mid-paragraph indented lines (lines that start new thoughts with indent)
    """
    
    def __init__(self, tolerance: float = 5.0):
        """
        Initialize indent handler.
        
        Args:
            tolerance: Tolerance in points for indent detection (default: 5pt)
        """
        self.tolerance = tolerance
    
    def detect_indent_pattern(self, lines: List[dict]) -> Dict:
        """
        Detect the indentation pattern in a group of lines.
        
        Args:
            lines: List of line dictionaries from PyMuPDF
            
        Returns:
            Dictionary with indent pattern information:
            {
                'type': 'none' | 'first-line' | 'hanging' | 'mixed' | 'full',
                'first_line_indent': float,  # in points
                'body_indent': float,  # in points
                'has_mid_indents': bool,
                'mid_indent_lines': List[int]  # indices of mid-indented lines
            }
        """
        if not lines or len(lines) == 0:
            return {'type': 'none', 'first_line_indent': 0, 'body_indent': 0, 
                    'has_mid_indents': False, 'mid_indent_lines': []}
        
        # Get x positions for all lines
        x_positions = []
        for line in lines:
            if line.get("spans") and len(line["spans"]) > 0:
                x_positions.append(line["spans"][0]["bbox"][0])
            else:
                x_positions.append(0)
        
        if len(x_positions) == 0:
            return {'type': 'none', 'first_line_indent': 0, 'body_indent': 0,
                    'has_mid_indents': False, 'mid_indent_lines': []}
        
        # Analyze pattern
        first_x = x_positions[0]
        
        if len(x_positions) == 1:
            # Single line - no indent pattern
            return {'type': 'none', 'first_line_indent': 0, 'body_indent': 0,
                    'has_mid_indents': False, 'mid_indent_lines': []}
        
        # Get the most common x position (body position)
        from collections import Counter
        position_counts = Counter(x_positions[1:])  # Exclude first line
        body_x = position_counts.most_common(1)[0][0] if position_counts else x_positions[1]
        
        # Check if ALL lines have the same indent (full paragraph indent)
        all_same_indent = all(abs(x - first_x) <= self.tolerance for x in x_positions)
        
        # Detect mid-paragraph indents
        mid_indent_lines = []
        for i in range(1, len(x_positions)):
            if abs(x_positions[i] - body_x) > self.tolerance:
                mid_indent_lines.append(i)
        
        # Determine indent type
        indent_type = 'none'
        first_line_indent = 0
        body_indent = 0
        
        if all_same_indent and abs(first_x) > self.tolerance:
            # All lines have the same indent - this is a full paragraph indent
            indent_type = 'full'
            body_indent = first_x
        elif abs(first_x - body_x) > self.tolerance:
            if first_x > body_x:
                # First line is more indented - first-line indent
                indent_type = 'first-line'
                first_line_indent = first_x - body_x
            else:
                # First line is less indented - hanging indent
                indent_type = 'hanging'
                body_indent = body_x - first_x
        
        if mid_indent_lines and indent_type != 'full':
            indent_type = 'mixed'
        
        return {
            'type': indent_type,
            'first_line_indent': first_line_indent,
            'body_indent': body_indent,
            'has_mid_indents': len(mid_indent_lines) > 0,
            'mid_indent_lines': mid_indent_lines,
            'body_x': body_x,
            'x_positions': x_positions
        }
    
    def format_with_indents(self, lines: List[dict], line_texts: List[str], 
                           dehyphenate_func) -> str:
        """
        Format lines with proper indent handling.
        
        Args:
            lines: List of line dictionaries from PyMuPDF
            line_texts: List of formatted text for each line
            dehyphenate_func: Function to dehyphenate text
            
        Returns:
            HTML string with proper indent styling
        """
        pattern = self.detect_indent_pattern(lines)
        
        if pattern['type'] == 'none':
            # No special indentation - just join normally
            content = dehyphenate_func(line_texts)
            return f'<p>{content}</p>'
        
        elif pattern['type'] == 'full':
            # Full paragraph indent - use CSS margin-left
            content = dehyphenate_func(line_texts)
            indent_em = round(pattern['body_indent'] / 12.0, 2)
            return f'<p style="margin-left:{indent_em}em">{content}</p>'
        
        elif pattern['type'] == 'first-line':
            # First-line indent - use CSS text-indent
            content = dehyphenate_func(line_texts)
            indent_em = round(pattern['first_line_indent'] / 12.0, 2)
            return f'<p style="text-indent:{indent_em}em">{content}</p>'
        
        elif pattern['type'] == 'hanging':
            # Hanging indent - use CSS padding-left and negative text-indent
            content = dehyphenate_func(line_texts)
            indent_em = round(pattern['body_indent'] / 12.0, 2)
            return f'<p style="padding-left:{indent_em}em;text-indent:-{indent_em}em">{content}</p>'
        
        elif pattern['type'] == 'mixed':
            # Mixed indents - need to handle line by line
            return self._format_mixed_indents(lines, line_texts, pattern, dehyphenate_func)
        
        else:
            # Fallback
            content = dehyphenate_func(line_texts)
            return f'<p>{content}</p>'
    
    def _format_mixed_indents(self, lines: List[dict], line_texts: List[str],
                             pattern: Dict, dehyphenate_func) -> str:
        """
        Format paragraph with mixed indentation (some lines indented mid-paragraph).
        
        This creates line breaks with indentation for lines that start new thoughts.
        
        Args:
            lines: List of line dictionaries
            line_texts: List of formatted text for each line
            pattern: Indent pattern dictionary
            dehyphenate_func: Function to dehyphenate text
            
        Returns:
            HTML string with line breaks and indents
        """
        body_x = pattern['body_x']
        x_positions = pattern['x_positions']
        
        # Group consecutive lines with same indent level
        groups = []
        current_group = []
        current_indent = 0
        
        for i, (line, text) in enumerate(zip(lines, line_texts)):
            line_x = x_positions[i]
            line_indent = line_x - body_x
            
            # Check if indent changed significantly
            if current_group and abs(line_indent - current_indent) > self.tolerance:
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
        
        # Format groups
        html_parts = []
        for indent, group_texts in groups:
            # Dehyphenate within group
            group_content = dehyphenate_func(group_texts)
            
            if abs(indent) > self.tolerance:
                # This group is indented
                indent_em = round(abs(indent) / 12.0, 2)
                if indent > 0:
                    # Positive indent (indented to the right)
                    html_parts.append(f'<span style="display:block;margin-left:{indent_em}em">{group_content}</span>')
                else:
                    # Negative indent (outdented to the left)
                    html_parts.append(f'<span style="display:block;margin-left:-{indent_em}em">{group_content}</span>')
            else:
                # Normal indent
                html_parts.append(group_content)
        
        # Join all parts
        content = ' '.join(html_parts)
        
        # Add first-line indent if detected
        if pattern['first_line_indent'] > self.tolerance:
            indent_em = round(pattern['first_line_indent'] / 12.0, 2)
            return f'<p style="text-indent:{indent_em}em">{content}</p>'
        else:
            return f'<p>{content}</p>'
