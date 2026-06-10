# Session 19 Changes — Soft Delete, Real-Time Progress, Model Fix, Resume/Retry

**Date**: 16 May 2026  
**Status**: ✅ COMPLETE

---

## Summary

Five independent feature areas were addressed in this session:

1. **Soft delete** — deleted jobs are preserved in DB for spend tracking
2. **Deleted jobs pagination** — Activity page lists deleted jobs with prev/next paging
3. **Real-time pipeline progress fix** — stages and % now update live during a run
4. **Model display fix** — running jobs showed wrong model name
5. **Resume / Retry same job** — no longer creates a new job; resets and re-runs in-place

---

## 1. Soft Delete (preserve DB record on deletion)

### Problem
Deleting a job removed the database row entirely. This meant the spend shown on the Activity dashboard excluded jobs that were run and then deleted, under-reporting lifetime cost.

### Solution
Replace hard-delete with soft-delete: set `deleted_at` timestamp, remove files from disk, keep DB row.

### Backend changes

**`backend/app/db/models.py`**
- Added `JOB_DELETED = "job_deleted"` to `EventType` enum
- Added `deleted_at: Mapped[Optional[datetime]]` column to `Job` model (nullable, indexed)

**`backend/app/main.py`**
- Added `from sqlalchemy import text` import
- Added inline migration block in `lifespan` to `ALTER TABLE jobs ADD COLUMN deleted_at DATETIME` — silently ignored if column already exists (safe for existing databases)

**`backend/app/services/job_manager.py`**
- `cleanup_job` — now sets `job.deleted_at = now()` instead of `db.delete(job)`; files are still removed from disk; logs `JOB_DELETED` event
- `get_all_jobs` — added `.where(Job.deleted_at.is_(None))` to hide deleted jobs from the main list
- `find_completed_by_filename_and_size` — also excludes deleted jobs from duplicate detection
- `get_daily_stats` — returns two new fields: `deleted_count` and `deleted_spend_usd`; `spend_all_time_usd` covers ALL jobs (active + deleted) since it queries without a deleted_at filter
- Added `get_deleted_jobs(db, limit, offset)` — returns a page of soft-deleted rows, newest first, with total count

**`backend/app/api/endpoints/activity.py`**
- Added `GET /api/activity/deleted-jobs?limit=20&offset=0` endpoint returning paginated response:
  ```json
  { "total": 247, "limit": 20, "offset": 0, "items": [...] }
  ```
  Max page size capped at 100.

### Frontend changes

**`frontend/src/types/api.ts`**
- `ActivityStats` — added `deleted_count?: number` and `deleted_spend_usd?: number`
- Added `DeletedJobSummary` interface
- Added `DeletedJobsPage` interface (wraps items + pagination metadata)

**`frontend/src/services/api.ts`**
- Added `getDeletedJobs(limit, offset): Promise<DeletedJobsPage>` method

**`frontend/src/pages/Activity.tsx`**
- "Spend (all time)" KPI footnote now shows `· incl. deleted` (with tooltip showing deleted count and spend) when deleted jobs exist
- Added **Deleted jobs** card below the activity grid — shows filename, job ID, status badge, cost, tokens, model, deleted-at timestamp
- Pagination controls (Prev / Next with record range counter) appear in the card header when total > 20

---

## 2. Real-Time Pipeline Progress Fix

### Problem
Progress percentage stayed at 0% until the job completed, then jumped directly to 100%. Pipeline stage rows in the drawer showed `—` (pending) throughout the run instead of updating to Running / Completed as each stage finished.

### Root cause
The previous approach used `asyncio.sleep(0)` to yield between stages and a separate `_drain_progress` consumer task to write DB updates. `asyncio.sleep(0)` only suspends for **one event loop tick**, but the consumer needed ~6 async operations per event (open session → `get_job` → `complete_stage` → `start_stage` → `update_job_status` → commit). The next pipeline stage started before the consumer finished, so all intermediate stage/progress writes arrived after the job was already marked COMPLETED.

### Fix

**`backend/app/pipeline/orchestrator.py`**
- `_fire_progress` changed from `def` to `async def`; now awaits the callback if it returns a coroutine
- All 6 stage methods now `await self._fire_progress(...)` — DB write completes before the next stage begins
- All `await asyncio.sleep(0)` calls removed (no longer needed)
- Added end-of-stage progress fires: parse→20%, normalize→35%, transform→80%, enrich→84%
- Cache-hit classify path now fires at 60% before returning
- `_on_batch` (per-batch classify progress) made `async def` so batch updates also commit before the next batch

**`backend/app/pipeline/classifier.py`**
- `on_progress` call in `classify_with_semaphore` now checks `asyncio.iscoroutine(r)` and `await`s it, in both the checkpoint fast-path and the API slow-path

**`backend/app/api/endpoints/conversion.py`**
- Removed `progress_queue`, `_drain_progress` task, `consumer`, `_stop_consumer` entirely
- Replaced with a single `async def on_progress(stage, progress, detail)` that opens a fresh DB session, completes the previous stage, starts the new stage, and commits — all inline before the orchestrator proceeds
- Removed all `await _stop_consumer()` calls

### Result
Each stage transition is now a synchronous committed DB write from the pipeline's perspective. The frontend's 1.2 s polling picks up accurate stage statuses (PENDING → RUNNING → COMPLETED) and progress percentages as the job moves through the pipeline.

