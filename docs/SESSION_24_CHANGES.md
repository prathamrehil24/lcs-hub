# Session 24 Changes — Post-Classification Structure Validator

**Date**: 17 May 2026  
**Status**: ✅ COMPLETE  

---

## Overview

Added a post-classification structural coherence check (5 deterministic rules) that runs after Stage 3 (Classify) before Stage 4 (Transform). Also fixed 10 pre-existing test failures and brought the test suite to 215 passing tests.

---

## New Component: Structure Validator

### `backend/app/pipeline/structure_validator.py`
New `StructureValidator` class with 5 rules:

| Rule | Description |
|------|-------------|
| `level_depth_consistency` | No `level-N` jumps (e.g., level-1 → level-3 with no level-2 in between) |
| `appendix_at_end` | Appendix nodes must not appear before non-appendix level-1 siblings |
| `orphaned_body_content` | `<p>` / `<table>` etc. must be inside a level or appendix, not at publication root |
| `duplicate_section_numbers` | Two siblings with identical `<number>` in their titlegroup |
| `missing_titlegroup` | Structural level-N with no titlegroup at all |

Each violation is collected into `ValidationIssue(rule, severity, node_id, message)`.  
Severity is `warning` or `error`; errors promote job status to `COMPLETED_WITH_WARNINGS`.

### Integration Points
- **`backend/app/pipeline/orchestrator.py`**: `_classify_stage()` calls `StructureValidator.validate(classified_tree)` after AI classification returns; issues appended to `state["stats"]["structure_issues"]`
- Both the standard orchestration path and the source-driven `transform_v2` path invoke the validator

---

## Test Suite

- **34 new tests** in `backend/tests/unit/test_structure_validator.py`
- **10 pre-existing test failures fixed**: stale import paths after module restructuring, missing fixtures, wrong expected enum values
- **Total: 215 tests, 0 failures**

---

## Modified Files

**Backend**: `pipeline/orchestrator.py`, `pipeline/structure_validator.py` (new), `db/models.py` (COMPLETED_WITH_WARNINGS enum value)  
**Tests**: `tests/unit/test_structure_validator.py` (new), various fixture fixes
