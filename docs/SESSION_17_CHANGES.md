# Session 17 — 15 May 2026 (Token Tracking, Sequential Queue, GPT-5 Mini Default)

**Date**: 15 May 2026  
**Status**: ✅ COMPLETE — TypeScript build clean (0 errors), backend config updated

---

## Overview

Three improvements on top of the Session 16 real-time progress work:

1. **Token tracking** — input/output token counts were always 0 in the UI; root cause was a 3-layer bug chain through classifier → cost_tracker → conversion endpoint.
2. **Sequential job queue** — multiple jobs submitted together all started immediately and fought for the SQLite write lock; replaced with a module-level FIFO queue so only one job runs at a time.
3. **GPT-5 Mini as default model** — the model was already in the cost tracker's pricing table but not offered in the UI or used by the backend by default.

---

## Fix 1 — Token Tracking (3-Layer Bug Chain)

### Layer 1 — `backend/app/pipeline/classifier.py`

The classifier called the AI API many times (one per batch) but only accumulated `total_tokens_used`. Input and output tokens were never tracked separately.

**Before**:
```python
# __init__ — no input/output counters
self.total_tokens_used = 0

# per API call:
self.total_tokens_used += usage.total_tokens
```

**After**:
```python
# __init__
self.total_input_tokens = 0
self.total_output_tokens = 0
self.total_tokens_used = 0

# per API call:
self.total_input_tokens  += input_tokens
self.total_output_tokens += output_tokens
self.total_tokens_used   += total_tokens

# get_statistics() now includes:
"total_input_tokens":  self.total_input_tokens,
"total_output_tokens": self.total_output_tokens,
```

---

### Layer 2 — `backend/app/utils/cost_tracker.py`

`calculate_cost()` only produced a `"total"` key in `cost_report["tokens"]`. The conversion endpoint later tried to read `"input"` and `"output"` but got `None`.

**Before**:
```python
"tokens": {
    "total": total_tokens,
    ...
}
```

**After**:
```python
input_tokens  = classifier_stats.get("total_input_tokens", 0)
output_tokens = classifier_stats.get("total_output_tokens", 0)
total_tokens  = classifier_stats.get("total_tokens_used", 0) or (input_tokens + output_tokens)

"tokens": {
    "input":  input_tokens,
    "output": output_tokens,
    "total":  total_tokens,
    ...
}
```

---

### Layer 3 — `backend/app/api/endpoints/conversion.py`

The endpoint read `cost_report["tokens"]["input"]` and `["output"]` which were missing (returning `None`, stored as 0 in the DB).

**Fix**: No code change required at this layer once layers 1 and 2 were fixed — the keys now exist and the existing read logic works correctly.

---

### Result

After this fix:
- Input and output tokens are individually tracked per classifier API call
- Both are accumulated across all batches for the full job
- The DB stores `input_tokens` and `output_tokens` correctly
- The UI displays them in the job drawer and jobs list

---

## Fix 2 — Sequential Job Queue

### Problem

`convert_file` called `asyncio.create_task(process_conversion(...))` directly. When multiple jobs were submitted:
- All tasks started concurrently
- They all competed for the SQLite write lock
- Stage tracking for concurrent jobs was unreliable
- The queue+consumer progress architecture (added in Session 16) assumes single-job serialism

### Solution

Module-level FIFO queue with a single long-lived worker task:

```python
_job_queue: asyncio.Queue = asyncio.Queue()
_queue_worker_task: Optional[asyncio.Task] = None

async def _queue_worker() -> None:
    """Long-lived coroutine — processes jobs one at a time from _job_queue."""
    while True:
        try:
            args = await _job_queue.get()
        except asyncio.CancelledError:
            return
        if args is None:           # sentinel — stop worker
            _job_queue.task_done()
            return
        job_id, input_path, output_path, enable_validation, use_cache = args
        # Skip cancelled jobs (may have been stopped while waiting in queue)
        async with AsyncSessionLocal() as db:
            job_check = await job_manager.get_job(db, job_id)
            if not job_check or job_check.status == JobStatus.INTERRUPTED:
                _job_queue.task_done()
                continue
        task = asyncio.create_task(
            process_conversion(job_id, input_path, output_path, enable_validation, use_cache)
        )
        _running_tasks[job_id] = task
        try:
            await task
        except Exception:
            pass
        finally:
            _running_tasks.pop(job_id, None)
            _job_queue.task_done()

def _ensure_queue_worker() -> None:
    """Start the worker task if it is not already running."""
    global _queue_worker_task
    if _queue_worker_task is None or _queue_worker_task.done():
        _queue_worker_task = asyncio.create_task(_queue_worker())
```

