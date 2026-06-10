# Folder Reorganization Summary

## Current Structure (Updated: 2026-05-28)

```
XML1-2/
│
├── backend/                   ← Python FastAPI server
│   ├── app/
│   │   ├── api/               Endpoints
│   │   ├── auth/              JWT auth
│   │   ├── core/              Config, settings
│   │   ├── db/                Database models
│   │   ├── models/            Pydantic schemas
│   │   ├── pipeline/          Transformer, orchestrator, classifier
│   │   ├── services/          Business logic
│   │   └── utils/             Titlegroup builder, helpers
│   ├── alembic/               DB migrations
│   ├── cache/                 Runtime cache (jobs.db, classifications, checkpoints)
│   └── tests/                 Unit + integration tests (215 passing)
│
├── frontend/                  ← React TypeScript UI
│
├── Review/                    ← v1 + v2 XML pairs per publication
│   ├── AISC90220W2019P1/
│   ├── ANCRWBM2020P1/
│   ├── CAAC2022P2/
│   ├── CAEC2022P3/
│   ├── CNRSPSPPG2021P1/
│   ├── IBC2021P1/
│   ├── ICC12102023P1/
│   ├── ICC5002020P1/
│   └── IGCC2018P2/
│
├── patches/                   ← Fix guides for each publication + integration tools
│   ├── CAAC2022P2_fixes/
│   │   └── CAAC2022P2_patch.md
│   ├── IBC2021P1_fixes/
│   │   └── APPLY_THESE_FIXES.md
│   ├── ICC5002020P1_fixes/
│   │   └── APPLY_THESE_FIXES.md
│   ├── IGCC2018P2_fixes/
│   │   └── APPLY_THESE_FIXES.md
│   ├── integrate_transformer_methods.py   ← Integration helper script
│   └── NEW_TRANSFORMER_METHODS.py         ← New methods for other developer
│
├── docs/                      ← Technical implementation docs
│   ├── CONVERTED_FILES_KNOWLEDGE_BASE.md  ← Cross-file QA guard (actively updated)
│   ├── OPEN_TRANSFORMER_FIXES.md
│   ├── QA_BUG_TRACKER.md
│   ├── ICC_XML_V1_to_V2_Conversion.md
│   ├── ICC_XML2_Agent_Standard.md
│   ├── ICC_XML2_Tech_Stack.md
│   ├── Project_Overview_Architecture.md
│   ├── IMPLEMENTATION_SUMMARY.md
│   ├── REFACTORING_DOCUMENTATION.md
│   ├── VALIDATION_FLOW_DIAGRAM.md
│   ├── VALIDATION_QUICK_REFERENCE.md
│   ├── XSD_SCHEMATRON_VALIDATION_GUIDE.md
│   ├── COST_TRACKING_IMPLEMENTATION.md
│   ├── FILE_MANIFEST.md
│   ├── README_IMPLEMENTATION.md
│   ├── TRANSFORMER_FIX_SUMMARY.md
│   ├── VERIFICATION_REPORT.md
│   ├── DOCUMENTATION_UPDATE_LOG.md
│   ├── DOCUMENTATION_UPDATE_SUMMARY.md
│   ├── SESSION_8_CHANGES.md ... SESSION_32_SUMMARY.md  (historical session logs)
│   └── README.md
│
├── guides/                    ← Human-readable learning & reference
│   ├── README.md
│   ├── QUICK_START.md
│   ├── AI_LEARNING_AND_ACCURACY.md
│   ├── CACHE_MANAGEMENT.md
│   ├── CACHE_QUICK_REFERENCE.md
│   ├── COST_TRACKING_GUIDE.md
│   └── DEVELOPMENT.md
│
├── examples/                  ← Sample XMLs and example scripts
│   ├── xmlv1-sample.xml
│   ├── xmlv2-sample.xml
│   └── validation_example.py
│
├── schemas/                   ← ICC v2 XSD schema files (currently empty)
├── schema-client/             ← Schema client tooling
├── outputs/                   ← Generated conversion outputs (system-managed)
│   ├── costs/
│   └── *.xml
├── cache/                     ← Runtime cache (system-managed)
├── logs/                      ← app.log (system-managed)
│
├── May 21 Convertion/         ← Archive: old conversion run (2026-05-21)
│   └── *.icc-v2.xml           (AISC, ANCRWBM, CAAC, CAEC, CNRSPSPPG, CRHIRC, IBC)
│
└── [Root Files]               ← Active system / project files
    ├── README.md                  Project overview and setup
    ├── DOCUMENTATION_MAP.md       Master navigation index
    ├── REORGANIZATION_SUMMARY.md  This file
    ├── PROGRESS.md                Current session progress log
    ├── .aicontext                 Agent quick reference
    ├── .env / .env.example        Environment config
    ├── .gitignore
    ├── pyproject.toml / poetry.lock
    ├── manage_cache.py            CLI cache management tool
    ├── demo_few_shot_learning.py  AI demo script
    ├── test_classification_cache.py  One-off test scripts
    ├── test_cost_tracking.py
    └── test_transformer_complete.py
```

