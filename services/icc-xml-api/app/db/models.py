"""
SQLAlchemy ORM models for LCS Hub.

Tables
------
users             — application users (super_admin / admin / user)
user_module_access — which modules each user/admin has access to
jobs              — one row per conversion job (all job-list columns)
job_stages        — one row per pipeline stage per job (Parse…Validate)
events            — append-only activity-log / event-stream rows
job_files         — file artifacts (input, output, intermediate)
"""

import enum
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    BigInteger,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    JSON,
    Boolean,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.db.base import Base


def _enum(cls, **kw):
    """Return an Enum column type that stores the Python enum's .value (lowercase),
    not its .name (uppercase). This ensures SQLAlchemy matches the lowercase values
    created in the PostgreSQL native enum by Alembic migrations."""
    return Enum(cls, values_callable=lambda obj: [e.value for e in obj], **kw)


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class UserRole(str, enum.Enum):
    SUPER_ADMIN = "super_admin"
    ADMIN       = "admin"
    USER        = "user"


class ModuleType(str, enum.Enum):
    """LCS Hub modules — one value per product tab."""
    ICC_XML        = "icc_xml"        # ICC XML v1 → v2 (existing pipeline)
    ALT_TEXT_PDF  = "alt_text_pdf"
    ALT_TEXT_EPUB = "alt_text_epub"
    ALT_TEXT_PPT  = "alt_text_ppt"


class JobStatus(str, enum.Enum):
    QUEUED      = "queued"
    PROCESSING  = "processing"
    PAUSED      = "paused"
    COMPLETED   = "completed"
    FAILED      = "failed"
    INTERRUPTED = "interrupted"


class StageStatus(str, enum.Enum):
    PENDING   = "pending"
    RUNNING   = "running"
    COMPLETED = "completed"
    FAILED    = "failed"
    SKIPPED   = "skipped"


class EventType(str, enum.Enum):
    JOB_CREATED        = "job_created"
    JOB_STARTED        = "job_started"
    JOB_PAUSED         = "job_paused"
    JOB_COMPLETED      = "job_completed"
    JOB_FAILED         = "job_failed"
    JOB_INTERRUPTED    = "job_interrupted"
    JOB_RESTARTED      = "job_restarted"
    JOB_DELETED        = "job_deleted"
    STAGE_STARTED      = "stage_started"
    STAGE_COMPLETED    = "stage_completed"
    STAGE_FAILED       = "stage_failed"
    PROGRESS_UPDATE    = "progress_update"


class FileType(str, enum.Enum):
    INPUT        = "input"
    OUTPUT       = "output"
    INTERMEDIATE = "intermediate"
    LOG          = "log"


# ---------------------------------------------------------------------------
# users
# ---------------------------------------------------------------------------

class User(Base):
    """Application user — admin or regular user."""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    username:        Mapped[str]           = mapped_column(String(64), unique=True, nullable=False, index=True)
    email:           Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    hashed_password: Mapped[str]           = mapped_column(String(256), nullable=False)
    role:            Mapped[UserRole]      = mapped_column(_enum(UserRole), nullable=False, default=UserRole.USER)
    is_active:       Mapped[bool]          = mapped_column(Boolean, nullable=False, default=True)
    spend_limit_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    created_at:    Mapped[datetime]           = mapped_column(DateTime, nullable=False, server_default=func.now())
    created_by_id: Mapped[Optional[int]]      = mapped_column(Integer, ForeignKey("users.id"), nullable=True)

    jobs: Mapped[list["Job"]] = relationship("Job", back_populates="user", foreign_keys="Job.user_id")
    module_access: Mapped[list["UserModuleAccess"]] = relationship(
        "UserModuleAccess",
        back_populates="user",
        cascade="all, delete-orphan",
        foreign_keys="UserModuleAccess.user_id",
    )

    def __repr__(self) -> str:
        return f"<User {self.username} role={self.role}>"


# ---------------------------------------------------------------------------
# user_module_access
# ---------------------------------------------------------------------------

