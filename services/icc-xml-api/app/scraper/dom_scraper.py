"""
Playwright DOM / TOC scraping fallback.

Port of ``dcp-scraper.ts`` and its ICC-stage TOC discovery helpers.
Used when the ICC content API is unavailable or ``prefer_api=False``.

Launches headless Chromium, navigates the SPA to discover the overview +
table-of-contents links, then visits each chapter page and captures the
rendered HTML.
"""

from __future__ import annotations

import asyncio
import re
from datetime import datetime
from typing import Any, Callable, Optional

from app.core.logging import get_logger
from .models import ScrapedBook, ScrapedBookMetadata, ScrapedChapter, SourceInfo

logger = get_logger(__name__)

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class DomScraperError(Exception):
    """Raised when DOM scraping fails."""
    pass


# ---------------------------------------------------------------------------
# Configuration dataclass (simpler than the full TypeScript ScrapeConfig)
# ---------------------------------------------------------------------------


class DomScrapeConfig:
    """Configuration for a DOM scrape run."""

    def __init__(
        self,
        *,
        slug: str,
        origin: str,
        start_url: str,
        bootstrap_path: str,
        title: str = "",
        user_agent: str = DEFAULT_USER_AGENT,
        storage_state_path: Optional[str] = None,
        headless: bool = True,
        navigation_timeout_ms: int = 120_000,
        content_selector: str = "main",
        title_selector: str = "h1",
        settle_ms: int = 2_000,
        chapter_settle_ms: int = 1_500,
        overview_start_heading: str = r"^About This Title",
        overview_end_heading: str = r"^Table of Contents",
        max_toc_chapters: int = 0,
        open_toc_selectors: Optional[list[str]] = None,
    ) -> None:
        self.slug = slug
        self.origin = origin
        self.start_url = start_url
        self.bootstrap_path = bootstrap_path
        self.title = title or slug
        self.user_agent = user_agent
        self.storage_state_path = storage_state_path
        self.headless = headless
        self.navigation_timeout_ms = navigation_timeout_ms
        self.content_selector = content_selector
        self.title_selector = title_selector
        self.settle_ms = settle_ms
        self.chapter_settle_ms = chapter_settle_ms
        self.overview_start_heading = overview_start_heading
        self.overview_end_heading = overview_end_heading
        self.max_toc_chapters = max_toc_chapters
        self.open_toc_selectors = open_toc_selectors or [
            'a[href="/codes/2024-commentaries"]',
            'a[aria-label="Go to 2024 Commentaries"]',
        ]


# ---------------------------------------------------------------------------
# TOC link type
# ---------------------------------------------------------------------------


class TocLink:
    """A link discovered from the table of contents."""

    def __init__(self, url: str, label: str) -> None:
        self.url = url
        self.label = label

    def __repr__(self) -> str:
        return f"TocLink({self.label!r}, {self.url!r})"


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


