"""full_schema

Complete LCS Hub schema — single canonical migration.
Replaces the previous two-migration chain.

Revision ID: 0001_full_schema
Revises:
Create Date: 2026-06-09
"""

from alembic import op
import sqlalchemy as sa

revision: str = "0001_full_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ------------------------------------------------------------------ enums
    userrole_enum    = sa.Enum("super_admin", "admin", "user",               name="userrole")
    moduletype_enum  = sa.Enum("icc_xml", "alt_text_pdf", "alt_text_epub", "alt_text_ppt", name="moduletype")
    jobstatus_enum   = sa.Enum("queued", "processing", "paused", "completed", "failed", "interrupted", name="jobstatus")
    stagestatus_enum = sa.Enum("pending", "running", "completed", "failed", "skipped", name="stagestatus")
    filetype_enum    = sa.Enum("input", "output", "intermediate", "log",     name="filetype")

    # ------------------------------------------------------------------ users
    op.create_table(
        "users",
        sa.Column("id",               sa.Integer(),    primary_key=True, autoincrement=True),
        sa.Column("username",         sa.String(64),   nullable=False),
        sa.Column("email",            sa.String(256),  nullable=True),
        sa.Column("hashed_password",  sa.String(256),  nullable=False),
        sa.Column("role",             userrole_enum,   nullable=False, server_default="user"),
        sa.Column("is_active",        sa.Boolean(),    nullable=False, server_default=sa.true()),
        sa.Column("spend_limit_usd",  sa.Float(),      nullable=True),
        sa.Column("created_at",       sa.DateTime(),   nullable=False, server_default=sa.func.now()),
        sa.Column("created_by_id",    sa.Integer(),    sa.ForeignKey("users.id"), nullable=True),
    )
    op.create_index("ix_users_username", "users", ["username"], unique=True)

    # -------------------------------------------------------- user_module_access
    op.create_table(
        "user_module_access",
        sa.Column("id",            sa.Integer(),       primary_key=True, autoincrement=True),
        sa.Column("user_id",       sa.Integer(),       sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("module",        moduletype_enum,    nullable=False),
        sa.Column("granted_by_id", sa.Integer(),       sa.ForeignKey("users.id"), nullable=True),
        sa.Column("granted_at",    sa.DateTime(),      nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "module", name="uq_user_module"),
    )
    op.create_index("ix_user_module_access_user", "user_module_access", ["user_id"])

    # ------------------------------------------------------------------- jobs
    op.create_table(
        "jobs",
        sa.Column("id",                 sa.Integer(),    primary_key=True, autoincrement=True),
        sa.Column("job_id",             sa.String(64),   nullable=False),
        sa.Column("module_type",        moduletype_enum, nullable=False, server_default="icc_xml"),
        sa.Column("input_filename",     sa.String(512),  nullable=False),
        sa.Column("input_file_size",    sa.BigInteger(), nullable=True),
        sa.Column("input_file_type",    sa.String(16),   nullable=True),
        sa.Column("output_filename",    sa.String(512),  nullable=True),
        sa.Column("status",             jobstatus_enum,  nullable=False, server_default="queued"),
        sa.Column("progress",           sa.Integer(),    nullable=False, server_default="0"),
        sa.Column("current_stage",      sa.String(64),   nullable=True),
        sa.Column("stage_detail",       sa.String(256),  nullable=True),
        sa.Column("error_message",      sa.Text(),       nullable=True),
        sa.Column("model",              sa.String(128),  nullable=True),
        sa.Column("model_provider",     sa.String(64),   nullable=True),
        sa.Column("input_tokens",       sa.Integer(),    nullable=False, server_default="0"),
        sa.Column("output_tokens",      sa.Integer(),    nullable=False, server_default="0"),
        sa.Column("total_tokens",       sa.Integer(),    nullable=False, server_default="0"),
        sa.Column("cost_usd",           sa.Float(),      nullable=False, server_default="0"),
        sa.Column("statistics",         sa.JSON(),       nullable=True),
        sa.Column("user_id",            sa.Integer(),    sa.ForeignKey("users.id"), nullable=True),
        sa.Column("validation_enabled", sa.Boolean(),    nullable=False, server_default=sa.true()),
        sa.Column("created_at",         sa.DateTime(),   nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at",         sa.DateTime(),   nullable=False, server_default=sa.func.now()),
        sa.Column("started_at",         sa.DateTime(),   nullable=True),
        sa.Column("completed_at",       sa.DateTime(),   nullable=True),
        sa.Column("deleted_at",         sa.DateTime(),   nullable=True),
    )
    op.create_index("ix_jobs_job_id",        "jobs", ["job_id"],             unique=True)
    op.create_index("ix_jobs_status",        "jobs", ["status"])
    op.create_index("ix_jobs_status_created","jobs", ["status", "created_at"])
    op.create_index("ix_jobs_module_type",   "jobs", ["module_type"])
    op.create_index("ix_jobs_user_id",       "jobs", ["user_id"])
    op.create_index("ix_jobs_deleted_at",    "jobs", ["deleted_at"])

    # -------------------------------------------------------------- job_stages
    op.create_table(
        "job_stages",
        sa.Column("id",                sa.Integer(),       primary_key=True, autoincrement=True),
        sa.Column("job_id",            sa.String(64),      sa.ForeignKey("jobs.job_id", ondelete="CASCADE"), nullable=False),
        sa.Column("stage_number",      sa.Integer(),       nullable=False),
        sa.Column("stage_name",        sa.String(64),      nullable=False),
        sa.Column("stage_description", sa.Text(),          nullable=True),
        sa.Column("status",            stagestatus_enum,   nullable=False, server_default="pending"),
        sa.Column("duration_ms",       sa.Integer(),       nullable=True),
        sa.Column("error_message",     sa.Text(),          nullable=True),
        sa.Column("started_at",        sa.DateTime(),      nullable=True),
        sa.Column("completed_at",      sa.DateTime(),      nullable=True),
    )
    op.create_index("ix_job_stages_job_id",    "job_stages", ["job_id"])
    op.create_index("ix_job_stages_job_stage", "job_stages", ["job_id", "stage_number"], unique=True)

    # ----------------------------------------------------------------- events
    op.create_table(
        "events",
        sa.Column("id",         sa.Integer(),   primary_key=True, autoincrement=True),
        sa.Column("job_id",     sa.String(64),  sa.ForeignKey("jobs.job_id", ondelete="SET NULL"), nullable=True),
        sa.Column("event_type", sa.String(64),  nullable=False),
        sa.Column("message",    sa.Text(),      nullable=False),
        sa.Column("extra",      sa.JSON(),      nullable=True),
        sa.Column("created_at", sa.DateTime(),  nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_events_job_id",     "events", ["job_id"])
    op.create_index("ix_events_event_type", "events", ["event_type"])
    op.create_index("ix_events_created_at", "events", ["created_at"])
    op.create_index("ix_events_created",    "events", ["created_at"])

    # --------------------------------------------------------------- job_files
    op.create_table(
        "job_files",
        sa.Column("id",                sa.Integer(),    primary_key=True, autoincrement=True),
        sa.Column("job_id",            sa.String(64),   sa.ForeignKey("jobs.job_id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id",           sa.Integer(),    sa.ForeignKey("users.id"), nullable=True),
        sa.Column("file_type",         filetype_enum,   nullable=False),
        sa.Column("original_filename", sa.String(512),  nullable=False),
        sa.Column("content_type",      sa.String(128),  nullable=False, server_default="application/xml"),
        sa.Column("file_size_bytes",   sa.BigInteger(), nullable=True),
        sa.Column("s3_key",            sa.String(1024), nullable=True),
        sa.Column("s3_bucket",         sa.String(256),  nullable=True),
        sa.Column("local_path",        sa.String(1024), nullable=True),
        sa.Column("uploaded_at",       sa.DateTime(),   nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at",        sa.DateTime(),   nullable=True),
    )
    op.create_index("ix_job_files_job_id",   "job_files", ["job_id"])
    op.create_index("ix_job_files_user_id",  "job_files", ["user_id"])
    op.create_index("ix_job_files_job_type", "job_files", ["job_id", "file_type"])
    op.create_index("ix_job_files_user",     "job_files", ["user_id"])


def downgrade() -> None:
    op.drop_table("job_files")
    op.drop_table("events")
    op.drop_table("job_stages")
    op.drop_table("jobs")
    op.drop_table("user_module_access")
    op.drop_table("users")
    for name in ("filetype", "stagestatus", "jobstatus", "moduletype", "userrole"):
        sa.Enum(name=name).drop(op.get_bind(), checkfirst=True)
