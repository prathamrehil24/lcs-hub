"""
Conversion API Endpoints

Provides REST API endpoints for XML conversion operations:
- Upload and convert XML v1.0 to v2.0
- Check conversion job status
- Download converted files
- Validate XML v2.0 files
- Retry / resume a failed or interrupted job
- Checkpoint status for a job
"""

import asyncio
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user, require_admin
from app.core.config import settings
from app.core.logging import get_logger
from app.db.session import get_db
from app.db.models import Job, JobFile, JobStage, JobStatus, FileType, StageStatus, User, UserRole
from app.models.conversion import ConversionStatus
from app.pipeline.orchestrator import ConversionOrchestrator
from app.services.job_manager import job_manager
from app.services.s3_storage import get_s3_storage

logger = get_logger(__name__)

router = APIRouter()


def _is_elevated(user: User) -> bool:
    """True for admin and super_admin — allows access to any user's jobs."""
    return user.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN)


async def _get_managed_user_ids(db: AsyncSession, user: User) -> Optional[List[int]]:
    """
    Returns the list of user IDs an admin manages (their created users).
    Returns None for super_admin (no filter → all users).
    Returns a single-element list for regular users (own jobs only — should call user_id instead).
    """
    if user.role == UserRole.SUPER_ADMIN:
        return None
    if user.role == UserRole.ADMIN:
        from sqlalchemy import select as _sel
        result = await db.execute(_sel(User.id).where(User.created_by_id == user.id))
        return list(result.scalars().all())
    return [user.id]


# Currently-running asyncio tasks (job_id → Task) — used for cancellation
_running_tasks: Dict[str, asyncio.Task] = {}

# Sequential job queue — jobs are processed one at a time
_job_queue: asyncio.Queue = asyncio.Queue()
_queue_worker_task: Optional[asyncio.Task] = None

# Stage name prefix → DB stage number mapping
_STAGE_PREFIX_TO_NUM: Dict[str, int] = {
    "pars": 1, "normaliz": 2, "classif": 3, "transform": 4, "enrich": 5, "validat": 6,
}


async def _queue_worker() -> None:
    """Runs conversion jobs one at a time in FIFO order.

    Jobs are enqueued as (job_id, input_path, output_path, enable_validation,
    use_cache) tuples.  A None sentinel shuts the worker down (used during
    server shutdown / testing).
    """
    from app.db.session import AsyncSessionLocal

    while True:
        try:
            args = await _job_queue.get()
        except asyncio.CancelledError:
            return

        if args is None:          # shutdown sentinel
            _job_queue.task_done()
            return

        if len(args) == 7:
            job_id, input_path, output_path, enable_validation, use_cache, url, storage_state_path = args
        else:
            job_id, input_path, output_path, enable_validation, use_cache = args
            url = None
            storage_state_path = None

        # Skip jobs that were cancelled while waiting in the queue
        async with AsyncSessionLocal() as db:
            job_check = await job_manager.get_job(db, job_id)
            if not job_check or job_check.status == JobStatus.INTERRUPTED:
                logger.info(f"[{job_id}] Skipping cancelled/missing queued job")
                _job_queue.task_done()
                continue

        # Run the job and wait for it to finish before taking the next one
        task = asyncio.create_task(
            process_conversion(
                job_id,
                input_path,
                output_path,
                enable_validation,
                use_cache,
                url=url,
                storage_state_path=storage_state_path,
            )
        )
        _running_tasks[job_id] = task
        try:
            await task
        except asyncio.CancelledError:
            # Cancellation is expected (user-initiated stop); don't log a traceback.
            logger.info(f"[{job_id}] Job task cancelled")
        except Exception as exc:
            # process_conversion is supposed to catch everything and record
            # FAILED status on the job, but if anything slips through (e.g. a
            # NameError or import-time failure) we MUST surface it here —
            # silently swallowing it hides real bugs.
            logger.error(
                f"[{job_id}] Unhandled exception escaped process_conversion: {exc}",
                exc_info=True,
            )
        finally:
            _running_tasks.pop(job_id, None)
            _job_queue.task_done()


def _ensure_queue_worker() -> None:
    """Start the queue worker task if it is not already running."""
    global _queue_worker_task
    if _queue_worker_task is None or _queue_worker_task.done():
        _queue_worker_task = asyncio.create_task(_queue_worker())


