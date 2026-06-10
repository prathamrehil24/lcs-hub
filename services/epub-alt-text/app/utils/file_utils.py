"""Utilities for file handling."""
import os
import time
import random
import string
import zipfile
from pathlib import Path
from typing import List


def generate_job_id() -> str:
    chars = string.ascii_lowercase + string.digits
    return f"job-{int(time.time() * 1000)}-{''.join(random.choices(chars, k=8))}"


def is_epub(path: Path) -> bool:
    return path.suffix.lower() == ".epub"


def is_zip(path: Path) -> bool:
    return path.suffix.lower() == ".zip"


def extract_epubs_from_zip(zip_path: Path, dest_dir: Path) -> List[Path]:
    """Extract all .epub files from a zip archive into dest_dir."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    epubs: List[Path] = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.namelist():
            if member.lower().endswith(".epub") and not member.startswith("__MACOSX"):
                # Flatten: only keep basename to avoid nested paths
                basename = Path(member).name
                target = dest_dir / basename
                target.write_bytes(zf.read(member))
                epubs.append(target)
    return epubs


def safe_filename(name: str) -> str:
    """Replace characters unsafe for filenames."""
    return "".join(c if c.isalnum() or c in "._- " else "_" for c in name).strip()
