# Session 16 — 15 May 2026 (API Integration Fixes, Real-Time Progress, Stop/Delete)

**Date**: 15 May 2026  
**Status**: ✅ COMPLETE — TypeScript build clean, backend syntax valid, 0 errors

---

## Overview

Two rounds of fixes after the Session 15b frontend redesign was wired to the real backend:

**Round A** — Backend connectivity bugs (server not responding, MissingGreenlet errors, SQLAlchemy missing from dependencies).  
**Round B** — Real-time per-stage progress (queue+consumer architecture), Stop/Cancel endpoint, Delete with disk cleanup, two-click confirmation UI, adaptive frontend polling.

---

## Round A: Backend Connectivity & API Fixes

### Problem 1 — Missing Python dependencies

`sqlalchemy`, `aiosqlite`, and `alembic` were used throughout the backend but not listed in `pyproject.toml`. The backend's uvicorn worker crashed on import, leaving the parent process accepting TCP connections but never responding.

**Fix** — `pyproject.toml`:
```toml
# Database
sqlalchemy = {extras = ["asyncio"], version = "^2.0.0"}
aiosqlite = "^0.20.0"
alembic = "^1.13.0"
```

---

### Problem 2 — `MissingGreenlet: greenlet_spawn has not been called`

`GET /api/jobs` timed out; `GET /api/activity/stats` returned 500. Root cause: accessing `job.stages` relationship outside an async greenlet context.

**Fix** — `backend/app/services/job_manager.py` — `get_all_jobs`:
```python
result = await db.execute(
    select(Job)
    .options(selectinload(Job.stages))   # ← added
    .order_by(Job.created_at.desc())
)
```

---

### Problem 3 — `App.tsx` TypeScript build error

`JobDrawer` call still passed `onResume`/`onPause` props after those handlers were removed. Caused compile error: "Cannot find name 'handleResume'".

**Fix** — `frontend/src/App.tsx`:
```tsx
<JobDrawer
  job={openJob}
  onClose={() => setOpenId(null)}
  onStop={handleStop}      // was onResume
  onDelete={handleDelete}  // was onPause
  onRetry={handleRetry}
  onDownload={handleDownload}
/>
```

---

## Round B: Real-Time Progress, Stop & Delete

### Root Cause Analysis — Progress stuck at 0

The original `_async_progress` function used `loop.create_task(...)` (fire-and-forget) to update the DB from the sync progress callback. This had two fatal flaws:

1. **SQLite write-lock contention** — each `create_task` opened its own `AsyncSessionLocal` session; concurrent sessions competed for the SQLite write lock and failed silently (no `try/except` around DB calls).

2. **Race condition on synchronous stages** — parse, normalize, transform, enrich, and validate stages are all synchronous (no internal `await`). Their `create_task` calls were only scheduled, never actually executed, until after `convert_file` returned. By then, `process_conversion` had already set `JobStatus.COMPLETED`, and the terminal-state guard in `_async_progress` blocked all pending tasks from running. Result: all 6 stages remained `PENDING` in the DB for the lifetime of the job.

---

### Fix 1 — Queue + Serial Consumer (`conversion.py`)

Replaced fire-and-forget with a **queue + single consumer** pattern local to each `process_conversion` call:

```python
progress_queue: asyncio.Queue = asyncio.Queue()
active_stage: Dict[str, int] = {"num": 0}

async def _drain_progress() -> None:
    while True:
        item = await progress_queue.get()
        if item is None:      # sentinel
            break
        stage, prog, detail = item
        try:
            async with AsyncSessionLocal() as pdb:
                job_check = await job_manager.get_job(pdb, job_id)
                if not job_check or job_check.status in (
                    JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.INTERRUPTED
                ):
                    continue
                # Stage transition: complete prev, start new
                new_num = next(
                    (n for p, n in _STAGE_PREFIX_TO_NUM.items()
                     if stage.lower().startswith(p)), 0
                )
                prev_num = active_stage["num"]
                if new_num > 0 and new_num != prev_num:
                    if prev_num > 0:
                        await job_manager.complete_stage(pdb, job_id, prev_num)
                    await job_manager.start_stage(pdb, job_id, new_num)
                    active_stage["num"] = new_num
                await job_manager.update_job_status(
                    pdb, job_id, JobStatus.PROCESSING,
                    progress=prog, current_stage=stage, stage_detail=detail,
                )
        except Exception as exc:
            logger.warning(f"[{job_id}] progress update error: {exc}")

consumer = asyncio.create_task(_drain_progress())
```