async def scrape_book_dom(
    config: DomScrapeConfig,
    *,
    on_progress: Optional[Callable[[int, int], Any]] = None,
    book_id: Optional[int] = None,
    playwright_cookies: Optional[list[dict]] = None,
) -> ScrapedBook:
    """
    Full DOM scrape: discover overview + TOC → visit each chapter → capture HTML.

    When no TOC links are found and ``book_id`` is available, falls back to
    fetching chapters via the ICC content API using the browser's own session
    cookies (Playwright-assisted API fetch).

    Args:
        config:              DOM scrape configuration.
        on_progress:         Optional callback ``(completed_chapters, total_chapters)``.
        book_id:             ICC numeric book ID (from discovery phase).
        playwright_cookies:  Cookies captured during discovery (used to seed
                             the browser context if we need to re-open one).

    Returns:
        A fully populated ScrapedBook.
    """
    from playwright.async_api import async_playwright
    import json as _json

    chapters: list[ScrapedChapter] = []

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=config.headless)

        context_kwargs: dict = {"user_agent": config.user_agent}
        if config.storage_state_path:
            from pathlib import Path
            if Path(config.storage_state_path).exists():
                context_kwargs["storage_state"] = config.storage_state_path

        context = await browser.new_context(**context_kwargs)

        # Inject cookies from discovery phase so the browser session has
        # the same auth tokens that were set during book-ID discovery.
        if playwright_cookies:
            try:
                await context.add_cookies(playwright_cookies)
                logger.info(f"[dom] Injected {len(playwright_cookies)} discovery cookies")
            except Exception as exc:
                logger.warning(f"[dom] Failed to inject cookies: {exc}")

        page = await context.new_page()
        page.set_default_timeout(config.navigation_timeout_ms)

        try:
            # Discover overview and TOC
            overview, toc_links = await _run_toc_discovery(page, config)

            # ----- Playwright-assisted API fallback -----
            # If no TOC links found and we have a book_id, fetch chapter
            # list and XML via the browser's authenticated session.
            if not toc_links and book_id:
                logger.info(
                    f"[dom] No TOC links found — trying Playwright-assisted "
                    f"API fetch for bookId={book_id}"
                )
                api_chapters = await _fetch_chapters_via_playwright(
                    page, config.origin, config.slug, book_id, on_progress
                )
                if api_chapters:
                    # Prepend overview as chapter 1
                    overview_chapter = ScrapedChapter(
                        order=1,
                        url=config.start_url,
                        title=overview.get("title", "About This Title"),
                        fetched_at=datetime.utcnow().isoformat(),
                        content_html=overview.get("html", ""),
                        page_kind="overview",
                    )
                    chapters.append(overview_chapter)
                    chapters.extend(api_chapters)

                    await browser.close()

                    return ScrapedBook(
                        format_version=1,
                        source=SourceInfo(
                            base_url=f"{config.origin}/",
                            scraped_at=datetime.utcnow().isoformat(),
                            notes=f"Playwright-assisted API scrape bookId={book_id}",
                        ),
                        metadata=ScrapedBookMetadata(
                            title=config.title,
                            publication_id=config.slug,
                            icc_api_book_id=str(book_id),
                        ),
                        chapters=chapters,
                    )

            # ----- Standard TOC-based scraping -----
            total = 1 + len(toc_links)
            completed = 0

            # Add overview as chapter 1
            overview_chapter = ScrapedChapter(
                order=1,
                url=config.start_url,
                title=overview.get("title", "About This Title"),
                fetched_at=datetime.utcnow().isoformat(),
                content_html=overview.get("html", ""),
                page_kind="overview",
            )
            chapters.append(overview_chapter)
            completed += 1

            if on_progress:
                _fire(on_progress, completed, total)

            # Visit each TOC chapter
            for i, link in enumerate(toc_links):
                order = i + 2  # 1-based, overview is 1
                try:
                    ch = await _capture_chapter_page(
                        page, config, order, link.url, link.label, "chapter"
                    )
                    chapters.append(ch)
                except Exception as exc:
                    logger.error(f"[dom] Failed to capture chapter {order} ({link.url}): {exc}")
                    chapters.append(ScrapedChapter(
                        order=order,
                        url=link.url,
                        title=link.label or f"Chapter {order}",
                        fetched_at=datetime.utcnow().isoformat(),
                        content_html=f"<!-- scrape error: {exc} -->",
                        page_kind="chapter",
                    ))

                completed += 1
                if on_progress:
                    _fire(on_progress, completed, total)

        finally:
            await browser.close()

    return ScrapedBook(
        format_version=1,
        source=SourceInfo(
            base_url=f"{config.origin}/",
            scraped_at=datetime.utcnow().isoformat(),
            notes="DOM/TOC scrape via Playwright",
        ),
        metadata=ScrapedBookMetadata(
            title=config.title,
            publication_id=config.slug,
        ),
        chapters=chapters,
    )


# ---------------------------------------------------------------------------
# TOC discovery (port of runIccStageTocDiscovery)
# ---------------------------------------------------------------------------


async def _run_toc_discovery(
    page: Any,
    config: DomScrapeConfig,
) -> tuple[dict, list[TocLink]]:
    """
    Navigate to start_url, wait for hydration, extract overview HTML and
    collect TOC links.

    Returns:
        (overview_info, toc_links)
    """
    logger.info(f"[dom] Navigating to {config.start_url} for TOC discovery")

    await page.goto(
        config.start_url,
        wait_until="networkidle",
        timeout=config.navigation_timeout_ms,
    )
    await asyncio.sleep(config.settle_ms / 1000.0)

    # Extract overview HTML
    overview_html = await _extract_overview_html(
        page,
        config.overview_start_heading,
        config.overview_end_heading,
    )

    if not overview_html.strip():
        logger.warning(
            "[dom] Overview HTML empty — check overview heading patterns "
            "against live page content."
        )

    overview_title = "About This Title"
    try:
        h1 = page.locator(config.title_selector).first
        if await h1.count() > 0:
            overview_title = (await h1.text_content()) or overview_title
    except Exception:
        pass

    # Collect TOC links
    toc_links = await _collect_toc_links(page, config.bootstrap_path, config.start_url)

    # If no TOC links found, try clicking opener selectors
    if not toc_links and config.open_toc_selectors:
        for sel in config.open_toc_selectors:
            try:
                loc = page.locator(sel).first
                if await loc.is_visible():
                    await loc.click()
                    await page.wait_for_load_state("networkidle", timeout=config.navigation_timeout_ms)
                    await asyncio.sleep(config.settle_ms / 1000.0)
                    toc_links = await _collect_toc_links(
                        page, config.bootstrap_path, config.start_url
                    )
                    if toc_links:
                        break
            except Exception:
                continue

    # Apply max_toc_chapters limit
    if config.max_toc_chapters > 0:
        toc_links = toc_links[: config.max_toc_chapters]

    if not toc_links:
        logger.warning(
            "[dom] No TOC links matched bootstrap_path; consider providing "
            "open_toc_selectors or explicit chapter URLs."
        )

    logger.info(f"[dom] Discovered {len(toc_links)} TOC links")

    return {"html": overview_html, "title": overview_title.strip()}, toc_links


