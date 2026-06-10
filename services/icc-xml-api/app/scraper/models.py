"""
Pydantic models for the scraper pipeline.

These mirror the TypeScript types in ``neww/scraped-book.ts`` but use
snake_case and Pydantic validation.  The ``ScrapedBook`` is the canonical
intermediate format between scraping and the HTML→ElementTree parser.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


# ---------------------------------------------------------------------------
# Scraped book types (mirrors TypeScript ScrapedBook / ScrapedChapter)
# ---------------------------------------------------------------------------


class ScrapedChapter(BaseModel):
    """One chapter (or overview slice) captured from the source."""

    order: int = Field(..., ge=1, description="1-based chapter ordering")
    url: str = Field(..., description="Canonical page URL for this chapter")
    title: str = Field(..., description="Chapter title text")
    fetched_at: str = Field(
        default_factory=lambda: datetime.utcnow().isoformat(),
        description="ISO-8601 timestamp of when the chapter was fetched",
    )

    content_html: str = Field(default="", description="Raw HTML fragment from the DCP reader")
    content_xml: Optional[str] = Field(
        default=None,
        description="Raw XML from /api/content/chapter-xml (preferred over content_html when present)",
    )

    api_chapter_id: Optional[str] = Field(default=None, description="ICC API chapter id")
    page_kind: Literal["overview", "chapter"] = Field(
        default="chapter",
        description="overview = frontmatter-like slice, chapter = normal body chapter",
    )


class ScrapedBookMetadata(BaseModel):
    """Publication-level metadata extracted or inferred during scraping."""

    title: str
    edition: Optional[str] = None
    publication_id: Optional[str] = None
    publication_abbrev: Optional[str] = None
    year: Optional[str] = None
    parent_document: Optional[str] = None
    icc_api_book_id: Optional[str] = None


class SourceInfo(BaseModel):
    """Provenance info attached to the scraped book."""

    base_url: str = Field(..., description="Base site / book entry URL")
    scraped_at: str = Field(
        default_factory=lambda: datetime.utcnow().isoformat(),
        description="ISO-8601 timestamp of scrape run",
    )
    notes: Optional[str] = None


class ScrapedBook(BaseModel):
    """
    Complete scraped book — this is the shape written to ``book.json``.

    Equivalent to the TypeScript ``ScrapedBook`` type.
    """

    format_version: int = Field(default=1, description="Schema version for forward compatibility")
    source: SourceInfo
    metadata: ScrapedBookMetadata
    chapters: list[ScrapedChapter] = Field(default_factory=list)


class ScrapeManifest(BaseModel):
    """Manifest that lists on-disk chapter JSON shards before compilation."""

    version: int = 1
    book_slug: str
    created_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    chapters: list[dict] = Field(
        default_factory=list,
        description="List of {order, relative_path} dicts",
    )


# ---------------------------------------------------------------------------
# Helper / result types
# ---------------------------------------------------------------------------


class ContentUrlInfo(BaseModel):
    """Parsed components of an ICC content page URL."""

    origin: str = Field(..., description="Protocol + host, e.g. https://codes.iccsafe.org")
    slug: str = Field(..., description="Book slug, e.g. IBCComm2024P1")
    bootstrap_path: str = Field(..., description="/content/{slug}")
    start_url: str = Field(..., description="Full canonical URL without fragment")


class DiscoveryResult(BaseModel):
    """Result of Playwright-based book-ID discovery."""

    book_id: str
    page_title: str
    cookies: Optional[list[dict]] = Field(
        default=None,
        description="Playwright browser cookies captured during discovery — "
        "forwarded to the API client to avoid 403 errors",
    )


class ChapterRef(BaseModel):
    """Reference to a single chapter from the chapters-list API response."""

    chapter_id: int
    title: str
    slug: Optional[str] = None
    url: Optional[str] = None
    order: Optional[int] = None


class ScrapeResult(BaseModel):
    """Final result returned by the scrape orchestrator."""

    book_json_path: Path
    book: ScrapedBook
    slug: str
    book_id: Optional[str] = None
    page_title: Optional[str] = None
    scrape_mode: Literal["api", "dom"] = "api"
    chapter_count: int = 0
    errors: list[str] = Field(default_factory=list)
