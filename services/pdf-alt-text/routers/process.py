"""
Processing router — endpoints to submit alt text generation jobs.
"""
import os
import shutil
import zipfile
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, UploadFile, File, Form, BackgroundTasks, HTTPException
from fastapi.responses import FileResponse

from models.job import JobType, JobStatus, JobDetail
from services.job_store import create_job, update_job, append_log
from services.alt_text_service import (
    run_standard_pipeline,
    run_bilingual_pipeline,
    extract_images_from_pdf,
    extract_pdfs_from_zip,
    upload_images_to_s3,
)

router = APIRouter(prefix="/process", tags=["Processing"])

# Workspace where job outputs are stored
OUTPUT_BASE = Path(tempfile.gettempdir()) / "pdf_alt_text_api_outputs"
OUTPUT_BASE.mkdir(parents=True, exist_ok=True)


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────

def _save_upload(upload: UploadFile, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "wb") as f:
        shutil.copyfileobj(upload.file, f)
    return dest


def _save_images(images: list[UploadFile], folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for img in images:
        dest = folder / img.filename
        with open(dest, "wb") as f:
            shutil.copyfileobj(img.file, f)
        paths.append(dest)
    return paths


def _run_standard_bg(job_id: str, pdf_path: str, images_folder: str, chapter_name: str, output_dir: str):
    try:
        result = run_standard_pipeline(job_id, pdf_path, images_folder, chapter_name, output_dir)
        update_job(
            job_id,
            status=JobStatus.completed,
            excel_filename=Path(result["excel_path"]).name,
            json_filename=Path(result["json_path"]).name,
            images_count=result["images_processed"],
            result={"alt_texts": result["alt_texts"]},
        )
    except Exception as exc:
        update_job(job_id, status=JobStatus.failed, error=str(exc))
        append_log(job_id, f"ERROR: {exc}")


def _run_bilingual_bg(
    job_id: str,
    images_folder: str,
    chapter_name: str,
    output_dir: str,
    pdf_path: Optional[str],
):
    try:
        result = run_bilingual_pipeline(job_id, images_folder, chapter_name, output_dir, pdf_path)
        update_job(
            job_id,
            status=JobStatus.completed,
            excel_filename=Path(result["excel_path"]).name,
            json_filename=Path(result["json_path"]).name,
            images_count=result["images_processed"],
            result={"alt_texts": result["alt_texts"]},
        )
    except Exception as exc:
        update_job(job_id, status=JobStatus.failed, error=str(exc))
        append_log(job_id, f"ERROR: {exc}")


# ──────────────────────────────────────────────────────────────────────────────
# Endpoints
# ──────────────────────────────────────────────────────────────────────────────

@router.post(
    "/standard",
    summary="Run standard (English) alt text pipeline",
    status_code=202,
    response_model=JobDetail,
)
async def process_standard(
    background_tasks: BackgroundTasks,
    pdf: UploadFile = File(..., description="The source PDF file"),
    images: list[UploadFile] = File(..., description="Pre-extracted image files"),
    chapter_name: str = Form(..., description="Chapter name used in the Excel report and context"),
):
    """
    Upload a PDF and its pre-extracted images to generate short + long alt text.

    The job runs asynchronously. Poll `/jobs/{job_id}` for status and
    use `/jobs/{job_id}/download/excel` or `/jobs/{job_id}/download/json`
    to retrieve the results.
    """
    job = create_job(JobType.standard, chapter_name=chapter_name)
    job_dir = OUTPUT_BASE / job.job_id
    job_dir.mkdir(parents=True)

    pdf_path = _save_upload(pdf, job_dir / pdf.filename)
    images_folder = job_dir / "images"
    _save_images(images, images_folder)

    background_tasks.add_task(
        _run_standard_bg,
        job.job_id,
        str(pdf_path),
        str(images_folder),
        chapter_name,
        str(job_dir),
    )

    return update_job(job.job_id, status=JobStatus.pending)


@router.post(
    "/bilingual",
    summary="Run bilingual (Italian + English) alt text pipeline",
    status_code=202,
    response_model=JobDetail,
)
async def process_bilingual(
    background_tasks: BackgroundTasks,
    images: list[UploadFile] = File(..., description="Pre-extracted image files"),
    chapter_name: str = Form(..., description="Chapter name"),
    pdf: Optional[UploadFile] = File(default=None, description="Optional PDF for context extraction"),
):
    """
    Generate alt text in both **Italian** and **English** (short + long for each).

    A PDF is optional — if omitted the pipeline runs without page context.
    """
    job = create_job(JobType.bilingual, chapter_name=chapter_name)
    job_dir = OUTPUT_BASE / job.job_id
    job_dir.mkdir(parents=True)

    pdf_path = None
    if pdf:
        pdf_path = str(_save_upload(pdf, job_dir / pdf.filename))

    images_folder = job_dir / "images"
    _save_images(images, images_folder)

    background_tasks.add_task(
        _run_bilingual_bg,
        job.job_id,
        str(images_folder),
        chapter_name,
        str(job_dir),
        pdf_path,
    )

    return update_job(job.job_id, status=JobStatus.pending)


@router.post(
    "/s3-batch",
    summary="Trigger S3 batch processing job",
    status_code=202,
    response_model=JobDetail,
)
async def process_s3_batch(
    background_tasks: BackgroundTasks,
    mode: str = Form(
        default="batch",
        description="Processing mode: `batch` (all books), `book` (single book), or `single` (one chapter)",
    ),
    book_name: Optional[str] = Form(default=None, description="Book name (required for `book` and `single` modes)"),
    chapter_name: Optional[str] = Form(default=None, description="Chapter name (required for `single` mode)"),
):
    """
    Trigger a batch job that pulls pre-extracted images from S3 and generates
    alt text reports using the current configuration.

    Uses credentials from environment variables (`AWS_ACCESS_KEY_ID`,
    `AWS_SECRET_ACCESS_KEY`) or an IAM role attached to the instance.
    """
    if mode == "single" and (not book_name or not chapter_name):
        raise HTTPException(status_code=422, detail="`book_name` and `chapter_name` are required for `single` mode.")
    if mode == "book" and not book_name:
        raise HTTPException(status_code=422, detail="`book_name` is required for `book` mode.")

    job = create_job(JobType.s3_batch, chapter_name=chapter_name or book_name or "batch")

    def _run_s3_bg():
        try:
            import sys
            from pathlib import Path as _Path
            _parent = str(_Path(__file__).resolve().parents[2])
            if _parent not in sys.path:
                sys.path.insert(0, _parent)

            from s3_batch_processor import S3BatchProcessor
            from services.config_store import get_config

            cfg = get_config()
            processor = S3BatchProcessor(
                bucket_name=cfg.s3.bucket_name,
                aws_region=cfg.s3.aws_region,
            )
            update_job(job.job_id, status=JobStatus.running)

            if mode == "single":
                results = [processor.process_single(book_name, chapter_name)]
            elif mode == "book":
                results = processor.process_book(book_name, max_workers=cfg.s3.s3_workers)
            else:
                results = processor.process_all(max_workers=cfg.s3.s3_workers)

            successes = sum(1 for r in results if r.success)
            update_job(
                job.job_id,
                status=JobStatus.completed,
                images_count=successes,
                result={"total": len(results), "succeeded": successes},
            )
        except Exception as exc:
            update_job(job.job_id, status=JobStatus.failed, error=str(exc))
            append_log(job.job_id, f"ERROR: {exc}")

    background_tasks.add_task(_run_s3_bg)
    return update_job(job.job_id, status=JobStatus.pending)


# ──────────────────────────────────────────────────────────────────────────────
# Upload endpoint — PDF or ZIP → extract images → (S3) → alt text → Excel
# ──────────────────────────────────────────────────────────────────────────────

def _run_upload_bg(
    job_id: str,
    file_path: str,
    chapter_name: str,
    mode: str,
    output_dir: str,
):
    """
    Background task for /process/upload.

    Flow per PDF:
      1. Extract embedded images via PyMuPDF
      2. Upload images to S3 (if bucket configured)
      3. Run standard or bilingual alt text pipeline
      4. Create Excel report

    For a single PDF  → excel_filename is set on the job.
    For a ZIP with N PDFs → each PDF produces its own Excel;
                            all Excels are bundled into one zip_filename.
    """
    from services.config_store import get_config

    try:
        is_zip = file_path.lower().endswith(".zip")

        if is_zip:
            pdfs_dir = os.path.join(output_dir, "pdfs")
            pdf_entries = extract_pdfs_from_zip(file_path, pdfs_dir)
        else:
            pdf_entries = [file_path]

        if not pdf_entries:
            raise ValueError("No PDF files found in the uploaded archive.")

        update_job(job_id, status=JobStatus.running, total_pdfs=len(pdf_entries))
        append_log(job_id, f"Processing {len(pdf_entries)} PDF(s)")

        cfg = get_config()
        all_excel_paths: list[str] = []
        total_images = 0

        for pdf_path in pdf_entries:
            pdf_stem = Path(pdf_path).stem
            chap = chapter_name if len(pdf_entries) == 1 else pdf_stem

            # ── Step 1: Extract images ────────────────────────────────────────
            images_folder = os.path.join(output_dir, "images", pdf_stem)
            append_log(job_id, f"[{pdf_stem}] Extracting images from PDF…")
            image_paths = extract_images_from_pdf(pdf_path, images_folder)

            if not image_paths:
                append_log(job_id, f"[{pdf_stem}] No images found — skipping")
                continue

            append_log(job_id, f"[{pdf_stem}] Extracted {len(image_paths)} image(s)")
            total_images += len(image_paths)

            # ── Step 2: Upload to S3 (optional) ───────────────────────────────
            if cfg.s3.bucket_name:
                append_log(job_id, f"[{pdf_stem}] Uploading images to S3…")
                s3_keys = upload_images_to_s3(
                    image_paths,
                    cfg.s3.bucket_name,
                    f"{job_id}/{pdf_stem}",
                    cfg.s3.aws_region,
                )
                if s3_keys:
                    append_log(job_id, f"[{pdf_stem}] Uploaded {len(s3_keys)} image(s) to S3")
                else:
                    append_log(job_id, f"[{pdf_stem}] S3 upload skipped (check credentials/bucket)")

            # ── Step 3: Run alt text pipeline ─────────────────────────────────
            chap_output_dir = os.path.join(output_dir, pdf_stem)
            os.makedirs(chap_output_dir, exist_ok=True)

            if mode == "bilingual":
                result = run_bilingual_pipeline(
                    job_id, images_folder, chap, chap_output_dir, pdf_path
                )
            else:
                result = run_standard_pipeline(
                    job_id, pdf_path, images_folder, chap, chap_output_dir
                )

            all_excel_paths.append(result["excel_path"])

        if not all_excel_paths:
            raise ValueError(
                "No images were found in any of the uploaded PDF(s). "
                "The PDFs may contain only text or vector graphics."
            )

        update_job(job_id, images_count=total_images)

        # ── Step 4: Finalise job ──────────────────────────────────────────────
        if len(all_excel_paths) == 1:
            update_job(
                job_id,
                status=JobStatus.completed,
                excel_filename=Path(all_excel_paths[0]).name,
            )
        else:
            # Bundle all per-chapter Excels into one ZIP
            zip_name = f"{chapter_name}_reports.zip"
            zip_path = os.path.join(output_dir, zip_name)
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for ep in all_excel_paths:
                    zf.write(ep, os.path.basename(ep))
            update_job(
                job_id,
                status=JobStatus.completed,
                zip_filename=zip_name,
            )
            append_log(job_id, f"Bundled {len(all_excel_paths)} report(s) → {zip_name}")

        append_log(job_id, "Done")

    except Exception as exc:
        update_job(job_id, status=JobStatus.failed, error=str(exc))
        append_log(job_id, f"ERROR: {exc}")


@router.post(
    "/upload",
    summary="Upload a PDF or ZIP of PDFs → extract images → generate alt text → Excel",
    status_code=202,
    response_model=JobDetail,
)
async def process_upload(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(
        ...,
        description="Single PDF file, or a ZIP archive containing one or more PDF files",
    ),
    chapter_name: Optional[str] = Form(
        default=None,
        description="Chapter / book name. Derived from the filename when omitted.",
    ),
    mode: str = Form(
        default="standard",
        description="Pipeline mode: `standard` (English) or `bilingual` (Italian + English)",
    ),
):
    """
    All-in-one endpoint: upload a PDF (or ZIP of PDFs), images are extracted
    automatically, optionally pushed to S3, then alt text is generated and an
    Excel report produced.

    - **Single PDF** → one Excel report available via `GET /jobs/{id}/download/excel`
    - **ZIP of PDFs** → per-chapter Excels bundled into a ZIP available via
      `GET /jobs/{id}/download/zip`
    """
    filename = file.filename or "upload"
    ext = Path(filename).suffix.lower()
    if ext not in (".pdf", ".zip"):
        raise HTTPException(
            status_code=422,
            detail="Only .pdf and .zip files are accepted.",
        )
    if mode not in ("standard", "bilingual"):
        raise HTTPException(
            status_code=422,
            detail="`mode` must be 'standard' or 'bilingual'.",
        )

    derived_name = chapter_name or Path(filename).stem
    job = create_job(JobType.from_upload, chapter_name=derived_name)
    job_dir = OUTPUT_BASE / job.job_id
    job_dir.mkdir(parents=True)

    saved_path = job_dir / filename
    with open(saved_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    background_tasks.add_task(
        _run_upload_bg,
        job.job_id,
        str(saved_path),
        derived_name,
        mode,
        str(job_dir),
    )

    return update_job(job.job_id, status=JobStatus.pending)
