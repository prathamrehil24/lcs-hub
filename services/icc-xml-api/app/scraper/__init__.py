"""
Scraper package — pure-Python URL → ScrapedBook pipeline.

Replaces the TypeScript scraper (neww/) with Python equivalents using
Playwright (async API) for browser automation and httpx for HTTP API calls.

Modules
-------
models              Pydantic data models (ScrapedBook, ScrapedChapter, etc.)
url_parser          ICC content URL parsing & slug extraction
book_discovery      Playwright-based book-ID discovery
content_api_client  httpx-based ICC content API client
dom_scraper         Playwright DOM/TOC scraping fallback
scrape_orchestrator Top-level URL → book.json orchestrator
"""

from .models import (
    ScrapedBook,
    ScrapedBookMetadata,
    ScrapedChapter,
    ScrapeManifest,
    SourceInfo,
    ContentUrlInfo,
    DiscoveryResult,
    ScrapeResult,
)
from .url_parser import parse_content_url, guess_publication_abbrev, guess_year
from .scrape_orchestrator import scrape_url_to_book

__all__ = [
    # Models
    "ScrapedBook",
    "ScrapedBookMetadata",
    "ScrapedChapter",
    "ScrapeManifest",
    "SourceInfo",
    "ContentUrlInfo",
    "DiscoveryResult",
    "ScrapeResult",
    # URL parsing
    "parse_content_url",
    "guess_publication_abbrev",
    "guess_year",
    # Orchestrator
    "scrape_url_to_book",
]
