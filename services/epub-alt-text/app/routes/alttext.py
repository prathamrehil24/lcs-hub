"""
Alt text generation API endpoints.

POST /api/v1/generate
    Accepts: a single .epub file  OR  a .zip containing multiple .epub files.
    Processes each EPUB:
        1. Extract + parse images and surrounding context.
        2. Upload each image to S3.
        3. Generate short + long alt text via OpenAI Vision.
        4. Build an Excel report.
        5. Upload the Excel to S3.
    Returns: a single .xlsx (one EPUB) or a .zip of .xlsx files (multiple EPUBs).

GET /api/v1/health
    Simple liveness probe.
"""
import asyncio
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import List

from fastapi import APIRouter, BackgroundTasks, HTTPException, UploadFile, File
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from app.config import OPENAI_API_KEY, OUTPUT_DIR, TEMP_DIR, runtime_config
from app.services.alttext_service import AltTextService
from app.services.epub_extractor import (
    detect_epub_language,
    extract_epub,
    find_images_needing_alt,
    get_epub_title,
)
from app.services.excel_service import create_excel_report
from app.services.s3_service import S3Service
from app.utils.file_utils import (
    extract_epubs_from_zip,
    generate_job_id,
    is_epub,
    is_zip,
    safe_filename,
)

router = APIRouter(prefix="/api/v1", tags=["alt-text"])

# In-memory job store  {job_id: {"status": ..., "result_path": ..., "error": ...}}
_jobs: dict = {}


# ---------------------------------------------------------------------------
# Config schema
# ---------------------------------------------------------------------------

class EpubConfig(BaseModel):
    generation_model: str
    review_model: str
    alt_workers: int
    short_min_words: int
    short_max_words: int
    long_max_words: int
    s3_bucket: str
    aws_region: str


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

@router.get("/health")
async def health():
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

@router.get("/config", response_model=EpubConfig)
async def get_config():
    return EpubConfig(**runtime_config)


@router.put("/config", response_model=EpubConfig)
async def update_config(body: EpubConfig):
    runtime_config.update(body.model_dump())
    return EpubConfig(**runtime_config)


# ---------------------------------------------------------------------------
# Generate (async – fire and forget, poll /jobs/{id})
# ---------------------------------------------------------------------------

@router.post("/generate")
async def generate_alt_text(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
):
    """
    Submit an EPUB or ZIP for alt text generation.
    Returns a job_id to poll with GET /api/v1/jobs/{job_id}.
    """
    if not OPENAI_API_KEY:
        raise HTTPException(status_code=500, detail="OPENAI_API_KEY not configured")

    filename = file.filename or ""
    suffix = Path(filename).suffix.lower()
    if suffix not in {".epub", ".zip"}:
        raise HTTPException(
            status_code=400,
            detail="Only .epub or .zip files are accepted",
        )

    # Save upload to a temp file
    job_id = generate_job_id()
    job_tmp_dir = TEMP_DIR / job_id
    job_tmp_dir.mkdir(parents=True, exist_ok=True)
    upload_path = job_tmp_dir / f"upload{suffix}"
    upload_path.write_bytes(await file.read())

    _jobs[job_id] = {"status": "queued", "result_path": None, "error": None}

    background_tasks.add_task(
        _run_job,
        job_id=job_id,
        upload_path=upload_path,
        job_tmp_dir=job_tmp_dir,
    )

    return JSONResponse(
        status_code=202,
        content={"job_id": job_id, "status": "queued"},
    )


# ---------------------------------------------------------------------------
# Job status
# ---------------------------------------------------------------------------

@router.get("/jobs/{job_id}")
async def job_status(job_id: str):
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "job_id": job_id,
        "status": job["status"],
        "error": job.get("error"),
    }


@router.delete("/jobs/{job_id}")
async def delete_job(job_id: str):
    if job_id not in _jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    
    # Clear cache files
    import shutil
    output_dir = OUTPUT_DIR / job_id
    if output_dir.exists():
        try:
            shutil.rmtree(output_dir)
        except Exception:
            pass

    del _jobs[job_id]
    return {"message": "Job deleted and cache cleared successfully"}




# ---------------------------------------------------------------------------
# Download result
# ---------------------------------------------------------------------------