Key properties:
- **One write at a time** — no lock contention
- **Queue is drained before COMPLETED is set** — `await _stop_consumer()` blocks until all events are processed
- **All 6 stages guaranteed** — queue processes all stage transitions before the final status update
- **Per-job isolation** — `active_stage` is a local dict, not a module global; multiple concurrent jobs don't interfere
- **Removed** `_async_progress` function and `_job_active_stage` global

---

### Fix 2 — Cooperative Yield Points (`orchestrator.py`)

The synchronous stages (parse, normalize, transform, enrich) needed to yield control to the consumer task between stages. Added `await asyncio.sleep(0)` at the end of each:

```python
# _parse_stage, _normalize_stage, _transform_stage, _enrich_stage
logger.info(f"[{state['job_id']}] Parse stage complete")
await asyncio.sleep(0)   # yield so progress consumer updates DB
return state
```

Effect: each stage's DB update fires **before** the next stage begins. The frontend polls and sees each stage turn green in real time.

Also added `import asyncio` to `orchestrator.py` (was missing).

---

### Fix 3 — Stop/Cancel Endpoint

New endpoint `POST /api/cancel/{job_id}` cancels the running asyncio task or marks the job INTERRUPTED if it is not in-flight:

```python
@router.post("/cancel/{job_id}")
async def cancel_job(job_id: str, db: AsyncSession = Depends(get_db)):
    task = _running_tasks.get(job_id)
    if task and not task.done():
        task.cancel()
        return {"message": f"Job {job_id} is being stopped."}
    job = await job_manager.get_job(db, job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    if job.status not in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.INTERRUPTED):
        await job_manager.update_job_status(
            db, job_id, JobStatus.INTERRUPTED,
            error_message="Job was stopped by user.",
        )
    return {"message": f"Job {job_id} stopped."}
```

`CancelledError` handling in `process_conversion`: drains the queue, closes the active stage with `error_message="Cancelled"`, marks job INTERRUPTED, then re-raises.

Frontend wiring (`services/api.ts`):
```typescript
async cancelJob(jobId: string): Promise<void> {
  await this.client.post(`/cancel/${jobId}`);
}
```

---

### Fix 4 — Delete with Disk Cleanup

`DELETE /api/jobs/{job_id}` cancels any running task first, then delegates to `job_manager.cleanup_job(db, job_id)` which:
1. Removes `uploads/{job_id}_*.xml`
2. Removes `outputs/{job_id}_converted.xml`
3. Deletes the DB row (cascade deletes `job_stages` and `events` rows)

Two-click inline confirmation UI — no modal required:

**In `JobsList.tsx`** (`DeleteBtn` component):
```tsx
// First click: show "Delete?" + Cancel buttons
// Second click: call onDelete(jobId)
```

**In `JobDrawer.tsx`** (`DrawerDeleteBtn` component):
```tsx
// Same two-step pattern; also calls onClose() after confirmed delete
```

---

### Fix 5 — Adaptive Polling (`useJobPolling.ts`)

Replaced fixed 4s interval with dynamic scheduling:

```typescript
const POLL_ACTIVE = 1200;  // ms — when any job is running/queued
const POLL_IDLE   = 5000;  // ms — when all jobs are at rest
```

After each fetch, `reschedule()` checks `jobs.some(j => j.status === 'running' || j.status === 'queued')` and sets the next interval accordingly. Result: the frontend sees per-stage updates within ~1–2 s during active conversions; idles at 5 s when nothing is running.

