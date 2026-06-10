"""
HTML Parser — Bridge between scraped book JSON and the existing pipeline.

Converts a ``ScrapedBook`` (from the URL scraper) into an
``lxml.etree._ElementTree`` — the **exact same type** that
``pipeline.parser.XMLParser.parse()`` returns.  This means the existing
``Normalizer → Classifier → Transformer → Enricher → Validator`` pipeline
works unchanged.

Stage 1B in the pipeline diagram::

    URL → Scraper → ScrapedBook → [HTMLParser] → ElementTree → Stage 2 (Normalize)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional, Union

from lxml import etree, html

from app.core.logging import get_logger

logger = get_logger(__name__)

# XHTML namespace
XHTML_NS = "http://www.w3.org/1999/xhtml"
EPUB_NS = "http://www.idpf.org/2007/ops"
NSMAP = {None: XHTML_NS, "epub": EPUB_NS}


class HTMLParserError(Exception):
    """Exception raised when HTML parsing fails."""
    pass


class HTMLParser:
    """
    Parse a scraped book (JSON or in-memory ScrapedBook) into an lxml ElementTree.

    The output is a well-formed XHTML document with this structure::

        <html xmlns="http://www.w3.org/1999/xhtml">
          <head>
            <title>{title}</title>
            <meta name="publication-id" content="{publication_id}"/>
            <meta name="year" content="{year}"/>
          </head>
          <body id="{publication_id}">
            <section class="chapter" data-order="1" data-page-kind="overview">
              <!-- chapter 1 HTML content -->
            </section>
            <section class="chapter" data-order="2" data-page-kind="chapter">
              <!-- chapter 2 HTML content -->
            </section>
          </body>
        </html>

    This is the same type returned by ``pipeline.parser.XMLParser.parse()``,
    so it feeds directly into ``pipeline.normalizer.XMLNormalizer.normalize()``.
    """

    def parse_book_json(self, book_json_path: Union[str, Path]) -> etree._ElementTree:
        """
        Load a ``book.json`` file and convert to ElementTree.

        Args:
            book_json_path: Path to the book.json file.

        Returns:
            lxml ElementTree (XHTML).

        Raises:
            HTMLParserError: If the file can't be read or parsed.
        """
        path = Path(book_json_path)
        if not path.exists():
            raise HTMLParserError(f"book.json not found: {path}")

        try:
            raw = path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except Exception as exc:
            raise HTMLParserError(f"Failed to read/parse book.json: {exc}") from exc

        # Import here to avoid circular import
        from app.scraper.models import ScrapedBook

        try:
            book = ScrapedBook.model_validate(data)
        except Exception as exc:
            raise HTMLParserError(f"Invalid ScrapedBook structure: {exc}") from exc

        return self.parse_scraped_book(book)

    def parse_scraped_book(self, book: "ScrapedBook") -> etree._ElementTree:
        """
        Convert an in-memory ScrapedBook into an lxml ElementTree.

        Args:
            book: A validated ScrapedBook instance.

        Returns:
            lxml ElementTree (XHTML).

        Raises:
            HTMLParserError: If conversion fails.
        """
        try:
            root = self._build_xhtml_document(book)
            tree = root.getroottree()

            element_count = len(list(root.iter()))
            logger.info(
                f"HTMLParser: built XHTML document with {element_count} elements "
                f"from {len(book.chapters)} chapters"
            )

            return tree
        except Exception as exc:
            raise HTMLParserError(f"Failed to build XHTML from ScrapedBook: {exc}") from exc

    def _build_xhtml_document(self, book: "ScrapedBook") -> etree._Element:
        """Build the XHTML root element from a ScrapedBook.

        Produces a *flat* structure (matching the verified XML1-2 v2 behavior):

            <html>
              <head>...meta...</head>
              <body id="{publication_id}">
                <section class="chapter" data-order="1" data-page-kind="...">
                  <h1>{title}</h1>
                  ...chapter content...
                </section>
                ...
              </body>
            </html>

        The downstream transformer's ``_find_body_sections`` walks the
        ``<body>`` for ``<section>`` children, so wrapping inside a
        ``<section class="volume">`` is unnecessary and was causing all
        content to be dropped when serialize/reparse changed direct-child
        relationships.
        """
        # Create <html> root
        html_el = etree.Element("html", nsmap=NSMAP)

        # <head>
        head_el = etree.SubElement(html_el, "head")

        # <title>
        title_el = etree.SubElement(head_el, "title")
        title_el.text = book.metadata.title or "Untitled"

        # <meta> tags for publication metadata
        self._add_meta(head_el, "publication-id", book.metadata.publication_id)
        self._add_meta(head_el, "publication-abbrev", book.metadata.publication_abbrev)
        self._add_meta(head_el, "year", book.metadata.year)
        self._add_meta(head_el, "edition", book.metadata.edition)
        self._add_meta(head_el, "parent-document", book.metadata.parent_document)
        self._add_meta(head_el, "icc-api-book-id", book.metadata.icc_api_book_id)
        self._add_meta(head_el, "source-url", book.source.base_url)
        self._add_meta(head_el, "scraped-at", book.source.scraped_at)

        # <body>
        body_el = etree.SubElement(html_el, "body")
        if book.metadata.publication_id:
            body_el.set("id", book.metadata.publication_id)

        # Add each chapter as a <section>
        sorted_chapters = sorted(book.chapters, key=lambda ch: ch.order)

        for chapter in sorted_chapters:
            section_el = self._build_chapter_section(chapter)
            body_el.append(section_el)

        return html_el

    def _build_chapter_section(self, chapter: "ScrapedChapter") -> etree._Element:
        """Build a <section> element for one chapter."""
        section_el = etree.Element("section")
        section_el.set("class", "chapter")
        section_el.set("data-order", str(chapter.order))
        section_el.set("data-page-kind", chapter.page_kind)
        if chapter.api_chapter_id:
            section_el.set("data-api-chapter-id", chapter.api_chapter_id)

        # Chapter title as <h1>
        h1_el = etree.SubElement(section_el, "h1")
        h1_el.text = chapter.title

        # Parse chapter content
        if chapter.content_xml:
            # Prefer XML content (already well-formed from the API)
            self._append_xml_content(section_el, chapter.content_xml)
        elif chapter.content_html:
            # Parse HTML content (may not be well-formed)
            self._append_html_content(section_el, chapter.content_html)

        return section_el

    def _append_xml_content(self, parent: etree._Element, xml_text: str) -> None:
        """Parse well-formed XML content and append children to parent."""
        xml_text = xml_text.strip()
        if not xml_text:
            return

        # Handle double-encoded JSON string fallback (e.g. from API response or scraper)
        if (xml_text.startswith('"') and xml_text.endswith('"')) or (xml_text.startswith("'") and xml_text.endswith("'")):
            try:
                decoded = json.loads(xml_text)
                if isinstance(decoded, str):
                    xml_text = decoded.strip()
            except Exception:
                pass

        if not xml_text:
            return

        try:
            # Wrap in a container to handle fragments, declaring the EPUB namespace
            wrapped = f'<div xmlns:epub="{EPUB_NS}">{xml_text}</div>'
            fragment = etree.fromstring(wrapped.encode("utf-8"))

            # Copy children and text from the wrapper <div>
            if fragment.text:
                # Append text before first child
                if len(parent) > 0:
                    last = parent[-1]
                    last.tail = (last.tail or "") + fragment.text
                else:
                    parent.text = (parent.text or "") + fragment.text

            for child in fragment:
                parent.append(child)

        except etree.XMLSyntaxError:
            # Fall back to HTML parsing if XML parsing fails
            logger.debug("XML content parse failed, falling back to HTML parser")
            self._append_html_content(parent, xml_text)

    def _append_html_content(self, parent: etree._Element, html_text: str) -> None:
        """Parse HTML content (possibly not well-formed) and append to parent."""
        if not html_text.strip():
            return

        try:
            # lxml.html handles malformed HTML gracefully
            fragment = html.fragments_fromstring(html_text)

            for item in fragment:
                if isinstance(item, str):
                    # Text node — append as text
                    if len(parent) > 0:
                        last = parent[-1]
                        last.tail = (last.tail or "") + item
                    else:
                        parent.text = (parent.text or "") + item
                elif isinstance(item, html.HtmlElement):
                    # Convert html element to plain etree element
                    # (strip the HtmlElement class but keep structure)
                    converted = self._html_to_etree(item)
                    if converted is not None:
                        parent.append(converted)

        except Exception as exc:
            logger.warning(f"HTML content parse failed: {exc}")
            # Last resort: add raw HTML as text in a <div>
            div = etree.SubElement(parent, "div")
            div.set("class", "raw-html-content")
            div.text = html_text

    def _html_to_etree(self, html_el: html.HtmlElement) -> Optional[etree._Element]:
        """
        Convert an ``lxml.html.HtmlElement`` to a plain ``lxml.etree._Element``.

        This strips the HtmlElement class but preserves the tag, attributes,
        text, tail, and child structure.
        """
        try:
            # Serialize to bytes and re-parse as plain XML
            raw = etree.tostring(html_el, encoding="unicode")
            # Wrap in a namespace-free parser
            parser = etree.XMLParser(recover=True, remove_blank_text=False)
            result = etree.fromstring(raw.encode("utf-8"), parser=parser)
            result.tail = html_el.tail
            return result
        except Exception:
            # If re-parsing fails, try a simpler approach
            try:
                el = etree.Element(html_el.tag, attrib=dict(html_el.attrib))
                el.text = html_el.text
                el.tail = html_el.tail
                for child in html_el:
                    child_el = self._html_to_etree(child)
                    if child_el is not None:
                        el.append(child_el)
                return el
            except Exception as exc:
                logger.warning(f"Failed to convert HTML element <{html_el.tag}>: {exc}")
                return None

    @staticmethod
    def _add_meta(parent: etree._Element, name: str, content: Optional[str]) -> None:
        """Add a <meta name="..." content="..."/> if content is not empty."""
        if content:
            meta = etree.SubElement(parent, "meta")
            meta.set("name", name)
            meta.set("content", content)

    # ------------------------------------------------------------------
    # Convenience methods
    # ------------------------------------------------------------------

    def get_statistics(self, tree: etree._ElementTree) -> dict:
        """Get basic stats about the parsed HTML tree."""
        root = tree.getroot()
        total = len(list(root.iter()))
        sections = len(root.findall(".//section"))
        headings = sum(len(root.findall(f".//{h}")) for h in ["h1", "h2", "h3", "h4", "h5", "h6"])
        tables = len(root.findall(".//table"))
        images = len(root.findall(".//img"))
        lists = len(root.findall(".//ul")) + len(root.findall(".//ol"))

        return {
            "total_elements": total,
            "sections": sections,
            "headings": headings,
            "tables": tables,
            "images": images,
            "lists": lists,
        }


# ---------------------------------------------------------------------------
# Convenience function
# ---------------------------------------------------------------------------


def parse_book_json(book_json_path: Union[str, Path]) -> etree._ElementTree:
    """
    Quick function to parse a book.json file into an ElementTree.

    Args:
        book_json_path: Path to the book.json file.

    Returns:
        lxml ElementTree.
    """
    parser = HTMLParser()
    return parser.parse_book_json(book_json_path)