class UserModuleAccess(Base):
    """
    Maps which LCS Hub modules an admin (or user) may access.

    super_admin always has full access (checked in code, not stored here).
    admin rows in this table define which modules the admin is scoped to.
    user rows define which modules a regular user can submit jobs against.
    """
    __tablename__ = "user_module_access"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    module: Mapped[ModuleType] = mapped_column(
        _enum(ModuleType), nullable=False,
    )
    granted_by_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True,
    )
    granted_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(),
    )

    user: Mapped["User"] = relationship("User", back_populates="module_access", foreign_keys=[user_id])

    __table_args__ = (
        UniqueConstraint("user_id", "module", name="uq_user_module"),
        Index("ix_user_module_access_user", "user_id"),
    )

    def __repr__(self) -> str:
        return f"<UserModuleAccess user={self.user_id} module={self.module}>"


# ---------------------------------------------------------------------------
# jobs
# ---------------------------------------------------------------------------

class Job(Base):
    """
    Core conversion job record.

    UI columns covered:
      INPUT     → input_filename, input_file_size, input_file_type
      JOB ID    → job_id
      STATUS    → status
      PROGRESS  → progress, current_stage, stage_detail
      TOKENS    → input_tokens, output_tokens, total_tokens
      COST      → cost_usd
      MODEL     → model, model_provider
      ACTIONS   → output_filename (download), error_message (retry hint)
    """
    __tablename__ = "jobs"

    # Primary key — internal auto-increment; job_id is the public UUID string
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # ---- Identity ----
    job_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)

    # ---- Module (LCS Hub product tab) ----
    module_type: Mapped[ModuleType] = mapped_column(
        _enum(ModuleType), nullable=False, default=ModuleType.ICC_XML, index=True
    )

    # ---- Input file ----
    input_filename: Mapped[str]  = mapped_column(String(512), nullable=False)
    input_file_size: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    input_file_type: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)   # "xml", "json", "url"

    # ---- Output file ----
    output_filename: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)

    # ---- Status / progress ----
    status: Mapped[JobStatus] = mapped_column(
        _enum(JobStatus), nullable=False, default=JobStatus.QUEUED, index=True
    )
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_stage: Mapped[Optional[str]]  = mapped_column(String(64),  nullable=True)
    stage_detail:  Mapped[Optional[str]]  = mapped_column(String(256), nullable=True)
    error_message: Mapped[Optional[str]]  = mapped_column(Text, nullable=True)

    # ---- Model / provider ----
    model:          Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    model_provider: Mapped[Optional[str]] = mapped_column(String(64),  nullable=True)

    # ---- Token / cost metrics ----
    input_tokens:  Mapped[int]   = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int]   = mapped_column(Integer, nullable=False, default=0)
    total_tokens:  Mapped[int]   = mapped_column(Integer, nullable=False, default=0)
    cost_usd:      Mapped[float] = mapped_column(Float,   nullable=False, default=0.0)

    # ---- Extra statistics JSON (transformer counts, validation summary, …) ----
    statistics: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    # ---- Owner ----
    user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True, index=True
    )

    # ---- Config flags ----
    validation_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # ---- Timestamps ----
    created_at:   Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at:   Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )
    started_at:   Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    deleted_at:   Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, index=True)

    # ---- Relationships ----
    user: Mapped[Optional["User"]] = relationship("User", back_populates="jobs", foreign_keys=[user_id])
    stages: Mapped[list["JobStage"]] = relationship(
        "JobStage", back_populates="job",
        cascade="all, delete-orphan",
        order_by="JobStage.stage_number",
    )
    events: Mapped[list["Event"]] = relationship(
        "Event", back_populates="job",
        cascade="all, delete-orphan",
        order_by="Event.created_at",
    )
    files: Mapped[list["JobFile"]] = relationship(
        "JobFile", back_populates="job",
        cascade="all, delete-orphan",
        order_by="JobFile.uploaded_at",
    )

    __table_args__ = (
        Index("ix_jobs_status_created", "status", "created_at"),
    )

    def __repr__(self) -> str:
        return f"<Job {self.job_id} status={self.status} progress={self.progress}%>"


