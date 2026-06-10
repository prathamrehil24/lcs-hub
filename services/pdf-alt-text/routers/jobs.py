"""
Jobs router — list, inspect, and download results for processing jobs.
"""
import os
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from models.job import JobDetail, JobStatus, JobSummary
from services.job_store import get_job, list_jobs

router = APIRouter(prefix="/jobs", tags=["Jobs"])

OUTPUT_BASE = Path(os.path.join(__import__("tempfile").gettempdir(), "pdf_alt_text_api_outputs"))


@router.get("/", summary="List all jobs", response_model=list[JobSummary])
def get_all_jobs(
    status: Optional[JobStatus] = None,
    job_type: Optional[str] = None,
):
    """
    Return a paginated list of all jobs, newest first.

    Filter by **status** (`pending`, `running`, `completed`, `failed`)
    or by **job_type** (`standard`, `bilingual`, `s3_batch`).
    """
    jobs = list_jobs()
    if status:
        jobs = [j for j in jobs if j.status == status]
    if job_type:
        jobs = [j for j in jobs if j.job_type == job_type]
    return jobs


@router.get("/{job_id}", summary="Get job details", response_model=JobDetail)
def get_job_detail(job_id: str):
    """Return full details of a single job including logs and result summary."""
    job = get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return job


@router.get(
    "/{job_id}/download/excel",
    summary="Download the Excel report for a completed job",
    response_class=FileResponse,
)
def download_excel(job_id: str):
    """Download the `.xlsx` alt text report produced by a completed job."""
    job = get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    if job.status != JobStatus.completed:
        raise HTTPException(
            status_code=409,
            detail=f"Job is not completed yet (current status: {job.status}).",
        )
    if not job.excel_filename:
        raise HTTPException(status_code=404, detail="No Excel file associated with this job.")

    excel_path = OUTPUT_BASE / job_id / job.excel_filename
    if not excel_path.exists():
        raise HTTPException(status_code=404, detail="Excel file not found on disk.")

    return FileResponse(
        path=str(excel_path),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=job.excel_filename,
    )


@router.get(
    "/{job_id}/download/json",
    summary="Download the alt text JSON for a completed job",
    response_class=FileResponse,
)
def download_json(job_id: str):
    """Download the raw `.json` alt text data produced by a completed job."""
    job = get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    if job.status != JobStatus.completed:
        raise HTTPException(
            status_code=409,
            detail=f"Job is not completed yet (current status: {job.status}).",
        )
    if not job.json_filename:
        raise HTTPException(status_code=404, detail="No JSON file associated with this job.")

    json_path = OUTPUT_BASE / job_id / job.json_filename
    if not json_path.exists():
        raise HTTPException(status_code=404, detail="JSON file not found on disk.")

    return FileResponse(
        path=str(json_path),
        media_type="application/json",
        filename=job.json_filename,
    )


@router.get(
    "/{job_id}/download/zip",
    summary="Download the ZIP bundle of Excel reports (multi-PDF jobs)",
    response_class=FileResponse,
)
def download_zip(job_id: str):
    """Download the `.zip` bundle produced by a multi-PDF upload job."""
    job = get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    if job.status != JobStatus.completed:
        raise HTTPException(
            status_code=409,
            detail=f"Job is not completed yet (current status: {job.status}).",
        )
    if not job.zip_filename:
        raise HTTPException(
            status_code=404,
            detail="No ZIP bundle for this job. Use /download/excel for single-PDF jobs.",
        )

    zip_path = OUTPUT_BASE / job_id / job.zip_filename
    if not zip_path.exists():
        raise HTTPException(status_code=404, detail="ZIP file not found on disk.")

    return FileResponse(
        path=str(zip_path),
        media_type="application/zip",
        filename=job.zip_filename,
    )


@router.delete("/{job_id}", summary="Delete a job")
def delete_job_route(job_id: str):
    """Delete a job and its records from memory, and clear its output directory."""
    from services.job_store import delete_job
    import shutil
    
    # Clean up output directory
    output_dir = OUTPUT_BASE / job_id
    if output_dir.exists():
        try:
            shutil.rmtree(output_dir)
        except Exception:
            pass

    if not delete_job(job_id):
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return {"message": f"Job '{job_id}' successfully deleted and cache cleared."}


