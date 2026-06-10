"""
Alt text generation service — wraps the parent project's pipeline
and applies the current API configuration.
"""
import sys
import os
import shutil
import tempfile
import logging
import zipfile
from pathlib import Path
from typing import List, Optional

# Allow importing from parent project directory
_PARENT = str(Path(__file__).resolve().parents[2])
if _PARENT not in sys.path:
    sys.path.insert(0, _PARENT)

from services.config_store import get_config, resolve_prompts
from services.job_store import update_job, append_log
from models.job import JobStatus

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────────────────────────────
# PDF / ZIP utilities
# ──────────────────────────────────────────────────────────────────────────────

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".webp"}


def extract_images_from_pdf(pdf_path: str, output_folder: str) -> List[str]:
    """
    Extract every embedded image from a PDF using PyMuPDF.
    Skips duplicate xrefs (same image referenced from multiple pages).
    Returns sorted list of saved image file paths.
    """
    import fitz  # PyMuPDF

    os.makedirs(output_folder, exist_ok=True)
    doc = fitz.open(pdf_path)
    image_paths: List[str] = []
    seen_xrefs: set = set()

    for page_num in range(len(doc)):
        page = doc[page_num]
        for img_idx, img_info in enumerate(page.get_images(full=True)):
            xref = img_info[0]
            if xref in seen_xrefs:
                continue
            seen_xrefs.add(xref)
            try:
                base_image = doc.extract_image(xref)
                image_bytes = base_image["image"]
                ext = base_image.get("ext", "png")
                if ext not in ("png", "jpeg", "jpg", "tiff", "bmp", "webp"):
                    ext = "png"
                img_filename = f"page{page_num + 1:04d}_img{img_idx + 1:03d}.{ext}"
                img_path = os.path.join(output_folder, img_filename)
                with open(img_path, "wb") as f:
                    f.write(image_bytes)
                image_paths.append(img_path)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Could not extract image xref=%s from %s: %s", xref, pdf_path, exc)

    doc.close()
    return sorted(image_paths)


def extract_pdfs_from_zip(zip_path: str, output_folder: str) -> List[str]:
    """
    Extract all PDF files from a ZIP archive.
    Skips macOS metadata entries (__MACOSX / .DS_Store).
    Returns list of extracted PDF paths.
    """
    os.makedirs(output_folder, exist_ok=True)
    pdf_paths: List[str] = []

    with zipfile.ZipFile(zip_path, "r") as z:
        for name in z.namelist():
            # Skip macOS metadata and hidden files
            if name.startswith("__MACOSX") or os.path.basename(name).startswith("."):
                continue
            if not name.lower().endswith(".pdf"):
                continue
            safe_name = os.path.basename(name)
            if not safe_name:
                continue
            out_path = os.path.join(output_folder, safe_name)
            with z.open(name) as src, open(out_path, "wb") as dst:
                dst.write(src.read())
            pdf_paths.append(out_path)

    return sorted(pdf_paths)


def upload_images_to_s3(
    image_paths: List[str],
    bucket: str,
    prefix: str,
    region: str,
) -> List[str]:
    """
    Upload images to S3.  Returns list of uploaded S3 keys.
    Never raises — S3 upload is an optional step; failures are logged only.
    """
    if not bucket or not image_paths:
        return []
    try:
        import boto3  # type: ignore
        s3 = boto3.client("s3", region_name=region)
        s3_keys: List[str] = []
        for img_path in image_paths:
            key = f"{prefix}/{os.path.basename(img_path)}"
            s3.upload_file(img_path, bucket, key)
            s3_keys.append(key)
        return s3_keys
    except Exception as exc:  # noqa: BLE001
        logger.warning("S3 upload failed (non-fatal): %s", exc)
        return []



    """Patch module-level globals with current API config values."""
    model_cfg = cfg.model
    length_cfg = cfg.length
    proc_cfg = cfg.processing

    if hasattr(module, "MODEL_NAME"):
        module.MODEL_NAME = model_cfg.generation_model
    if hasattr(module, "REVIEW_MODEL_NAME"):
        module.REVIEW_MODEL_NAME = model_cfg.review_model
    if hasattr(module, "TRANSLATION_MODEL_NAME"):
        module.TRANSLATION_MODEL_NAME = model_cfg.translation_model
    if hasattr(module, "MAX_RETRIES"):
        module.MAX_RETRIES = model_cfg.max_retries
    if hasattr(module, "INITIAL_BACKOFF"):
        module.INITIAL_BACKOFF = model_cfg.initial_backoff
    if hasattr(module, "SHORT_MIN"):
        module.SHORT_MIN = length_cfg.short_min_words
    if hasattr(module, "SHORT_MAX"):
        module.SHORT_MAX = length_cfg.short_max_words
    if hasattr(module, "SHORT_MIN_CHARS"):
        module.SHORT_MIN_CHARS = length_cfg.short_min_chars
    if hasattr(module, "SHORT_MAX_CHARS"):
        module.SHORT_MAX_CHARS = length_cfg.short_max_chars
    if hasattr(module, "OUTPUT_LANGUAGE"):
        module.OUTPUT_LANGUAGE = proc_cfg.output_language.value
    if hasattr(module, "DEFAULT_THUMBNAIL_SIZE"):
        module.DEFAULT_THUMBNAIL_SIZE = tuple(proc_cfg.thumbnail_size)

    # Apply prompt overrides
    effective_prompts = resolve_prompts()
    import prompts as base_prompts
    base_prompts.CORE_GUIDELINES = effective_prompts["core_guidelines"]
    base_prompts.SYMBOL_RULES = effective_prompts["symbol_rules"]
    base_prompts.WORD_SUBSTITUTION_RULES = effective_prompts["word_substitution_rules"]
    base_prompts.FORMATTING_RULES = effective_prompts["formatting_rules"]


