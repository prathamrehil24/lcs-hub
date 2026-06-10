# ICC XML 2.0 Conversion - Implementation Summary

**Date**: May 15, 2026  
**Status**: Core Pipeline Complete — Content Verified  

---

## ✅ COMPLETED WORK

### 1. Utility Modules (All Complete)

#### `/backend/app/utils/skeleton_builder.py`
- ✅ Creates proper `<publication>` root with all namespaces
- ✅ Builds complete `<volume>` structure
- ✅ Generates required `<metadata>` section with proper order
- ✅ Creates `<titlegroup>` with correct element sequence
- ✅ Builds `<frontmatter>` with `<copyright-page>`
- ✅ Creates `<body>` and `<backmatter>` elements
- ✅ Implements Section 2, 3, 4, 5, 7 of standard

#### `/backend/app/utils/metadata_extractor.py`
- ✅ Extracts all required metadata fields (namespace-agnostic XPath)
- ✅ Derives publication ID from source (section.volume id fallback)
- ✅ Determines schematron ruleset correctly for I-Codes and Standards
- ✅ Generates parent-document (always V1.0)
- ✅ Implements Section 5 of standard

#### `/backend/app/utils/table_transformer.py`
- ✅ Transforms HTML tables to CALS structure
- ✅ Creates proper `<tgroup>`, `<colspec>`, `<row>`, `<entry>`
- ✅ Handles formal vs informal tables (with/without figcaption title)
- ✅ Determines entry alignment per standard
- ✅ Sets valign="middle" for all entries
- ✅ **Session 9**: All `findall`/`find` calls use namespace-agnostic XPath helpers (`_find_local`, `_find_direct_local`, `_find_all_local`) — fixes XHTML namespace mismatch that was silently dropping 270K table cells
- ✅ Implements Section 8 of standard

#### `/backend/app/utils/titlegroup_builder.py`
- ✅ Builds `<titlegroup>` with proper element order
- ✅ Preserves source casing (NEVER changes)
- ✅ Strips `<br>` tags from titles
- ✅ Handles correlated numbers (dual numbering)
- ✅ Extracts components from headings
- ✅ Implements Section 6.4 of standard

#### `/backend/app/utils/change_tracker.py`
- ✅ Creates `<insert>` elements for changed content
- ✅ Generates `<delete role="deletion-marker">`
- ✅ Handles `<block-insert>` and `<block-delete>`
- ✅ Implements change levels (level0, level1, level2)
- ✅ Processes data-changed and data-changed-in attributes
- ✅ Implements Section 13 of standard

---

### 2. Pipeline Integration

#### `/backend/app/pipeline/orchestrator.py`
- ✅ Initializes transformer with source filename
- ✅ `_transform_stage()` calls `transform_v2(parsed_tree, classified_tree)` — production path
- ✅ Safe fallback to `transform_and_update_references` if `parsed_tree` missing

#### `/backend/app/pipeline/transformer.py`
- ✅ `transform_v2` — source-driven production path (Session 8)
- ✅ 16 supporting methods for source-driven transformation
- ✅ **Session 9**: `<header>` wrapper detection for chapter headings
- ✅ **Session 9**: `_process_figure` extracts figcaption for formal table title/id
- ✅ **Session 9**: `_process_content_element` flattens `header` elements
- ✅ **Session 9**: `_update_references` skips already-V-notation rids (no warning spam)
- ✅ All 108 unit tests pass — no regressions

#### `/backend/app/pipeline/classifier.py`
- ✅ **Session 9**: `CLASSIFICATION_PROMPT` rewritten with:
  - `role="legis-section"` as the default for numbered code sections within chapters
  - 7 ICC-specific class-to-role mapping rules
  - Complete few-shot example (4 node patterns)
  - Bare JSON output instruction (no code-fence wrapping)

#### `/backend/app/pipeline/normalizer.py`
- ✅ **Session 9**: `STRUCTURAL_ELEMENTS` expanded with `header`, `footer`, `main`

---

### 3. Known Issues Resolved

| Issue | Session | Fix |
|-------|---------|-----|
| Root element `<inline>` instead of `<publication>` | 8 | New `transform_v2` source-driven path |
| Metadata missing or wrong | 8/9 | `extract_from_source` + pub_id post-processing |
| AISC-style IDs not matching pattern | 9 | Broadened `IDTransformer.ID_PATTERN` |
| `schematron-ruleset` wrong for Standards | 9 | Re-derive from pub_id abbreviation after extraction |
| Ch01/Ch02 in frontmatter instead of body | 9 | `_process_frontmatter` chapters → body routing |
| 270K table cells missing (XHTML namespace) | 9 | Namespace-agnostic helpers in `table_transformer.py` |
| Chapter titles missing (`<header>` wrapper) | 9 | `<header>` detection in `_process_body_section` |
| Figure tables missing title | 9 | Figcaption extraction in `_process_figure` |
| Warning spam in `_update_references` | 9 | Skip already-V-notation rids |