`convert_file` and `retry_job` now enqueue instead of spawning directly:

```python
# was: asyncio.create_task(process_conversion(...))
_job_queue.put_nowait((job_id, input_path, output_path, enable_validation, use_cache))
_ensure_queue_worker()
```

### Key properties

- **One job at a time** — next job only starts when `await task` in the worker returns
- **Auto-start** — when a job completes the worker immediately dequeues the next one
- **Cancelled jobs are skipped** — worker re-checks DB status before starting; if INTERRUPTED, it skips without touching the filesystem
- **Single DB writer** — only one `process_conversion` instance runs at a time, eliminating SQLite write contention at the job level

---

## Fix 3 — GPT-5 Mini as Default Model

GPT-5 Mini was already in the cost tracker pricing table and used in real conversions, but was missing from three places:

### `frontend/src/pages/Settings.tsx`

Added as the **first entry** in `MODELS` array so it appears at the top of the dropdown and is selected when the default is applied:

```typescript
const MODELS = [
  { id: 'gpt-5-mini', name: 'GPT-5 Mini', provider: 'OpenAI', inRate: 0.40, outRate: 1.60 },
  { id: 'claude-haiku-4-5',  name: 'Claude Haiku 4.5',  ... },
  { id: 'claude-sonnet-4-6', name: 'Claude Sonnet 4.6', ... },
  { id: 'gpt-4.1-mini',      name: 'GPT-4.1 mini',      ... },
  { id: 'gemini-2.5-pro',    name: 'Gemini 2.5 Pro',    ... },
];
```

### `frontend/src/types/api.ts`

Added to `MODELS_INFO` so `toUIJob()` can display the correct name + provider for completed jobs:

```typescript
export const MODELS_INFO: Record<string, { name: string; provider: string }> = {
  'gpt-5-mini':        { name: 'GPT-5 Mini',        provider: 'OpenAI' },
  'claude-haiku-4-5':  { name: 'Claude Haiku 4.5',  provider: 'Anthropic' },
  ...
};
```

### `frontend/src/App.tsx`

- `defaultModel` initial state: `'claude-sonnet-4-6'` → `'gpt-5-mini'`
- Optimistic job placeholder model: `{ name: 'GPT-5 Mini', provider: 'OpenAI' }`

### `backend/app/core/config.py`

The most important fix — the backend was still defaulting to `claude-4-sonnet-20250514`:

```python
# Before:
ai_model: str = Field(default="claude-4-sonnet-20250514", ...)

# After:
ai_model: str = Field(default="gpt-5-mini", ...)
```

This is the value passed to the OpenAI-compatible proxy when the classifier calls the AI API. Without this change, the frontend showed GPT-5 Mini in settings but the backend was calling Claude.

---

## Files Changed

### Backend

| File | Change |
|------|--------|
| `app/pipeline/classifier.py` | Added `total_input_tokens` / `total_output_tokens` accumulators; exposed in `get_statistics()` |
| `app/utils/cost_tracker.py` | Reads `total_input_tokens`/`total_output_tokens` from classifier stats; adds `"input"` and `"output"` keys to `cost_report["tokens"]` |
| `app/api/endpoints/conversion.py` | Added `_job_queue`, `_queue_worker_task`, `_queue_worker()`, `_ensure_queue_worker()`; `convert_file` and `retry_job` enqueue instead of spawning directly |
| `app/core/config.py` | `ai_model` default changed from `"claude-4-sonnet-20250514"` to `"gpt-5-mini"` |

### Frontend

| File | Change |
|------|--------|
| `src/pages/Settings.tsx` | `gpt-5-mini` added as first entry in `MODELS` array |
| `src/types/api.ts` | `'gpt-5-mini'` added to `MODELS_INFO` |
| `src/App.tsx` | `defaultModel` initial state → `'gpt-5-mini'`; optimistic placeholder model → GPT-5 Mini |

---

## Behaviour After Fix

| Scenario | Before | After |
|----------|--------|-------|
| Two jobs submitted back-to-back | Both start immediately; DB lock contention | Job 2 waits in queue; auto-starts when job 1 finishes |
| Stopped queued job | Gets picked up and starts even if INTERRUPTED | Worker checks status before starting; skips INTERRUPTED |
| Token display in job drawer | Always 0 / 0 | Correct input + output counts per classify run |
| Default model in Settings UI | Claude Sonnet 4.5 | GPT-5 Mini |
| Model actually used by backend | Claude (claude-4-sonnet-20250514) | GPT-5 Mini via proxy |

---

**Session 17 — 15 May 2026**
