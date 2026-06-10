"""
EPUB image + context extractor.

Given an extracted EPUB directory (assets_dir), this module:
  1. Locates all XHTML/HTML spine documents.
  2. Walks each document to find <img> and SVG <image> elements.
  3. For every image that lacks a meaningful alt text, it collects
     ~300 characters of surrounding text as context.
  4. Resolves the absolute path to each image file on disk.
"""
import os
import re
import zipfile
from pathlib import Path
from typing import Dict, List, Optional

from bs4 import BeautifulSoup, NavigableString


# ---------------------------------------------------------------------------
# EPUB extraction helpers
# ---------------------------------------------------------------------------

def extract_epub(epub_path: Path, dest_dir: Path) -> Path:
    """Unzip an EPUB into dest_dir and return the root directory."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(epub_path, "r") as zf:
        zf.extractall(dest_dir)
    return dest_dir


def find_opf_path(assets_dir: Path) -> Optional[Path]:
    """Find the OPF package document inside an extracted EPUB."""
    # Try container.xml first (standard)
    container = assets_dir / "META-INF" / "container.xml"
    if container.exists():
        try:
            soup = BeautifulSoup(container.read_text(encoding="utf-8"), "lxml-xml")
            rootfile = soup.find("rootfile")
            if rootfile and rootfile.get("full-path"):
                return assets_dir / rootfile["full-path"]
        except Exception:
            pass

    # Fallback: glob
    for opf in assets_dir.rglob("*.opf"):
        return opf
    return None


def get_epub_title(assets_dir: Path) -> str:
    """Extract dc:title from the OPF file, or return empty string."""
    opf = find_opf_path(assets_dir)
    if not opf or not opf.exists():
        return ""
    try:
        soup = BeautifulSoup(opf.read_text(encoding="utf-8"), "lxml-xml")
        tag = soup.find("dc:title") or soup.find("title")
        if tag and tag.string:
            return tag.string.strip()
    except Exception:
        pass
    return ""


def detect_epub_language(assets_dir: Path) -> str:
    """
    Return the base language code (e.g. 'it', 'en', 'fr') from OPF metadata.
    Falls back to a short content sample (for LLM-based detection) or 'en'.
    """
    opf = find_opf_path(assets_dir)
    if opf and opf.exists():
        try:
            soup = BeautifulSoup(opf.read_text(encoding="utf-8"), "lxml-xml")
            lang_tag = soup.find("dc:language") or soup.find("language")
            if lang_tag and lang_tag.string:
                return lang_tag.string.strip().lower().split("-")[0]
        except Exception:
            pass

    # Fallback: sample first XHTML
    for xhtml in find_xhtml_files(assets_dir):
        try:
            soup = BeautifulSoup(Path(xhtml).read_text(encoding="utf-8"), "lxml-xml")
            body = soup.find("body")
            if body:
                sample = body.get_text(strip=True)[:500]
                if sample:
                    return sample  # caller passes to LLM for detection
        except Exception:
            break

    return "en"


def find_xhtml_files(assets_dir: Path) -> List[str]:
    """
    Return sorted list of absolute paths to XHTML/HTML spine files.
    Priority is given to standard EPUB directory names.
    """
    assets_dir = Path(assets_dir)
    preferred_roots = {
        "oebps/xhtml", "oebps/html", "oebps",
        "ops/xhtml", "ops/html", "ops",
        "OEBPS/xhtml", "OEBPS/html", "OEBPS",
        "OPS/xhtml", "OPS/html", "OPS",
    }
    results = []
    for root, _dirs, files in os.walk(assets_dir):
        for fname in files:
            if fname.endswith((".xhtml", ".html")):
                full = os.path.join(root, fname)
                rel = os.path.relpath(full, assets_dir).replace("\\", "/")
                if any(rel.lower().startswith(p.lower()) for p in preferred_roots):
                    results.append(full)
    return sorted(results)


# ---------------------------------------------------------------------------
# Heuristic: does an image need a new alt text?
# ---------------------------------------------------------------------------

def needs_alt_text(alt_text: str, book_title: str = "") -> bool:
    """Return True when the existing alt attribute is missing or non-descriptive."""
    if not alt_text or not alt_text.strip():
        return True

    alt_text = alt_text.strip()
    cleaned_alt = re.sub(r"[^a-z0-9]", "", alt_text.lower())

    # Matches book title
    if book_title:
        cleaned_title = re.sub(r"[^a-z0-9]", "", book_title.lower())
        if cleaned_alt == cleaned_title or cleaned_title in cleaned_alt or cleaned_alt in cleaned_title:
            return True

    # Publisher/logo placeholders
    publisher_placeholders = [
        "mondadori", "lemonnier", "saggioltre", "universita",
        "publisher", "logo", "editore",
    ]
    for pub in publisher_placeholders:
        if pub in cleaned_alt and len(alt_text.split()) < 8:
            return True

    # Caption patterns (figure numbers, table labels)
    caption_patterns = [
        r"^(fig|figura|figure|tab|tabella|table|tavola|grafico|graph|chart|diagram|diagramma)\b",
        r"^\d+\s*[-–.]",
    ]
    for pat in caption_patterns:
        if re.search(pat, alt_text.lower()):
            return True

    # Too short
    if len(alt_text.split()) < 15:
        return True

    # Looks like a filename
    if re.search(r"\.(jpg|jpeg|png|gif|svg|bmp|webp)$", alt_text.lower()):
        return True
    if re.search(r"^[a-z0-9_\-]+\d+[a-z]?$", alt_text.lower()):
        return True
    if sum(c.isdigit() for c in alt_text) / max(len(alt_text), 1) > 0.4:
        return True

    # High ratio of technical characters
    tech_chars = len(re.findall(r"[_\-\d]", alt_text))
    if len(alt_text) > 0 and (tech_chars / len(alt_text)) > 0.25:
        return True

    return False


# ---------------------------------------------------------------------------
# Core: extract images + context from a single XHTML file
# ---------------------------------------------------------------------------

def _collect_surrounding_text(element, direction: str, char_limit: int = 300) -> str:
    """Walk the parse tree forward/backward collecting NavigableString text."""
    collected: List[str] = []
    char_count = 0
    skip_tags = {"script", "style", "title", "head", "meta", "link"}

    iterator = element.previous_elements if direction == "before" else element.next_elements
    for node in iterator:
        if not isinstance(node, NavigableString):
            continue
        text = node.strip()
        if not text:
            continue
        parent = node.parent
        if parent and parent.name and parent.name.lower() in skip_tags:
            continue
        collected.append(text)
        char_count += len(text)
        if char_count >= char_limit:
            break

    if direction == "before":
        collected.reverse()
    return " ".join(collected)


def extract_images_with_context(html_path: str, book_title: str = "") -> List[Dict]:
    """
    Parse *html_path* and return a list of dicts for images that need alt text.
    Each dict has: img_src, context, current_alt, current_word_count.
    """
    path = Path(html_path)
    soup = BeautifulSoup(path.read_text(encoding="utf-8"), "lxml-xml")

    all_imgs = []
    for elem in soup.find_all("img"):
        if elem.get("src"):
            all_imgs.append((elem, elem["src"]))

    for elem in soup.find_all("image"):
        href = elem.get("href") or elem.get("xlink:href")
        if href:
            all_imgs.append((elem, href))

    results = []
    for elem, src in all_imgs:
        alt = elem.get("alt", "").strip()
        if not alt and elem.name == "image":
            child = elem.find("title") or elem.find("desc")
            if child:
                alt = child.get_text().strip()

        if not needs_alt_text(alt, book_title):
            continue

        before = _collect_surrounding_text(elem, "before")
        after = _collect_surrounding_text(elem, "after")
        context = f"{before} {after}".strip()

        word_count = len(alt.split()) if alt else 0
        results.append({
            "img_src": src,
            "context": context,
            "current_alt": alt,
            "current_word_count": word_count,
        })

    return results


# ---------------------------------------------------------------------------
# Aggregate: find all images across the whole EPUB
# ---------------------------------------------------------------------------

def find_images_needing_alt(assets_dir: Path) -> List[Dict]:
    """
    Walk the entire extracted EPUB and return all images that need alt text.

    Each returned dict has:
        xhtml_path, img_src, abs_image_path, context,
        chapter_name, current_alt, current_word_count
    """
    assets_dir = Path(assets_dir)
    book_title = get_epub_title(assets_dir)
    xhtml_files = find_xhtml_files(assets_dir)

    results: List[Dict] = []
    for xhtml_path in xhtml_files:
        chapter_name = Path(xhtml_path).stem
        chapter_dir = Path(xhtml_path).parent

        for img_data in extract_images_with_context(xhtml_path, book_title):
            src = img_data["img_src"]

            # Resolve absolute image path (handle relative references)
            if src.startswith("http://") or src.startswith("https://") or src.startswith("data:"):
                abs_image_path = None  # remote / inline – skip
            else:
                # Strip query / fragment
                src_clean = src.split("?")[0].split("#")[0]
                candidate = (chapter_dir / src_clean).resolve()
                abs_image_path = str(candidate) if candidate.exists() else None

            results.append({
                "xhtml_path": xhtml_path,
                "img_src": src,
                "abs_image_path": abs_image_path,
                "context": img_data["context"],
                "chapter_name": chapter_name,
                "current_alt": img_data["current_alt"],
                "current_word_count": img_data["current_word_count"],
            })

    return results