def run_standard_pipeline(
    job_id: str,
    pdf_path: str,
    images_folder: str,
    chapter_name: str,
    output_dir: str,
) -> dict:
    """
    Run the standard (English-only) alt text pipeline.
    Returns a dict with paths to generated Excel and JSON files.
    """
    import pdf_altify as altify

    cfg = get_config()
    _apply_config_to_module(altify, cfg)

    context_json = os.path.join(output_dir, f"{chapter_name}_context.json")
    alt_json = os.path.join(output_dir, f"{chapter_name}_alt_texts.json")
    excel_path = os.path.join(output_dir, f"{chapter_name}_alt_text_report.xlsx")

    image_paths = sorted(
        str(p) for p in Path(images_folder).iterdir()
        if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".tiff", ".bmp", ".webp"}
    )

    if not image_paths:
        raise ValueError(f"No images found in folder: {images_folder}")

    update_job(job_id, status=JobStatus.running, images_count=len(image_paths))
    append_log(job_id, f"Found {len(image_paths)} images")

    # Step 1: Extract context
    append_log(job_id, "Extracting context from PDF…")
    context_data = altify.extract_context_from_pdf(pdf_path, image_paths, context_json)

    # Step 2: Generate alt texts
    append_log(job_id, "Generating alt texts…")
    alt_text_data = altify.generate_all_alt_texts(
        context_data,
        images_folder,
        chapter_name,
        alt_json,
        max_workers=cfg.processing.alt_workers,
    )

    # Step 3: Create Excel report
    append_log(job_id, "Creating Excel report…")
    altify.create_excel_report(alt_text_data, images_folder, excel_path)

    append_log(job_id, "Pipeline complete")
    return {
        "excel_path": excel_path,
        "json_path": alt_json,
        "images_processed": len(alt_text_data),
        "alt_texts": alt_text_data,
    }


def run_bilingual_pipeline(
    job_id: str,
    images_folder: str,
    chapter_name: str,
    output_dir: str,
    pdf_path: Optional[str] = None,
) -> dict:
    """
    Run the bilingual (Italian + English) alt text pipeline.
    Returns a dict with paths to generated Excel and JSON files.
    """
    import bilingual_altify as bi

    cfg = get_config()
    _apply_config_to_module(bi, cfg)

    context_json = os.path.join(output_dir, f"{chapter_name}_context.json")
    translated_json = os.path.join(output_dir, f"{chapter_name}_context_en.json")
    alt_json = os.path.join(output_dir, f"{chapter_name}_bilingual_alt_texts.json")
    excel_path = os.path.join(output_dir, f"{chapter_name}_bilingual_alt_text_report.xlsx")

    image_paths = sorted(
        str(p) for p in Path(images_folder).iterdir()
        if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".tiff", ".bmp", ".webp"}
    )

    if not image_paths:
        raise ValueError(f"No images found in folder: {images_folder}")

    update_job(job_id, status=JobStatus.running, images_count=len(image_paths))
    append_log(job_id, f"Found {len(image_paths)} images (bilingual mode)")

    # Step 1: Extract context (optional)
    if pdf_path:
        append_log(job_id, "Extracting context from PDF…")
        context_data = bi.extract_context_from_pdf(pdf_path, image_paths, context_json)
        append_log(job_id, "Translating context to English…")
        context_data = bi.translate_context_to_english(
            context_data, translated_json, max_workers=cfg.processing.alt_workers
        )
    else:
        context_data = {os.path.basename(p): {"combined": ""} for p in image_paths}
        append_log(job_id, "No PDF provided — proceeding without context")

    # Step 2: Generate bilingual alt texts
    append_log(job_id, "Generating bilingual alt texts…")
    alt_text_data = bi.generate_all_alt_texts(
        context_data,
        images_folder,
        chapter_name,
        alt_json,
        max_workers=cfg.processing.alt_workers,
    )

    # Step 3: Create Excel report
    append_log(job_id, "Creating bilingual Excel report…")
    bi.create_excel_report(alt_text_data, images_folder, excel_path)

    append_log(job_id, "Bilingual pipeline complete")
    return {
        "excel_path": excel_path,
        "json_path": alt_json,
        "images_processed": len(alt_text_data),
        "alt_texts": alt_text_data,
    }
