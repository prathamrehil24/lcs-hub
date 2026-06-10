"""
Playwright-based book-ID discovery.

Port of ``discoverBookId`` from ``neww/batch-pipeline.ts``.

Launches a headless Chromium browser, navigates to the ICC content page,
and intercepts ``/api/content/chapters/{id}`` network responses to discover
the numeric book ID.
"""

from __future__ import annotations

import asyncio
import re
from typing import Optional

from app.core.logging import get_logger
from .models import DiscoveryResult

logger = get_logger(__name__)

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_CHAPTERS_API_RE = re.compile(r"/api/content/chapters/(\d+)")


async def discover_book_id(
    start_url: str,
    *,
    storage_state_path: Optional[str] = None,
    user_agent: str = DEFAULT_USER_AGENT,
    timeout_ms: int = 120_000,
) -> DiscoveryResult:
    """
    Discover the ICC book ID by intercepting API calls on the content page.

    Opens a headless Chromium browser, navigates to ``start_url``, and
    listens for ``/api/content/chapters/{id}`` responses.  The first
    detected ``{id}`` is returned as the book ID.

    Args:
        start_url:          Full URL to the ICC content page.
        storage_state_path: Optional path to Playwright storage-state JSON
                            (for authenticated sessions).
        user_agent:         Browser User-Agent string.
        timeout_ms:         Navigation timeout in milliseconds.

    Returns:
        DiscoveryResult with ``book_id`` and ``page_title``.

    Raises:
        RuntimeError: If no book ID is found (page didn't trigger chapters API).
    """
    # Lazy import — playwright is heavy and only needed for scraping
    from playwright.async_api import async_playwright

    found: set[str] = set()

    logger.info(f"[discover] Opening {start_url} to detect book ID…")

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)

        context_kwargs: dict = {"user_agent": user_agent}
        if storage_state_path:
            try:
                # Verify file exists before passing to Playwright
                import aiofiles.os
                if await aiofiles.os.path.exists(storage_state_path):
                    context_kwargs["storage_state"] = storage_state_path
                else:
                    logger.warning(
                        f"[discover] storage_state_path not found: {storage_state_path}"
                    )
            except Exception:
                logger.warning(
                    f"[discover] Could not check storage_state_path: {storage_state_path}"
                )

        context = await browser.new_context(**context_kwargs)
        page = await context.new_page()

        # Intercept API responses to discover book ID
        def _on_response(response):  # type: ignore[no-untyped-def]
            match = _CHAPTERS_API_RE.search(response.url)
            if match:
                found.add(match.group(1))

        page.on("response", _on_response)

        try:
            await page.goto(start_url, wait_until="networkidle", timeout=timeout_ms)
        except Exception as exc:
            logger.warning(f"[discover] Navigation completed with issue: {exc}")
        finally:
            # Extra settle time for late-arriving API calls
            await asyncio.sleep(2)

        page_title = ""
        try:
            page_title = (await page.title()).strip()
        except Exception:
            pass

        # Capture browser cookies so the API client can reuse them
        # (the ICC SPA sets auth cookies via JS that are required for API access)
        captured_cookies: list[dict] = []
        try:
            captured_cookies = await context.cookies()
            logger.info(f"[discover] Captured {len(captured_cookies)} cookies from browser session")
        except Exception as exc:
            logger.warning(f"[discover] Failed to capture cookies: {exc}")

        await browser.close()

    ids = sorted(found)

    if not ids:
        raise RuntimeError(
            f"No /api/content/chapters/{{id}} response detected for {start_url}. "
            "The page may require authentication (provide storage_state) or the URL may be incorrect."
        )

    if len(ids) > 1:
        logger.warning(
            f"[discover] Multiple book IDs detected ({', '.join(ids)}); using {ids[0]}"
        )

    logger.info(f"[discover] Found book ID: {ids[0]}, title: {page_title!r}")

    return DiscoveryResult(
        book_id=ids[0],
        page_title=page_title,
        cookies=captured_cookies or None,
    )
