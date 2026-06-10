# ICC XML Conversion Project - Documentation Map

> **Visual guide to all documentation files and their purposes**  
> Last Updated: 15 May 2026

---

## � Folder Organization

```
LCS-hub-v1/
├── services/            ← 📦 MULTIPLE SERVICES (icc-xml-api, frontend, alt-text, etc.)
├── guides/              ← 📚 HUMAN-READABLE GUIDES (Learning & Reference)
├── docs/                ← 🔧 TECHNICAL IMPLEMENTATION DOCS
├── nginx/               ← 🌐 Nginx gateway reverse proxy
└── scripts/             ← 🛠️ Centralized CLI & maintenance scripts
```

**Navigation:**
- **Want to learn?** → [guides/](#-user-guides--learning-materials-guides) folder
- **Need technical details?** → [docs/](#-technical-documentation-docs) folder
- **Working on features?** → [Root documentation](#-session-tracking--status-root-level)

---

## 📖 Quick Start Paths

### 🆕 New to the Project?
1. [README.md](#readmemd-) (5 min) - Overview & setup
2. [guides/AI_LEARNING_AND_ACCURACY.md](#ai_learning_and_accuracymd--ai-accuracy-guide) (25 min) - Understand AI
3. [docs/Project_Overview_Architecture.md](#project_overview_architecturemd--must-read) (45 min) - Architecture
4. [guides/CACHE_QUICK_REFERENCE.md](#cache_quick_referencemd--cache-quick-reference) (3 min) - Save money!

### 💰 Cost Management?
1. [guides/COST_TRACKING_GUIDE.md](#cost_tracking_guidemd--cost-tracking-quick-reference) (5 min)
2. [guides/CACHE_QUICK_REFERENCE.md](#cache_quick_referencemd--cache-quick-reference) (3 min)
3. Run: `python3 manage_cache.py list`

### 🤖 Understanding AI Learning?
1. [guides/AI_LEARNING_AND_ACCURACY.md](#ai_learning_and_accuracymd--ai-accuracy-guide) (25 min) - Complete guide
2. Run: `python3 demo_few_shot_learning.py`

### 🔧 Implementing Features?
1. [PROGRESS.md](#progressmd--session-changelog) - Current status
2. [docs/Project_Overview_Architecture.md](#project_overview_architecturemd--must-read) - Architecture
3. Relevant technical docs in [docs/](#-technical-documentation-docs)

---

## �📂 Complete Documentation Structure

```
/home/arunkumart/Desktop/LCS/ICC/XML1-2/
│
├── 📋 SESSION TRACKING & STATUS (Root Level)
│   │
│   ├── .aicontext ⭐ START HERE for new sessions
│   │   └── Quick reference guide for AI agents
│   │       • Critical rules and constraints
│   │       • Technology stack summary
│   │       • Current status at a glance
│   │       • Quick troubleshooting
│   │       Size: ~8KB | Read Time: 3-5 min
│   │
│   ├── README.md ⭐ Project overview
│   │   └── Setup instructions and quick start
│   │       • What this project does
│   │       • Installation guide
│   │       • Development commands
│   │       • API documentation
│   │       Size: ~12KB | Read Time: 5-7 min
│   │
│   ├── DOCUMENTATION_MAP.md ⭐ This file!
│   │   └── Navigation hub for all documentation
│   │       • Visual folder structure
│   │       • Quick start paths
│   │       • File descriptions
│   │       Size: ~20KB | Read Time: 10-15 min
│   │
│   ├── PROGRESS.md ⭐ Session changelog
│   │   └── Session-by-session work log
│   │       • Sessions 1-12 work logs
│   │       • Work completed, issues, learnings
│   │       • Handoff notes
│   │       Size: ~45KB | Grows over time
│   │
│   ├── COST_TRACKING_IMPLEMENTATION.md ⭐ Implementation details
│   │   └── Technical implementation of cost tracking
│   │       • Cost tracker module design
│   │       • Pipeline integration details
│   │       • File formats and structures
│   │       Size: ~25KB | Read Time: 15-20 min
│   │
│   ├── manage_cache.py ⭐ Cache management CLI
│   │   └── Command-line tool for cache operations
│   │       • list/delete/stats/clear commands
│   │       • Usage: python3 manage_cache.py [command]
│   │
│   ├── demo_few_shot_learning.py ⭐ Few-shot learning demo
│   │   └── Shows how to improve AI accuracy
│   │       • Before/after examples
│   │       • Copy-paste ready improved prompt
│   │       • Usage: python3 demo_few_shot_learning.py
│   │
│   └── test_*.py ⭐ Demo/test scripts
│       └── Various testing and demo scripts
│
├── 📚 USER GUIDES & LEARNING MATERIALS (guides/)
│   │
│   ├── README.md ⭐ Guides folder index
│   │   └── Complete session documentation (one per major session)
│   │       • SESSION_2_SUMMARY.md - Core pipeline implementation
│   │       • SESSION_3_SUMMARY.md - Frontend development
│   │       • SESSION_4_SUMMARY.md - UI completion & debugging
│   │       • SESSION_5_SUMMARY.md - Real-time progress & logging
│   │       • Comprehensive work breakdown
│   │       • Code examples and decisions
│   │       • Testing and verification
│   │       Size: ~15-30KB each | Read Time: 10-15 min each
│   │
│   ├── COST_TRACKING_IMPLEMENTATION.md ⭐ Cost tracking deep dive
│   │   └── Comprehensive cost tracking implementation
│   │       • Cost tracker module details
│   │       • Pipeline integration
│   │       • Output file formats (JSON + CSV)
│   │       • API response enhancement
│   │       • Usage examples and testing
│   │       Size: ~25KB | Read Time: 15-20 min
│   │
│   ├── COST_TRACKING_GUIDE.md ⭐ Cost tracking quick reference
│   │   └── Quick reference for using cost tracking
│   │       • How to view costs
│   │       • Cost structure and pricing
│   │       • Integration status
│   │       • Files modified
│   │       Size: ~8KB | Read Time: 5-7 min
│   │
│   ├── test_cost_tracking.py ⭐ Cost tracking demo script
│   │   └── Executable script to demo cost tracking
│   │       • Shows cumulative statistics
│   │       • Lists recent conversions
│   │       • Usage instructions
│   │       Size: ~5KB | Runtime: <1 sec
│   │
│   ├── CACHE_MANAGEMENT.md ⭐⭐ Cache management guide
│   │   └── Complete guide for classification cache
│   │       • How caching works
│   │       • Cache structure and identification
│   │       • CLI and API management
│   │       • Use cases and troubleshooting
│   │       • Best practices
│   │       Size: ~25KB | Read Time: 20 min
│   │
│   ├── manage_cache.py ⭐ Cache management CLI tool
│   │   └── Command-line tool for cache operations
│   │       • List/delete/clear cached files
│   │       • Interactive confirmations
│   │       • Usage: python3 manage_cache.py list
│   │       Size: ~8KB | Executable
│   │
│   ├── README.md ⭐ Guides folder index
│   │   └── Navigation for human-readable docs
│   │       • Reading order guide
│   │       • Quick start for beginners
│   │       Size: ~4KB | Read Time: 3-4 min
│   │
│   ├── AI_LEARNING_AND_ACCURACY.md ⭐⭐ AI accuracy guide
│   │   └── Comprehensive AI learning guide (MUST READ!)
│   │       • Why LLMs aren't 100% accurate
│   │       • Why you can't retrain Claude
│   │       • Few-shot learning (add examples)
│   │       • RAG (Retrieval-Augmented Generation)
│   │       • Human-in-the-loop validation
│   │       • Practical roadmap
│   │       • Measuring accuracy
│   │       Size: ~35KB | Read Time: 25-30 min
│   │
│   ├── CACHE_MANAGEMENT.md ⭐⭐ Cache system guide
│   │   └── Complete classification cache guide
│   │       • How caching works (SHA256)
│   │       • Cache structure and formats
│   │       • CLI and API management
│   │       • Use cases and troubleshooting
│   │       • Best practices
│   │       Size: ~25KB | Read Time: 15-20 min
│   │
│   ├── CACHE_QUICK_REFERENCE.md ⭐ Cache quick reference
│   │   └── Quick reference card for cache
│   │       • Common commands (copy-paste ready)
│   │       • API endpoints
│   │       • Common scenarios
│   │       • When to delete cache
│   │       Size: ~5KB | Read Time: 3-5 min
│   │
│   ├── COST_TRACKING_GUIDE.md ⭐ Cost tracking quick reference
│   │   └── How to use cost tracking
│   │       • View cost reports
│   │       • Understand pricing
│   │       • Optimize spending
│   │       Size: ~8KB | Read Time: 5-7 min
│   │
│   ├── DEVELOPMENT.md ⭐ Development guide
│   │   └── Development workflow and practices
│   │       • Development phases
│   │       • Project structure
│   │       • Best practices
│   │       Size: ~16KB | Read Time: 10-12 min
│   │
│   └── SESSION_*_SUMMARY.md ⭐ Historical session reports
│       └── Detailed session-by-session reports
│           • SESSION_2_SUMMARY.md - Core pipeline
│           • SESSION_3_SUMMARY.md - Frontend
│           • SESSION_4_SUMMARY.md - UI completion
│           • SESSION_5_SUMMARY.md - Real-time progress
│           Size: ~8-20KB each | Read Time: 10-20 min each
│
├── 📚 TECHNICAL DOCUMENTATION (docs/)
│   │
│   ├── README.md ⭐ Documentation index
│   │   └── Navigation hub for all technical docs
│   │       • Links to all documents
│   │       • Reading order guide
│   │       • Quick reference tables
│   │       Size: ~6KB | Read Time: 3-4 min
│   │
│   ├── Project_Overview_Architecture.md ⭐⭐⭐ MUST READ
│   │   └── Complete system architecture (1800+ lines)
│   │       • What we're building and why
│   │       • 6-stage pipeline architecture
│   │       • Component breakdowns with code examples
│   │       • Technology stack justification
│   │       • Data flow examples
│   │       • Critical considerations
│   │       • Development phases
│   │       • Success criteria
│   │       Size: ~65KB | Read Time: 30-45 min
│   │
│   ├── ICC_XML2_Agent_Standard.md ⭐⭐⭐ Official ICC spec
│   │   └── XML 2.0 conversion rules and standards
│   │       • Schema version: v1.29.04
│   │       • Schematron: BC01.00.07 (268+ rules)
│   │       • Element mapping rules
│   │       • ID transformation rules (P1/P2 → V1.0/V2.0)
│   │       • Critical constraints (MathML, images)
│   │       • Document skeleton
│   │       Size: ~38KB | Read Time: 25-35 min
│   │
│   ├── ICC_XML2_Tech_Stack.md ⭐⭐ Technology specs
│   │   └── Complete technology stack specification
│   │       • Python 3.11+ rationale
│   │       • Poetry dependency management
│   │       • lxml for XML processing
│   │       • FastAPI for web framework
│   │       • Anthropic Claude integration
│   │       • LangGraph orchestration
│   │       • Installation guides
│   │       • Configuration examples
│   │       Size: ~32KB | Read Time: 20-30 min
│   │
   ├── ICC_XML_V1_to_V2_Conversion.md ⭐⭐ Conversion guide
   │   └── Detailed conversion guidelines
   │       • Element-by-element rules
   │       • Complex transformation patterns
   │       • Edge case handling
   │       • Validation requirements
   │       • Before/after examples
   │       Size: ~41KB | Read Time: 25-35 min
   │
   ├── XSD_SCHEMATRON_VALIDATION_GUIDE.md ⭐⭐ Validation guide
   │   └── Complete XSD and Schematron validation guide
   │       • Understanding XSD vs Schematron
   │       • XSD validation implementation
   │       • Schematron validation implementation
   │       • Validation report structure
   │       • Common validation errors and fixes
   │       • Setting up schema files
   │       • Best practices and troubleshooting
   │       Size: ~55KB | Read Time: 30-40 min
   │
   ├── VALIDATION_QUICK_REFERENCE.md ⭐ Validation quick reference
   │   └── Quick lookup for validation commands
   │       • Quick validation commands
   │       • XSD vs Schematron comparison
   │       • Common errors and fixes
   │       • Batch validation examples
   │       • Troubleshooting tips
   │       Size: ~12KB | Read Time: 5-8 min
   │
   ├── VALIDATION_FLOW_DIAGRAM.md ⭐ Validation flow diagrams
   │   └── Visual validation pipeline diagrams
   │       • Stage 6 validation flow
   │       • Error handling flows
   │       • Decision trees
   │       • Performance considerations
   │       • Integration with pipeline
   │       Size: ~15KB | Read Time: 10-15 min
   │
   ├── SESSION_12_CHANGES.md ⭐ Session 12 change log
   │   └── Stage 6 validation live — schema files created
   │       • Root cause analysis (empty schemas/ dir)
   │       • New files: icc-schema.xsd v1.29.04, bc-schematron.sch BC01.00.07
   │       • 24 Schematron rules across 10 patterns
   │       • End-to-end validation results (XSD ✅, 575× BC-R0060 tbody logged)
   │       • Modified: test_validator.py (real schema, correct namespace)
   │       Size: ~5KB | Read Time: 5 min
   │
   ├── SESSION_13_CHANGES.md ⭐ Session 13 change log
   │   └── Validation fixes, job persistence, batch checkpoints, resume
   │       • XSD anyAttribute ##any fix (168 errors → 0)
   │       • COMPLETED_WITH_WARNINGS no longer marked FAILED
   │       • Job persistence (cache/jobs/*.json, survives restart)
   │       • Per-stage/per-batch progress (current_stage, stage_detail)
   │       • BatchCheckpointManager: save/resume per AI batch
   │       • /api/retry and /api/checkpoint-status endpoints
   │       Size: ~5KB | Read Time: 5 min
   │
   ├── SESSION_14_CHANGES.md ⭐ Session 14 change log
   │   └── 4 transformer/table bug fixes; 179 tests pass
   │       • BC-R0060 empty tbody/thead guard (575 occurrences fixed)
   │       • xref drop fix: recurse into unknown spans in _copy_inline_content
   │       • Table cell inline content restored via copy_inline_content callback
   │       • ins/change-tracking in spans covered by xref fix
   │       Size: ~4KB | Read Time: 5 min
   │
   └── SESSION_15_CHANGES.md ⭐ Session 15 change log
       └── SQLite DB setup; async job manager rewrite; activity API; 181 tests pass
           • New db/ package: Job/JobStage/Event ORM models
           • Alembic initial migration (ba2f87f3561f)
           • job_manager.py full async rewrite with SQLite persistence
           • GET /api/activity/stats and GET /api/activity/events endpoints
           • 6 new DB integration tests; pytest.ini asyncio_mode=auto
           Size: ~5KB | Read Time: 5 min
│
└── 🗂️ MEMORY (not in repo, in agent context)
    └── /memories/session/icc-xml-conversion-project.md
        └── Current session state for AI continuity
            • What's completed
            • What's in progress
            • Next steps
            • Context for handoff
```

---

## 🎯 Reading Paths by Role

### Path 1: New AI Agent Starting Fresh Session
1. **.aicontext** (3 min) - Get oriented
2. **DEVELOPMENT.md** (5 min) - Current status
3. **PROGRESS.md** (3 min) - Latest work
4. **docs/Project_Overview_Architecture.md** (30 min) - Deep dive
5. Continue from "Next Steps" in DEVELOPMENT.md

**Total Time**: ~45 minutes to full context

---

### Path 2: Implementing Conversion Logic
1. **docs/ICC_XML2_Agent_Standard.md** (30 min) - Rules
2. **docs/ICC_XML_V1_to_V2_Conversion.md** (25 min) - Examples
3. **docs/Project_Overview_Architecture.md** (focus on Pipeline section) (15 min)
4. **.aicontext** (5 min) - Quick reference while coding

**Total Time**: ~75 minutes

---

### Path 3: Implementing Validation ✅ (Complete — Session 12)
1. **docs/XSD_SCHEMATRON_VALIDATION_GUIDE.md** (35 min) - Complete guide
2. **docs/VALIDATION_QUICK_REFERENCE.md** (7 min) - Quick reference
3. **docs/SESSION_12_CHANGES.md** (5 min) - What was built and why
4. **docs/VALIDATION_FLOW_DIAGRAM.md** (12 min) - Visual flows

**Total Time**: ~60 minutes  
**Status**: XSD and Schematron validation live; schemas bundled in `backend/schemas/`

---

### Path 3: Setting Up Development Environment
1. **README.md** (5 min) - Setup guide
2. **docs/ICC_XML2_Tech_Stack.md** (20 min) - Technology details
3. **DEVELOPMENT.md** (5 min) - Current configuration
4. Start installation

**Total Time**: ~30 minutes + installation time

---

### Path 4: Understanding Architecture
1. **docs/README.md** (3 min) - Documentation index
2. **docs/Project_Overview_Architecture.md** (45 min) - Complete architecture
3. **docs/ICC_XML2_Tech_Stack.md** (20 min) - Technology rationale

**Total Time**: ~70 minutes

---

## 📊 Documentation Metrics

| Document | Category | Priority | Size | Read Time | Last Updated |
|----------|----------|----------|------|-----------|--------------|
| .aicontext | Session | ⭐⭐⭐ | 8KB | 3-5 min | 13 May 2026 |
| README.md | Session | ⭐⭐ | 10KB | 5-7 min | 13 May 2026 |
| DEVELOPMENT.md | Session | ⭐⭐⭐ | 8KB | 4-6 min | 13 May 2026 |
| PROGRESS.md | Session | ⭐⭐ | 6KB | 3-4 min | 13 May 2026 |
| docs/README.md | Technical | ⭐⭐ | 6KB | 3-4 min | 13 May 2026 |
| docs/Project_Overview_Architecture.md | Technical | ⭐⭐⭐ | 65KB | 30-45 min | 13 May 2026 |
| docs/ICC_XML2_Agent_Standard.md | Spec | ⭐⭐⭐ | 38KB | 25-35 min | From ICC |
| docs/ICC_XML2_Tech_Stack.md | Spec | ⭐⭐ | 32KB | 20-30 min | From ICC |
| docs/ICC_XML_V1_to_V2_Conversion.md | Spec | ⭐⭐ | 41KB | 25-35 min | From ICC |
| docs/XSD_SCHEMATRON_VALIDATION_GUIDE.md | Technical | ⭐⭐ | 55KB | 30-40 min | 15 May 2026 |
| docs/VALIDATION_QUICK_REFERENCE.md | Technical | ⭐⭐ | 12KB | 5-8 min | 15 May 2026 |
| docs/VALIDATION_FLOW_DIAGRAM.md | Technical | ⭐ | 15KB | 10-15 min | 15 May 2026 |
| docs/SESSION_12_CHANGES.md | Session | ⭐ | 5KB | 5 min | 15 May 2026 |
| docs/SESSION_13_CHANGES.md | Session | ⭐ | 5KB | 5 min | 15 May 2026 |
| docs/SESSION_14_CHANGES.md | Session | ⭐ | 4KB | 5 min | 15 May 2026 |
| docs/SESSION_15_CHANGES.md | Session | ⭐ | 5KB | 5 min | 15 May 2026 |
| backend/schemas/icc-schema.xsd | Schema | ⭐⭐⭐ | ~18KB | — | 15 May 2026 |
| backend/schemas/bc-schematron.sch | Schema | ⭐⭐⭐ | ~10KB | — | 15 May 2026 |

**Total Documentation**: ~274KB | **Total Read Time**: ~2.5-3.5 hours for complete understanding  
**Sessions covered**: 15 | **Tests passing**: 181

---

## 🔄 Update Frequency

| Document | Update Frequency | Updated By |
|----------|-----------------|------------|
| .aicontext | Rarely (only for critical rule changes) | Any session |
| README.md | Occasionally (setup changes) | Any session |
| DEVELOPMENT.md | Frequently (after each task completion) | Every session |
| PROGRESS.md | Always (end of every session) | Every session |
| docs/README.md | Rarely (only when adding new docs) | Any session |
| docs/Project_Overview_Architecture.md | Rarely (only for architecture changes) | Lead dev |
| docs/XSD_SCHEMATRON_VALIDATION_GUIDE.md | Rarely (only for schema/rule changes) | Any session |
| docs/VALIDATION_QUICK_REFERENCE.md | Rarely (when commands or rules change) | Any session |
| docs/SESSION_*_CHANGES.md | Never (frozen change logs) | Session that created them |
| docs/ICC specs | Never (official ICC documents) | ICC only |
| backend/schemas/*.xsd / *.sch | Never (schema files are versioned) | ICC only |

---

## 🎨 Document Purposes

### Session Tracking Documents (Root)
**Purpose**: Track current work, provide continuity across sessions
**Audience**: AI agents, developers
**Style**: Concise, actionable, current
**Updates**: Frequent

### Technical Documentation (docs/)
**Purpose**: Reference material, specifications, architecture
**Audience**: Developers, architects, ICC team
**Style**: Comprehensive, detailed, examples
**Updates**: Rare (only for major changes)

---

## 🔍 Cross-Reference Map

```
.aicontext
  ├─→ DEVELOPMENT.md (for current status)
  ├─→ PROGRESS.md (for latest work)
  └─→ docs/Project_Overview_Architecture.md (for architecture)

README.md
  ├─→ .aicontext (for quick start)
  ├─→ DEVELOPMENT.md (for status)
  ├─→ docs/README.md (for full docs)
  └─→ All docs/ files (for references)

DEVELOPMENT.md
  ├─→ PROGRESS.md (for history)
  ├─→ docs/Project_Overview_Architecture.md (for architecture)
  └─→ docs/ICC specs (for rules)

PROGRESS.md
  ├─→ DEVELOPMENT.md (for overall status)
  └─→ docs/* (for context)

docs/README.md
  ├─→ All docs/ files (index)
  └─→ Root docs (navigation)

docs/Project_Overview_Architecture.md
  ├─→ docs/ICC_XML2_Agent_Standard.md (for rules)
  ├─→ docs/ICC_XML2_Tech_Stack.md (for tech specs)
  └─→ docs/ICC_XML_V1_to_V2_Conversion.md (for examples)

docs/ICC specs
  └─→ Each other (for related rules)
```

---

## ✅ Documentation Quality Checklist

- [x] All docs have clear purpose and audience
- [x] Cross-references use relative links
- [x] Update dates present on all docs
- [x] Consistent formatting (Markdown)
- [x] Clear navigation paths
- [x] Quick reference sections
- [x] Code examples where appropriate
- [x] No broken links
- [x] Organized into logical folders
- [x] Index/README in docs/ folder

---

## 📝 Best Practices

### When Adding New Documentation
1. Add to appropriate folder (root vs docs/)
2. Update docs/README.md index
3. Add cross-references in related docs
4. Update this map
5. Add to .gitignore if needed (e.g., generated docs)

### When Updating Existing Documentation
1. Update "Last Updated" date
2. Check all cross-references still valid
3. Update related docs if needed
4. Note major changes in PROGRESS.md

### When Starting New Session
1. Read .aicontext first
2. Check DEVELOPMENT.md for status
3. Review PROGRESS.md for latest work
4. Continue from "Next Steps"
5. Update PROGRESS.md at end of session

---

**Created**: 13 May 2026  
**For**: Easy navigation and organization of all project documentation  
**Maintained by**: All contributors (keep this up to date!)
