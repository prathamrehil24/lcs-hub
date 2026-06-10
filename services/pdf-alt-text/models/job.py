from pydantic import BaseModel, Field
from typing import Optional, Dict, Any
from enum import Enum
from datetime import datetime


class JobStatus(str, Enum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"


class JobType(str, Enum):
    standard = "standard"
    bilingual = "bilingual"
    s3_batch = "s3_batch"
    from_upload = "from_upload"


class JobSummary(BaseModel):
    job_id: str
    job_type: JobType
    status: JobStatus
    created_at: datetime
    updated_at: datetime
    chapter_name: Optional[str] = None
    images_count: Optional[int] = None
    error: Optional[str] = None


class JobDetail(JobSummary):
    result: Optional[Dict[str, Any]] = None
    excel_filename: Optional[str] = None
    json_filename: Optional[str] = None
    zip_filename: Optional[str] = None
    total_pdfs: Optional[int] = None
    logs: list[str] = Field(default_factory=list)