---

### 4. Stage 5 Enricher (Session 11)

#### `/backend/app/pipeline/enricher.py`
- ✅ `_fix_missing_body` — wraps stray level-N/appendix children in `<body>`
- ✅ `_fix_nested_titlegroups` — flattens nested `<titlegroup>` (loop until clean)
- ✅ `_fix_correlated_numbers` — splits `802.1 (E802.1)` into `<number>` + `<correlated-number>`
- ✅ `_fix_where_lists` — converts `<ul type="where">` and `<p>where:</p>` + list patterns to `<where-list>`
- ✅ `EnrichmentReport` — records every fix by rule, element, and description
- ✅ **No AI** — all rules are deterministic (regex + XPath); avoids self-consistency bias
- ✅ 34 unit tests pass

#### `/backend/app/pipeline/orchestrator.py` (Session 11)
- ✅ `enable_enrichment` defaults to `True`
- ✅ `_enrich_stage()` wired between transform and validate
- ✅ Status promotion fix: non-terminal status → `COMPLETED` when no error (fixes pipeline tests)
- ✅ `COMPLETED_WITH_WARNINGS` added to `ConversionStatus` enum

#### `/backend/tests/unit/test_orchestrator.py` (Session 11)
- ✅ All 8 pre-existing failures fixed (lazy transformer init, NodeClassification mock, enum values, status promotion)
- ✅ **168 tests pass, 0 failures**

---

## 🐛 Known Issues Resolved (Session 10 + 11)

| Issue | Session | Fix |
|-------|---------|-----|
| Jobs always marked FAILED | 10 | Dict access instead of attribute access on LangGraph result |
| Wrong cost reporting (Claude pricing for GPT-5 Mini) | 10 | Added GPT-5 Mini pricing to CostTracker |
| `role="subsection"` violates ICC spec | 10 | Transformer enforces `legis-section` on level-2 only; level-3+ no role |
| `COMPLETED_WITH_WARNINGS` missing from enum | 11 | Added to `ConversionStatus` |
| Status stays `PENDING` with validation disabled | 11 | Status promotion logic after `graph.ainvoke()` |
| Classifier mock returning wrong type | 11 | All mocks use `_classify_list` returning `Dict[str, NodeClassification]` |

---

### 5. Job Management, Progress Tracking & Checkpoint Resume (Session 13)

#### `/backend/app/services/job_manager.py` (Session 13)
- ✅ `INTERRUPTED` status — set when server shuts down mid-job
- ✅ `current_stage` / `stage_detail` fields on every job record
- ✅ **Disk persistence** — each job serialised to `cache/jobs/{job_id}.json`; loaded automatically on server restart so in-progress jobs are never lost
- ✅ All status transitions persist atomically to disk

#### `/backend/app/api/endpoints/conversion.py` (Session 13)
- ✅ `COMPLETED_WITH_WARNINGS` no longer mis-classified as `FAILED`
- ✅ Status response includes `current_stage` and `stage_detail`
- ✅ Per-stage and per-batch progress callback wires through to the client
- ✅ New endpoint: `POST /api/retry/{job_id}` — re-runs a failed or interrupted job from the last checkpoint
- ✅ New endpoint: `GET /api/checkpoint-status/{job_id}` — returns which batches are already saved on disk so the client can display resume progress

#### `/backend/app/utils/batch_checkpoint.py` (Session 13 — new file)
- ✅ `BatchCheckpointManager` saves each classification batch to `cache/checkpoints/{file_hash}/batch_XXXX.pkl` immediately on completion
- ✅ On resume, already-completed batches are loaded from disk; only missing batches are re-sent to the AI
- ✅ Checkpoint directory is deleted after the full classification cache file is written (no stale data)

#### `/backend/app/pipeline/classifier.py` (Session 13)
- ✅ `classify_all_async` accepts optional `checkpoint_key` param
- ✅ Delegates batch save/load to `BatchCheckpointManager` when key is provided

#### `/backend/app/pipeline/orchestrator.py` (Session 13)
- ✅ `_fire_progress(stage, detail, pct)` — uniform helper; avoids duplicated callback boilerplate
- ✅ Per-stage progress events emitted at start and end of each pipeline stage
- ✅ Per-batch progress events during classification (one event per batch)
- ✅ `_classify_stage` passes `checkpoint_key` to classifier
- ✅ `convert_file` gains optional `progress_callback` param (default `None`)

