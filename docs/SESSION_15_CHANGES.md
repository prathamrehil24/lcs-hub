# Session 15 — 15 May 2026 (SQLite Database Setup — Async Job Store, Stage Tracking & Activity Dashboard)

**Date**: 15 May 2026  
**Status**: ✅ COMPLETE — 181 tests pass, 0 failures

---

## Overview

Replaced the in-memory + JSON-file job store with a proper async SQLite database backed by SQLAlchemy 2.x, `aiosqlite`, and Alembic. The new store tracks per-stage progress, emits a structured event log, and exposes an activity dashboard API. All existing endpoints remain backward-compatible.

**Stack**: SQLite + SQLAlchemy 2.x async + `aiosqlite` + Alembic migrations

---

## DB Schema

### Table 1: `jobs`

One row per conversion job.

| Field | Type | Notes |
|-------|------|-------|
| `job_id` | TEXT PK | UUID string |
| `status` | TEXT | `JobStatus` enum |
| `progress` | REAL | 0–100 |
| `current_stage` | TEXT | Stage name string |
| `stage_detail` | TEXT | Human-readable detail |
| `input_filename` | TEXT | Original upload filename |
| `input_file_size` | INTEGER | Bytes |
| `input_file_type` | TEXT | MIME type or extension |
| `output_filename` | TEXT | Generated output filename |
| `model` | TEXT | Model ID used |
| `model_provider` | TEXT | Provider name |
| `input_tokens` | INTEGER | Total input tokens consumed |
| `output_tokens` | INTEGER | Total output tokens produced |
| `total_tokens` | INTEGER | Sum of input + output |
| `cost_usd` | REAL | Estimated USD cost |
| `statistics` | JSON | Arbitrary pipeline stats blob |
| `validation_enabled` | BOOLEAN | Whether Stage 6 ran |
| `error_message` | TEXT | Error detail if FAILED |
| `created_at` | DATETIME | Row creation time |
| `updated_at` | DATETIME | Last update time |
| `started_at` | DATETIME | Processing start time |
| `completed_at` | DATETIME | Completion time |

### Table 2: `job_stages`

One row per pipeline stage per job (6 rows pre-created in PENDING state when a job is created).

| Field | Type | Notes |
|-------|------|-------|
| `id` | INTEGER PK | Auto-increment |
| `job_id` | TEXT FK | References `jobs.job_id` |
| `stage_number` | INTEGER | 1–6 |
| `stage_name` | TEXT | Stage identifier |
| `stage_description` | TEXT | Human-readable label |
| `status` | TEXT | `StageStatus` enum |
| `duration_ms` | INTEGER | Wall-clock ms (set on completion) |
| `error_message` | TEXT | Error detail if stage failed |
| `started_at` | DATETIME | Stage start time |
| `completed_at` | DATETIME | Stage completion time |

### Table 3: `events`

Append-only activity log. Populated automatically on job and stage state changes.

| Field | Type | Notes |
|-------|------|-------|
| `id` | INTEGER PK | Auto-increment |
| `job_id` | TEXT FK | References `jobs.job_id`; nullable for system events |
| `event_type` | TEXT | `EventType` enum |
| `message` | TEXT | Human-readable event description |
| `extra` | JSON | Arbitrary extra payload |
| `created_at` | DATETIME | Event timestamp |

---

## New Files

| File | Purpose |
|------|---------|
| `app/db/__init__.py` | Package exports for `Base`, `AsyncSessionLocal`, `get_db`, ORM models, enums, `PIPELINE_STAGES` |
| `app/db/base.py` | SQLAlchemy `DeclarativeBase` |
| `app/db/session.py` | Async engine (`sqlite+aiosqlite:///cache/icc_jobs.db`), `AsyncSessionLocal`, `get_db` FastAPI dependency |
| `app/db/models.py` | ORM tables (`Job`, `JobStage`, `Event`) and enums (`JobStatus`, `StageStatus`, `EventType`) plus `PIPELINE_STAGES` constant |
| `app/api/endpoints/activity.py` | Two new activity dashboard endpoints (see below) |
| `alembic.ini` | Alembic configuration pointing at the async engine |
| `alembic/env.py` | Alembic env using async engine + `render_as_batch=True` for SQLite ALTER support |
| `alembic/versions/ba2f…_initial_schema.py` | Initial schema migration creating all 3 tables |
| `pytest.ini` | Sets `asyncio_mode = auto` (required for pytest-asyncio async tests) |
| `docs/SESSION_15_CHANGES.md` | This file |