---

## 3. Model Display Fix

### Problem
Jobs showed "Claude Sonnet 4.6 / Anthropic" in the model column while running or paused, even though `gpt-5-mini` was configured as the default.

### Root cause — two bugs
1. `create_job` was called without `model`/`model_provider` so those fields were `NULL` until the job completed
2. `toUIJob` in the frontend had `r.model ?? 'claude-sonnet-4-6'` as a hardcoded fallback

### Fix

**`backend/app/api/endpoints/conversion.py`**
- Both `convert_file` and `retry_job` now pass `model=settings.ai_model` and `model_provider` at job creation time so the correct model is visible immediately in queued/running/paused state

**`frontend/src/types/api.ts`**
- Changed fallback in `toUIJob`: `r.model ?? 'claude-sonnet-4-6'` → `r.model ?? 'gpt-5-mini'`

---

## 4. Resume Paused Jobs (UI)

### Problem
Stopped/paused jobs had no action button — no way to restart them from the job list or the detail drawer.

### Fix

**`frontend/src/pages/JobsList.tsx`**
- Added Resume button (▶ play icon) in the table actions column for `paused` status jobs

**`frontend/src/components/JobDrawer.tsx`**
- Added "Resume" button in the drawer header for `paused` status jobs

Both call `onRetry(job.id)` which routes to the same reset-and-rerun backend endpoint.

---

## 5. Resume / Retry Same Job In-Place

### Problem
Clicking Retry or Resume called `/retry/{job_id}` which created a **new job** with a new ID. The original job stayed in the list as failed/paused, and a second row appeared as a new job — confusing and polluting the job list.

### Fix

**`backend/app/db/models.py`**
- Added `JOB_RESTARTED = "job_restarted"` to `EventType` enum

**`backend/app/services/job_manager.py`**
- Added `reset_job_for_rerun(db, job_id)` method:
  - Resets `status → QUEUED`, `progress → 0`
  - Clears `current_stage`, `stage_detail`, `error_message`, `output_filename`, `started_at`, `completed_at`, token and cost fields
  - Resets all 6 `job_stages` rows to `PENDING` (clears `started_at`, `completed_at`, `duration_ms`, `error_message`)
  - Logs a `JOB_RESTARTED` event
  - Preserves `job_id`, `input_filename`, `input_file_size`, `model`, creation timestamp

**`backend/app/api/endpoints/conversion.py`**  
`POST /api/retry/{job_id}` rewritten:
- Finds the original uploaded file on disk (still present from first run)
- Calls `reset_job_for_rerun` to wipe the job's state in-place
- Re-enqueues the **same** `job_id` to `_job_queue`
- Returns the same `job_id` in the response
- Classification cache is reused automatically (same file → same SHA256 → same cache key)

**`frontend/src/App.tsx`**
- Toast changed from "Retry started" → "Job restarted"

### Result
Clicking Resume or Retry:
- Resets the existing row in the list (no new row appears)
- The same job ID progresses from QUEUED through all stages again
- Classification is skipped from cache → restart is fast

---

## Files Modified (Session 19)

### Backend
| File | Change |
|---|---|
| `app/db/models.py` | `deleted_at` column on `Job`; `JOB_DELETED` and `JOB_RESTARTED` event types |
| `app/main.py` | Inline migration for `deleted_at`; `from sqlalchemy import text` |
| `app/services/job_manager.py` | Soft-delete `cleanup_job`; `get_deleted_jobs`; `reset_job_for_rerun`; updated `get_all_jobs` / `find_completed_by_filename_and_size` / `get_daily_stats` |
| `app/api/endpoints/activity.py` | `GET /api/activity/deleted-jobs` paginated endpoint |
| `app/api/endpoints/conversion.py` | `retry_job` rewritten (reset in-place); `on_progress` direct async; model set at creation |
| `app/pipeline/orchestrator.py` | `_fire_progress` async + awaited; `asyncio.sleep(0)` removed; end-of-stage fires added |
| `app/pipeline/classifier.py` | `on_progress` awaited in `classify_with_semaphore` |

### Frontend
| File | Change |
|---|---|
| `src/types/api.ts` | `ActivityStats` new fields; `DeletedJobSummary`; `DeletedJobsPage`; `toUIJob` model fallback fix |
| `src/services/api.ts` | `getDeletedJobs(limit, offset)` method |
| `src/pages/Activity.tsx` | Deleted jobs card + pagination; spend footnote |
| `src/pages/JobsList.tsx` | Resume button for paused jobs |
| `src/components/JobDrawer.tsx` | Resume button for paused jobs |
| `src/App.tsx` | Toast message for retry/resume |

---

## API Changes

| Endpoint | Change |
|---|---|
| `DELETE /api/jobs/{job_id}` | Now soft-deletes (sets `deleted_at`); files removed from disk |
| `POST /api/retry/{job_id}` | Resets existing job in-place; no longer creates a new job |
| `GET /api/activity/deleted-jobs` | New — paginated list of soft-deleted jobs |
| `GET /api/activity/stats` | Now returns `deleted_count` and `deleted_spend_usd` |

---

## Testing Notes

- Restart server after this session to apply the inline `deleted_at` migration
- Existing jobs with no `deleted_at` will be treated as active (NULL = not deleted)
- Classification cache is preserved across retries/resumes — only re-classifies if cache is missing