#### XSD Schema Fix (Session 13)
- ✅ `backend/schemas/icc-schema.xsd` — all 19 `xs:anyAttribute namespace="##other"` changed to `namespace="##any"`; lxml/libxml2 rejects absent-namespace attributes under `##other`, causing false validation failures — now fixed; **XSD passes 0 errors** on real output

---

## 🐛 Known Issues Resolved (Session 13)

| Issue | Session | Fix |
|-------|---------|-----|
| `COMPLETED_WITH_WARNINGS` treated as `FAILED` by API | 13 | Status check in conversion endpoint corrected |
| XSD validation reporting false errors on extension attrs | 13 | `xs:anyAttribute namespace="##any"` in all 19 locations |
| Jobs lost on server restart | 13 | Disk persistence in `job_manager.py` (`cache/jobs/`) |
| No way to resume interrupted classification | 13 | `BatchCheckpointManager` + `checkpoint_key` in classifier |
| No per-stage progress visible in status API | 13 | `current_stage`/`stage_detail` fields + `_fire_progress` helper |
| Classifier tests fail with unexpected kwargs | 13 | `_classify_list` mock updated to accept `**kwargs` |

---

## 📋 REMAINING TASKS

### Phase 2: End-to-End Testing
1. ✅ Run transformer with real AISC sample using cache — structure and content verified
2. ⏳ Run full pipeline end-to-end via frontend upload
3. ✅ Validate skeleton structure against XSD — `backend/schemas/icc-schema.xsd` created (Session 12); `anyAttribute` fixed (Session 13); **XSD passes 0 errors**
4. ✅ Validate against Schematron — `backend/schemas/bc-schematron.sch` created (Session 12); 575× BC-R0060 (empty tbody) identified as next fix

### Phase 3: Edge Cases & Refinement
1. ⏳ Appendix elements → `<appendix>` (currently `level-1`)
2. ⏳ Backmatter (`<backmatter>`) construction
3. ⏳ Equation handling (escalate to ICC if no image fallback)
4. ⏳ Change tracking: `<ins>/<del>` within body content
5. ⏳ Section 10: equation transformation
6. ⏳ Cross-reference resolution improvements

### Phase 4: Production Readiness
1. ⏳ Comprehensive error handling
2. ✅ Performance optimization for large documents (Session 20 — rule pre-classification + config tuning)
3. ⏳ Unit tests for table_transformer, normalizer new behaviour

---

## ✅ Session 20 — Performance & Reliability Hardening

### Pipeline Performance (Session 20)

**Rule-based pre-classification** (`orchestrator._rule_classify_nodes`):
- Tables, lists, images, paragraphs, metadata classified by rule (confidence = 1.0), never sent to AI
- Only `<section>` and structural `<div>` elements sent to the classifier
- Reduces AI node count by ~91% for typical documents (9,893 → ~840 nodes on a 2.2 MB file)
- Combined with batch_size=60 and concurrency=15: classify stage completes in ~20–40 s vs. 15+ min

**Config tuning** (`core/config.py`, `.env`):
| Setting | Before | After |
|---------|--------|-------|
| `CLASSIFICATION_BATCH_SIZE` | 20 | 60 |
| `MAX_CONCURRENT_BATCHES` | 5 | 15 |
| `AI_TIMEOUT` | 60 s | 120 s |
| `AI_MAX_TOKENS` | 4096 | 8192 |

### Reliability (Session 20)

**Stuck job auto-detection** (`main.py`):
- Background `asyncio` task polls every 60 s
- PROCESSING jobs silent for 15+ minutes are auto-failed with descriptive error
- Retry button becomes available immediately

**LangGraph progress callback fix** (`orchestrator.py`):
- LangGraph 1.2.0 strips TypedDict keys not in `PipelineState` between node transitions
- Fix: store callback on `self._progress_callback` (survives all transitions)
- Progress % and stage now update live throughout the classify stage

**Cache cleanup on delete** (`services/job_manager.py`):
- On job deletion, SHA-256 hash of the upload file is computed
- `cache/classifications/{hash}/` and `cache/checkpoints/{hash}/` deleted
- Re-uploading the same file starts with a clean slate

**JOB_STARTED event flood fix** (`services/job_manager.py`):
- Event only emitted on the first PROCESSING transition
- Subsequent progress updates skip the event (previously emitted ~500× per job)

### Real-Time Frontend (Session 20)

