"""
Shared helpers for locating DocLayout-YOLO weights.
"""

import os
from typing import Optional


DEFAULT_DOCLAYOUT_YOLO_REPO = "juliozhao/DocLayout-YOLO-DocStructBench"
DEFAULT_DOCLAYOUT_YOLO_DIRNAME = "DocLayout-YOLO-DocStructBench"
DEFAULT_DOCLAYOUT_YOLO_WEIGHT = "doclayout_yolo_docstructbench_imgsz1024.pt"
MIN_VALID_WEIGHT_SIZE_BYTES = 1_000_000
BUILT_IN_DOCLAYOUT_YOLO_PATH_ENV = "DOCLAYOUT_YOLO_BUNDLED_PATH"


def project_root() -> str:
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def _is_valid_weight_file(path: str) -> bool:
    return os.path.isfile(path) and os.path.getsize(path) > MIN_VALID_WEIGHT_SIZE_BYTES


def describe_doclayout_yolo_candidates(explicit_path: Optional[str] = None) -> str:
    """
    Return a compact diagnostic summary of the candidate paths we checked.
    """
    candidates = [
        ("explicit_path", explicit_path),
        ("YOLO_MODEL_PATH", os.getenv("YOLO_MODEL_PATH")),
        ("DOCLAYOUT_YOLO_MODEL_PATH", os.getenv("DOCLAYOUT_YOLO_MODEL_PATH")),
        (BUILT_IN_DOCLAYOUT_YOLO_PATH_ENV, os.getenv(BUILT_IN_DOCLAYOUT_YOLO_PATH_ENV)),
    ]

    default_dir = os.path.join(project_root(), "models", DEFAULT_DOCLAYOUT_YOLO_DIRNAME)
    candidates.append(("default_weight", os.path.join(default_dir, DEFAULT_DOCLAYOUT_YOLO_WEIGHT)))

    if os.path.isdir(default_dir):
        for filename in os.listdir(default_dir):
            if filename.lower().endswith(".pt"):
                candidates.append(("dir_scan", os.path.join(default_dir, filename)))

    parts = []
    seen = set()
    for label, candidate in candidates:
        if not candidate:
            continue

        resolved = os.path.abspath(candidate)
        if resolved in seen:
            continue
        seen.add(resolved)

        exists = os.path.exists(resolved)
        size = os.path.getsize(resolved) if exists and os.path.isfile(resolved) else None
        parts.append(f"{label}={resolved} exists={exists} size={size}")

    if not parts:
        return "no candidates"
    return "; ".join(parts)


def resolve_doclayout_yolo_weight_path(explicit_path: Optional[str] = None) -> Optional[str]:
    """
    Find a usable local DocLayout-YOLO weight file.

    Resolution order:
    1. Explicit path passed by the caller.
    2. `YOLO_MODEL_PATH` / `DOCLAYOUT_YOLO_MODEL_PATH` environment variables.
    3. The checked-in default weight file in `models/DocLayout-YOLO-DocStructBench/`.
    4. Any other `.pt` file in that directory that looks like a real weight file.
    """
    candidates = [
        explicit_path,
        os.getenv("YOLO_MODEL_PATH"),
        os.getenv("DOCLAYOUT_YOLO_MODEL_PATH"),
        os.getenv(BUILT_IN_DOCLAYOUT_YOLO_PATH_ENV),
    ]

    default_dir = os.path.join(project_root(), "models", DEFAULT_DOCLAYOUT_YOLO_DIRNAME)
    candidates.append(os.path.join(default_dir, DEFAULT_DOCLAYOUT_YOLO_WEIGHT))

    if os.path.isdir(default_dir):
        for filename in os.listdir(default_dir):
            if filename.lower().endswith(".pt"):
                candidates.append(os.path.join(default_dir, filename))

    seen = set()
    for candidate in candidates:
        if not candidate:
            continue

        resolved = os.path.abspath(candidate)
        if resolved in seen:
            continue
        seen.add(resolved)

        if _is_valid_weight_file(resolved):
            return resolved

    return None