# ---------------------------------------------------------------------------
# job_stages
# ---------------------------------------------------------------------------

# Canonical stage definitions (order, name, description) — matches the UI
PIPELINE_STAGES = [
    (1, "parse",      "Tokenize source XML/JSON and build the input AST."),
    (2, "normalize",  "Strip whitespace, unify encodings, resolve namespaces."),
    (3, "classify",   "LLM identifies content type, schema family, intent."),
    (4, "transform",  "Map source elements onto the ICC v2 schema tree."),
    (5, "enrich",     "Resolve references, attach metadata, fill gaps."),
    (6, "validate",   "Run ICC v2 XSD checks and integrity assertions."),
]


class JobStage(Base):
    """
    One row per pipeline stage per job.

    UI columns covered (detail panel → PIPELINE STAGES):
      Stage name, description, duration, status (✓ / ✗)
    """
    __tablename__ = "job_stages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    job_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("jobs.job_id", ondelete="CASCADE"),
        nullable=False, index=True,
    )

    stage_number:      Mapped[int]           = mapped_column(Integer, nullable=False)
    stage_name:        Mapped[str]           = mapped_column(String(64), nullable=False)
    stage_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    status: Mapped[StageStatus] = mapped_column(
        _enum(StageStatus), nullable=False, default=StageStatus.PENDING
    )

    duration_ms:  Mapped[Optional[int]]      = mapped_column(Integer, nullable=True)
    error_message: Mapped[Optional[str]]     = mapped_column(Text, nullable=True)
    started_at:   Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    job: Mapped["Job"] = relationship("Job", back_populates="stages")

    __table_args__ = (
        Index("ix_job_stages_job_stage", "job_id", "stage_number", unique=True),
    )

    def __repr__(self) -> str:
        return f"<JobStage {self.job_id} stage={self.stage_number}:{self.stage_name} {self.status}>"


# ---------------------------------------------------------------------------
# events
# ---------------------------------------------------------------------------

class Event(Base):
    """
    Append-only activity log.

    UI columns covered (Activity page → Event stream):
      event_type, job_id, filename (via job FK), message, metadata, created_at
    """
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    job_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("jobs.job_id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    message:    Mapped[str] = mapped_column(Text, nullable=False)

    # Flexible payload: tokens, cost, elapsed_ms, stage_name, …
    extra:   Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), index=True
    )

    job: Mapped[Optional["Job"]] = relationship("Job", back_populates="events")

    __table_args__ = (
        Index("ix_events_created", "created_at"),
    )

    def __repr__(self) -> str:
        return f"<Event {self.event_type} job={self.job_id} at={self.created_at}>"


# ---------------------------------------------------------------------------
# job_files
# ---------------------------------------------------------------------------

class JobFile(Base):
    """
    Tracks every file artifact associated with a job.

    When S3 is configured, files are uploaded and s3_key / s3_bucket are populated.
    When S3 is not configured, only local_path is meaningful.
    """
    __tablename__ = "job_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    job_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("jobs.job_id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True, index=True,
    )

    file_type: Mapped[FileType] = mapped_column(
        _enum(FileType), nullable=False, index=True,
    )
    original_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    content_type: Mapped[str] = mapped_column(String(128), nullable=False, default="application/xml")
    file_size_bytes: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)

    # S3 coordinates (populated only when S3 is enabled)
    s3_key: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    s3_bucket: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)

    # Local disk path (always populated)
    local_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)

    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(),
    )
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Relationships
    job: Mapped["Job"] = relationship("Job", back_populates="files")

    __table_args__ = (
        Index("ix_job_files_job_type", "job_id", "file_type"),
        Index("ix_job_files_user", "user_id"),
    )

    def __repr__(self) -> str:
        return f"<JobFile {self.file_type.value} job={self.job_id} s3={self.s3_key}>"