async def _extract_overview_html(
    page: Any,
    start_heading_pattern: str,
    end_heading_pattern: str,
) -> str:
    """
    Extract HTML between two heading markers on the page.

    Looks for headings matching ``start_heading_pattern`` (inclusive) and
    ``end_heading_pattern`` (exclusive) and returns the HTML in between.
    """
    try:
        result = await page.evaluate(
            """([startPat, endPat]) => {
                const startRe = new RegExp(startPat, 'i');
                const endRe   = new RegExp(endPat, 'i');

                const headings = document.querySelectorAll('h1, h2, h3, h4, h5, h6');
                let capturing = false;
                const parts = [];

                for (const h of headings) {
                    const text = h.textContent.trim();
                    if (!capturing && startRe.test(text)) {
                        capturing = true;
                        parts.push(h.outerHTML);
                        // Capture siblings between this heading and the next marker
                        let sibling = h.nextElementSibling;
                        while (sibling) {
                            const sibTag = sibling.tagName.toLowerCase();
                            if (/^h[1-6]$/.test(sibTag) && endRe.test(sibling.textContent.trim())) {
                                break;
                            }
                            parts.push(sibling.outerHTML);
                            sibling = sibling.nextElementSibling;
                        }
                        break;
                    }
                }

                return parts.join('\\n');
            }""",
            [start_heading_pattern, end_heading_pattern],
        )
        return result or ""
    except Exception as exc:
        logger.warning(f"[dom] Overview extraction failed: {exc}")
        return ""


async def _collect_toc_links(
    page: Any,
    toc_path_prefix: str,
    start_url: str,
) -> list[TocLink]:
    """
    Collect anchor links that match the TOC path prefix.
    Deduplicates and excludes the start URL itself.
    """
    try:
        raw = await page.evaluate(
            """([prefix, startUrl]) => {
                const links = [];
                const seen = new Set();

                for (const a of document.querySelectorAll('a[href]')) {
                    const href = a.href;
                    const pathname = new URL(href, window.location.origin).pathname;
                    if (pathname.startsWith(prefix + '/') && href !== startUrl && !seen.has(href)) {
                        seen.add(href);
                        links.push({ url: href, label: (a.textContent || '').trim() });
                    }
                }

                return links;
            }""",
            [toc_path_prefix, start_url],
        )
        return [TocLink(url=item["url"], label=item["label"]) for item in (raw or [])]
    except Exception as exc:
        logger.warning(f"[dom] TOC link collection failed: {exc}")
        return []


# ---------------------------------------------------------------------------
# Chapter page capture (port of captureChapterPage)
# ---------------------------------------------------------------------------


async def _capture_chapter_page(
    page: Any,
    config: DomScrapeConfig,
    order: int,
    url: str,
    title_hint: Optional[str],
    page_kind: str,
) -> ScrapedChapter:
    """
    Navigate to a chapter URL, wait for content, and capture the HTML.
    """
    await page.goto(
        url,
        wait_until="networkidle",
        timeout=config.navigation_timeout_ms,
    )
    await asyncio.sleep(config.chapter_settle_ms / 1000.0)

    # Determine title
    title = title_hint or ""
    if not title.strip():
        try:
            h1 = page.locator(config.title_selector).first
            if await h1.count() > 0:
                title = (await h1.text_content()) or ""
        except Exception:
            pass
    if not title.strip():
        try:
            title = await page.title()
        except Exception:
            title = f"Chapter {order}"
    title = title.strip()

    # Extract content HTML
    content_html = ""
    try:
        content_el = page.locator(config.content_selector).first
        if await content_el.count() > 0:
            content_html = await content_el.inner_html()
    except Exception:
        pass

    if not content_html:
        # Fallback: try <main>, then [role="main"], then full page
        for selector in ["main", '[role="main"]']:
            try:
                loc = page.locator(selector).first
                if await loc.count() > 0:
                    content_html = await loc.inner_html()
                    break
            except Exception:
                continue

    if not content_html:
        try:
            content_html = await page.content()
        except Exception:
            content_html = "<!-- failed to capture page content -->"

    return ScrapedChapter(
        order=order,
        url=url,
        title=title,
        fetched_at=datetime.utcnow().isoformat(),
        content_html=content_html,
        page_kind=page_kind,
    )