---

## What Goes Where — Decision Rules

| File type | Destination | Why |
|-----------|------------|-----|
| Publication patch/fix docs | `patches/<PUB_fixes>/` | Each publication gets its own subfolder |
| Integration scripts for other developers | `patches/` | Part of the patch delivery workflow |
| Technical spec / architecture / session logs | `docs/` | Implementation details |
| User-facing guides, tutorials, quick references | `guides/` | Human learning materials |
| Sample XML files | `examples/` | Reference data |
| Executable CLI tools actively used in dev | Root | Easy `python3 manage_cache.py` access |
| Generated outputs / runtime data | `outputs/`, `cache/`, `logs/` | System-managed, not committed |
| v1 + v2 XML pairs under review | `Review/<PUB>/` | One folder per publication |

---

## Change History

### 2026-05-28 (Session 35 — second reorganization pass)

**Moved to `patches/`:**
- `integrate_transformer_methods.py` ← from root
- `NEW_TRANSFORMER_METHODS.py` ← from root

**Moved to `examples/`:**
- `xmlv1-sample.xml` ← from root
- `xmlv2-sample.xml` ← from root

**Moved to `docs/`:**
- `COST_TRACKING_IMPLEMENTATION.md` ← from root
- `FILE_MANIFEST.md` ← from root
- `README_IMPLEMENTATION.md` ← from root
- `TRANSFORMER_FIX_SUMMARY.md` ← from root
- `VERIFICATION_REPORT.md` ← from root
- `DOCUMENTATION_UPDATE_LOG.md` ← from root
- `DOCUMENTATION_UPDATE_SUMMARY.md` ← from root

**Moved to `guides/`:**
- `QUICK_START.md` ← from root

---

### 2026-05-14 (First reorganization pass)

**Created `guides/` folder:**
- Moved 9 files from root: `AI_LEARNING_AND_ACCURACY.md`, `CACHE_MANAGEMENT.md`, `CACHE_QUICK_REFERENCE.md`, `COST_TRACKING_GUIDE.md`, `DEVELOPMENT.md`, `SESSION_2–5_SUMMARY.md` (4 files)
- Created `guides/README.md`

**`docs/` already contained:** Technical specs, session logs, architecture docs

---

## Root Directory — Intentionally Kept Files

These files remain at root by design:

| File | Reason |
|------|--------|
| `README.md` | Always root — entry point for new developers |
| `DOCUMENTATION_MAP.md` | Navigation index — must be root-discoverable |
| `REORGANIZATION_SUMMARY.md` | This file — meta reference |
| `PROGRESS.md` | Actively updated during sessions |
| `.aicontext` | Agent quick reference — loaded by agents at session start |
| `.env` / `.env.example` | Standard project root location |
| `pyproject.toml` / `poetry.lock` | Standard Python project root |
| `.gitignore` | Always root |
| `manage_cache.py` | CLI tool — run as `python3 manage_cache.py list` |
| `demo_few_shot_learning.py` | Demo script — run from root |
| `test_*.py` (3 files) | One-off test scripts — easy `python3 test_cost_tracking.py` |