async def shutdown_queue_worker() -> None:
    """
    Gracefully stop the background queue worker so it doesn't outlive the app.

    Strategy:
      1. Push a None sentinel so the worker exits its loop cleanly once the
         current job finishes (or immediately if it is idle).
      2. Cancel any in-flight conversion task — they will set the job to
         INTERRUPTED via their own CancelledError handlers.
      3. Await the worker task with a short timeout, then cancel as a last
         resort to guarantee the app actually terminates.
    """
    global _queue_worker_task

    # Cancel any currently-running conversion tasks
    for job_id, task in list(_running_tasks.items()):
        if not task.done():
            logger.info(f"[{job_id}] Cancelling running job for shutdown")
            task.cancel()

    if _queue_worker_task is None or _queue_worker_task.done():
        return

    try:
        # Send the shutdown sentinel; the worker handles it on next iteration.
        _job_queue.put_nowait(None)
    except Exception as exc:
        logger.warning(f"Could not enqueue shutdown sentinel: {exc}")

    try:
        await asyncio.wait_for(_queue_worker_task, timeout=10.0)
    except asyncio.TimeoutError:
        logger.warning("Queue worker did not exit in 10s — cancelling")
        _queue_worker_task.cancel()
        try:
            await _queue_worker_task
        except (asyncio.CancelledError, Exception):
            pass
    except (asyncio.CancelledError, Exception) as exc:
        logger.warning(f"Queue worker shutdown error: {exc}")
    finally:
        _queue_worker_task = None
        logger.info("Job queue worker started")


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------

class ConversionResponse(BaseModel):
    job_id: str
    status: str
    message: str
    cached: bool = False


class StageResponse(BaseModel):
    stage_number: int
    stage_name: str
    stage_description: Optional[str] = None
    status: str
    duration_ms: Optional[int] = None
    error_message: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None


class JobStatusResponse(BaseModel):
    job_id: str
    status: str
    progress: int
    created_at: str
    updated_at: str
    input_filename: str
    input_file_size: Optional[int] = None
    input_file_type: Optional[str] = None
    output_filename: Optional[str] = None
    error_message: Optional[str] = None
    current_stage: Optional[str] = None
    stage_detail: Optional[str] = None
    model: Optional[str] = None
    model_provider: Optional[str] = None
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0
    statistics: Optional[dict] = None
    stages: List[StageResponse] = []
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    user_id: Optional[int] = None
    username: Optional[str] = None
    module_type: str = "icc_xml"


class ValidationRequest(BaseModel):
    xml_content: str


class ValidationResponse(BaseModel):
    valid: bool
    xsd_valid: bool
    schematron_valid: bool
    errors: list
    warnings: list


# ---------------------------------------------------------------------------
# Background conversion task
# ---------------------------------------------------------------------------

