"""
Job store — tracks background processing jobs in memory.
"""
import uuid
from datetime import datetime, timezone
from typing import Dict, Optional, List

from models.job import JobDetail, JobStatus, JobType


_jobs: Dict[str, JobDetail] = {}


def create_job(job_type: JobType, chapter_name: Optional[str] = None) -> JobDetail:
    now = datetime.now(timezone.utc)
    job = JobDetail(
        job_id=str(uuid.uuid4()),
        job_type=job_type,
        status=JobStatus.pending,
        created_at=now,
        updated_at=now,
        chapter_name=chapter_name,
    )
    _jobs[job.job_id] = job
    return job


def get_job(job_id: str) -> Optional[JobDetail]:
    return _jobs.get(job_id)


def list_jobs() -> List[JobDetail]:
    return sorted(_jobs.values(), key=lambda j: j.created_at, reverse=True)


def update_job(job_id: str, **kwargs) -> Optional[JobDetail]:
    job = _jobs.get(job_id)
    if job is None:
        return None
    kwargs["updated_at"] = datetime.now(timezone.utc)
    updated = job.model_copy(update=kwargs)
    _jobs[job_id] = updated
    return updated


def append_log(job_id: str, message: str) -> None:
    job = _jobs.get(job_id)
    if job:
        new_logs = list(job.logs) + [message]
        _jobs[job_id] = job.model_copy(update={"logs": new_logs, "updated_at": datetime.now(timezone.utc)})


def delete_job(job_id: str) -> bool:
    if job_id in _jobs:
        del _jobs[job_id]
        return True
    return False