---

## Modified Files

| File | Change |
|------|--------|
| `app/services/job_manager.py` | Fully rewritten as async DB-backed service; all methods now coroutines accepting `db: AsyncSession`; adds `create_job`, `get_job`, `update_job_status`, `start_stage`, `complete_stage`, `cleanup_job`, `get_daily_stats`, `get_recent_events`; backward-compat re-export `ConversionJob = Job` |
| `app/api/endpoints/conversion.py` | All endpoints inject `db: AsyncSession = Depends(get_db)`; `JobStatusResponse` gains `input_file_size`, `input_file_type`, `model`, `model_provider`, `input_tokens`, `output_tokens`, `total_tokens`, `cost_usd`, `stages: List[StageResponse]`; new `StageResponse` Pydantic model; new `GET /api/jobs` endpoint; background task writes token/cost data back to DB; `process_conversion` uses `AsyncSessionLocal` directly (background task context) |
| `app/main.py` | Imports and registers `activity` router; lifespan calls `Base.metadata.create_all` on startup and `engine.dispose()` on shutdown |
| `tests/unit/test_api.py` | `mock_job` fixture uses `Mock(spec=Job)` with all new fields; all `job_manager` mocks use `AsyncMock`; `get_db` dependency overridden with mock session; new `TestJobManagerDB` class with 6 async integration tests against real in-memory SQLite |

---

## New API Endpoints

### `GET /api/activity/stats`

Returns aggregated dashboard statistics:

```json
{
  "jobs_today": 12,
  "success_rate": 91.7,
  "avg_conversion_seconds": 34.2,
  "spend_all_time_usd": 1.84,
  "total_tokens_all_time": 1240000
}
```

### `GET /api/activity/events?limit=50&job_id=<uuid>`

Returns the event log (most recent first). `job_id` is optional — omit to retrieve system-wide events.

```json
[
  {
    "id": 42,
    "job_id": "abc-123",
    "event_type": "STAGE_COMPLETED",
    "message": "Stage 3 classification completed in 18 204 ms",
    "extra": {"stage_number": 3, "duration_ms": 18204},
    "created_at": "2026-05-15T10:33:07"
  }
]
```

### `GET /api/jobs`

Returns all jobs (for job list UI), ordered by `created_at` descending.

---

## Migration Instructions

### First-time setup

```bash
cd backend
alembic upgrade head
```

This creates `cache/icc_jobs.db` with all 3 tables.

### Subsequent schema changes

```bash
alembic revision --autogenerate -m "describe_change"
alembic upgrade head
```

### Cold-start fallback

`app/main.py` calls `Base.metadata.create_all` on startup, so the database is also created automatically without running Alembic (useful in development and CI).

---

## Test Changes

| What changed | Detail |
|-------------|--------|
| `pytest.ini` added | `asyncio_mode = auto` enables `async def` test functions without manual event-loop setup |
| `mock_job` fixture updated | Now uses `Mock(spec=Job)` with all DB-backed fields (`input_file_size`, `input_file_type`, `model`, `model_provider`, token/cost fields) |
| All `job_manager` mocks | Converted to `AsyncMock` to match async coroutine signatures |
| `get_db` dependency | Overridden in test client with a mock `AsyncSession` so unit tests do not touch disk |
| `TestJobManagerDB` class (new) | 6 async integration tests against a real in-memory SQLite database: job creation, 6 stage rows pre-created, `update_job_status`, `start_stage`/`complete_stage`, `get_daily_stats`, event log population |

### Test Count

| Point | Tests |
|-------|-------|
| Session 14 end | 179 pass, 0 fail |
| After Session 15 changes | **181 pass, 0 fail** |

---

## Impact

- **Persistence**: Jobs survive server restarts. No data loss on crash.
- **Stage visibility**: Each of the 6 pipeline stages has its own row with start time, duration, and status — ready for a per-stage progress bar in the UI.
- **Activity dashboard**: `/api/activity/stats` and `/api/activity/events` provide live feed data without any frontend polling hacks.
- **Cost tracking**: `input_tokens`, `output_tokens`, `total_tokens`, and `cost_usd` are stored on the job row and returned in every status response.
- **Backward compatibility**: `ConversionJob = Job` re-export keeps all pre-existing import paths working. `JobStatusResponse` fields are additive (no removals).

---

**Session 15 — 15 May 2026**