async def process_conversion(
    job_id: str,
    input_path: Path,
    output_path: Path,
    enable_validation: bool,
    use_cache: bool = True,
    *,
    url: Optional[str] = None,
    storage_state_path: Optional[Path] = None,
):
    """Background task — runs the 6-stage pipeline and writes results back to DB.

    Each DB write uses its own short-lived session that is opened and closed
    immediately.  No session is ever held open during pipeline execution, which
    prevents SQLite BUSY errors when on_progress tries to write concurrently.
    """
    from app.db.session import AsyncSessionLocal

    active_stage: Dict[str, int] = {"num": 0}   # tracks which DB stage is currently RUNNING
    stage_started_at: Dict[str, object] = {}     # stage_num → datetime when RUNNING began

    async def on_progress(
        stage: str,
        progress: int,
        detail: str = None,
        *,
        input_tokens: int = None,
        output_tokens: int = None,
        cost_usd: float = None,
    ) -> None:
        """Open a fresh session, write stage transition + progress + token data, close immediately."""
        from datetime import datetime as _dt
        stage_lower = stage.lower()
        new_num = next(
            (n for p, n in _STAGE_PREFIX_TO_NUM.items() if stage_lower.startswith(p)),
            0,
        )
        prev_num = active_stage["num"]
        now = _dt.utcnow()
        try:
            async with AsyncSessionLocal() as pdb:
                # Abort if job already reached a terminal state
                job_check = await job_manager.get_job(pdb, job_id)
                if not job_check or job_check.status in (
                    JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.INTERRUPTED
                ):
                    return

                if new_num > 0 and new_num != prev_num:
                    # Complete previous stage
                    if prev_num > 0:
                        duration = None
                        if prev_num in stage_started_at:
                            duration = int(
                                (now - stage_started_at[prev_num]).total_seconds() * 1000
                            )
                        await job_manager.complete_stage(
                            pdb, job_id, prev_num, duration_ms=duration
                        )
                    # Start new stage
                    await job_manager.start_stage(pdb, job_id, new_num)
                    active_stage["num"] = new_num
                    stage_started_at[new_num] = now

                await job_manager.update_job_status(
                    pdb, job_id, JobStatus.PROCESSING,
                    progress=progress, current_stage=stage, stage_detail=detail,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    cost_usd=cost_usd,
                )
        except Exception as exc:
            logger.warning(f"[{job_id}] progress update error: {exc}", exc_info=True)

    # ── Mark job as PROCESSING and immediately close the session ──────────────
    # IMPORTANT: do NOT hold this session open during pipeline execution.
    # SQLite only allows one writer at a time; keeping a session open blocks
    # every on_progress write attempt with SQLITE_BUSY.
    async with AsyncSessionLocal() as db:
        await job_manager.update_job_status(db, job_id, JobStatus.PROCESSING, progress=0)
    # session is now fully closed — pipeline has exclusive write access

    # ── URL scrape stage ──────────────────────────────────────────────────────
    if url is not None:
        try:
            from app.scraper.scrape_orchestrator import scrape_url_to_book
            from app.pipeline.html_parser import parse_book_json

            # Progress callback helper for scraping stage
            def scrape_progress(stage: str, percent: int, detail: str = "") -> None:
                # Scraping stage represents overall progress 0-20%
                scaled_percent = int(percent * 0.2)

                async def update_db():
                    try:
                        async with AsyncSessionLocal() as pdb:
                            await job_manager.update_job_status(
                                pdb,
                                job_id,
                                JobStatus.PROCESSING,
                                progress=scaled_percent,
                                current_stage="scraping",
                                stage_detail=detail,
                            )
                    except Exception as exc:
                        # Progress writes are best-effort; log so we can see
                        # persistent failures instead of silently dropping them.
                        logger.warning(
                            f"[{job_id}] Scrape progress DB write failed: {exc}"
                        )

                try:
                    # We are inside an async background task, so the running
                    # loop is always available. Using get_event_loop() here
                    # is deprecated and can create a brand-new loop in 3.12+.
                    loop = asyncio.get_running_loop()
                except RuntimeError:
                    return  # no running loop — can't schedule, drop progress
                loop.create_task(update_db())

            scrape_res = await scrape_url_to_book(
                url,
                settings.scraped_dir,
                storage_state_path=str(storage_state_path) if storage_state_path else None,
                prefer_api=settings.scraper_prefer_api,
                user_agent=settings.scraper_user_agent,
                concurrency=settings.scraper_concurrency,
                delay_ms=settings.scraper_delay_ms,
                timeout_ms=settings.scraper_timeout_ms,
                on_progress=scrape_progress,
            )

            # Parse book.json and generate XHTML ElementTree
            tree = parse_book_json(scrape_res.book_json_path)

            # Write tree to input_path
            input_path.parent.mkdir(parents=True, exist_ok=True)
            tree.write(str(input_path), encoding="utf-8", xml_declaration=True)

            # Record the scraped input file in DB + upload to S3 (mirrors the
            # /convert upload flow so URL-sourced jobs also appear in S3).
            try:
                async with AsyncSessionLocal() as rdb:
                    job_row = await job_manager.get_job(rdb, job_id)
                    if job_row is not None:
                        await job_manager.record_file(
                            rdb, job_id, job_row.user_id,
                            local_path=input_path,
                            file_type=FileType.INPUT,
                            original_filename=input_path.name,
                        )
                        await rdb.commit()
            except Exception as rec_exc:
                logger.warning(
                    f"[{job_id}] Failed to record scraped input file in S3/DB: {rec_exc}",
                    exc_info=True,
                )

        except Exception as e:
            logger.error(f"[{job_id}] Scraping / parsing bridge failed: {e}", exc_info=True)
            async with AsyncSessionLocal() as db:
                await job_manager.update_job_status(
                    db, job_id, JobStatus.FAILED, error_message=f"Scrape / HTML parsing failed: {e}"
                )
            _running_tasks.pop(job_id, None)
            return

    orchestrator = ConversionOrchestrator(enable_validation=enable_validation)
    result = None
    try:
        result = await asyncio.wait_for(
            orchestrator.convert_file(
                str(input_path),
                str(output_path),
                use_cache=use_cache,
                progress_callback=on_progress,
            ),
            timeout=1800.0,
        )
    except asyncio.TimeoutError:
        logger.error(f"Conversion timed out for job {job_id}")
        async with AsyncSessionLocal() as db:
            await job_manager.update_job_status(
                db, job_id, JobStatus.FAILED,
                error_message="Conversion timed out after 30 minutes.",
            )
        return
    except asyncio.CancelledError:
        logger.info(f"Job {job_id} was cancelled")
        async with AsyncSessionLocal() as db:
            if active_stage["num"]:
                await job_manager.complete_stage(
                    db, job_id, active_stage["num"], error_message="Cancelled"
                )
            await job_manager.update_job_status(
                db, job_id, JobStatus.INTERRUPTED,
                error_message="Job was stopped by user.",
            )
        raise
    except Exception as e:
        logger.error(f"Error processing job {job_id}: {e}", exc_info=True)
        async with AsyncSessionLocal() as db:
            await job_manager.update_job_status(
                db, job_id, JobStatus.FAILED, error_message=str(e)
            )
        return
    finally:
        _running_tasks.pop(job_id, None)

    # ── Pipeline finished — complete last active stage then write final status ─
    async with AsyncSessionLocal() as db:
        if active_stage["num"]:
            duration = None
            if active_stage["num"] in stage_started_at:
                from datetime import datetime as _dt2
                duration = int(
                    (_dt2.utcnow() - stage_started_at[active_stage["num"]]).total_seconds() * 1000
                )
            await job_manager.complete_stage(db, job_id, active_stage["num"], duration_ms=duration)

        success = result.get("status") in (
            ConversionStatus.COMPLETED,
            ConversionStatus.COMPLETED_WITH_WARNINGS,
        )

        if success:
            cost_report = result.get("cost_report", {})
            stats = result.get("stats") or {}
            if cost_report:
                stats["cost_report"] = cost_report

            tokens        = cost_report.get("tokens", {})
            input_tokens  = tokens.get("input", 0)
            output_tokens = tokens.get("output", 0)
            cost_usd      = cost_report.get("costs", {}).get("total_usd", 0.0)
            model_name    = cost_report.get("model") or settings.ai_model
            model_provider = "Anthropic" if "claude" in model_name.lower() else (
                "OpenAI" if "gpt" in model_name.lower() else "Google"
            )

            with_warnings = result.get("status") == ConversionStatus.COMPLETED_WITH_WARNINGS
            if with_warnings:
                validation = result.get("validation_report")
                if validation:
                    stats["validation_errors"]   = getattr(validation, "total_errors", 0)
                    stats["validation_warnings"] = getattr(validation, "total_warnings", 0)

            await job_manager.update_job_status(
                db, job_id, JobStatus.COMPLETED,
                progress=100,
                output_filename=output_path.name,
                statistics=stats,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=cost_usd,
                model=model_name,
                model_provider=model_provider,
            )

            # Record output file in DB (and upload to S3 if configured)
            if output_path.exists():
                # Look up the job here — `job` is not in scope inside
                # process_conversion (only job_id is passed through the queue).
                job_row = await job_manager.get_job(db, job_id)
                if job_row is not None:
                    await job_manager.record_file(
                        db, job_id, job_row.user_id,
                        local_path=output_path,
                        file_type=FileType.OUTPUT,
                        original_filename=output_path.name,
                    )
                    await db.commit()
                else:
                    logger.warning(
                        f"[{job_id}] Could not record output file: job row not found"
                    )
        else:
            error_msg = result.get("error") or "Conversion failed"
            await job_manager.update_job_status(
                db, job_id, JobStatus.FAILED, error_message=error_msg
            )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/convert", response_model=ConversionResponse)