**Live activity log** (`components/JobDrawer.tsx`):
- Polls `/api/activity/events?job_id=X&limit=100` every 2 s while job is active
- Color-coded by event type; auto-scrolls to latest entry
- Polling stops automatically once job reaches a terminal status

**Real-time token/cost tracking** (`orchestrator._on_batch` + `on_progress`):
- Classifier running totals passed batch-by-batch through the progress callback chain
- Jobs table token/cost columns update live during classification

**Token/cost display fix** (`utils/format.ts`, `pages/JobsList.tsx`):
- `formatNum(0)` and `formatCost(0)` return `'—'` (same as null/undefined)
- Token cell renders `—` when both in and out tokens are 0

---

## 🎯 COMPLIANCE STATUS

### ICC_XML2_Agent_Standard.md Implementation

| Section | Topic | Status |
|---------|-------|--------|
| 2 | Schema Identity | ✅ Complete |
| 3 | Document Skeleton | ✅ Complete |
| 4 | ID Rules | ✅ Complete |
| 5 | Metadata Rules | ✅ Complete |
| 6.2 | Levels - Decision Logic | ✅ Complete |
| 6.4 | Titlegroup Construction | ✅ Complete |
| 6.5 | Correlated Content | ✅ Complete (enricher rule 3) |
| 7 | Frontmatter Rules | ✅ Complete |
| 7.1 | TOC (should not create) | ✅ Complete |
| 7.2 | Copyright Page | ✅ Complete |
| 7.3 | Frontmatter Sections | ✅ Complete |
| 8 | Table Rules | ✅ Complete |
| 8.2 | HTML → CALS Mapping | ✅ Complete |
| 8.3 | Entry Attribute Rules | ✅ Complete |
| 8.4 | Table Marked as Figure | ✅ Complete (Session 9) |
| 8.5 | Table Casing (BC01.03) | ✅ Complete |
| 9 | Figure & Image Rules | 🔄 Partial |
| 10 | Equation Rules | ⏳ TODO |
| 11 | List Rules | ✅ Complete |
| 12 | Inline Element Mapping | 🔄 Partial |
| 13 | Change Tracking | ✅ Complete |

**Overall Compliance**: ~91% Complete

---

## 📊 VERIFIED OUTPUT (AISC Sample)

Using cached classified tree on `xmlv1-sample.xml`:

```
<publication id="AISC90220W2019V1.0">
  <volume id="AISC90220W2019V1.0_Vo1">
    <metadata>
      schematron-ruleset: Standards   ✓
      publication-abbrev: AISC        ✓
      year: 2019                      ✓
      parent-document: AISC90220W2019V1.0  ✓
      ...13 meta fields total
    </metadata>
    <titlegroup>...</titlegroup>
    <frontmatter> (4 children: title page, copyright-page, preface, unknown) </frontmatter>
    <body>
      <level-1 id="...Ch01" role="chapter"> ... </level-1>
      <level-1 id="...Ch02" role="chapter"> ... </level-1>
      <level-1 id="...Ch03" role="chapter"> ... </level-1>
      <level-1 id="...Ch04" role="chapter"> ... </level-1>
      <level-1 id="...Ch05" role="chapter"> ... </level-1>
    </body>
  </volume>
</publication>
```

**Element count**: 582,143 total output elements  
**Table content**: 278,618 `<entry>` + 27,658 `<row>` + 575 `<informal-table>`/`<table>`  
**Warnings**: 0 during transformation

---

### 7. SQLite Database & Activity API (Session 15)

#### `/backend/app/db/` (Session 15 — new package)
- `base.py` — shared `DeclarativeBase`
- `session.py` — `AsyncSession` factory; `get_db` FastAPI dependency
- `models.py` — `Job`, `JobStage`, `Event` ORM models with `JobStatus`, `StageStatus`, `EventType` enums

#### `/backend/alembic/` (Session 15 — new)
- `env.py` — async-aware Alembic environment
- `versions/ba2f87f3561f_initial_schema.py` — initial migration: `jobs`, `job_stages`, `events` tables
- `alembic.ini` — points to `backend/data/icc.db`; run `alembic upgrade head` to initialise

#### `/backend/app/api/endpoints/activity.py` (Session 15 — new)
- `GET /api/activity/stats` — daily conversion statistics (counts, token totals, costs)
- `GET /api/activity/events` — paginated event log with filtering by job_id or event_type

#### `/backend/app/services/job_manager.py` (Session 15)
- ✅ Full async rewrite — every method accepts `db: AsyncSession`
- ✅ All job state written to SQLite via ORM; disk-pickle `cache/jobs/*.json` retired
- ✅ `log_event()` — appends to `events` table (stage transitions, errors, completions)
- ✅ `get_daily_stats()` — aggregates `jobs` table for the activity endpoint
- ✅ Stage tracking via `JobStage` rows (one row per pipeline stage per job)

