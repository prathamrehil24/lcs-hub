# Session 11 Changes — Stage 5 Enricher + Test Fixes

**Date**: 15 May 2026  
**Status**: ✅ Complete  
**Test result**: 168 passed (up from 124), 0 failures

---

## Architecture Decision: Stage 5 is Rule-Based (No AI)

### Why Not AI for Stage 5?

Stage 5 was originally designed to use an AI model to validate and fix edge cases.
After analysis, the decision was made to implement it as deterministic Python instead:

- **Self-consistency bias**: Using the same model (GPT-5 Mini) that classified nodes in
  Stage 3 to validate its own Stage 4 output would cause the model to agree with its own
  prior decisions, systematically missing the same errors it introduced.
- **All 4 edge cases are fully deterministic**: regex + XPath is both sufficient and faster.
- **No AI cost**: Rule-based fixes are free and instant.

---

## New File: `backend/app/pipeline/enricher.py`

Complete Stage 5 implementation as `XMLEnricher` class.

### 4 Rules Applied (in order)

**Rule 1 — `_fix_missing_body`**
Finds `level-N` and `appendix` elements that have stray children (not inside `<body>`).
Wraps them in a new `<body>` element, inserted after `<titlegroup>` if present.

**Rule 2 — `_fix_nested_titlegroups`**
Finds `<titlegroup>` nested inside another `<titlegroup>` and flattens them.
Loops until fully clean (handles multi-level nesting).
Key fix: `outer.iter(tag) if e is not outer` — `iter()` includes self, must filter.

**Rule 3 — `_fix_correlated_numbers`**
Regex `r"^([\d.]+)\s*[\(\[]([A-Za-z][\d.]+)[\)\]]$"` splits a combined number like
`802.1 (E802.1)` into separate `<number>802.1</number>` and
`<correlated-number>E802.1</correlated-number>` elements.

**Rule 4 — `_fix_where_lists`**
Two detection paths:
- **Case A**: `<ul type="where">` already flagged by transformer → rename to `<where-list>`
- **Case B**: `<p>where:</p>` immediately followed by `<ul>`/`<ol>` → remove `<p>`, convert list

### Public API

```python
from app.pipeline.enricher import XMLEnricher, EnricherError, EnrichmentReport, enrich_xml

enricher = XMLEnricher()
enriched_root, report = enricher.enrich(root)

print(report.total_fixes)       # int
print(report.by_rule())         # Dict[str, int]
print(report.to_dict())         # full dict for stats

# Convenience function
enriched_root, report = enrich_xml(root)
```

---

## New File: `backend/tests/unit/test_enricher.py`

34 unit tests covering all 4 rules and edge cases (all pass).

---

## Modified: `backend/app/pipeline/orchestrator.py`

### Enricher integrated
- `enable_enrichment` default changed `False` → `True`
- `XMLEnricher()` instantiated in `__init__` when `enable_enrichment=True`
- New `_enrich_stage()` method (progress 82→84%) inserted between transform and validate
- `_build_graph()` updated: `transform → enrich → validate → END`

### Status promotion fix
When `enable_validation=False`, the pipeline never reaches `_validate_stage`, so
`status` stayed `PENDING` — causing all pipeline tests to see `conversions_failed += 1`
instead of `conversions_completed`.

Fix: after `graph.ainvoke()` in both `convert_file` and `convert_string`, promote
any non-terminal status to `COMPLETED` when no error is present.

---

## Modified: `backend/app/models/conversion.py`

Added missing enum value that `_validate_stage` was already using:
```python
COMPLETED_WITH_WARNINGS = "completed_with_warnings"
```

---

## Modified: `backend/app/pipeline/__init__.py`

Added enricher exports:
```python
from .enricher import XMLEnricher, EnricherError, EnrichmentReport, enrich_xml
```

---

## Modified: `backend/tests/unit/test_orchestrator.py`

Fixed all 8 pre-existing failures (from Session 10):

| Test | Root Cause | Fix |
|------|-----------|-----|
| `test_initialization` | Assertion `transformer is not None` was wrong — transformer is lazy | Changed to `is None`; added `enricher is not None` |
| `test_classify_stage` | Mock returned `CINode`; `.items()` called on it | `side_effect = _classify_list` returning `Dict[str, NodeClassification]` |
| `test_validate_stage_success` | `COMPLETED_WITH_WARNINGS` missing from enum | Added to `ConversionStatus` |
| 5 pipeline tests | Mock received `List[CINode]`, tried `.children` on list | Rewrote all with `_classify_list` helper |

Added shared mock helper:
```python
async def _classify_list(nodes: List[CINode]) -> Dict[str, NodeClassification]:
    return {node.node_id: _make_node_classification(node) for node in nodes}
```

---

## Test Count Progress

| Session | Tests Passed | Tests Failed |
|---------|-------------|-------------|
| Session 10 | 124 | 8 |
| Session 11 (after enricher) | 158 | 8 (same pre-existing) |
| Session 11 (after all fixes) | **168** | **0** |

---

## Summary of All Files Changed

| File | Change |
|------|--------|
| `backend/app/pipeline/enricher.py` | **NEW** — XMLEnricher, 4 rules |
| `backend/tests/unit/test_enricher.py` | **NEW** — 34 unit tests |
| `backend/app/pipeline/orchestrator.py` | Enricher stage, status promotion, stats |
| `backend/app/models/conversion.py` | `COMPLETED_WITH_WARNINGS` enum value |
| `backend/app/pipeline/__init__.py` | Enricher exports |
| `backend/tests/unit/test_orchestrator.py` | All 8 failures fixed |
| `docs/Project_Overview_Architecture.md` | Stage 5 rewritten (rule-based) |
| `docs/SESSION_11_CHANGES.md` | This file |
