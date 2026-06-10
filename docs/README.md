# ICC XML Conversion - Documentation Index

> **Documentation Hub for ICC XML v1.0 → v2.0 Conversion Project**  
> All technical specifications, guidelines, and architecture documents

---

## 📚 Documentation Structure

### 0. QA Bug Tracking

#### [QA_BUG_TRACKER.md](QA_BUG_TRACKER.md)
**Active QA bug register** — canonical record for all QA-identified defects

**Contents**:
- Unique bug IDs (`QA-NNN`) with severity, status, root cause, fix, and verification
- Sectioned by area: Pipeline/XML, Frontend/UI, Auth, API/Backend, Performance
- Summary table at the bottom for quick status overview

**Read this to**: Find, track, and record QA bugs as they are discovered and fixed.

---

### 1. Architecture & Design

#### [Project_Overview_Architecture.md](Project_Overview_Architecture.md)
**Complete system architecture and design** (1800+ lines)

**Contents**:
- What we're building and why
- 6-stage conversion pipeline architecture
- Complete component breakdown (Frontend, Backend, Pipeline)
- Technology stack justification
- Data flow examples with code
- Critical considerations and rules
- Development phases and success criteria

**Read this to**: Understand the complete system design and how all components fit together.

---

### 2. ICC Specifications

#### [ICC_XML2_Agent_Standard.md](ICC_XML2_Agent_Standard.md)
**Official ICC XML 2.0 conversion rules and standards**

**Contents**:
- XML 2.0 schema specifications (v1.29.04)
- Schematron validation rules (BC01.00.07 - 268+ rules)
- Element mapping rules (v1.0 → v2.0)
- ID transformation rules (P1/P2 → V1.0/V2.0)
- Critical constraints (MathML, images, casing)
- Document skeleton and required elements

**Read this to**: Understand the official ICC rules that MUST be followed during conversion.

---

#### [ICC_XML2_Tech_Stack.md](ICC_XML2_Tech_Stack.md)
**Complete technology stack specification**

**Contents**:
- Programming language: Python 3.11+
- Dependency management: Poetry 1.8+
- XML processing: lxml 5.2.0+
- Web framework: FastAPI 0.111+
- AI integration: Anthropic Claude Sonnet 4
- Pipeline orchestration: LangGraph
- Frontend: React 18 + TypeScript + Vite
- Installation and configuration guides
- Tool-specific usage patterns

**Read this to**: Understand technology choices, installation requirements, and configuration.

---

#### [ICC_XML_V1_to_V2_Conversion.md](ICC_XML_V1_to_V2_Conversion.md)
**Detailed conversion guidelines and examples**

**Contents**:
- Element-by-element conversion rules
- Complex transformation patterns
- Edge case handling
- Validation requirements
- Common pitfalls and solutions
- Before/after examples

**Read this to**: Understand specific conversion rules and how to handle edge cases.

---

## 🚀 Quick Start Guide

### For New Sessions / AI Agents

Read documentation in this order:

1. **[../.aicontext](../.aicontext)** (root) - Quick reference guide
2. **[../DEVELOPMENT.md](../DEVELOPMENT.md)** (root) - Current project status
3. **[../PROGRESS.md](../PROGRESS.md)** (root) - Latest session updates
4. **[Project_Overview_Architecture.md](Project_Overview_Architecture.md)** - Architecture details
5. **[ICC_XML2_Agent_Standard.md](ICC_XML2_Agent_Standard.md)** - Conversion rules

### For Implementation Work

**Building the pipeline?**
→ Read [Project_Overview_Architecture.md](Project_Overview_Architecture.md) sections:
- "Core Components Breakdown" → "Conversion Pipeline"
- "Data Flow Example"

**Writing conversion logic?**
→ Read [ICC_XML2_Agent_Standard.md](ICC_XML2_Agent_Standard.md) sections:
- "ID Rules"
- "Element Mapping Rules"
- Critical rules (MathML, images, etc.)

**Setting up environment?**
→ Read [ICC_XML2_Tech_Stack.md](ICC_XML2_Tech_Stack.md) sections:
- "Core Technology Stack"
- "Dependency Management"
- Installation guides

**Implementing validation?**
→ Read [XSD_SCHEMATRON_VALIDATION_GUIDE.md](XSD_SCHEMATRON_VALIDATION_GUIDE.md) sections:
- "Understanding XSD vs Schematron"
- "XSD Validation Implementation"
- "Schematron Validation Implementation"
- "Common Validation Errors"

---

## 📊 Documentation Status