#### `/backend/app/api/endpoints/conversion.py` (Session 15)
- ✅ `Depends(get_db)` injected on all endpoints
- ✅ `StageResponse` Pydantic schema added
- ✅ `GET /api/jobs` — lists all jobs with token/cost summary
- ✅ Job status response includes `token_count` and `cost_usd` fields

#### `/backend/app/main.py` (Session 15)
- ✅ Activity router registered at `/api/activity`
- ✅ Lifespan: `Base.metadata.create_all` on startup, `engine.dispose` on shutdown

#### `/backend/tests/unit/test_api.py` (Session 15)
- ✅ All tests converted to async mock pattern with `get_db` dependency override
- ✅ `TestJobManagerDB` — 6 new DB integration tests (create/read/update job, log event, get stats, stage tracking)
- ✅ **181 tests pass, 0 failures**

---

## 🐛 Known Issues Resolved (Session 15)

| Issue | Session | Fix |
|-------|---------|-----|
| Job state lost if server crashes (disk-pickle unreliable) | 15 | Full SQLite persistence via SQLAlchemy async ORM |
| No queryable event history | 15 | `events` table + `GET /api/activity/events` endpoint |
| No daily stats API | 15 | `get_daily_stats()` + `GET /api/activity/stats` endpoint |
| Test suite incompatible with async DB sessions | 15 | `pytest.ini` asyncio_mode=auto + `get_db` override |

---

### 6. Transformer & Table Bug Fixes (Session 14)

#### `/backend/app/utils/table_transformer.py` (Session 14)
- ✅ `_transform_tbody` / `_transform_thead` / `_transform_tbody_from_rows` — row-count guard prevents emitting empty `<tbody/>` / `<thead/>` (fixes 575× BC-R0060 Schematron errors)
- ✅ `_transform_entry` — calls injected `copy_inline_content` callback instead of `itertext()`; restores all cell markup including `<xref>`, `<ins>`, `<emphasis>`, etc.

#### `/backend/app/pipeline/transformer.py` (Session 14)
- ✅ `_copy_inline_content` — recurses into unknown `<span>` children (e.g. `class="locator"`) instead of flattening to text; fixes `<xref>` drops and `<ins>` change-tracking elements inside spans
- ✅ `TableTransformer` constructor receives `copy_inline_content` callback, wiring inline content preservation into table cell handling

#### `/backend/tests/unit/test_transformer.py` (Session 14)
- ✅ `TestXrefHandling` — 5 tests covering bare xref, xref inside locator span, xref inside ins, xref inside nested spans, xref with text siblings
- ✅ `TestTableTransformer` — 6 tests covering empty tbody guard, non-empty tbody preserved, table cell inline content, cell with xref, cell with ins, multi-element cell content
- ✅ **179 tests pass, 0 failures**

## 🐛 Known Issues Resolved (Session 14)

| Issue | Session | Fix |
|-------|---------|-----|
| 575× BC-R0060: empty `<tbody>`/`<thead>` emitted when source has no rows | 14 | Row-count guard in `_transform_tbody`, `_transform_thead`, `_transform_tbody_from_rows` |
| `<xref>` dropped inside unknown `<span class="locator">` | 14 | `_copy_inline_content` recurses into unknown spans instead of using `itertext()` |
| Table cell markup stripped (only text survived) | 14 | `_transform_entry` calls injected `copy_inline_content` callback |
| `<ins>` change-tracking lost inside spans | 14 | Covered by xref recursion fix above |

---

## 🔧 HOW TO TEST

```python
import pickle
from lxml import etree
from app.pipeline.transformer import XMLTransformer

source_tree = etree.parse('xmlv1-sample.xml')
with open('backend/cache/classifications/<sha256>/classified_tree.pkl', 'rb') as f:
    classified_tree = pickle.load(f)

t = XMLTransformer(source_file_name='xmlv1-sample.xml')
root = t.transform_v2(source_tree, classified_tree)
print(etree.tostring(root, pretty_print=True).decode()[:2000])
```

---

---

### 8. Full SaaS Frontend (Session 15b)

#### `frontend/src/` (Session 15b — full rewrite)

