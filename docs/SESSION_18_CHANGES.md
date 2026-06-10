# Session 18 — 16 May 2026 (Token Split Back-Calculation for Legacy Cache)

**Date**: 16 May 2026  
**Status**: ✅ COMPLETE — backend imports clean, back-calculation verified

---

## Overview

Root cause investigation of why `input_tokens` and `output_tokens` were still 0 after the Session 17 fix.

The Session 17 fix correctly added accumulators to the classifier and exposed them via `get_statistics()`. However, all recent jobs were running against an existing **classification cache** that was saved before those fields existed. The cached `classification_stats` only had `total_tokens_used` and `total_cost` — not `total_input_tokens` / `total_output_tokens`. So `cost_tracker.create_conversion_report()` found those keys missing and defaulted both to 0.

Log evidence:
```
Cost report for b20f266f-...: 0 in + 0 out = 179717 tokens, $0.163900 (25 API calls)
```
Total is correct. Split is 0/0. Classic sign of missing keys in legacy cache data.

---

## Root Cause

**Classification cache saves `get_statistics()` output.** When the cache was written (before Session 17), `get_statistics()` did not include `total_input_tokens` or `total_output_tokens`. The cached `metadata.json` only contains:

```json
{
  "total_api_calls": 25,
  "total_tokens_used": 179717,
  "total_cost": 0.1639,
  ...
}
```

When a subsequent job loads this cache, `classifier_stats.get("total_input_tokens", 0)` returns `0`.

**No cache deletion required.** The fix is to back-calculate the split algebraically — we have two knowns (`total_tokens` and `total_cost`) and the model's input/output pricing, giving two equations and two unknowns.

---

## Fix 1 — Add `model` to `classifier.get_statistics()`

**File**: `backend/app/pipeline/classifier.py`

Previously, the model name was not included in the stats dict, so the cost tracker could not look up the correct pricing for the back-calculation.

```python
def get_statistics(self) -> Dict[str, Any]:
    return {
        "model": self.model,   # ← added; used by cost_tracker for pricing lookup
        "total_api_calls": self.total_api_calls,
        "total_input_tokens": self.total_input_tokens,
        "total_output_tokens": self.total_output_tokens,
        ...
    }
```

This also flows into the classification cache via the orchestrator:
```python
classification_stats = self.classifier.get_statistics()
cache.save(..., classification_stats=classification_stats)
```

So all new cache entries now store the model name alongside the token stats.

---

## Fix 2 — Back-Calculation in `cost_tracker.create_conversion_report()`

**File**: `backend/app/utils/cost_tracker.py`

When `total_input_tokens = 0` and `total_output_tokens = 0` but `total_tokens > 0` and `total_cost > 0`:

```
cost   = input / 1M × input_rate  + output / 1M × output_rate
tokens = input + output
```

Solving for `output`:
```
output = (cost × 1M − tokens × input_rate) / (output_rate − input_rate)
input  = tokens − output
```

Implementation added immediately after the token extraction block:

```python
# Back-calculate the input/output split when only the total is available
# (happens for legacy classification caches saved before split tracking was added).
if input_tokens == 0 and output_tokens == 0 and total_tokens > 0 and total_cost > 0:
    model_id = classifier_stats.get("model") or self.model
    pricing  = self.PRICING.get(model_id, self.pricing)
    ir, or_  = pricing["input"], pricing["output"]
    if abs(or_ - ir) > 0.001:
        out_est = (total_cost * 1_000_000 - total_tokens * ir) / (or_ - ir)
        output_tokens = max(0, min(int(round(out_est)), total_tokens))
        input_tokens  = total_tokens - output_tokens
        logger.info(
            f"Back-calculated token split for {job_id} using {model_id} pricing: "
            f"{input_tokens} in + {output_tokens} out"
        )
    else:
        input_tokens = total_tokens  # identical pricing — can't split
```

### Verification (real job values from the log)

Input: `total_tokens = 179717`, `total_cost = 0.1639`, model = `gpt-5-mini` ($0.40/M in, $1.60/M out)

```
output = (0.1639 × 1_000_000 − 179717 × 0.40) / (1.60 − 0.40)
       = (163900 − 71886.8) / 1.20
       = 92013.2 / 1.20
       ≈ 76678
input  = 179717 − 76678
       = 103039
```

Cross-check: `0.40/M × 103039 + 1.60/M × 76678 = $0.163900` ✓

---

## Fix 3 — Global `cost_tracker` Instance Uses Configured Model

**File**: `backend/app/utils/cost_tracker.py`

The module-level singleton was hard-coded to `model="claude-sonnet-4"`:

```python
# Before
cost_tracker = CostTracker()   # always claude-sonnet-4 pricing
```

When `classifier_stats` doesn't contain a `"model"` key (old cache), the fallback `self.model` in the back-calculation used claude-sonnet-4 pricing, giving wrong results.

**After** — initialise with `settings.ai_model` (currently `"gpt-5-mini"`):

```python
def _make_default_cost_tracker() -> "CostTracker":
    try:
        from app.core.config import settings
        return CostTracker(model=settings.ai_model)
    except Exception:
        return CostTracker()

cost_tracker = _make_default_cost_tracker()
```

Now the fallback pricing matches the configured model, so old caches without a stored model name get the right back-calculation.

---

## Files Changed

| File | Change |
|------|--------|
| `backend/app/pipeline/classifier.py` | Added `"model": self.model` key to `get_statistics()` return dict |
| `backend/app/utils/cost_tracker.py` | Back-calculation block in `create_conversion_report()`; global instance uses `settings.ai_model` |

---

## Behaviour After Fix

| Scenario | Before | After |
|----------|--------|-------|
| Job runs from **existing** classification cache (no split in cache) | `0 in + 0 out = 179717 total` | `103039 in + 76678 out = 179717 total` (calculated) |
| Job runs **fresh** classification (new file) | correct split (Session 17 fix) | unchanged — same correct split |
| Cost display | always correct | unchanged |
| Any cache deletion needed? | N/A | **No** — back-calculation works on existing cache files |

---

## Notes

- The back-calculation is mathematically exact (not an estimate) when the correct model pricing is used.
- Old cache files that pre-date the Session 17 fix have no `"model"` key in their stats. The global `cost_tracker` now defaults to `settings.ai_model` (`gpt-5-mini`), which is the same model that was used to classify those files, so the pricing is correct.
- Going forward, all new cache saves include `"model"` in `classification_stats` so the direct lookup path is always used.

---

**Session 18 — 16 May 2026**