# ---------------------------------------------------------------------------
# Playwright-assisted API fallback
# ---------------------------------------------------------------------------


async def _fetch_chapters_via_playwright(
    page: Any,
    origin: str,
    slug: str,
    book_id: int,
    on_progress: Optional[Callable[[int, int], Any]] = None,
) -> list[ScrapedChapter]:
    """
    Fetch chapter list + XML via the browser's authenticated session.

    Uses ``page.evaluate(fetch(...))`` so the request inherits the browser's
    cookies — bypassing 403 errors that the httpx client encounters.

    Returns an empty list if the API call fails (caller should fall through to
    the standard TOC-based scrape).
    """
    chapters_url = f"{origin}/api/content/chapters/{book_id}"

    logger.info(f"[dom-api] Fetching chapter list: {chapters_url}")

    try:
        chapters_json = await page.evaluate(
            """async (url) => {
                const resp = await fetch(url, { credentials: 'include' });
                if (!resp.ok) return { error: resp.status };
                return await resp.json();
            }""",
            chapters_url,
        )
    except Exception as exc:
        logger.warning(f"[dom-api] Chapter list fetch failed: {exc}")
        return []

    if isinstance(chapters_json, dict) and "error" in chapters_json:
        logger.warning(
            f"[dom-api] Chapter list returned HTTP {chapters_json['error']}"
        )
        return []

    # Normalize chapter list (could be array or wrapped object)
    items: list[dict] = []
    if isinstance(chapters_json, list):
        items = chapters_json
    elif isinstance(chapters_json, dict):
        for key in ("chapters", "data", "items", "results"):
            if key in chapters_json and isinstance(chapters_json[key], list):
                items = chapters_json[key]
                break
        if not items:
            for val in chapters_json.values():
                if isinstance(val, list):
                    items = val
                    break

    if not items:
        logger.warning("[dom-api] No chapters found in API response")
        return []

    logger.info(f"[dom-api] Found {len(items)} chapters, fetching XML…")
    if items:
        logger.info(f"[dom-api] First item structure: {items[0]}")

    scraped: list[ScrapedChapter] = []
    total = len(items)

    for idx, item in enumerate(items):
        chapter_id = (
            item.get("id")
            or item.get("chapterId")
            or item.get("chapter_id")
            or item.get("content_id")
        )
        if chapter_id is None:
            logger.warning(f"[dom-api] Chapter item at index {idx} has no id key: {item}")
            continue

        title = (
            item.get("title")
            or item.get("name")
            or item.get("chapterTitle")
            or f"Chapter {chapter_id}"
        )

        chapter_xml_url = f"{origin}/api/content/chapter-xml/{book_id}/{chapter_id}"

        try:
            xml_text = await page.evaluate(
                """async (url) => {
                    const resp = await fetch(url, { credentials: 'include' });
                    if (!resp.ok) return '';
                    return await resp.text();
                }""",
                chapter_xml_url,
            )
        except Exception as exc:
            logger.error(f"[dom-api] Failed to fetch chapter {chapter_id}: {exc}")
            xml_text = ""

        order = idx + 2  # 1-based, overview is 1

        chapter_url = item.get("url") or item.get("chapterUrl") or ""
        if not chapter_url:
            chapter_slug = item.get("slug") or item.get("chapterSlug") or item.get("chapter_slug")
            if chapter_slug:
                doc_slug = item.get("document_slug") or slug
                chapter_url = f"{origin}/content/{doc_slug}/{chapter_slug}"
            else:
                chapter_url = f"{origin}/content/{slug}/{chapter_id}"
        elif not chapter_url.startswith("http"):
            chapter_url = f"{origin}{chapter_url}"

        scraped.append(ScrapedChapter(
            order=order,
            url=chapter_url,
            title=str(title).strip(),
            fetched_at=datetime.utcnow().isoformat(),
            content_html="",
            content_xml=xml_text if xml_text else None,
            api_chapter_id=str(chapter_id),
            page_kind="chapter",
        ))

        if on_progress:
            _fire(on_progress, idx + 1, total)

    logger.info(
        f"[dom-api] Fetched {len(scraped)} chapters "
        f"({sum(1 for c in scraped if c.content_xml)} with XML content)"
    )

    return scraped


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _fire(callback: Callable, *args: Any) -> None:
    """Fire a progress callback, swallowing exceptions."""
    try:
        result = callback(*args)
        if asyncio.iscoroutine(result):
            asyncio.ensure_future(result)
    except Exception:
        pass