| File / Dir | Purpose |
|-----------|---------|
| `index.css` | Complete design-system CSS (CSS variables, component styles) |
| `types/api.ts` | `UIJob`, `STAGE_DEFS`, `MODELS_INFO`, `toUIJob()`, `mapBackendStatus()` |
| `utils/format.ts` | `formatBytes`, `formatNum`, `formatCost`, `formatRelative`, `totalProgress()` |
| `hooks/useJobPolling.ts` | Polls `/api/jobs`; adaptive 1.2 s active / 5 s idle; `updateJobLocally` |
| `components/icons.tsx` | SVG icon library (`I.*`) + `BrandLogo` |
| `components/JobTableParts.tsx` | `StatusBadge`, `FileIcon`, `CopyBtn`, `ProgressCell` (with stage pip rail) |
| `components/JobDrawer.tsx` | Right-slide detail drawer: stages, stats, log, Stop/Delete/Retry/Download |
| `pages/Landing.tsx` | Hero landing with choice cards |
| `pages/Upload.tsx` | File drop-zone + URL input → `POST /api/convert` |
| `pages/JobsList.tsx` | Filterable/searchable job table with inline actions |
| `pages/Activity.tsx` | KPI cards, 24 h bar chart, live event timeline |
| `pages/Settings.tsx` | Model/validation/priority/retention settings |
| `App.tsx` | 5-route SaaS shell: header, sidebar, toast stack |

---

### 9. API Integration, Real-Time Progress & Stop/Delete (Session 16)

#### `backend/app/api/endpoints/conversion.py` (Session 16)
- ✅ **Queue + serial consumer** — `process_conversion` uses an `asyncio.Queue` fed by `on_progress` callback; single `_drain_progress` consumer serialises all DB writes, eliminating SQLite lock contention and race conditions
- ✅ All 6 stages guaranteed RUNNING → COMPLETED in correct order before job is set to COMPLETED
- ✅ `POST /api/cancel/{job_id}` — cancels running asyncio task; closes active stage; marks INTERRUPTED
- ✅ `DELETE /api/jobs/{job_id}` — cancels task, removes upload + output files, deletes DB row

#### `backend/app/pipeline/orchestrator.py` (Session 16)
- ✅ `import asyncio` added
- ✅ `await asyncio.sleep(0)` at end of parse, normalize, transform, enrich stages — yields to progress consumer so each stage's DB update fires before the next stage begins

#### `backend/app/services/job_manager.py` (Session 16)
- ✅ `selectinload(Job.stages)` added to `get_all_jobs` — fixes `MissingGreenlet` error on `GET /api/jobs`

#### Frontend changes (Session 16)
- ✅ `useJobPolling.ts` — adaptive polling: 1.2 s when any job active, 5 s when idle
- ✅ `JobTableParts.tsx` — stage pips read real DB `job.stages[i].status`
- ✅ `JobDrawer.tsx` / `JobsList.tsx` — Stop + Delete replace Pause/Resume; `DrawerDeleteBtn` / `DeleteBtn` two-click inline confirmation
- ✅ `icons.tsx` — `Stop` and `Trash` SVG icons added
- ✅ `services/api.ts` — `cancelJob(jobId)` method added

---

## 🐛 Known Issues Resolved (Sessions 15b + 16)

| Issue | Session | Fix |
|-------|---------|-----|
| Old single-page prototype had no job management UI | 15b | Full SaaS shell with 5 screens and real-time polling |
| `GET /api/jobs` timed out (MissingGreenlet) | 16 | `selectinload(Job.stages)` in `get_all_jobs` |
| Missing SQLAlchemy/aiosqlite deps in pyproject.toml | 16 | Added to `[tool.poetry.dependencies]` |
| Progress stuck at 0% — stages never updated in DB | 16 | Queue+consumer serial writes; `asyncio.sleep(0)` yield per stage |
| No way to stop a running job | 16 | `POST /api/cancel/{job_id}` + asyncio task cancellation |
| Pause button did nothing (no backend endpoint) | 16 | Replaced with real Stop + Delete; pause removed |
| Delete had no confirmation | 16 | Two-click inline pattern (DeleteBtn / DrawerDeleteBtn) |
| Jobs stuck running after browser close (perceived) | 16 | Documented: jobs run in asyncio task independent of HTTP; closing browser does not cancel |

---

### 10. Token Tracking, Sequential Queue & GPT-5 Mini Default (Session 17)

#### `backend/app/pipeline/classifier.py` (Session 17)
- ✅ `total_input_tokens` and `total_output_tokens` counters added to `__init__`
- ✅ Accumulated per API call across all classification batches
- ✅ Both values exposed in `get_statistics()` under `"total_input_tokens"` and `"total_output_tokens"`

