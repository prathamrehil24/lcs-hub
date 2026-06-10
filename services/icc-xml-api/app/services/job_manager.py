"""
Job Manager — async, DB-backed.

Replaces the previous in-memory + JSON-file implementation with SQLAlchemy
async sessions.  Public interface is intentionally compatible with the old
JobManager so callers require minimal changes.
"""

import asyncio
import hashlib
import shutil
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from sqlalchemy import select, func, update, case
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.logging import get_logger
from app.db.models import (
    Job,
    JobFile,
    JobStage,
    JobStatus,
    FileType,
    StageStatus,
    Event,
    EventType,
    PIPELINE_STAGES,
)
from app.services.s3_storage import get_s3_storage

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _detect_file_type(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    return {".xml": "xml", ".json": "json"}.get(ext, "xml")


def _make_job_id() -> str:
    """Short human-readable job ID: icc_<8hex>."""
    return "icc_" + uuid.uuid4().hex[:8]


# ---------------------------------------------------------------------------
# JobManager
# ---------------------------------------------------------------------------

class JobManager:
    """
    Async DB-backed job manager.

    All public methods are async coroutines that accept an AsyncSession.
    A module-level helper `job_manager` still exists for backwards compat
    but its methods now require a session argument.
    """

    # ------------------------------------------------------------------
    # Create
    # ------------------------------------------------------------------

    async def create_job(
        self,
        db: AsyncSession,
        input_filename: str,
        input_file_size: Optional[int] = None,
        model: Optional[str] = None,
        model_provider: Optional[str] = None,
        validation_enabled: bool = True,
        user_id: Optional[int] = None,
    ) -> Job:
        now = datetime.utcnow()
        job = Job(
            job_id=_make_job_id(),
            status=JobStatus.QUEUED,
            input_filename=input_filename,
            input_file_size=input_file_size,
            input_file_type=_detect_file_type(input_filename),
            model=model,
            model_provider=model_provider,
            validation_enabled=validation_enabled,
            user_id=user_id,
            created_at=now,
            updated_at=now,
        )
        db.add(job)

        # Pre-create all 6 stage rows in PENDING state
        for num, name, desc in PIPELINE_STAGES:
            db.add(JobStage(
                job_id=job.job_id,
                stage_number=num,
                stage_name=name,
                stage_description=desc,
                status=StageStatus.PENDING,
            ))

        await db.flush()   # get job.id without committing
        await self._log_event(
            db, job.job_id, EventType.JOB_CREATED,
            f"Conversion job created · {input_filename}"
            + (f" · {input_file_size / 1_048_576:.1f} MB" if input_file_size else ""),
        )
        await db.commit()
        await db.refresh(job)
        logger.info(f"Created job {job.job_id} for {input_filename}")
        return job

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    async def get_job(self, db: AsyncSession, job_id: str) -> Optional[Job]:
        result = await db.execute(
            select(Job)
            .where(Job.job_id == job_id)
            .options(selectinload(Job.stages), selectinload(Job.events))
        )
        return result.scalar_one_or_none()

    async def get_all_jobs(
        self, db: AsyncSession,
        user_id: Optional[int] = None,
        user_ids: Optional[List[int]] = None,
        module_type: Optional[object] = None,
    ) -> List[Job]:
        q = (
            select(Job)
            .options(selectinload(Job.stages))
            .where(Job.deleted_at.is_(None))
            .order_by(Job.created_at.desc())
        )
        if user_ids is not None:
            q = q.where(Job.user_id.in_(user_ids))
        elif user_id is not None:
            q = q.where(Job.user_id == user_id)
        if module_type is not None:
            q = q.where(Job.module_type == module_type)
        result = await db.execute(q)
        return list(result.scalars().all())

    async def get_stuck_processing_jobs(
        self, db: AsyncSession, threshold_minutes: int = 15
    ) -> List[Job]:
        """Return PROCESSING jobs whose updated_at has not changed in threshold_minutes."""
        cutoff = datetime.utcnow() - timedelta(minutes=threshold_minutes)
        result = await db.execute(
            select(Job)
            .options(selectinload(Job.stages))
            .where(Job.status == JobStatus.PROCESSING)
            .where(Job.updated_at < cutoff)
            .where(Job.deleted_at.is_(None))
        )
        return list(result.scalars().all())

    async def find_completed_by_filename_and_size(
        self, db: AsyncSession, filename: str, file_size: int
    ) -> Optional[Job]:
        """Return the most recent non-deleted COMPLETED job matching filename + size."""
        result = await db.execute(
            select(Job)
            .options(selectinload(Job.stages))
            .where(Job.input_filename == filename)
            .where(Job.input_file_size == file_size)
            .where(Job.status == JobStatus.COMPLETED)
            .where(Job.deleted_at.is_(None))
            .order_by(Job.created_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    # ------------------------------------------------------------------
    # Update status / progress
    # ------------------------------------------------------------------

    async def update_job_status(
        self,
        db: AsyncSession,
        job_id: str,
        status: JobStatus,
        progress: Optional[int] = None,
        error_message: Optional[str] = None,
        output_filename: Optional[str] = None,
        statistics: Optional[Dict] = None,
        current_stage: Optional[str] = None,
        stage_detail: Optional[str] = None,
        input_tokens: Optional[int] = None,
        output_tokens: Optional[int] = None,
        cost_usd: Optional[float] = None,
        model: Optional[str] = None,
        model_provider: Optional[str] = None,
    ) -> Optional[Job]:
        job = await self.get_job(db, job_id)
        if not job:
            logger.warning(f"update_job_status: job {job_id} not found")
            return None

        now = datetime.utcnow()
        prev_status = job.status
        job.status = status
        job.updated_at = now

        if progress is not None:       job.progress = progress
        if error_message is not None:  job.error_message = error_message
        if output_filename is not None: job.output_filename = output_filename
        if statistics is not None:     job.statistics = statistics
        if current_stage is not None:  job.current_stage = current_stage
        if stage_detail is not None:   job.stage_detail = stage_detail
        if model is not None:          job.model = model
        if model_provider is not None: job.model_provider = model_provider

        if input_tokens is not None:
            job.input_tokens = input_tokens
            job.output_tokens = output_tokens or job.output_tokens
            job.total_tokens = job.input_tokens + job.output_tokens
        if cost_usd is not None:
            job.cost_usd = cost_usd

        if status == JobStatus.PROCESSING and job.started_at is None:
            job.started_at = now
        if status in (JobStatus.COMPLETED, JobStatus.FAILED):
            job.completed_at = now

        # Emit event
        event_map = {
            JobStatus.PROCESSING:  (EventType.JOB_STARTED,    f"Job started · {job.input_filename}"),
            JobStatus.COMPLETED:   (EventType.JOB_COMPLETED,  f"Conversion complete · {job.input_filename}"),
            JobStatus.FAILED:      (EventType.JOB_FAILED,     f"Job failed · {job.input_filename}"),
            JobStatus.PAUSED:      (EventType.JOB_PAUSED,     f"Job paused · {job.input_filename}"),
            JobStatus.INTERRUPTED: (EventType.JOB_INTERRUPTED, f"Job interrupted · {job.input_filename}"),
        }
        if status in event_map:
            # Only emit JOB_STARTED on the first PROCESSING transition, not on every progress update
            if status == JobStatus.PROCESSING and prev_status == JobStatus.PROCESSING:
                pass
            else:
                etype, msg = event_map[status]
                meta = {}
                if job.total_tokens:  meta["total_tokens"] = job.total_tokens
                if job.cost_usd:      meta["cost_usd"] = round(job.cost_usd, 4)
                if job.completed_at and job.started_at:
                    meta["elapsed_ms"] = int(
                        (job.completed_at - job.started_at).total_seconds() * 1000
                    )
                await self._log_event(db, job_id, etype, msg, meta or None)

        await db.commit()
        logger.info(
            f"Job {job_id}: {status} {job.progress}%"
            + (f" [{current_stage}]" if current_stage else "")
        )
        return job

    # ------------------------------------------------------------------
    # Stage tracking
    # ------------------------------------------------------------------

    async def start_stage(
        self, db: AsyncSession, job_id: str, stage_number: int
    ) -> Optional[JobStage]:
        result = await db.execute(
            select(JobStage).where(
                JobStage.job_id == job_id,
                JobStage.stage_number == stage_number,
            )
        )
        stage = result.scalar_one_or_none()
        if not stage:
            return None
        stage.status = StageStatus.RUNNING
        stage.started_at = datetime.utcnow()
        await self._log_event(
            db, job_id, EventType.STAGE_STARTED,
            f"Stage {stage_number} · {stage.stage_name} · started",
        )
        await db.commit()
        return stage

    async def complete_stage(
        self,
        db: AsyncSession,
        job_id: str,
        stage_number: int,
        duration_ms: Optional[int] = None,
        error_message: Optional[str] = None,
    ) -> Optional[JobStage]:
        result = await db.execute(
            select(JobStage).where(
                JobStage.job_id == job_id,
                JobStage.stage_number == stage_number,
            )
        )
        stage = result.scalar_one_or_none()
        if not stage:
            return None

        now = datetime.utcnow()
        if error_message:
            stage.status = StageStatus.FAILED
            stage.error_message = error_message
        else:
            stage.status = StageStatus.COMPLETED

        stage.completed_at = now
        if duration_ms is not None:
            stage.duration_ms = duration_ms
        elif stage.started_at:
            stage.duration_ms = int((now - stage.started_at).total_seconds() * 1000)

        etype = EventType.STAGE_COMPLETED if not error_message else EventType.STAGE_FAILED
        await self._log_event(
            db, job_id, etype,
            f"Stage {stage_number} · {stage.stage_name} · "
            + (f"complete · {stage.duration_ms}ms" if not error_message else f"failed · {error_message[:80]}"),
            {"duration_ms": stage.duration_ms, "stage": stage.stage_name},
        )
        await db.commit()
        return stage

    # ------------------------------------------------------------------
    # File tracking (S3 + DB)
    # ------------------------------------------------------------------

    async def record_file(
        self,
        db: AsyncSession,
        job_id: str,
        user_id: Optional[int],
        local_path: Path,
        file_type: FileType,
        original_filename: str,
        content_type: str = "application/xml",
    ) -> JobFile:
        """
        Record a file artifact for a job.

        If S3 is configured, uploads the file and stores the S3 key.
        Always creates a DB row in job_files.
        """
        s3 = get_s3_storage()
        s3_key = None
        s3_bucket = None
        file_size = local_path.stat().st_size if local_path.exists() else None

        if s3.is_available and user_id is not None:
            key = s3.get_s3_key(user_id, job_id, original_filename, file_type.value)
            uploaded = s3.upload_file(local_path, key, content_type=content_type)
            if uploaded:
                s3_key = key
                s3_bucket = settings.aws_s3_bucket_name

        job_file = JobFile(
            job_id=job_id,
            user_id=user_id,
            file_type=file_type,
            original_filename=original_filename,
            content_type=content_type,
            file_size_bytes=file_size,
            s3_key=s3_key,
            s3_bucket=s3_bucket,
            local_path=str(local_path),
            uploaded_at=datetime.utcnow(),
        )
        db.add(job_file)
        await db.flush()

        logger.info(
            f"[{job_id}] Recorded {file_type.value} file: {original_filename}"
            + (f" → s3://{s3_bucket}/{s3_key}" if s3_key else " (local only)")
        )
        return job_file

    async def get_job_files(
        self, db: AsyncSession, job_id: str,
    ) -> List[JobFile]:
        """Return all file records for a given job."""
        result = await db.execute(
            select(JobFile)
            .where(JobFile.job_id == job_id)
            .order_by(JobFile.uploaded_at)
        )
        return list(result.scalars().all())

    async def get_user_files(
        self,
        db: AsyncSession,
        user_id: int,
        file_type: Optional[FileType] = None,
        limit: int = 100,
    ) -> List[JobFile]:
        """Return file records across all jobs for a user, optionally filtered by type."""
        q = (
            select(JobFile)
            .where(JobFile.user_id == user_id)
            .order_by(JobFile.uploaded_at.desc())
            .limit(limit)
        )
        if file_type is not None:
            q = q.where(JobFile.file_type == file_type)
        result = await db.execute(q)
        return list(result.scalars().all())

    # ------------------------------------------------------------------
    # Cleanup
    # ------------------------------------------------------------------

    async def reset_job_for_rerun(self, db: AsyncSession, job_id: str) -> Optional[Job]:
        """Reset an existing job back to QUEUED so it can be re-enqueued and re-run in-place."""
        job = await self.get_job(db, job_id)
        if not job:
            return None

        now = datetime.utcnow()
        job.status      = JobStatus.QUEUED
        job.progress    = 0
        job.current_stage   = None
        job.stage_detail    = None
        job.error_message   = None
        job.output_filename = None
        job.started_at      = None
        job.completed_at    = None
        job.input_tokens    = 0
        job.output_tokens   = 0
        job.total_tokens    = 0
        job.cost_usd        = 0.0
        job.statistics      = None
        job.updated_at      = now

        # Reset all pipeline stages to PENDING
        for stage in job.stages:
            stage.status       = StageStatus.PENDING
            stage.started_at   = None
            stage.completed_at = None
            stage.duration_ms  = None
            stage.error_message = None

        await self._log_event(
            db, job_id, EventType.JOB_RESTARTED,
            f"Job restarted · {job.input_filename}",
        )
        await db.commit()
        await db.refresh(job)
        logger.info(f"Reset job {job_id} for rerun")
        return job

    async def cleanup_job(self, db: AsyncSession, job_id: str) -> bool:
        """Soft-delete a job: clear classification cache/checkpoints, remove files + S3 objects, keep DB record."""
        job = await self.get_job(db, job_id)
        if not job:
            return False

        uploads = Path(settings.uploads_dir)

        # Find the upload file first so we can hash it before removing it.
        # Globbing + SHA-256 + rmtree are all blocking; run filesystem work in
        # a worker thread so we don't stall the event loop.
        upload_files = await asyncio.to_thread(
            lambda: list(uploads.glob(f"{job_id}_*"))
        )
        cache_key: str | None = None
        if upload_files:
            def _hash_file(p: Path) -> str:
                h = hashlib.sha256()
                with open(p, "rb") as fh:
                    for chunk in iter(lambda: fh.read(65536), b""):
                        h.update(chunk)
                return h.hexdigest()
            try:
                cache_key = await asyncio.to_thread(_hash_file, upload_files[0])
            except Exception as exc:
                logger.warning(f"[{job_id}] Could not hash upload for cache cleanup: {exc}")

        # Delete classification cache and batch checkpoints for this file
        if cache_key:
            def _purge_cache_dirs(key: str) -> None:
                for cache_subdir in ("cache/classifications", "cache/checkpoints"):
                    target = Path(cache_subdir) / key
                    if target.exists():
                        shutil.rmtree(target, ignore_errors=True)
                        logger.info(f"[{job_id}] Deleted {cache_subdir}/{key[:16]}…")
            await asyncio.to_thread(_purge_cache_dirs, cache_key)

        # Remove upload and output files from local disk
        def _remove_local_files() -> None:
            for f in upload_files:
                f.unlink(missing_ok=True)
            if job.output_filename:
                out = Path(settings.outputs_dir) / job.output_filename
                out.unlink(missing_ok=True)
        await asyncio.to_thread(_remove_local_files)

        # Delete S3 objects for this job (all files under the job prefix).
        # boto3 calls are blocking too — offload them.
        s3 = get_s3_storage()
        s3_deleted = 0
        if s3.is_available and job.user_id:
            prefix = f"users/{job.user_id}/jobs/{job_id}/"
            s3_deleted = await asyncio.to_thread(s3.delete_prefix, prefix)

        job.deleted_at = datetime.utcnow()
        job.updated_at = datetime.utcnow()
        await self._log_event(
            db, job_id, EventType.JOB_DELETED,
            f"Job deleted · {job.input_filename}"
            + (f" · cache cleared" if cache_key else "")
            + (f" · {s3_deleted} S3 objects removed" if s3_deleted else ""),
        )
        await db.commit()
        logger.info(
            f"Soft-deleted job {job_id}"
            + (f" (cache key {cache_key[:16]}…)" if cache_key else "")
            + (f" ({s3_deleted} S3 objects)" if s3_deleted else "")
        )
        return True

    async def get_deleted_jobs(
        self, db: AsyncSession, limit: int = 20, offset: int = 0,
        user_id: Optional[int] = None,
        user_ids: Optional[List[int]] = None,
    ) -> tuple[List[Job], int]:
        """Return a page of soft-deleted jobs and the total count.
        Pass user_id for single-user scope, user_ids for multi-user scope, None for all."""
        base = select(func.count()).where(Job.deleted_at.isnot(None))
        query = (
            select(Job)
            .options(selectinload(Job.stages))
            .where(Job.deleted_at.isnot(None))
            .order_by(Job.deleted_at.desc())
            .limit(limit)
            .offset(offset)
        )
        if user_ids is not None:
            base = base.where(Job.user_id.in_(user_ids))
            query = query.where(Job.user_id.in_(user_ids))
        elif user_id is not None:
            base = base.where(Job.user_id == user_id)
            query = query.where(Job.user_id == user_id)

        total = await db.scalar(base) or 0
        result = await db.execute(query)
        return list(result.scalars().all()), total

    # ------------------------------------------------------------------
    # Dashboard aggregates
    # ------------------------------------------------------------------

    async def get_daily_stats(
        self, db: AsyncSession,
        user_id: Optional[int] = None,
        user_ids: Optional[List[int]] = None,
    ) -> Dict:
        """Stats for the Activity dashboard header cards."""
        today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)

        def _user_filter(q):
            if user_ids is not None:
                return q.where(Job.user_id.in_(user_ids))
            return q.where(Job.user_id == user_id) if user_id is not None else q

        jobs_today = await db.scalar(
            _user_filter(select(func.count()).where(Job.created_at >= today))
        )
        completed = await db.scalar(
            _user_filter(select(func.count()).where(
                Job.created_at >= today, Job.status == JobStatus.COMPLETED
            ))
        )
        failed = await db.scalar(
            _user_filter(select(func.count()).where(
                Job.created_at >= today, Job.status == JobStatus.FAILED
            ))
        )
        avg_ms = await db.scalar(
            _user_filter(select(func.avg(
                func.strftime("%s", Job.completed_at) -
                func.strftime("%s", Job.started_at)
            )).where(
                Job.status == JobStatus.COMPLETED,
                Job.started_at.isnot(None),
                Job.completed_at.isnot(None),
            ))
        )
        total_cost = await db.scalar(
            _user_filter(select(func.sum(Job.cost_usd)))
        ) or 0.0
        total_tokens = await db.scalar(
            _user_filter(select(func.sum(Job.total_tokens)))
        ) or 0

        deleted_count = await db.scalar(
            _user_filter(select(func.count()).where(Job.deleted_at.isnot(None)))
        ) or 0
        deleted_spend = await db.scalar(
            _user_filter(select(func.sum(Job.cost_usd)).where(Job.deleted_at.isnot(None)))
        ) or 0.0

        return {
            "jobs_today": jobs_today or 0,
            "success_rate": round((completed / jobs_today * 100) if jobs_today else 0, 1),
            "completed_today": completed or 0,
            "failed_today": failed or 0,
            "avg_conversion_seconds": round(avg_ms or 0, 1),
            "spend_all_time_usd": round(total_cost, 4),
            "total_tokens_all_time": total_tokens,
            "deleted_count": deleted_count,
            "deleted_spend_usd": round(deleted_spend, 4),
        }

    async def get_recent_events(
        self,
        db: AsyncSession,
        limit: int = 50,
        job_id: Optional[str] = None,
        user_id: Optional[int] = None,
        user_ids: Optional[List[int]] = None,
    ) -> List[Event]:
        q = select(Event).order_by(Event.created_at.desc()).limit(limit)
        if job_id:
            q = q.where(Event.job_id == job_id)
        if user_ids is not None:
            q = q.join(Job, Event.job_id == Job.job_id, isouter=True).where(
                Job.user_id.in_(user_ids) | (Event.job_id.is_(None))
            )
        elif user_id is not None:
            q = q.join(Job, Event.job_id == Job.job_id, isouter=True).where(
                (Job.user_id == user_id) | (Event.job_id.is_(None))
            )
        result = await db.execute(q)
        return list(result.scalars().all())

    async def get_user_breakdown(
        self, db: AsyncSession,
        user_ids: Optional[List[int]] = None,
    ) -> List[Dict]:
        """Per-user job/spend/token summary. Pass user_ids to scope to specific users."""
        from app.db.models import User

        today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)

        users_q = select(User).order_by(User.created_at)
        if user_ids is not None:
            users_q = users_q.where(User.id.in_(user_ids))
        users_result = await db.execute(users_q)
        users = list(users_result.scalars().all())

        agg_result = await db.execute(
            select(
                Job.user_id,
                func.count().label("total_jobs"),
                func.sum(case((Job.status == JobStatus.COMPLETED, 1), else_=0)).label("completed"),
                func.sum(case((Job.status == JobStatus.FAILED, 1), else_=0)).label("failed"),
                func.sum(case((Job.status == JobStatus.PROCESSING, 1), else_=0)).label("running"),
                func.sum(case((Job.created_at >= today, 1), else_=0)).label("jobs_today"),
                func.sum(Job.total_tokens).label("total_tokens"),
                func.sum(Job.cost_usd).label("total_spend"),
                func.max(Job.updated_at).label("last_active"),
            ).where(Job.deleted_at.is_(None)).group_by(Job.user_id)
        )
        agg_map = {row.user_id: row for row in agg_result}

        result = []
        for u in users:
            row = agg_map.get(u.id)
            result.append({
                "user_id": u.id,
                "username": u.username,
                "role": u.role.value,
                "is_active": u.is_active,
                "spend_limit_usd": u.spend_limit_usd,
                "total_jobs": row.total_jobs if row else 0,
                "completed_jobs": row.completed if row else 0,
                "failed_jobs": row.failed if row else 0,
                "running_jobs": row.running if row else 0,
                "total_tokens": int(row.total_tokens or 0) if row else 0,
                "total_spend_usd": round(float(row.total_spend or 0), 6) if row else 0.0,
                "jobs_today": row.jobs_today if row else 0,
                "last_active_at": row.last_active.isoformat() if row and row.last_active else None,
            })
        return result

    async def get_daily_trends(
        self, db: AsyncSession, days: int = 30,
        user_id: Optional[int] = None,
        user_ids: Optional[List[int]] = None,
    ) -> List[Dict]:
        """Daily job counts + cost for the last N days, filling in zero-days."""
        since = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)

        q = (
            select(
                func.strftime("%Y-%m-%d", Job.created_at).label("date"),
                func.count().label("total"),
                func.sum(case((Job.status == JobStatus.COMPLETED, 1), else_=0)).label("completed"),
                func.sum(case((Job.status == JobStatus.FAILED, 1), else_=0)).label("failed"),
                func.sum(Job.cost_usd).label("cost_usd"),
            )
            .where(Job.created_at >= since)
            .group_by("date")
            .order_by("date")
        )
        if user_ids is not None:
            q = q.where(Job.user_id.in_(user_ids))
        elif user_id is not None:
            q = q.where(Job.user_id == user_id)

        rows = {row.date: row for row in (await db.execute(q))}

        output = []
        for i in range(days):
            d = (since + timedelta(days=i)).strftime("%Y-%m-%d")
            row = rows.get(d)
            output.append({
                "date": d,
                "total": row.total if row else 0,
                "completed": row.completed if row else 0,
                "failed": row.failed if row else 0,
                "cost_usd": round(float(row.cost_usd or 0), 6) if row else 0.0,
            })
        return output

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    async def _log_event(
        self,
        db: AsyncSession,
        job_id: Optional[str],
        event_type: EventType,
        message: str,
        extra: Optional[Dict] = None,
    ) -> None:
        db.add(Event(
            job_id=job_id,
            event_type=event_type.value,
            message=message,
            extra=extra,
            created_at=datetime.utcnow(),
        ))


# Module-level singleton
job_manager = JobManager()

# ---------------------------------------------------------------------------
# Backwards-compatibility re-exports (used by tests and old call sites)
# ---------------------------------------------------------------------------
from app.db.models import Job as ConversionJob  # noqa: E402, F401
