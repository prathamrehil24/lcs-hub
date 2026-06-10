"""
ICC Content-API client (async, httpx-based).

Port of the logic in ``neww/fetch-book-api.ts`` — fetches chapter lists and
per-chapter XML from the ICC ``/api/content/*`` endpoints.

Key improvements over the TypeScript version:
  * **chapter.url** is the canonical page URL (not the API endpoint)
  * **bootstrapPath** is always derived from the slug (no hardcoded fallback)
  * Uses ``httpx.AsyncClient`` with automatic cookie persistence
  * ``asyncio.Semaphore`` for bounded concurrency
  * Retry via ``tenacity``
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any, Callable, Optional

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.core.logging import get_logger
from .models import ChapterRef, ScrapedChapter

logger = get_logger(__name__)

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class ContentApiError(Exception):
    """Raised when an ICC content-API call fails."""
    pass


class ICCContentApiClient:
    """
    Async client for ICC ``/api/content/*`` endpoints.

    Typical usage::

        async with ICCContentApiClient(origin, slug) as client:
            await client.bootstrap_session()
            chapters = await client.fetch_chapters_list(book_id)
            scraped  = await client.scrape_all_chapters(book_id, chapters)
    """

    def __init__(
        self,
        origin: str,
        slug: str,
        *,
        user_agent: str = DEFAULT_USER_AGENT,
        storage_state_path: Optional[str] = None,
        timeout_s: float = 300.0,
        extra_headers: Optional[dict[str, str]] = None,
        playwright_cookies: Optional[list[dict]] = None,
    ) -> None:
        self.origin = origin.rstrip("/")
        self.slug = slug
        self.user_agent = user_agent
        self.storage_state_path = storage_state_path
        self.timeout_s = timeout_s
        self._extra_headers = extra_headers or {}
        self._session_headers: dict[str, str] = {}
        self._client: Optional[httpx.AsyncClient] = None
        self._playwright_cookies = playwright_cookies

    async def __aenter__(self) -> "ICCContentApiClient":
        headers = {
            "User-Agent": self.user_agent,
            **self._extra_headers,
        }

        # If we have a Playwright storage-state JSON, extract cookies from it
        cookies = None
        if self.storage_state_path:
            cookies = await self._load_cookies_from_storage_state()

        # Merge Playwright-captured cookies (from book discovery) if available.
        # These contain the JS-set auth tokens that the ICC API requires.
        if self._playwright_cookies:
            pw_cookies = self._convert_playwright_cookies(self._playwright_cookies)
            if cookies:
                # Merge: Playwright cookies take precedence
                for name, value in pw_cookies.items():
                    cookies.set(name, value)
            else:
                cookies = pw_cookies
            logger.info(
                f"[api] Injected {len(self._playwright_cookies)} Playwright cookies"
            )

        self._client = httpx.AsyncClient(
            base_url=self.origin,
            headers=headers,
            cookies=cookies,
            timeout=httpx.Timeout(self.timeout_s),
            follow_redirects=True,
        )
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    # ------------------------------------------------------------------
    # Session bootstrap
    # ------------------------------------------------------------------

    async def bootstrap_session(self, bootstrap_path: Optional[str] = None) -> dict[str, str]:
        """
        GET the content page to acquire cookies and any CSRF tokens.

        Always derives the path from ``self.slug`` unless overridden.

        Returns:
            Extra headers (e.g. CSRF tokens) extracted from the response.
        """
        path = bootstrap_path or f"/content/{self.slug}"
        logger.info(f"[api] Bootstrapping session via GET {path}")

        try:
            resp = await self._client.get(path)
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            logger.warning(f"[api] Bootstrap returned {exc.response.status_code}")
        except Exception as exc:
            logger.warning(f"[api] Bootstrap failed: {exc}")

        # Extract common anti-CSRF headers from cookies
        csrf_candidates = ["csrf-token", "xsrf-token", "_csrf", "x-csrf-token"]
        for cookie_name in self._client.cookies.jar:
            name_lower = cookie_name.name.lower()
            if any(c in name_lower for c in ["csrf", "xsrf"]):
                header_name = "X-CSRF-TOKEN"
                self._session_headers[header_name] = cookie_name.value
                logger.debug(f"[api] Extracted CSRF token from cookie {cookie_name.name}")
                break

        return self._session_headers

    # ------------------------------------------------------------------
    # Chapter list
    # ------------------------------------------------------------------

    async def fetch_chapters_list(self, book_id: int) -> list[ChapterRef]:
        """
        GET ``/api/content/chapters/{book_id}`` → parsed list of chapter refs.

        Handles both array and ``{chapters: [...]}`` response shapes.
        """
        url = f"/api/content/chapters/{book_id}"
        logger.info(f"[api] Fetching chapter list: {url}")

        resp = await self._client.get(
            url,
            headers=self._session_headers,
        )
        resp.raise_for_status()

        raw = resp.json()
        return self._normalize_chapters_payload(raw)

    def _normalize_chapters_payload(self, raw: Any) -> list[ChapterRef]:
        """Convert the ICC chapters JSON to a list of ChapterRef."""
        items: list[dict] = []

        if isinstance(raw, list):
            items = raw
        elif isinstance(raw, dict):
            # Some endpoints wrap in {chapters: [...]} or {data: [...]}
            for key in ("chapters", "data", "items", "results"):
                if key in raw and isinstance(raw[key], list):
                    items = raw[key]
                    break
            if not items:
                # Maybe it's a single-key dict with an array value
                for val in raw.values():
                    if isinstance(val, list):
                        items = val
                        break

        refs: list[ChapterRef] = []
        for item in items:
            if not isinstance(item, dict):
                continue

            chapter_id = (
                item.get("id")
                or item.get("chapterId")
                or item.get("chapter_id")
                or item.get("content_id")
            )
            if chapter_id is None:
                continue

            title = (
                item.get("title")
                or item.get("name")
                or item.get("chapterTitle")
                or f"Chapter {chapter_id}"
            )

            refs.append(ChapterRef(
                chapter_id=int(chapter_id),
                title=str(title).strip(),
                slug=item.get("slug") or item.get("chapterSlug") or item.get("chapter_slug"),
                url=item.get("url") or item.get("chapterUrl"),
                order=item.get("order") or item.get("sortOrder") or item.get("sortorder"),
            ))

        logger.info(f"[api] Parsed {len(refs)} chapter refs")
        return refs

    # ------------------------------------------------------------------
    # Chapter XML fetch
    # ------------------------------------------------------------------

    @retry(
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.ReadTimeout)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        reraise=True,
    )
    async def fetch_chapter_xml(self, book_id: int, chapter_id: int) -> str:
        """
        GET ``/api/content/chapter-xml/{book_id}/{chapter_id}`` → XML string.

        Retries up to 3 times with exponential backoff on HTTP errors or timeouts.
        """
        url = f"/api/content/chapter-xml/{book_id}/{chapter_id}"

        resp = await self._client.get(
            url,
            headers=self._session_headers,
        )
        resp.raise_for_status()
        return resp.text

    # ------------------------------------------------------------------
    # Bulk scraping
    # ------------------------------------------------------------------

    async def scrape_all_chapters(
        self,
        book_id: int,
        chapter_refs: list[ChapterRef],
        *,
        concurrency: int = 6,
        delay_ms: int = 120,
        on_progress: Optional[Callable[[int, int], Any]] = None,
    ) -> list[ScrapedChapter]:
        """
        Fetch all chapter XML with bounded concurrency.

        Args:
            book_id:       ICC book ID.
            chapter_refs:  List of chapter references to fetch.
            concurrency:   Max simultaneous chapter-xml fetches.
            delay_ms:      Delay between sequential fetches (when concurrency=1).
            on_progress:   Optional callback ``(completed, total) -> None``.

        Returns:
            List of ScrapedChapter with content_xml populated.
        """
        sem = asyncio.Semaphore(concurrency)
        completed = 0
        total = len(chapter_refs)
        results: list[ScrapedChapter] = [None] * total  # type: ignore[list-item]

        async def _fetch_one(idx: int, ref: ChapterRef) -> None:
            nonlocal completed

            async with sem:
                # Rate-limit sequential mode
                if concurrency == 1 and delay_ms > 0 and idx > 0:
                    await asyncio.sleep(delay_ms / 1000.0)

                order = idx + 1

                try:
                    xml = await self.fetch_chapter_xml(book_id, ref.chapter_id)
                except Exception as exc:
                    logger.error(
                        f"[api] Failed to fetch chapter {ref.chapter_id}: {exc}"
                    )
                    xml = ""

                # Build canonical page URL (NOT the API endpoint)
                chapter_url = self._build_chapter_url(ref)

                results[idx] = ScrapedChapter(
                    order=order,
                    url=chapter_url,
                    title=ref.title,
                    fetched_at=datetime.utcnow().isoformat(),
                    content_html="",
                    content_xml=xml if xml else None,
                    api_chapter_id=str(ref.chapter_id),
                    page_kind="chapter",
                )

                completed += 1
                if on_progress:
                    try:
                        result = on_progress(completed, total)
                        if asyncio.iscoroutine(result):
                            await result
                    except Exception:
                        pass

        tasks = [_fetch_one(i, ref) for i, ref in enumerate(chapter_refs)]
        await asyncio.gather(*tasks)

        # Filter out any None entries (shouldn't happen, but be safe)
        return [ch for ch in results if ch is not None]

    def _build_chapter_url(self, ref: ChapterRef) -> str:
        """
        Build the canonical page URL for a chapter.

        This fixes the TypeScript bug where ``chapter.url`` was set to the
        API endpoint instead of the user-facing content page URL.
        """
        if ref.url:
            if ref.url.startswith("http"):
                return ref.url
            return f"{self.origin}{ref.url}"

        if ref.slug:
            return f"{self.origin}/content/{self.slug}/{ref.slug}"

        return f"{self.origin}/content/{self.slug}/{ref.chapter_id}"

    # ------------------------------------------------------------------
    # Storage-state cookie extraction
    # ------------------------------------------------------------------

    async def _load_cookies_from_storage_state(self) -> Optional[httpx.Cookies]:
        """
        Load cookies from a Playwright storage-state JSON file.

        The storage state has the shape:
        ``{ "cookies": [{ "name", "value", "domain", "path", ... }, ...] }``
        """
        import json
        from pathlib import Path

        path = Path(self.storage_state_path)
        if not path.exists():
            logger.warning(f"[api] Storage state file not found: {path}")
            return None

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning(f"[api] Failed to parse storage state: {exc}")
            return None

        raw_cookies = data.get("cookies", [])
        if not raw_cookies:
            logger.warning("[api] Storage state has no cookies")
            return None

        cookies = httpx.Cookies()
        for c in raw_cookies:
            name = c.get("name", "")
            value = c.get("value", "")
            domain = c.get("domain", "")
            if name and value:
                cookies.set(name, value, domain=domain)

        logger.info(f"[api] Loaded {len(raw_cookies)} cookies from storage state")
        return cookies

    @staticmethod
    def _convert_playwright_cookies(pw_cookies: list[dict]) -> httpx.Cookies:
        """
        Convert Playwright ``context.cookies()`` output to ``httpx.Cookies``.

        Playwright cookies are dicts with keys: name, value, domain, path,
        expires, httpOnly, secure, sameSite.
        """
        cookies = httpx.Cookies()
        for c in pw_cookies:
            name = c.get("name", "")
            value = c.get("value", "")
            domain = c.get("domain", "")
            if name and value:
                cookies.set(name, value, domain=domain)
        return cookies
