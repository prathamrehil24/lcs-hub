"""
URL parsing utilities for ICC content pages.

Port of ``parseContentUrl``, ``guessPublicationAbbrev``, and ``guessYear``
from ``neww/batch-pipeline.ts``.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse, urlunparse

from app.core.logging import get_logger
from .models import ContentUrlInfo

logger = get_logger(__name__)

# Pre-compiled patterns
_CONTENT_PATH_RE = re.compile(r"^/content/([^/]+)$")
_ABBREV_RE = re.compile(r"^([A-Za-z]+)")
_YEAR_RE = re.compile(r"(\d{4})")


def parse_content_url(raw: str) -> ContentUrlInfo:
    """
    Parse an ICC content page URL into its components.

    Expects a URL of the form ``https://<host>/content/<bookSlug>``.

    Args:
        raw: The raw URL string.

    Returns:
        ContentUrlInfo with origin, slug, bootstrap_path, start_url.

    Raises:
        ValueError: If the URL is invalid or doesn't match the expected pattern.
    """
    raw = raw.strip()
    if not raw:
        raise ValueError("URL cannot be empty")

    try:
        parsed = urlparse(raw)
    except Exception as exc:
        raise ValueError(f"Invalid URL: {raw}") from exc

    if not parsed.scheme or not parsed.netloc:
        raise ValueError(
            f"Invalid URL (missing scheme or host): {raw}"
        )

    # Normalise path — strip trailing slash
    path = parsed.path.rstrip("/")

    match = _CONTENT_PATH_RE.match(path)
    if not match:
        raise ValueError(
            f"Expected path /content/{{bookSlug}}, got {parsed.path} (URL {raw})"
        )

    slug = match.group(1)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    bootstrap_path = f"/content/{slug}"

    # Rebuild without fragment
    start_url = urlunparse((
        parsed.scheme,
        parsed.netloc,
        parsed.path,
        parsed.params,
        parsed.query,
        "",  # drop fragment
    ))

    logger.debug(f"Parsed content URL: slug={slug}, origin={origin}")

    return ContentUrlInfo(
        origin=origin,
        slug=slug,
        bootstrap_path=bootstrap_path,
        start_url=start_url,
    )


def guess_publication_abbrev(slug: str) -> str | None:
    """
    Extract a publication abbreviation from the book slug.

    E.g. ``IBCComm2024P1`` → ``IBCComm``, ``IBC2024`` → ``IBC``.
    Returns None if no reasonable abbreviation can be guessed.
    """
    match = _ABBREV_RE.match(slug)
    if not match:
        return None
    abbrev = match.group(1)
    return abbrev if 2 <= len(abbrev) <= 12 else None


def guess_year(slug: str) -> str | None:
    """
    Extract the first 4-digit year from the book slug.

    E.g. ``IBCComm2024P1`` → ``2024``.
    """
    match = _YEAR_RE.search(slug)
    return match.group(1) if match else None
