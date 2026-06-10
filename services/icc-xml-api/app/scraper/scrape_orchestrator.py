"""
Top-level scrape orchestrator.

Ties together URL parsing → book-ID discovery → scraping (API or DOM) →
writing ``book.json``.  This is the single entry-point called by the
backend API endpoint.

Equivalent to ``processOneUrl`` in ``neww/batch-pipeline.ts``.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

from app.core.logging import get_logger
from .models import (
    ScrapedBook,
    ScrapedBookMetadata,
    ScrapedChapter,
    ScrapeResult,
    SourceInfo,
)
from .url_parser import guess_publication_abbrev, guess_year, parse_content_url

logger = get_logger(__name__)


async def scrape_url_to_book(
    url: str,
    output_dir: Path,
    *,
    storage_state_path: Optional[str] = None,
    prefer_api: bool = True,
    user_agent: Optional[str] = None,
    concurrency: int = 6,
    delay_ms: int = 120,
    timeout_ms: int = 120_000,
    on_progress: Optional[Callable[..., Any]] = None,
) -> ScrapeResult:
    """
    Full pipeline: URL → discover book ID → scrape (API or DOM) → book.json.

    Steps:
      1. ``parse_content_url(url)`` → slug, origin, bootstrap_path
      2. ``discover_book_id()`` → book_id, page_title
      3. If ``prefer_api``: use ``ICCContentApiClient``
         Else: use ``scrape_book_dom()``
      4. Write ``book.json`` to ``output_dir/{slug}/``
      5. Return ``ScrapeResult``

    Args:
        url:                 ICC content page URL.
        output_dir:          Root directory for scraped output.
        storage_state_path:  Optional Playwright storage-state JSON for auth.
        prefer_api:          If True, try the content API first; fall back to DOM.
        user_agent:          Custom User-Agent string.
        concurrency:         Chapter fetch concurrency (API mode).
        delay_ms:            Delay between chapter fetches (API sequential mode).
        timeout_ms:          Navigation / request timeout in ms.
        on_progress:         Optional callback for progress updates.

    Returns:
        ScrapeResult with path to book.json and the scraped book data.

    Raises:
        ValueError:   If the URL is invalid.
        RuntimeError: If book ID discovery fails.
    """
    from .book_discovery import DEFAULT_USER_AGENT

    ua = user_agent or DEFAULT_USER_AGENT

    # ----- Step 1: Parse URL -----
    logger.info(f"[scrape] Starting scrape for URL: {url}")
    parsed = parse_content_url(url)
    slug = parsed.slug
    origin = parsed.origin

    _report_progress(on_progress, "scraping", 5, "Parsing URL…")

    # ----- Step 2: Discover book ID -----
    _report_progress(on_progress, "scraping", 10, "Discovering book ID…")

    from .book_discovery import discover_book_id

    discovery = await discover_book_id(
        parsed.start_url,
        storage_state_path=storage_state_path,
        user_agent=ua,
        timeout_ms=timeout_ms,
    )

    book_id = discovery.book_id
    page_title = discovery.page_title
    book_id_num = int(book_id)

    logger.info(f"[scrape] Discovered book ID: {book_id}, title: {page_title!r}")
    _report_progress(on_progress, "scraping", 20, f"Book ID: {book_id}")

    # ----- Step 3: Scrape chapters -----
    scrape_mode = "api"
    book: Optional[ScrapedBook] = None
    errors: list[str] = []

    if prefer_api:
        try:
            book = await _scrape_via_api(
                origin=origin,
                slug=slug,
                book_id=book_id_num,
                page_title=page_title,
                user_agent=ua,
                storage_state_path=storage_state_path,
                playwright_cookies=discovery.cookies,
                concurrency=concurrency,
                delay_ms=delay_ms,
                timeout_ms=timeout_ms,
                on_progress=on_progress,
            )
            scrape_mode = "api"
        except Exception as exc:
            logger.warning(f"[scrape] API scrape failed, falling back to DOM: {exc}")
            errors.append(f"API scrape failed: {exc}")
            book = None

    if book is None:
        # Fallback to DOM scraping
        try:
            book = await _scrape_via_dom(
                origin=origin,
                slug=slug,
                start_url=parsed.start_url,
                bootstrap_path=parsed.bootstrap_path,
                page_title=page_title,
                user_agent=ua,
                storage_state_path=storage_state_path,
                timeout_ms=timeout_ms,
                on_progress=on_progress,
                book_id=book_id_num,
                playwright_cookies=discovery.cookies,
            )
            scrape_mode = "dom"
        except Exception as exc:
            logger.error(f"[scrape] DOM scrape also failed: {exc}")
            errors.append(f"DOM scrape failed: {exc}")
            raise RuntimeError(
                f"Both API and DOM scraping failed for {url}. Errors: {'; '.join(errors)}"
            ) from exc

    # ----- Step 4: Write book.json -----
    _report_progress(on_progress, "scraping", 90, "Writing book.json…")

    book_dir = output_dir / slug
    book_dir.mkdir(parents=True, exist_ok=True)
    book_json_path = book_dir / "book.json"

    book_json_path.write_text(
        book.model_dump_json(indent=2),
        encoding="utf-8",
    )

    logger.info(f"[scrape] Wrote {book_json_path} ({len(book.chapters)} chapters)")
    _report_progress(on_progress, "scraping", 95, "Scrape complete")

    return ScrapeResult(
        book_json_path=book_json_path,
        book=book,
        slug=slug,
        book_id=book_id,
        page_title=page_title,
        scrape_mode=scrape_mode,
        chapter_count=len(book.chapters),
        errors=errors,
    )


# ---------------------------------------------------------------------------
# Internal: API scraping path
# ---------------------------------------------------------------------------


async def _scrape_via_api(
    *,
    origin: str,
    slug: str,
    book_id: int,
    page_title: str,
    user_agent: str,
    storage_state_path: Optional[str],
    playwright_cookies: Optional[list[dict]] = None,
    concurrency: int,
    delay_ms: int,
    timeout_ms: int,
    on_progress: Optional[Callable[..., Any]],
) -> ScrapedBook:
    """Scrape all chapters via the ICC content API."""
    from .content_api_client import ICCContentApiClient

    _report_progress(on_progress, "scraping", 25, "Connecting to ICC API…")

    async with ICCContentApiClient(
        origin,
        slug,
        user_agent=user_agent,
        storage_state_path=storage_state_path,
        playwright_cookies=playwright_cookies,
        timeout_s=timeout_ms / 1000.0,
    ) as client:
        await client.bootstrap_session()
        _report_progress(on_progress, "scraping", 30, "Fetching chapter list…")

        chapter_refs = await client.fetch_chapters_list(book_id)

        if not chapter_refs:
            raise RuntimeError(
                f"No chapters found from /api/content/chapters/{book_id}. "
                "Check book ID or authentication."
            )

        _report_progress(
            on_progress, "scraping", 35,
            f"Fetching {len(chapter_refs)} chapters…"
        )

        def _api_progress(completed: int, total: int) -> None:
            pct = 35 + int((completed / total) * 50) if total else 35
            _report_progress(
                on_progress, "scraping", pct,
                f"Chapter {completed}/{total}"
            )

        chapters = await client.scrape_all_chapters(
            book_id,
            chapter_refs,
            concurrency=concurrency,
            delay_ms=delay_ms,
            on_progress=_api_progress,
        )

    return ScrapedBook(
        format_version=1,
        source=SourceInfo(
            base_url=f"{origin}/",
            scraped_at=datetime.utcnow().isoformat(),
            notes=f"ICC content API bookId={book_id}",
        ),
        metadata=ScrapedBookMetadata(
            title=page_title or slug,
            publication_id=slug,
            publication_abbrev=guess_publication_abbrev(slug),
            year=guess_year(slug),
            icc_api_book_id=str(book_id),
        ),
        chapters=chapters,
    )


# ---------------------------------------------------------------------------
# Internal: DOM scraping path
# ---------------------------------------------------------------------------


async def _scrape_via_dom(
    *,
    origin: str,
    slug: str,
    start_url: str,
    bootstrap_path: str,
    page_title: str,
    user_agent: str,
    storage_state_path: Optional[str],
    timeout_ms: int,
    on_progress: Optional[Callable[..., Any]],
    book_id: Optional[int] = None,
    playwright_cookies: Optional[list[dict]] = None,
) -> ScrapedBook:
    """Scrape all chapters via Playwright DOM/TOC discovery."""
    from .dom_scraper import DomScrapeConfig, scrape_book_dom

    _report_progress(on_progress, "scraping", 25, "Starting DOM scrape…")

    config = DomScrapeConfig(
        slug=slug,
        origin=origin,
        start_url=start_url,
        bootstrap_path=bootstrap_path,
        title=page_title or slug,
        user_agent=user_agent,
        storage_state_path=storage_state_path,
        navigation_timeout_ms=timeout_ms,
    )

    def _dom_progress(completed: int, total: int) -> None:
        pct = 25 + int((completed / total) * 60) if total else 25
        _report_progress(
            on_progress, "scraping", pct,
            f"Chapter {completed}/{total}"
        )

    book = await scrape_book_dom(
        config,
        on_progress=_dom_progress,
        book_id=book_id,
        playwright_cookies=playwright_cookies,
    )

    # Enrich metadata
    book.metadata.publication_id = slug
    book.metadata.publication_abbrev = guess_publication_abbrev(slug)
    book.metadata.year = guess_year(slug)

    return book


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _report_progress(
    callback: Optional[Callable[..., Any]],
    stage: str,
    percent: int,
    detail: str = "",
) -> None:
    """Fire a progress callback (sync or async), swallowing exceptions."""
    if callback is None:
        return
    import asyncio

    try:
        result = callback(stage, percent, detail)
        if asyncio.iscoroutine(result):
            asyncio.ensure_future(result)
    except Exception:
        pass