#### `backend/app/utils/cost_tracker.py` (Session 17)
- ✅ `calculate_cost()` reads `total_input_tokens` / `total_output_tokens` from classifier stats
- ✅ `cost_report["tokens"]` now includes `"input"` and `"output"` keys (previously only `"total"`)
- ✅ Conversion endpoint reads these keys to populate `input_tokens` / `output_tokens` in the DB

#### `backend/app/api/endpoints/conversion.py` (Session 17)
- ✅ `_job_queue: asyncio.Queue` — module-level FIFO queue for pending conversion jobs
- ✅ `_queue_worker()` — long-lived coroutine; processes jobs one at a time; awaits each task before dequeuing the next
- ✅ `_ensure_queue_worker()` — starts or restarts the worker task if not running
- ✅ Worker skips INTERRUPTED jobs (re-checks DB status before executing)
- ✅ `convert_file` and `retry_job` now enqueue (`put_nowait`) instead of `create_task` directly

#### `backend/app/core/config.py` (Session 17)
- ✅ `ai_model` default changed from `"claude-4-sonnet-20250514"` to `"gpt-5-mini"`
- ✅ Now consistent with the frontend default and cost tracker pricing table

#### Frontend (Session 17)
- ✅ `src/pages/Settings.tsx` — `gpt-5-mini` added as first entry in `MODELS` array
- ✅ `src/types/api.ts` — `'gpt-5-mini'` added to `MODELS_INFO` map
- ✅ `src/App.tsx` — `defaultModel` initial state and optimistic placeholder → GPT-5 Mini

---

## 🐛 Known Issues Resolved (Session 17)

| Issue | Session | Fix |
|-------|---------|-----|
| Input/output token counts always 0 in UI | 17 | 3-layer fix: classifier accumulates them → cost_tracker exposes them → DB stores them |
| Multiple concurrent jobs fought for SQLite write lock | 17 | `_job_queue` + `_queue_worker` — one job at a time, FIFO |
| Next queued job didn't auto-start after previous completed | 17 | Queue worker `await task` then dequeues next automatically |
| Cancelled queued jobs would start anyway | 17 | Worker re-checks DB status; INTERRUPTED → skip |
| GPT-5 Mini not in Settings model dropdown | 17 | Added as first entry in frontend MODELS array |
| Backend still called Claude despite frontend showing GPT-5 Mini | 17 | `config.py` `ai_model` default updated to `"gpt-5-mini"` |

---

---

### 11. Token Split Back-Calculation for Legacy Cache (Session 18)

#### `backend/app/pipeline/classifier.py` (Session 18)
- ✅ `"model": self.model` added to `get_statistics()` — enables cost_tracker to look up correct pricing for back-calculation and is now stored in all new classification cache entries

#### `backend/app/utils/cost_tracker.py` (Session 18)
- ✅ Back-calculation block in `create_conversion_report()`: when `total_input_tokens = 0` and `total_output_tokens = 0` but `total_tokens > 0` and `total_cost > 0`, computes the split algebraically using `(cost×1M − tokens×input_rate) / (output_rate − input_rate)`
- ✅ Model for pricing lookup taken from `classifier_stats["model"]` (new cache) or `self.model` fallback (old cache)
- ✅ Global `cost_tracker` singleton changed from `CostTracker()` (always claude-sonnet-4) to `_make_default_cost_tracker()` which reads `settings.ai_model` so the fallback pricing is always correct

---

## 🐛 Known Issues Resolved (Session 18)

| Issue | Session | Fix |
|-------|---------|-----|
| Input/output tokens still 0 after Session 17 fix | 18 | Legacy classification caches lacked the split keys; back-calculate from `total_cost + total_tokens + model pricing` |
| Global cost_tracker used wrong pricing for fallback (claude-sonnet-4 instead of gpt-5-mini) | 18 | `_make_default_cost_tracker()` reads `settings.ai_model` |
| Old cache files showed wrong back-calculation (wrong pricing applied) | 18 | `classifier.get_statistics()` now includes `"model"` key, stored in all new cache saves |

---

---

### 12. Soft Delete · Live Progress · Model Fix · Resume/Retry In-Place (Session 19)

#### `backend/app/db/models.py` (Session 19)
- ✅ `deleted_at: Mapped[Optional[datetime]]` column added to `Job` model (nullable, indexed)
- ✅ `JOB_DELETED = "job_deleted"` added to `EventType` enum
- ✅ `JOB_RESTARTED = "job_restarted"` added to `EventType` enum

#### `backend/app/main.py` (Session 19)
- ✅ Inline migration block runs `ALTER TABLE jobs ADD COLUMN deleted_at DATETIME` on every startup; silently ignored if column already exists