@router.get("/jobs/{job_id}/download")
async def download_result(job_id: str):
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job["status"] != "done":
        raise HTTPException(
            status_code=409,
            detail=f"Job is not done yet (status: {job['status']})",
        )
    result_path = Path(job["result_path"])
    if not result_path.exists():
        raise HTTPException(status_code=500, detail="Result file missing")

    media_type = (
        "application/zip"
        if result_path.suffix == ".zip"
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    return FileResponse(
        path=str(result_path),
        media_type=media_type,
        filename=result_path.name,
    )


# ---------------------------------------------------------------------------
# Background job runner
# ---------------------------------------------------------------------------

async def _run_job(job_id: str, upload_path: Path, job_tmp_dir: Path):
    _jobs[job_id]["status"] = "processing"
    try:
        # Collect epubs to process
        if is_epub(upload_path):
            epub_paths = [upload_path]
        elif is_zip(upload_path):
            epub_paths = extract_epubs_from_zip(upload_path, job_tmp_dir / "epubs")
            if not epub_paths:
                raise ValueError("No .epub files found inside the ZIP")
        else:
            raise ValueError("Unsupported file type")

        alt_service = AltTextService()
        s3_service = S3Service()
        excel_paths: List[Path] = []

        for epub_path in epub_paths:
            excel_path = await _process_single_epub(
                epub_path=epub_path,
                work_dir=job_tmp_dir / epub_path.stem,
                alt_service=alt_service,
                s3_service=s3_service,
            )
            if excel_path:
                excel_paths.append(excel_path)

        # Produce output
        output_dir = OUTPUT_DIR / job_id
        output_dir.mkdir(parents=True, exist_ok=True)

        if len(excel_paths) == 1:
            result_path = output_dir / excel_paths[0].name
            shutil.copy2(excel_paths[0], result_path)
        else:
            result_path = output_dir / f"{job_id}_alt_text_reports.zip"
            with zipfile.ZipFile(result_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for ep in excel_paths:
                    zf.write(ep, ep.name)

        _jobs[job_id]["status"] = "done"
        _jobs[job_id]["result_path"] = str(result_path)

    except Exception as exc:
        print(f"[JOB {job_id}] ERROR: {exc}")
        _jobs[job_id]["status"] = "error"
        _jobs[job_id]["error"] = str(exc)
    finally:
        # Clean up temp working directory
        try:
            shutil.rmtree(job_tmp_dir, ignore_errors=True)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Single EPUB processing
# ---------------------------------------------------------------------------

async def _process_single_epub(
    epub_path: Path,
    work_dir: Path,
    alt_service: AltTextService,
    s3_service: S3Service,
) -> Path:
    """
    Full pipeline for one EPUB:
      extract → collect images → upload images to S3
      → generate alt text → build Excel → upload Excel to S3.
    Returns path to the Excel file.
    """
    epub_name = safe_filename(epub_path.stem)
    print(f"[PIPELINE] Processing: {epub_path.name}")

    # 1. Extract EPUB
    assets_dir = work_dir / "assets"
    extract_epub(epub_path, assets_dir)

    # 2. Detect language
    epub_language = detect_epub_language(assets_dir)
    print(f"[PIPELINE] Language: {epub_language!r}")

    # 3. Find images needing alt text
    images = find_images_needing_alt(assets_dir)
    print(f"[PIPELINE] Images to process: {len(images)}")

    if not images:
        print(f"[PIPELINE] No images need alt text in {epub_path.name}")

    # 4. Upload images to S3 (fire-and-forget, non-blocking)
    _upload_images_to_s3(images, epub_name, s3_service)

    # 5. Generate alt text
    enriched = await alt_service.process_batch(images, epub_language=epub_language)

    # 6. Build Excel
    rows = []
    for item in enriched:
        rows.append({
            "image_name": Path(item.get("img_src", "")).name or item.get("img_src", ""),
            "abs_image_path": item.get("abs_image_path"),
            "chapter_name": item.get("chapter_name", ""),
            "short_alt": item.get("short_alt", ""),
            "long_alt": item.get("long_alt", ""),
            "review_notes": item.get("review_notes", ""),
        })

    excel_dir = work_dir / "output"
    excel_dir.mkdir(parents=True, exist_ok=True)
    excel_path = excel_dir / f"{epub_name}_alt_text.xlsx"
    create_excel_report(rows, excel_path, epub_name=epub_name)

    # 7. Upload Excel to S3
    s3_service.upload_excel(excel_path, epub_name)

    return excel_path


def _upload_images_to_s3(images: List[dict], epub_name: str, s3_service: S3Service):
    """Upload each image to S3 synchronously (runs inside async task thread)."""
    for img in images:
        abs_path = img.get("abs_image_path")
        if abs_path and Path(abs_path).exists():
            s3_service.upload_image(Path(abs_path), epub_name)
