# Session 27 Changes — QA Bug Fixes

**Date**: 19 May 2026  
**Status**: ✅ COMPLETE  
**QA Tracker**: [QA_BUG_TRACKER.md](QA_BUG_TRACKER.md)

---

## Overview

First QA bug-fix session. Introduced `docs/QA_BUG_TRACKER.md` as the canonical record for all QA-identified defects going forward. Fixed one pipeline bug.

---

## Bugs Fixed

### QA-001 — `mailto:` links lost during XML v1→v2 transformation

**File**: `backend/app/pipeline/transformer.py` line 1192  
**Method**: `XMLTransformer._map_inline_element`

**XML v1 input**:
```xml
<a class="url" href="mailto:cbsc@dgs.ca.gov">cbsc@dgs.ca.gov</a>
```

**XML v2 output before fix**: plain text — link silently dropped  
**XML v2 output after fix**:
```xml
<url href="mailto:cbsc@dgs.ca.gov">cbsc@dgs.ca.gov</url>
```

**Change**:
```python
# Before
elif href.startswith("http"):

# After
elif href.startswith("http") or href.startswith("mailto:"):
```

**Standard reference**: ICC XML2 Agent Standard §12.2 — "Email addresses use `<url href="mailto:...">`"

**Tests**: 27 transformer unit tests pass, 0 regressions.

---

## New Files

| File | Purpose |
|------|---------|
| `docs/QA_BUG_TRACKER.md` | Canonical QA bug register — all future QA fixes recorded here |
| `docs/SESSION_27_CHANGES.md` | This file |

---

## Modified Files

| File | Change |
|------|--------|
| `backend/app/pipeline/transformer.py` | `mailto:` now produces `<url>` element (line 1192) |
| `PROGRESS.md` | Session 27 entry added |
| `docs/README.md` | QA tracker + Session 27 registered |