#### `backend/app/services/job_manager.py` (Session 19)
- ✅ `cleanup_job` — soft-delete: sets `deleted_at = now()`, removes files from disk, keeps DB row, logs `JOB_DELETED`
- ✅ `get_all_jobs` — filters `deleted_at IS NULL` so deleted jobs are hidden from the main list
- ✅ `find_completed_by_filename_and_size` — also excludes deleted jobs from duplicate detection
- ✅ `get_daily_stats` — returns `deleted_count` and `deleted_spend_usd`; `spend_all_time_usd` includes ALL jobs
- ✅ `get_deleted_jobs(db, limit, offset)` — paginated list of soft-deleted jobs (newest first) with total count
- ✅ `reset_job_for_rerun(db, job_id)` — resets status/progress/stages/tokens/cost to initial state in-place for the same job_id; logs `JOB_RESTARTED`

#### `backend/app/api/endpoints/activity.py` (Session 19)
- ✅ `GET /api/activity/deleted-jobs?limit=20&offset=0` — paginated response `{ total, limit, offset, items[] }`

#### `backend/app/api/endpoints/conversion.py` (Session 19)
- ✅ `convert_file` and `retry_job` now pass `model=settings.ai_model` at `create_job` time
- ✅ `retry_job` rewritten: resets the existing job via `reset_job_for_rerun`, re-enqueues the same `job_id` — no new job is created
- ✅ `on_progress` replaced queue+consumer pattern with direct `async def on_progress` that commits to DB inline before the next stage starts

#### `backend/app/pipeline/orchestrator.py` (Session 19)
- ✅ `_fire_progress` changed to `async def`; awaits the callback when it returns a coroutine
- ✅ All 6 stage methods `await self._fire_progress(...)` — DB write completes before next stage begins
- ✅ `await asyncio.sleep(0)` removed from all stages (no longer needed)
- ✅ End-of-stage fires added: parse→20%, normalize→35%, transform→80%, enrich→84%
- ✅ Cache-hit classify path fires at 60% before returning
- ✅ `_on_batch` made `async def` for per-batch classify progress updates

#### `backend/app/pipeline/classifier.py` (Session 19)
- ✅ `on_progress` in `classify_with_semaphore` now checks `asyncio.iscoroutine(r)` and `await`s it (both checkpoint fast-path and API slow-path)

#### Frontend (Session 19)
- ✅ `src/types/api.ts` — `ActivityStats` gets `deleted_count?` / `deleted_spend_usd?`; `DeletedJobSummary` and `DeletedJobsPage` interfaces added; `toUIJob` model fallback changed to `'gpt-5-mini'`
- ✅ `src/services/api.ts` — `getDeletedJobs(limit, offset)` method added
- ✅ `src/pages/Activity.tsx` — Deleted jobs card with paginated table (20/page, prev/next); "Spend (all time)" footnote shows `· incl. deleted` when applicable
- ✅ `src/pages/JobsList.tsx` — Resume (▶) button added for `paused` status jobs
- ✅ `src/components/JobDrawer.tsx` — "Resume" button added in drawer header for `paused` status jobs
- ✅ `src/App.tsx` — toast message updated to "Job restarted"

---

## 🐛 Known Issues Resolved (Session 19)

| Issue | Session | Fix |
|-------|---------|-----|
| Deleted jobs excluded from lifetime spend total | 19 | Soft delete preserves DB row; `spend_all_time_usd` sums all jobs regardless of `deleted_at` |
| Deleted job history not visible anywhere | 19 | Activity page "Deleted jobs" card with paginated table |
| Deleted jobs table could load hundreds of records at once | 19 | Server-side pagination: `limit`/`offset` params, 20 rows/page default, 100 max |
| Pipeline stages showed `—` throughout run; progress stuck at 0% | 19 | `asyncio.sleep(0)` replaced by awaited `async on_progress` callbacks; each DB commit is synchronous from pipeline's perspective |
| Running/paused jobs showed "Claude Sonnet 4.6" model | 19 | `create_job` now passes `settings.ai_model`; frontend fallback changed to `'gpt-5-mini'` |
| Paused jobs had no Resume button | 19 | Resume (▶) button added to table row and drawer for `paused` status |
| Retry/Resume created a new duplicate job in the list | 19 | `/retry/{job_id}` rewritten to reset and re-enqueue the same job_id in-place |

---

**Last Updated**: 16 May 2026 (Session 19)  
**Version**: 3.3.0  
**Status**: Full SaaS UI live — live stage-by-stage progress — sequential job queue — soft delete with spend tracking — resume/retry in-place — GPT-5 Mini default — TypeScript build clean