| Document | Status | Last Updated | Lines |
|----------|--------|--------------|-------|
| Project_Overview_Architecture.md | ✅ Complete | 15 May 2026 (S11) | 1800+ |
| ICC_XML2_Agent_Standard.md | ✅ Complete | (from ICC) | 2000+ |
| ICC_XML2_Tech_Stack.md | ✅ Complete | (from ICC) | 1500+ |
| ICC_XML_V1_to_V2_Conversion.md | ✅ Complete | (from ICC) | 2000+ |
| XSD_SCHEMATRON_VALIDATION_GUIDE.md | ✅ Complete | 15 May 2026 | 1000+ |
| VALIDATION_QUICK_REFERENCE.md | ✅ Complete | 15 May 2026 | 300+ |
| VALIDATION_FLOW_DIAGRAM.md | ✅ Complete | 15 May 2026 | 400+ |
| IMPLEMENTATION_SUMMARY.md | ✅ Complete | 15 May 2026 (S11) | 350+ |
| SESSION_8_CHANGES.md | ✅ Complete | 14 May 2026 | — |
| SESSION_9_CHANGES.md | ✅ Complete | 15 May 2026 | — |
| SESSION_10_CHANGES.md | ✅ Complete | 15 May 2026 | — |
| SESSION_11_CHANGES.md | ✅ Complete | 15 May 2026 (S11) | — |
| SESSION_12_CHANGES.md | ✅ Complete | 15 May 2026 (S12) | — |
| SESSION_13_CHANGES.md | ✅ Complete | 15 May 2026 (S13) | — |
| SESSION_14_CHANGES.md | ✅ Complete | 15 May 2026 (S14) | — |
| SESSION_15_CHANGES.md | ✅ Complete | 15 May 2026 (S15) | — |
| SESSION_15b_CHANGES.md | ✅ Complete | 15 May 2026 (S15b) | — |
| SESSION_16_CHANGES.md | ✅ Complete | 15 May 2026 (S16) | — |
| SESSION_17_CHANGES.md | ✅ Complete | 15 May 2026 (S17) | — |
| SESSION_18_CHANGES.md | ✅ Complete | 16 May 2026 (S18) | — |
| SESSION_19_CHANGES.md | ✅ Complete | 16 May 2026 (S19) | — |
| SESSION_20_CHANGES.md | ✅ Complete | 16 May 2026 (S20) | — |
| SESSION_21_CHANGES.md | ✅ Complete | 16 May 2026 (S21) | — |
| SESSION_22_CHANGES.md | ✅ Complete | 16 May 2026 (S22) | — |
| SESSION_23_CHANGES.md | ✅ Complete | 17 May 2026 (S23) | — |
| SESSION_24_CHANGES.md | ✅ Complete | 17 May 2026 (S24) | — |
| SESSION_25_CHANGES.md | ✅ Complete | 18 May 2026 (S25) | — |
| SESSION_26_CHANGES.md | ✅ Complete | 19 May 2026 (S26) | — |
| SESSION_27_CHANGES.md | ✅ Complete | 19 May 2026 (S27) | — |
| SESSION_28_CHANGES.md | ✅ Complete | 20 May 2026 (S28) | — |
| **QA_BUG_TRACKER.md** | ✅ Active | 20 May 2026 (S28) | — |

---

## 🔍 Quick Reference

### Critical Rules (Never Break These)

From [ICC_XML2_Agent_Standard.md](ICC_XML2_Agent_Standard.md):

1. ❌ **NEVER generate MathML** - use `<image>` elements for equations
2. ❌ **NEVER modify image files** - only copy to `outputs/Images/`
3. ❌ **NEVER change text casing** unless explicitly required
4. ✅ **ALWAYS transform IDs**: `P1`/`P2` → `V1.0`/`V2.0`
5. ✅ **ALWAYS update `rid` attributes** (they don't auto-refresh)
6. ✅ **ALWAYS validate with both XSD and Schematron** - see [XSD_SCHEMATRON_VALIDATION_GUIDE.md](XSD_SCHEMATRON_VALIDATION_GUIDE.md)

### Key Transformations

| XML v1.0 | XML v2.0 | Notes |
|----------|----------|-------|
| `<section class="chapter">` | `<level-1 role="chapter">` | Add `<body>` after `<titlegroup>` |
| `<section class="section">` | `<level-2>`, `<level-3>`, etc. | Sequential nesting |
| `<span class="italic">` | `<emphasis>` | Inline formatting |
| `<table>` with number | `<table role="code">` (CALS) | Convert to CALS model |
| `IBC2024P1_Ch08` | `IBC2024V1.0_Vo1_Ch08` | ID transformation |

### Technology Stack Summary

From [ICC_XML2_Tech_Stack.md](ICC_XML2_Tech_Stack.md):

- **Language**: Python 3.11+
- **Framework**: FastAPI 0.111+
- **XML Library**: lxml 5.2.0+
- **AI**: Claude Sonnet 4 (Anthropic)
- **Orchestration**: LangGraph
- **Validation**: XSD v1.29.04 + Schematron BC01.00.07

---

## 📁 Project Root Documentation

In addition to these technical docs, the project root contains:

- **[../.aicontext](../.aicontext)** - Quick reference for AI agents
- **[../README.md](../README.md)** - Project overview and setup guide
- **[../DEVELOPMENT.md](../DEVELOPMENT.md)** - Current project status tracker
- **[../PROGRESS.md](../PROGRESS.md)** - Session-by-session changelog

---

## 🎯 Documentation Guidelines

### When to Update

- **Project_Overview_Architecture.md**: When architecture changes (rare)
- **ICC specs**: Don't modify (official ICC documents)
- **Root docs**: Update frequently as work progresses

### Cross-References

All documentation uses relative links for easy navigation:
- Links within docs/: `[File](File.md)`
- Links to root: `[File](../File.md)`
- Links to code: `[File](../backend/app/file.py)`

---

**Maintained by**: ICC XML Conversion Team  
**Last Updated**: 20 May 2026 (Session 28)  
**Version**: 2.8.0
