# Session 10 Changes — Bug Fixes & Role Compliance

**Date**: 15 May 2026  
**Status**: ✅ Complete  
**Test result**: 124 passed (up from 108), 0 regressions

---

## Problems Fixed

### 1. Job marked FAILED despite successful conversion

**File**: `backend/app/api/endpoints/conversion.py` — `process_conversion()`

**Problem**: LangGraph's `graph.ainvoke()` returns an `AddableValuesDict` (a dict subclass), not an object. The endpoint used attribute access (`result.status`, `result.statistics`, `result.error_message`) which all raised `AttributeError`, causing every successfully converted job to be marked FAILED.

**Seen in log**:
```
[fb4df960] Conversion complete: ConversionStatus.COMPLETED   ← orchestrator succeeded
ERROR - 'AddableValuesDict' object has no attribute 'status'  ← endpoint crashed
Updated job ca0180e0: status=JobStatus.FAILED                 ← wrong outcome
```

**Fix**:
- `result.status` → `result.get("status")`
- `result.statistics` → `result.get("stats")`
- `result.error_message` → `result.get("error")`
- Comparison updated to use `ConversionStatus.COMPLETED` (enum, not string `"completed"`)
- Added `from app.models.conversion import ConversionStatus` import
- Removed stale unused imports: `convert_xml_file`, `ConversionJob`

---

### 2. Classifier returning empty response — hitting `max_tokens` limit

**File**: `backend/app/core/config.py`

**Problem**: `ai_max_tokens` was 4096. Several batches logged `4096 out = 6371 tokens` — exactly at the limit, meaning the JSON array was truncated mid-output. Truncated responses fail the JSON parser with empty `''` response text.

**Fix**: Raised `ai_max_tokens` from `4096` → `8192`.

---

### 3. Proxy rate pressure from too many concurrent batches

**File**: `backend/app/core/config.py`

**Fix**: Lowered `max_concurrent_batches` from `5` → `3`. Reduces simultaneous API calls, less likely to trigger rate limits at the proxy.

---

### 4. Hardcoded Claude pricing — wrong cost for GPT-5 Mini

**Files**: `backend/app/utils/cost_tracker.py`, `backend/app/pipeline/classifier.py`

**Problem**: Two separate hardcoded pricing issues:
1. `classifier.py:285` always computed `cost = (input / 1M * 3.0) + (output / 1M * 15.0)` — Claude Sonnet 4 rates, regardless of model
2. `cost_tracker.py` PRICING dict had no entry for `gpt-5-mini` (or any GPT-4o variant), so fell back to Claude rates

This caused the app to report **$1.62** while the portal showed **$0.31** for the same job (GPT-5 Mini is ~80% cheaper than Claude Sonnet 4).

**Fix in `cost_tracker.py`**: Added missing models to PRICING dict:
```python
"claude-4-sonnet-20250514": {"input": 3.00,  "output": 15.00}
"gpt-4o":                   {"input": 2.50,  "output": 10.00}
"gpt-4o-mini":              {"input": 0.15,  "output": 0.60}
"gpt-5-mini":               {"input": 0.40,  "output": 1.60}
"gpt-5":                    {"input": 2.50,  "output": 10.00}
```

**Fix in `classifier.py`**: Replaced hardcoded rates with model-aware pricing:
- On `__init__`, looks up `self._input_price` / `self._output_price` from `CostTracker.PRICING`
- Falls back to Claude Sonnet rates with a WARNING log if model is not in the table
- Cost line changed to: `(input_tokens / 1M * self._input_price) + (output_tokens / 1M * self._output_price)`

---

### 5. Classifier tests using old Anthropic SDK mock format

**File**: `backend/tests/unit/test_classifier.py`

**Problem**: Three tests (`test_classify_batch_async`, `test_classify_batch_sync`, `test_classify_all_async_batching`) were written for the old Anthropic SDK:
- Patched `classifier.async_client.messages.create` (wrong — code uses `chat.completions.create`)
- Used `mock.content[0].text` (Anthropic format — code uses `choices[0].message.content`)
- Used `mock.usage.input_tokens` / `output_tokens` (Anthropic — code uses `prompt_tokens` / `completion_tokens`)
- Did not set `mock.usage.total_tokens` (code reads this field → `int += Mock` crash)

**Fix**: Updated all three tests to OpenAI-compatible mock format:
- Patch target: `classifier.async_client.chat.completions.create`
- Response: `mock_response.choices[0].message.content = "..."`
- Usage: `prompt_tokens`, `completion_tokens`, `total_tokens` all set to integers

**Test count**: 124 passed (was 108)

---

### 6. Wrong roles on subsection levels — ICC spec violation

**Files**: `backend/app/pipeline/transformer.py`, `backend/app/pipeline/classifier.py`

**Problem**: Converted output had `role="subsection"` on level-3 elements. ICC XML2 spec states:
```
first section level → role="legis-section"
subsections         → NO role attribute
```

The classifier prompt incorrectly listed `role="subsection"` for level-3 and `role="subsubsection"` for level-4. The transformer used `ci_node.role` from the classifier before checking the spec rule, so the wrong role propagated to output. This would fail Schematron validation.

**Fix in `transformer.py`** — `_process_body_section()`: spec rule now enforced directly, independent of classifier:
```python
if level == 1:
    role = ci_node.role if ci_node else None  # chapter/part/errata from classifier
elif level == 2:
    role = "legis-section"   # always — spec mandates this, no override allowed
else:
    role = None              # spec: no role on subsection descendant levels
```

**Fix in `classifier.py`** — prompt corrections:
- Level-3+ taxonomy changed from `role="subsection"` → `role=null`
- Rule #3: `class="level2"` → `level-3, role=null`
- Few-shot example: level-3 entry now shows `"role": null`
- Removed all references to `subsubsection`, `subparagraph` roles

---

## Verified Output (ANCR sample, job ca0180e0)

```
<publication>  id=ANCRWBM2020V1.0
<volume>       id=ANCRWBM2020V1.0_Vo1
<metadata>     13 fields, correct year/abbrev
<frontmatter>  2 children
<body>         6 children: chapters, role="chapter"
  <level-2>    role="legis-section"  ✓
  <level-3>    (no role)             ✓  ← fixed this session
```

Job now completes and is correctly marked **COMPLETED** in the UI.

---

## For Future Sessions

- `conversion.py` result access is dict-based (`result.get(...)`) — never use attribute access on LangGraph state
- `CostTracker.PRICING` must be updated when switching models — classifier reads from it at init
- Transformer enforces ICC role spec directly; classifier role is only used for level-1 semantic roles
- Level-2 is always `legis-section`; level-3+ always has no role — this is non-negotiable per spec
- Still pending: `<label>`/`<number>` in titlegroups, level-3/4 nesting depth, `<xref>` conversion, frontmatter content, change tracking