---

### Fix 6 — Stage Pips from DB Statuses (`JobTableParts.tsx`)

Updated `ProgressCell` stage pips to read actual DB `job.stages[i].status` before falling back to index-based inference:

```tsx
const dbStage = job.stages?.[i];
let cls = '';
if (dbStage) {
  if (dbStage.status === 'completed') cls = 'done';
  else if (dbStage.status === 'running') cls = 'running';
  else if (dbStage.status === 'failed') cls = 'failed';
}
if (!cls) {
  // fallback: infer from currentStageIndex + job.status
}
```

Effect: as each DB stage moves through RUNNING → COMPLETED, its pip turns green in the next poll, giving the user a live 6-pip progress track.

---

## Files Changed

### Backend

| File | Change |
|------|--------|
| `pyproject.toml` | Added `sqlalchemy[asyncio]`, `aiosqlite`, `alembic` under `# Database` |
| `app/services/job_manager.py` | Added `selectinload(Job.stages)` to `get_all_jobs` |
| `app/api/endpoints/conversion.py` | Removed `_async_progress` + `_job_active_stage` global; `process_conversion` rewritten with queue+consumer; `_stop_consumer()` helper; new `POST /api/cancel/{job_id}`; `DELETE /api/jobs/{job_id}` cancels task before delete; `asyncio.create_task` replaces `BackgroundTasks` |
| `app/pipeline/orchestrator.py` | `import asyncio` added; `await asyncio.sleep(0)` yield at end of parse, normalize, transform, enrich stages |

### Frontend

| File | Change |
|------|--------|
| `src/App.tsx` | `handleStop` (cancel) + `handleDelete` replace `handleResume`/`handlePause`; `JobDrawer` props updated |
| `src/types/api.ts` | `toUIJob` progress fix: `done` → forces `currentStageIndex=5, stageProgress=1`; `_STAGE_NAME_IDX` prefix map for fallback stage derivation |
| `src/utils/format.ts` | `totalProgress` returns `1` immediately for `done`; falls back to `job.progress/100` when no DB stages are tracked |
| `src/hooks/useJobPolling.ts` | Adaptive polling — 1.2 s active / 5 s idle; `reschedule()` after every fetch |
| `src/components/icons.tsx` | Added `Stop` (filled rect SVG) and `Trash` (trash-can SVG) icons |
| `src/components/JobTableParts.tsx` | Stage pips use DB `job.stages[i].status`; fallback to index-based inference |
| `src/components/JobDrawer.tsx` | Props: `onStop`/`onDelete` replace `onResume`/`onPause`; `DrawerDeleteBtn` two-click component |
| `src/pages/JobsList.tsx` | Props: `onStop`/`onDelete`; Stop/Delete buttons; `DeleteBtn` two-click component |
| `src/services/api.ts` | Added `cancelJob(jobId)` method → `POST /api/cancel/{jobId}` |

---

## Behaviour After Fix

| Stage | What the frontend sees |
|-------|------------------------|
| Job queued | 0%, "Waiting in queue", all pips grey |
| Parse running | 10%, pip 1 animated blue |
| Parse done, Normalize running | 25%, pip 1 green, pip 2 animated blue |
| Classify running | 40–60%, pip 3 animated blue, per-batch progress updates every ~1 s |
| Transform, Enrich, Validate | 65–100%, pips 4/5/6 green as each completes |
| Job completed | 100%, "Completed", all 6 pips green |

---

## Important Notes

- **Jobs survive browser close** — `asyncio.create_task` in FastAPI runs independently of HTTP connections; only restarting the uvicorn process cancels in-flight jobs.
- **No modal for delete** — inline two-click pattern (`DeleteBtn` / `DrawerDeleteBtn`) keeps the UI clean.
- **Classification stage is the long one** — per-batch progress events fire during classifier API calls; the consumer processes them in real time during those awaits.

---

**Session 16 — 15 May 2026**