async def convert_file(
    file: UploadFile = File(..., description="XML v1.0 file to convert"),
    enable_validation: bool = Form(True),
    use_cache: bool = Form(True),
    force_new: bool = Form(False),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Upload and convert XML v1.0 file to v2.0."""
    if not file.filename.endswith(".xml"):
        raise HTTPException(status_code=400, detail="Only .xml files are accepted.")

    try:
        content = await file.read()
        file_size = len(content)

        # Duplicate detection — skip if force_new=True
        if not force_new:
            import hashlib
            from app.utils.classification_cache import get_classification_cache
            # SHA-256 over a potentially large blob is CPU-bound — offload it.
            file_hash = await asyncio.to_thread(
                lambda: hashlib.sha256(content).hexdigest()
            )
            if get_classification_cache().exists(file_hash):
                existing = await job_manager.find_completed_by_filename_and_size(
                    db, file.filename, file_size
                )
                if existing:
                    logger.info(
                        f"Duplicate upload detected for '{file.filename}' "
                        f"— returning existing job {existing.job_id}"
                    )
                    return ConversionResponse(
                        job_id=existing.job_id,
                        status="completed",
                        message="File already converted. Returning existing job.",
                        cached=True,
                    )

        model_provider = "Anthropic" if "claude" in settings.ai_model.lower() else (
            "OpenAI" if "gpt" in settings.ai_model.lower() else "Google"
        )
        job = await job_manager.create_job(
            db,
            input_filename=file.filename,
            input_file_size=file_size,
            validation_enabled=enable_validation,
            model=settings.ai_model,
            model_provider=model_provider,
            user_id=current_user.id,
        )

        input_path  = Path(settings.uploads_dir)  / f"{job.job_id}_{file.filename}"
        output_path = Path(settings.outputs_dir) / f"{job.job_id}_converted.xml"
        # Disk write of an arbitrarily large file is blocking — offload it so
        # we don't stall the event loop and starve other concurrent requests.
        await asyncio.to_thread(input_path.write_bytes, content)
        logger.info(f"Saved uploaded file: {input_path}")

        # Record input file in DB (and upload to S3 if configured)
        await job_manager.record_file(
            db, job.job_id, current_user.id,
            local_path=input_path,
            file_type=FileType.INPUT,
            original_filename=file.filename,
        )
        await db.commit()

        # Enqueue — queue worker runs jobs one at a time; job stays QUEUED until its turn
        await _job_queue.put((job.job_id, input_path, output_path, enable_validation, use_cache, None, None))
        _ensure_queue_worker()
        logger.info(f"Job {job.job_id} enqueued (queue depth: {_job_queue.qsize()})")

        return ConversionResponse(
            job_id=job.job_id,
            status=job.status.value,
            message="Conversion job queued. Use job_id to check status.",
        )

    except Exception as e:
        logger.error(f"Error initiating conversion: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to initiate conversion: {e}")


class ConvertUrlRequest(BaseModel):
    url: str  # ICC content page URL
    enable_validation: bool = True
    use_cache: bool = True
    force_new: bool = False
    storage_state: Optional[dict] = None


@router.post("/convert-url", response_model=ConversionResponse)
async def convert_url(
    request: ConvertUrlRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Scrape a URL and convert the scraped content to ICC XML v2."""
    from app.scraper.url_parser import parse_content_url
    try:
        url_info = parse_content_url(request.url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    try:
        # Duplicate detection — skip if force_new=True
        if not request.force_new:
            existing = await job_manager.find_completed_by_filename_and_size(
                db, url_info.slug, 0
            )
            if existing:
                logger.info(
                    f"Duplicate URL detected for slug '{url_info.slug}' "
                    f"— returning existing job {existing.job_id}"
                )
                return ConversionResponse(
                    job_id=existing.job_id,
                    status="completed",
                    message="URL already converted. Returning existing job.",
                    cached=True,
                )

        model_provider = "Anthropic" if "claude" in settings.ai_model.lower() else (
            "OpenAI" if "gpt" in settings.ai_model.lower() else "Google"
        )
        job = await job_manager.create_job(
            db,
            input_filename=url_info.slug,
            input_file_size=0,
            validation_enabled=request.enable_validation,
            model=settings.ai_model,
            model_provider=model_provider,
            user_id=current_user.id,
        )
        job.input_file_type = "url"
        await db.commit()

        # Save storage state to disk if provided
        storage_state_path = None
        if request.storage_state:
            import json
            storage_state_path = Path(settings.uploads_dir) / f"{job.job_id}_storage_state.json"
            await asyncio.to_thread(
                storage_state_path.write_text,
                json.dumps(request.storage_state),
                "utf-8",
            )

        # XHTML input path to be created on scrape completion
        input_path = Path(settings.uploads_dir) / f"{job.job_id}_{url_info.slug}.xml"
        output_path = Path(settings.outputs_dir) / f"{job.job_id}_converted.xml"

        # Enqueue
        await _job_queue.put((
            job.job_id,
            input_path,
            output_path,
            request.enable_validation,
            request.use_cache,
            request.url,
            storage_state_path,
        ))
        _ensure_queue_worker()
        logger.info(f"URL conversion job {job.job_id} enqueued")

        return ConversionResponse(
            job_id=job.job_id,
            status=job.status.value,
            message="URL scraping and conversion job queued.",
        )

    except Exception as e:
        logger.error(f"Error initiating URL conversion: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to initiate URL conversion: {e}")


@router.post("/retry/{job_id}", response_model=ConversionResponse)
async def retry_job(
    job_id: str,
    enable_validation: bool = True,
    use_cache: bool = True,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Resume/retry the same job in-place: resets status and re-enqueues without creating a new job."""
    uploads_dir = Path(settings.uploads_dir)
    matches = list(uploads_dir.glob(f"{job_id}_*.xml"))
    if not matches:
        raise HTTPException(
            status_code=404,
            detail=f"No uploaded file found for job {job_id}. Please re-upload the file.",
        )

    original_file = matches[0]

    try:
        job = await job_manager.reset_job_for_rerun(db, job_id)
        if not job:
            raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
        if job.user_id != current_user.id and not _is_elevated(current_user):
            raise HTTPException(status_code=403, detail="Not your job")

        output_path = Path(settings.outputs_dir) / f"{job_id}_converted.xml"

        await _job_queue.put((job_id, original_file, output_path, enable_validation, use_cache))
        _ensure_queue_worker()
        logger.info(f"Job {job_id} reset and re-enqueued (queue depth: {_job_queue.qsize()})")

        return ConversionResponse(
            job_id=job_id,
            status=job.status.value,
            message="Job reset and re-queued. Classification cache will be reused if available.",
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error restarting job {job_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to restart job: {e}")


@router.post("/cancel/{job_id}")
async def cancel_job(job_id: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Stop a running or queued job."""
    job = await job_manager.get_job(db, job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    if job.user_id != current_user.id and not _is_elevated(current_user):
        raise HTTPException(status_code=403, detail="Not your job")

    task = _running_tasks.get(job_id)
    if task and not task.done():
        task.cancel()
        return {"message": f"Job {job_id} is being stopped."}

    if job.status not in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.INTERRUPTED):
        await job_manager.update_job_status(
            db, job_id, JobStatus.INTERRUPTED,
            error_message="Job was stopped by user.",
        )
    return {"message": f"Job {job_id} stopped."}


@router.get("/checkpoint-status/{job_id}")
async def get_checkpoint_status(job_id: str, current_user: User = Depends(get_current_user)):
    """Return how many classification batches are already checkpointed."""
    uploads_dir = Path(settings.uploads_dir)
    matches = list(uploads_dir.glob(f"{job_id}_*.xml"))
    if not matches:
        raise HTTPException(status_code=404, detail=f"No uploaded file found for job {job_id}.")

    from app.utils.classification_cache import get_classification_cache
    from app.utils.batch_checkpoint import get_batch_checkpoint_manager

    cache_key = get_classification_cache().get_cache_key(str(matches[0]))
    mgr = get_batch_checkpoint_manager()
    completed = sorted(mgr.completed_batch_indices(cache_key))
    full_cache_exists = get_classification_cache().exists(cache_key)

    return {
        "job_id": job_id,
        "file": matches[0].name,
        "full_classification_cache": full_cache_exists,
        "checkpointed_batches": len(completed),
        "last_checkpointed_batch": max(completed) if completed else None,
        "resume_note": (
            "Full cache exists — classification will be skipped entirely."
            if full_cache_exists
            else f"{len(completed)} batches checkpointed — only remaining batches will call the API."
            if completed
            else "No checkpoint found — classification will start from batch 0."
        ),
    }


@router.get("/jobs", response_model=List[JobStatusResponse])
async def list_jobs(
    module: Optional[str] = Query(None, description="Filter by LCS Hub module type (e.g. icc_xml)"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return jobs. Super admin sees all; admin sees their users' jobs; user sees own jobs.
    Optionally filtered by module_type."""
    from sqlalchemy import select as _sel
    from app.db.models import ModuleType

    # Resolve module filter
    module_filter = None
    if module:
        try:
            module_filter = ModuleType(module)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid module: {module}")

    if current_user.role == UserRole.SUPER_ADMIN:
        jobs = await job_manager.get_all_jobs(db, module_type=module_filter)
    elif current_user.role == UserRole.ADMIN:
        managed_ids = await _get_managed_user_ids(db, current_user)
        jobs = await job_manager.get_all_jobs(db, user_ids=managed_ids, module_type=module_filter)
    else:
        jobs = await job_manager.get_all_jobs(db, user_id=current_user.id, module_type=module_filter)

    # Batch-fetch usernames so the frontend can show owner info (for elevated roles)
    owner_ids = {j.user_id for j in jobs if j.user_id is not None}
    user_map: dict[int, str] = {}
    if owner_ids and _is_elevated(current_user):
        rows = await db.execute(_sel(User).where(User.id.in_(owner_ids)))
        for u in rows.scalars().all():
            user_map[u.id] = u.username

    responses = []
    for j in jobs:
        r = _job_to_response(j)
        r.username = user_map.get(j.user_id) if j.user_id and _is_elevated(current_user) else None
        responses.append(r)
    return responses


@router.get("/status/{job_id}", response_model=JobStatusResponse)
async def get_job_status(job_id: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Get conversion job status including per-stage detail."""
    job = await job_manager.get_job(db, job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    if job.user_id != current_user.id and not _is_elevated(current_user):
        raise HTTPException(status_code=403, detail="Not your job")
    return _job_to_response(job)


@router.get("/download/{job_id}")
async def download_converted_file(job_id: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Download converted XML v2.0 file."""
    job = await job_manager.get_job(db, job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    if job.user_id != current_user.id and not _is_elevated(current_user):
        raise HTTPException(status_code=403, detail="Not your job")
    if job.status != JobStatus.COMPLETED:
        raise HTTPException(status_code=400, detail=f"Job not completed. Status: {job.status.value}")
    if not job.output_filename:
        raise HTTPException(status_code=404, detail="Output file not found")

    output_path = Path(settings.outputs_dir) / Path(job.output_filename).name
    if not output_path.exists():
        raise HTTPException(status_code=404, detail="Output file does not exist")

    # If S3 is configured, stream the file through the backend to avoid CORS issues
    s3 = get_s3_storage()
    if s3.is_available and job.user_id:
        s3_key = s3.get_s3_key(
            job.user_id, job.job_id, job.output_filename, FileType.OUTPUT.value
        )
        result = s3.get_object_streaming_body(s3_key)
        if result:
            body, content_type, content_length = result
            download_name = job.input_filename.replace(".xml", "_v2.xml")
            headers = {"Content-Disposition": f'attachment; filename="{download_name}"'}
            if content_length:
                headers["Content-Length"] = str(content_length)
            return StreamingResponse(
                body.iter_chunks(65536),
                media_type=content_type or "application/xml",
                headers=headers,
            )

    # Fallback: serve from local disk
    return FileResponse(
        path=output_path,
        media_type="application/xml",
        filename=job.input_filename.replace(".xml", "_v2.xml"),
    )


@router.post("/validate", response_model=ValidationResponse)
async def validate_xml(request: ValidationRequest, current_user: User = Depends(get_current_user)):
    """Validate XML v2.0 content against XSD and Schematron."""
    try:
        from app.pipeline.validator import XMLValidator
        validator = XMLValidator()
        result = validator.validate_string(request.xml_content)

        errors, warnings = [], []
        if result.xsd_result and not result.xsd_result.valid:
            errors.extend([f"XSD Error (line {e.line}): {e.message}" for e in result.xsd_result.errors])
        if result.schematron_result:
            errors.extend([f"Schematron Error: {e.message} (XPath: {e.test})" for e in result.schematron_result.errors])
            warnings.extend([f"Schematron Warning: {w.message} (XPath: {w.test})" for w in result.schematron_result.warnings])

        return ValidationResponse(
            valid=result.is_valid,
            xsd_valid=result.xsd_result.valid if result.xsd_result else True,
            schematron_valid=result.schematron_result.valid if result.schematron_result else True,
            errors=errors,
            warnings=warnings,
        )
    except Exception as e:
        logger.error(f"Validation error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Validation failed: {e}")


@router.delete("/jobs/{job_id}")
async def cleanup_job(job_id: str, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Cancel if running, then delete job record, uploaded file, and output file."""
    job = await job_manager.get_job(db, job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    if job.user_id != current_user.id and not _is_elevated(current_user):
        raise HTTPException(status_code=403, detail="Not your job")

    task = _running_tasks.get(job_id)
    if task and not task.done():
        task.cancel()

    success = await job_manager.cleanup_job(db, job_id)
    if not success:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    return {"message": f"Job {job_id} deleted."}


@router.get("/logs", response_class=PlainTextResponse)
async def get_logs(
    lines: int = Query(default=100, ge=1, le=10000),
    job_id: Optional[str] = Query(default=None),
    current_user: User = Depends(require_admin),
):
    """Get application logs (tail of log file, optionally filtered by job_id)."""
    try:
        log_file = settings.log_file
        if not log_file or not log_file.exists():
            raise HTTPException(status_code=404, detail="Log file not found")
        all_lines = log_file.read_text(encoding="utf-8").splitlines(keepends=True)
        log_lines = all_lines[-lines:]
        if job_id:
            log_lines = [l for l in log_lines if job_id in l]
        return "".join(log_lines)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Log file not found")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read logs: {e}")


# ---------------------------------------------------------------------------
# Serialisation helper
# ---------------------------------------------------------------------------

def _job_to_response(job: Job) -> JobStatusResponse:
    return JobStatusResponse(
        job_id=job.job_id,
        status=job.status.value,
        progress=job.progress,
        created_at=job.created_at.isoformat(),
        updated_at=job.updated_at.isoformat(),
        input_filename=job.input_filename,
        input_file_size=job.input_file_size,
        input_file_type=job.input_file_type,
        output_filename=job.output_filename,
        error_message=job.error_message,
        current_stage=job.current_stage,
        stage_detail=job.stage_detail,
        model=job.model,
        model_provider=job.model_provider,
        input_tokens=job.input_tokens,
        output_tokens=job.output_tokens,
        total_tokens=job.total_tokens,
        cost_usd=job.cost_usd,
        statistics=job.statistics,
        started_at=job.started_at.isoformat() if job.started_at else None,
        completed_at=job.completed_at.isoformat() if job.completed_at else None,
        user_id=job.user_id,
        module_type=job.module_type.value if job.module_type else "icc_xml",
        stages=[
            StageResponse(
                stage_number=s.stage_number,
                stage_name=s.stage_name,
                stage_description=s.stage_description,
                status=s.status.value,
                duration_ms=s.duration_ms,
                error_message=s.error_message,
                started_at=s.started_at.isoformat() if s.started_at else None,
                completed_at=s.completed_at.isoformat() if s.completed_at else None,
            )
            for s in (job.stages or [])
        ],
    )


# ---------------------------------------------------------------------------
# File listing / download response models
# ---------------------------------------------------------------------------

class JobFileResponse(BaseModel):
    id: int
    job_id: str
    file_type: str
    original_filename: str
    content_type: str
    file_size_bytes: Optional[int] = None
    s3_key: Optional[str] = None
    s3_bucket: Optional[str] = None
    uploaded_at: str
    download_url: Optional[str] = None


def _file_to_response(f: JobFile) -> JobFileResponse:
    s3 = get_s3_storage()
    download_url = None
    if f.s3_key and s3.is_available:
        download_url = s3.generate_presigned_url(f.s3_key, bucket=f.s3_bucket)

    return JobFileResponse(
        id=f.id,
        job_id=f.job_id,
        file_type=f.file_type.value,
        original_filename=f.original_filename,
        content_type=f.content_type,
        file_size_bytes=f.file_size_bytes,
        s3_key=f.s3_key,
        s3_bucket=f.s3_bucket,
        uploaded_at=f.uploaded_at.isoformat(),
        download_url=download_url,
    )


# ---------------------------------------------------------------------------
# File listing endpoints
# ---------------------------------------------------------------------------

@router.get("/jobs/{job_id}/files", response_model=List[JobFileResponse])
async def list_job_files(
    job_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List all file artifacts for a specific job."""
    job = await job_manager.get_job(db, job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    if job.user_id != current_user.id and not _is_elevated(current_user):
        raise HTTPException(status_code=403, detail="Not your job")

    files = await job_manager.get_job_files(db, job_id)
    return [_file_to_response(f) for f in files]


@router.get("/files/my-files", response_model=List[JobFileResponse])
async def list_my_files(
    file_type: Optional[str] = Query(default=None, description="Filter by file type: input, output"),
    limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List all files for the currently authenticated user across all jobs."""
    ft = None
    if file_type:
        try:
            ft = FileType(file_type)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid file_type: {file_type}. Must be one of: {[e.value for e in FileType]}",
            )

    files = await job_manager.get_user_files(db, current_user.id, file_type=ft, limit=limit)
    return [_file_to_response(f) for f in files]


@router.get("/files/{file_id}/download")
async def download_file_by_id(
    file_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Download a specific file by its ID — redirects to presigned S3 URL or serves from disk."""
    from sqlalchemy import select as _sel

    result = await db.execute(_sel(JobFile).where(JobFile.id == file_id))
    job_file = result.scalar_one_or_none()
    if not job_file:
        raise HTTPException(status_code=404, detail="File not found")
    if job_file.user_id != current_user.id and not _is_elevated(current_user):
        raise HTTPException(status_code=403, detail="Not your file")

    # Try S3 first — stream through backend to avoid CORS issues
    s3 = get_s3_storage()
    if job_file.s3_key and s3.is_available:
        result = s3.get_object_streaming_body(job_file.s3_key, bucket=job_file.s3_bucket)
        if result:
            body, content_type, content_length = result
            filename = job_file.original_filename or "download"
            headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
            if content_length:
                headers["Content-Length"] = str(content_length)
            return StreamingResponse(
                body.iter_chunks(65536),
                media_type=content_type or job_file.content_type or "application/octet-stream",
                headers=headers,
            )

    # Fallback: serve from local disk
    if job_file.local_path and Path(job_file.local_path).exists():
        return FileResponse(
            path=job_file.local_path,
            media_type=job_file.content_type,
            filename=job_file.original_filename,
        )

    raise HTTPException(status_code=404, detail="File not available — not found on disk or S3")
