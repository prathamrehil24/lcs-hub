# ICC XML v1 to v2 Conversion Application - Project Overview & Architecture

> **Version:** 1.0.0  
> **Date:** 13 May 2026  
> **Purpose:** Complete architectural design and implementation guide  

---

## Table of Contents

1. [What We're Building](#what-were-building)
2. [Why This Approach](#why-this-approach)
3. [Architecture Overview](#architecture-overview)
4. [Core Components Breakdown](#core-components-breakdown)
5. [Technology Stack Justification](#technology-stack-justification)
6. [Data Flow Example](#data-flow-example)
7. [Critical Considerations](#critical-considerations)
8. [Development Phases](#development-phases)
9. [Success Criteria](#success-criteria)

---

## What We're Building

We're building an **AI-powered XML conversion system** that transforms ICC (International Code Council) XML v1.0 documents into the new XML v2.0 format. This is a complex document transformation pipeline that requires:

- **Structural transformation** (changing element names, nesting, attributes)
- **AI-assisted classification** (determining correct semantic elements)
- **Schema validation** (ensuring output meets XSD and Schematron rules)
- **Content preservation** (maintaining exact text, images, references)
- **Web-based UI** for easy file upload and conversion

### Key Features

✅ **Automated Conversion**: Upload XML v1.0, get XML v2.0 + images  
✅ **AI Intelligence**: Claude Sonnet 4 for semantic classification  
✅ **Validation**: XSD + Schematron (268+ rules)  
✅ **User-Friendly**: Web UI with drag-and-drop upload  
✅ **Production-Ready**: FastAPI backend, React frontend  

---

## Why This Approach?

### Problem Context

ICC publishes building codes (IBC, IMC, IPC, IRC, etc.) that were originally in XML v1.0 (XHTML/ePub-based) format. They're migrating to XML v2.0 (semantic schema) which has:

- Different element names (`<section>` → `<level-N>`, `<div>` → `<level-N>`)
- Complex ID transformation (`P1`/`P2` → `V1.0`/`V2.0`)
- Strict validation rules (268+ Schematron rules from BC01.00.07)
- Namespace changes (XHTML → ICC custom schema)

### Why AI is Necessary

Some conversions **cannot be done with pure XSLT/rule-based logic**:

#### 1. Ambiguous Structural Decisions
**Question**: Should this `<section>` be a `<level-1>` or `<level-2>`?  
**Answer**: Depends on semantic context, not just nesting depth.

**Example**:
```xml
<!-- Input XML v1.0 -->
<section class="chapter">
  <section class="section">  <!-- Is this level-2 or level-3? -->
    <section>                 <!-- What about this? -->
```

**AI Decision**: Analyze title patterns, numbering, parent context → `level-2`, `level-3`

#### 2. List Type Detection
**Question**: Is this `<ul>` a `type="disc"`, `type="custom"`, or `type="none"`?  
**Answer**: Must analyze child `<label>` patterns.

**Example**:
```xml
<!-- Custom labels like "A.", "B." → type="custom" -->
<ul>
  <li><span class="label">A.</span> Item text</li>
  <li><span class="label">B.</span> Item text</li>
</ul>

<!-- No labels → type="disc" -->
<ul>
  <li>Item text</li>
  <li>Item text</li>
</ul>
```

#### 3. Table/Figure Classification
**Question**: Is this a formal `<table>` or `<informal-table>`?  
**Answer**: Requires understanding numbering context and title presence.

**Formal Table**:
- Has `<number>` (e.g., "TABLE 2308.5")
- Has `<title>`
- Uses CALS table model
- `role="code"` for code tables

**Informal Table**:
- No number
- No title
- Can use HTML table model

#### 4. Correlated Content Detection
**Question**: Does this title contain two numbers that should be split?  
**Answer**: Pattern recognition required.

**Example**:
```xml
<!-- Single number -->
<number>802.1</number>

<!-- Correlated numbers (both present) -->
<number>802.1</number>
<correlated-number>E802.1</correlated-number>
```

**Claude Sonnet 4** (via Anthropic API) provides the intelligence layer for these decisions.

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────┐
│                     USER INTERFACE (React + TypeScript)              │
│                                                                       │
│  ┌─────────────────┐  ┌──────────────────┐  ┌────────────────────┐ │
│  │  File Upload    │  │  Progress Track  │  │  Download Results  │ │
│  │  (Drag & Drop)  │  │  (Real-time)     │  │  (XML + Images)    │ │
│  └─────────────────┘  └──────────────────┘  └────────────────────┘ │
│                                                                       │
│  ┌─────────────────────────────────────────────────────────────────┐ │
│  │              Validation Report Display (Errors/Warnings)         │ │
│  └─────────────────────────────────────────────────────────────────┘ │
└───────────────────────────────┬─────────────────────────────────────┘
                                │ HTTP REST API (JSON)
                                │
┌───────────────────────────────▼─────────────────────────────────────┐
│                   BACKEND API (FastAPI + Python)                     │
│                                                                       │
│  Endpoints:                                                          │
│  • POST   /api/convert          - Upload XML v1, trigger conversion │
│  • GET    /api/status/{job_id}  - Check conversion progress         │
│  • GET    /api/download/{job_id} - Download XML v2 + images ZIP     │
│  • POST   /api/validate         - Validate XML v2 against schema    │
│  • GET    /api/health           - Health check                      │
│                                                                       │
│  Features:                                                           │
│  • File handling & storage                                          │
│  • Background task processing                                       │
│  • Image bundling (ZIP creation)                                    │
│  • Error logging & reporting                                        │
└───────────────────────────────┬─────────────────────────────────────┘
                                │
                                │
┌───────────────────────────────▼─────────────────────────────────────┐
│              CONVERSION PIPELINE (LangGraph Orchestration)           │
│                                                                       │
│  ┌──────────────┐      ┌──────────────┐      ┌──────────────┐      │
│  │   STAGE 1    │      │   STAGE 2    │      │   STAGE 3    │      │
│  │              │      │              │      │              │      │
│  │    PARSE     │─────▶│  NORMALIZE   │─────▶│  CLASSIFY    │      │
│  │              │      │              │      │              │      │
│  │  (lxml)      │      │  (CI Tree)   │      │  (AI - Claude)│     │
│  │              │      │              │      │              │      │
│  │ • Load XML   │      │ • Extract    │      │ • Batch nodes│      │
│  │ • Validate   │      │   structure  │      │ • Determine  │      │
│  │   syntax     │      │ • Create     │      │   targets    │      │
│  │ • Build tree │      │   CI nodes   │      │ • Set roles  │      │
│  └──────────────┘      └──────────────┘      └──────┬───────┘      │
│                                                       │              │
│                                                       ▼              │
│  ┌──────────────┐      ┌──────────────┐      ┌──────────────┐      │
│  │   STAGE 6    │      │   STAGE 5    │      │   STAGE 4    │      │
│  │              │      │              │      │              │      │
│  │  VALIDATE    │◀─────│   ENRICH     │◀─────│  TRANSFORM   │      │
│  │              │      │              │      │              │      │
│  │(XSD+Schematron)│    │(Rule-based)  │      │  (lxml)      │      │
│  │              │      │              │      │              │      │
│  │ • XSD check  │      │ • Fix body   │      │ • Build v2.0 │      │
│  │ • Schematron │      │ • Flatten tg │      │ • Transform  │      │
│  │   rules      │      │ • Correlated │      │   IDs        │      │
│  │ • Generate   │      │   numbers    │      │ • Apply attrs│      │
│  │   report     │      │ • Where-lists│      │              │      │
│  └──────────────┘      └──────────────┘      └──────────────┘      │
│                                                                       │
└───────────────────────────────┬─────────────────────────────────────┘
                                │
                                │
┌───────────────────────────────▼─────────────────────────────────────┐
│                        EXTERNAL SERVICES                             │
│                                                                       │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │  Anthropic Claude API (claude-sonnet-4-20250514)              │  │
│  │  • Classification prompts                                     │  │
│  │  • Enrichment validation                                      │  │
│  │  • Cost tracking: ~$3 per million input tokens                │  │
│  └──────────────────────────────────────────────────────────────┘  │
│                                                                       │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │  File Storage                                                  │  │
│  │  • /uploads/      - Incoming XML v1.0 files                   │  │
│  │  • /outputs/      - Generated XML v2.0 + Images/              │  │
│  │  • /schemas/      - XSD + Schematron validation files         │  │
│  └──────────────────────────────────────────────────────────────┘  │
│                                                                       │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │  Schema Files                                                  │  │
│  │  • icc-schema.xsd        - XML Schema Definition (v1.29.04)   │  │
│  │  • bc-schematron.sch     - Business rules (BC01.00.07)        │  │
│  └──────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Core Components Breakdown

### 1. Frontend (React + TypeScript)

**Purpose**: User-friendly interface for conversion operations

**Features**:
- ✅ Drag-and-drop XML file upload with progress indicator
- ✅ Real-time conversion progress (via WebSocket or polling)
- ✅ Side-by-side preview (XML v1 input vs XML v2 output)
- ✅ Validation error display with line numbers and severity
- ✅ Download converted XML + Images folder as ZIP

**Tech Stack**:
- **React 18** with TypeScript for type safety
- **Vite** for fast development and HMR
- **TailwindCSS** for utility-first styling
- **React Query** for API state management and caching
- **Axios** for HTTP requests
- **React Dropzone** for file uploads
- **Monaco Editor** for XML syntax highlighting

**File Structure**:
```
frontend/
├── src/
│   ├── components/
│   │   ├── FileUploader.tsx
│   │   ├── ProgressTracker.tsx
│   │   ├── ValidationReport.tsx
│   │   └── DownloadButton.tsx
│   ├── hooks/
│   │   ├── useConversion.ts
│   │   └── useValidation.ts
│   ├── services/
│   │   └── api.ts
│   ├── types/
│   │   └── conversion.ts
│   ├── App.tsx
│   └── main.tsx
├── package.json
├── vite.config.ts
└── tsconfig.json
```

---

### 2. Backend API (FastAPI)

**Purpose**: REST API to handle file operations and orchestrate conversion

**Endpoints**:

| Method | Endpoint | Description | Request | Response |
|--------|----------|-------------|---------|----------|
| POST | `/api/convert` | Upload XML v1, trigger conversion | Multipart file | `{job_id, status}` |
| GET | `/api/status/{job_id}` | Check conversion progress | - | `{status, progress, errors}` |
| GET | `/api/download/{job_id}` | Download XML v2 + images ZIP | - | Binary ZIP file |
| POST | `/api/validate` | Validate XML v2 against schema | XML file | `{valid, errors[]}` |
| GET | `/api/health` | Health check | - | `{status: "ok"}` |

**Features**:
- ✅ Async file handling with streaming uploads
- ✅ Background task processing using `BackgroundTasks`
- ✅ Job status tracking with Redis or in-memory store
- ✅ Error handling with detailed logging
- ✅ CORS support for frontend integration
- ✅ Rate limiting to prevent API abuse

**Tech Stack**:
- **FastAPI** - Modern async Python web framework
- **Uvicorn** - Lightning-fast ASGI server
- **Pydantic** - Request/response validation with type hints
- **aiofiles** - Async file operations
- **python-multipart** - Multipart form data handling

**File Structure**:
```
backend/
├── app/
│   ├── api/
│   │   ├── endpoints/
│   │   │   ├── convert.py
│   │   │   ├── validate.py
│   │   │   └── health.py
│   │   └── router.py
│   ├── core/
│   │   ├── config.py
│   │   └── logging.py
│   ├── models/
│   │   └── schemas.py
│   ├── services/
│   │   └── conversion.py
│   └── main.py
├── tests/
└── pyproject.toml
```

---

### 3. Conversion Pipeline (LangGraph + Python)

The heart of the application - a multi-stage pipeline orchestrated by LangGraph.

#### **Stage 1: PARSE**

**Input**: XML v1.0 file (raw bytes)  
**Process**: Parse with `lxml.etree`, validate syntax  
**Output**: lxml ElementTree object  

**Purpose**: Create structured representation for traversal

```python
from lxml import etree

def parse_xml_v1(file_path: str) -> etree._ElementTree:
    """Parse XML v1.0 file and validate syntax"""
    try:
        tree = etree.parse(file_path)
        return tree
    except etree.XMLSyntaxError as e:
        raise ValueError(f"Invalid XML syntax: {e}")
```

**Key Operations**:
- ✅ Load XML file into memory
- ✅ Check for well-formedness
- ✅ Resolve namespaces
- ✅ Build element tree

---

#### **Stage 2: NORMALIZE**

**Input**: lxml ElementTree  
**Process**: Create **Canonical Intermediate (CI) tree** - normalized JSON representation  
**Output**: CI tree (Python dict/Pydantic models)  

**Purpose**: Decouples parsing from transformation; easier to debug and test

**CI Node Structure**:
```python
from pydantic import BaseModel
from typing import List, Optional, Dict, Any

class CINode(BaseModel):
    """Canonical Intermediate node representation"""
    node_id: str                        # Unique ID (e.g., "n001")
    node_type: str                      # "structural" | "inline" | "metadata"
    source_tag: str                     # Original tag name (e.g., "section")
    source_classes: List[str] = []      # CSS classes from v1.0
    source_attrs: Dict[str, str] = {}   # Original attributes
    text_content: Optional[str] = None  # Text node content
    children: List['CINode'] = []       # Child nodes
    
    # Added by classification stage
    target_element: Optional[str] = None  # Target v2.0 element (e.g., "level-1")
    role: Optional[str] = None            # Semantic role (e.g., "chapter")
    disp_level: Optional[str] = None      # Display level for lists
```

**Example**:
```python
{
    "node_id": "n001",
    "node_type": "structural",
    "source_tag": "section",
    "source_classes": ["chapter"],
    "source_attrs": {"id": "IBC2024P1_Ch08"},
    "text_content": None,
    "children": [
        {
            "node_id": "n001_title",
            "node_type": "metadata",
            "source_tag": "h2",
            "label": "CHAPTER",
            "number": "8",
            "title": "INTERIOR FINISHES"
        },
        {
            "node_id": "n002",
            "node_type": "structural",
            "source_tag": "section",
            "source_classes": ["section"],
            "source_attrs": {"id": "IBC2024P1_Ch08_Sec801.1"}
        }
    ]
}
```

---

#### **Stage 3: CLASSIFY (AI)**

**Input**: CI tree (batch of nodes)  
**Process**: Send to Claude API with classification prompts  
**Output**: Enriched CI tree with `target_element`, `role`, `disp_level`  

**Purpose**: AI determines semantic meaning that rule-based logic cannot

**AI Prompt Structure**:
```json
{
  "task": "classify_structural_elements",
  "instructions": "Analyze these XML nodes and determine the correct XML v2.0 element and role attribute based on ICC schema rules.",
  "rules": [
    "Chapters → level-1 with role='chapter'",
    "Sections → level-2, level-3, etc. (sequential nesting)",
    "Parts → Use part element if sibling of chapters, otherwise level-N with role='part'",
    "Appendices → Use appendix element, never level with role"
  ],
  "nodes": [
    {
      "node_id": "n001",
      "source_tag": "section",
      "source_classes": ["chapter"],
      "title_info": {
        "label": "CHAPTER",
        "number": "8",
        "title": "INTERIOR FINISHES"
      },
      "nesting_level": 1,
      "parent_context": null
    },
    {
      "node_id": "n002",
      "source_tag": "section",
      "source_classes": ["section"],
      "title_info": {
        "number": "801.1",
        "title": "General"
      },
      "nesting_level": 2,
      "parent_context": "chapter"
    }
  ]
}
```

**AI Response**:
```json
{
  "classifications": [
    {
      "node_id": "n001",
      "target_element": "level-1",
      "role": "chapter",
      "confidence": 0.99,
      "reasoning": "Has 'CHAPTER' label and is top-level structural element"
    },
    {
      "node_id": "n002",
      "target_element": "level-2",
      "role": null,
      "confidence": 0.95,
      "reasoning": "Section nested under chapter, no special role needed"
    }
  ]
}
```

**Batching Strategy**:
- Process 20 nodes per API call (balance cost vs latency)
- Use `asyncio.gather()` to run multiple batches concurrently
- Retry with examples if AI returns invalid JSON

**Cost Optimization**:
- Claude Sonnet 4: $3 per million input tokens, $15 per million output tokens
- Average conversion: ~50K tokens input, ~10K tokens output
- Estimated cost: **$0.30 per file**

---

#### **Stage 4: TRANSFORM**

**Input**: Classified CI tree  
**Process**: Generate XML v2.0 using `lxml.etree.Element` builders  
**Output**: lxml ElementTree (XML v2.0)  

**Purpose**: Direct element construction ensures namespace correctness

**Transformation Rules**:

| Source (v1.0) | Target (v2.0) | Notes |
|---------------|---------------|-------|
| `<section class="chapter">` | `<level-1 role="chapter">` | Add `<body>` after `<titlegroup>` |
| `<section class="section">` | `<level-2>`, `<level-3>`, etc. | Sequential nesting |
| `<h2>` with spans | `<titlegroup>` with `<label>`, `<number>`, `<title>` | Preserve casing |
| `<span class="italic">` | `<emphasis>` | Inline formatting |
| `<table>` with number | `<table role="code">` (CALS) | Convert to CALS model |
| `<img src="...">` | `<figure><image href="..."/></figure>` | Copy image to Images/ |
| `IBC2024P1_Ch08` | `IBC2024V1.0_Vo1_Ch08` | ID transformation |

**Example Transformation**:
```python
from lxml import etree

NSMAP = {'': 'https://schema.iccsafe.org/book/schema/1.0'}

def build_level(ci_node: CINode) -> etree.Element:
    """Build level-N element from CI node"""
    
    # Create level element
    level = etree.Element(
        ci_node.target_element,  # "level-1", "level-2", etc.
        nsmap=NSMAP
    )
    
    # Set attributes
    if ci_node.role:
        level.set("role", ci_node.role)
    
    # Transform ID
    new_id = transform_id(ci_node.source_attrs.get("id"))
    level.set("id", new_id)
    
    # Build titlegroup
    titlegroup = build_titlegroup(ci_node.title_info)
    level.append(titlegroup)
    
    # Create body element (REQUIRED)
    body = etree.Element("body", nsmap=NSMAP)
    
    # Process children recursively
    for child in ci_node.children:
        child_elem = transform_node(child)
        body.append(child_elem)
    
    level.append(body)
    
    return level
```

**ID Transformation Logic**:
```python
import re

def transform_id(source_id: str) -> str:
    """
    Transform XML v1.0 ID to XML v2.0 ID
    
    Examples:
        IBC2024P1_Ch08 → IBC2024V1.0_Vo1_Ch08
        IBC2024P2_Ch08 → IBC2024V2.0_Vo1_Ch08
        IRC2021P1_Pt03_Ch03 → IRC2021V1.0_Vo1_Pt03_Ch03
    """
    # Pattern: [ABBREV][YEAR]P[PRINTING]_...
    pattern = r'^([A-Z]+)(\d{4})P(\d+)_(.+)$'
    match = re.match(pattern, source_id)
    
    if not match:
        return source_id  # Return as-is if pattern doesn't match
    
    abbrev, year, printing, rest = match.groups()
    
    # P1 → V1.0, P2 → V2.0, P3 → V3.0
    version = f"V{printing}.0"
    
    # Add volume if not present (default to Vo1)
    if not re.search(r'_Vo\d+_', rest):
        rest = f"Vo1_{rest}"
    
    return f"{abbrev}{year}{version}_{rest}"
```

---

#### **Stage 5: ENRICH (Rule-Based — No AI)**

**Input**: XML v2.0 tree produced by Stage 4  
**Process**: Deterministic XPath + regex fixes applied in place  
**Output**: Structurally corrected XML v2.0 tree  

**Purpose**: Fix structural edge cases that the transformer cannot guarantee.
No AI is used here — using the same model that classified (Stage 3) to also
validate its own output would introduce **self-consistency bias** (the model
tends to agree with its own prior decisions and miss the same errors it
originally made). All four rules below are fully deterministic.

**Implementation**: `backend/app/pipeline/enricher.py` — `XMLEnricher` class

**Rules Applied** (in order):

1. **Fix Missing `<body>` Wrappers**  
   Every `<level-N>` / `<appendix>` must wrap its content inside `<body>`.
   If the transformer produced stray children outside `<body>`, they are moved in.
   ```xml
   <!-- Before (invalid) -->
   <level-2>
     <titlegroup>...</titlegroup>
     <p>Stray content</p>
   </level-2>

   <!-- After (fixed) -->
   <level-2>
     <titlegroup>...</titlegroup>
     <body>
       <p>Stray content</p>
     </body>
   </level-2>
   ```

2. **Flatten Nested `<titlegroup>` Elements**  
   A `<titlegroup>` inside another `<titlegroup>` is invalid per ICC schema.
   The inner titlegroup's children are lifted into the outer one and the wrapper removed.
   Repeated until no nesting remains.

3. **Split Correlated Section Numbers**  
   `<number>` text matching `"802.1 (E802.1)"` or `"802.1 [E802.1]"` is split
   into separate elements. Detection uses a single regex — zero AI cost.
   ```xml
   <!-- Before -->
   <number>802.1 (E802.1)</number>

   <!-- After -->
   <number>802.1</number>
   <correlated-number>E802.1</correlated-number>
   ```

4. **Convert Where-List Markup**  
   Two detection paths, both rule-based:
   - **Case A**: `<ul type="where">` already flagged by the transformer
     → renamed to `<where-list>`, `<li>` → `<where-list-item>`
   - **Case B**: `<p>` whose text starts with `"where:"` immediately followed
     by a `<ul>` or `<ol>` → paragraph removed, list converted to `<where-list>`
   ```xml
   <!-- After conversion -->
   <where-list>
     <where-list-item>
       <p>A = definition of A</p>
     </where-list-item>
   </where-list>
   ```

**EnrichmentReport**: Every fix is recorded with rule name, element tag, element id,
and a description. The report is stored in pipeline state under `stats.enricher`
and is zero-cost (no tokens, no API calls).

---

#### **Stage 6: VALIDATE**

**Input**: Final XML v2.0 tree  
**Process**: XSD validation + Schematron validation  
**Output**: Validation report (pass/fail + error list)  

**Purpose**: Ensure 100% compliance before delivery

**XSD Validation**:
```python
from lxml import etree

def validate_xsd(xml_tree: etree._ElementTree, xsd_path: str) -> tuple[bool, list]:
    """Validate XML against XSD schema"""
    
    with open(xsd_path, 'rb') as f:
        schema_doc = etree.parse(f)
        schema = etree.XMLSchema(schema_doc)
    
    is_valid = schema.validate(xml_tree)
    errors = []
    
    if not is_valid:
        for error in schema.error_log:
            errors.append({
                "line": error.line,
                "column": error.column,
                "message": error.message,
                "severity": "error"
            })
    
    return is_valid, errors
```

**Schematron Validation**:
```python
from pyschematron import Schematron

def validate_schematron(xml_tree: etree._ElementTree, sch_path: str) -> tuple[bool, list]:
    """Validate XML against Schematron rules"""
    
    sch = Schematron(file=sch_path)
    result = sch.validate(xml_tree)
    errors = []
    
    if not result:
        for error in sch.errors:
            errors.append({
                "test": error.test,
                "location": error.location,
                "message": error.message,
                "severity": "error" if error.role == "error" else "warning"
            })
    
    return result, errors
```

**Validation Report Structure**:
```json
{
  "valid": false,
  "xsd_validation": {
    "passed": true,
    "errors": []
  },
  "schematron_validation": {
    "passed": false,
    "errors": [
      {
        "rule": "BC-R0023",
        "location": "//level-1[@id='IBC2024V1.0_Vo1_Ch08']",
        "message": "level-1 with role='chapter' must have <body> after <titlegroup>",
        "severity": "error",
        "line": 42
      }
    ]
  },
  "total_errors": 1,
  "total_warnings": 0
}
```

---

## Technology Stack Justification

### Why Python?

✅ **lxml**: Fastest XML library (C-based libxml2), 10-100x faster than pure Python  
✅ **Rich AI ecosystem**: Anthropic SDK, LangChain, LangGraph built for Python  
✅ **Type safety**: Python 3.11+ with type hints and Pydantic  
✅ **Async/await**: Native support for concurrent processing  
✅ **Industry standard**: Proven for data processing pipelines  

**Alternatives Considered**:
- ❌ **Java**: Verbose, slower development cycle
- ❌ **Node.js**: Weak XML libraries, poor type system
- ❌ **Go**: Immature AI ecosystem

---

### Why FastAPI?

✅ **Native async support**: Handle multiple conversions concurrently  
✅ **Automatic API docs**: Swagger UI out of the box  
✅ **Pydantic integration**: Request/response validation  
✅ **Performance**: Comparable to Node.js/Go (Uvicorn ASGI server)  
✅ **Modern**: Type hints, dependency injection, background tasks  

**Alternatives Considered**:
- ❌ **Flask**: Synchronous by default, no automatic validation
- ❌ **Django**: Too heavy for API-only backend
- ❌ **Express.js**: Would require Node.js (see above)

---

### Why React?

✅ **Component reusability**: File uploader, progress bar, error display  
✅ **Large ecosystem**: Libraries for drag-drop, syntax highlighting, etc.  
✅ **TypeScript**: Type safety for API contracts  
✅ **Developer experience**: React DevTools, hot module replacement  
✅ **Team familiarity**: Industry standard for web UIs  

**Alternatives Considered**:
- ❌ **Vue**: Smaller ecosystem, less TypeScript support
- ❌ **Angular**: Too opinionated, steeper learning curve
- ❌ **Svelte**: Too new, smaller talent pool

---

### Why LangGraph?

✅ **State management**: Track conversion progress across stages  
✅ **Parallelization**: Classify multiple nodes concurrently  
✅ **Checkpointing**: Resume failed conversions from last stage  
✅ **Built for AI workflows**: Designed for multi-agent pipelines  
✅ **Observability**: Built-in logging and monitoring  

**Alternatives Considered**:
- ❌ **Pure Python**: Would require manual state management
- ❌ **Airflow**: Too heavy, designed for batch jobs not real-time
- ❌ **Prefect**: Similar to Airflow, overkill for this use case

---

### Why Claude Sonnet 4?

✅ **Best-in-class for structured output**: High accuracy JSON responses  
✅ **Large context window**: Can process entire chapters (200K tokens)  
✅ **Cost-effective**: $3 per million input tokens vs GPT-4 Turbo $10  
✅ **Function calling**: Returns JSON schemas reliably  
✅ **Speed**: Lower latency than GPT-4  

**Cost Comparison** (per 1M tokens):
| Model | Input | Output | Total (50K in, 10K out) |
|-------|-------|--------|-------------------------|
| Claude Sonnet 4 | $3 | $15 | $0.30 |
| GPT-4 Turbo | $10 | $30 | $0.80 |
| GPT-4o | $5 | $15 | $0.40 |

---

## Data Flow Example

Let's trace a simple chapter conversion through the entire pipeline.

### Input (XML v1.0):
```xml
<iccxml xmlns="http://www.w3.org/1999/xhtml">
  <section id="IBC2024P1_Ch08" class="chapter">
    <h2>
      <span class="label">CHAPTER</span>
      <span class="number">8</span>
      <span class="chapter_title">INTERIOR FINISHES</span>
    </h2>
    <section id="IBC2024P1_Ch08_Sec801" class="section">
      <h3>
        <span class="number">801.1</span>
        <span class="section_title">General</span>
      </h3>
      <p>This chapter applies to interior finishes.</p>
    </section>
  </section>
</iccxml>
```

---

### Stage 1: PARSE
**Output**: lxml ElementTree object

---

### Stage 2: NORMALIZE
**Output**: CI tree (JSON representation)

```json
{
  "node_id": "n001",
  "node_type": "structural",
  "source_tag": "section",
  "source_classes": ["chapter"],
  "source_attrs": {"id": "IBC2024P1_Ch08"},
  "children": [
    {
      "node_id": "n001_title",
      "node_type": "metadata",
      "source_tag": "h2",
      "title_info": {
        "label": "CHAPTER",
        "number": "8",
        "title": "INTERIOR FINISHES"
      }
    },
    {
      "node_id": "n002",
      "node_type": "structural",
      "source_tag": "section",
      "source_classes": ["section"],
      "source_attrs": {"id": "IBC2024P1_Ch08_Sec801"},
      "children": [
        {
          "node_id": "n002_title",
          "node_type": "metadata",
          "source_tag": "h3",
          "title_info": {
            "number": "801.1",
            "title": "General"
          }
        },
        {
          "node_id": "n003",
          "node_type": "inline",
          "source_tag": "p",
          "text_content": "This chapter applies to interior finishes."
        }
      ]
    }
  ]
}
```

---

### Stage 3: CLASSIFY (AI)
**Input to Claude**:
```json
{
  "task": "classify_structural_elements",
  "nodes": [
    {
      "node_id": "n001",
      "source_tag": "section",
      "source_classes": ["chapter"],
      "title_info": {"label": "CHAPTER", "number": "8", "title": "INTERIOR FINISHES"},
      "nesting_level": 1
    },
    {
      "node_id": "n002",
      "source_tag": "section",
      "source_classes": ["section"],
      "title_info": {"number": "801.1", "title": "General"},
      "nesting_level": 2,
      "parent_context": "chapter"
    }
  ]
}
```

**Output from Claude**:
```json
{
  "classifications": [
    {
      "node_id": "n001",
      "target_element": "level-1",
      "role": "chapter",
      "confidence": 0.99
    },
    {
      "node_id": "n002",
      "target_element": "level-2",
      "role": null,
      "confidence": 0.95
    }
  ]
}
```

---

### Stage 4: TRANSFORM
**Output**: XML v2.0 (lxml tree)

```xml
<publication xmlns="https://schema.iccsafe.org/book/schema/1.0"
             xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
             schema-version="1.29.04"
             schematron-version="BC01.00.07"
             xsi:schemaLocation="https://schema.iccsafe.org/book/schema/1.0 icc-schema.xsd">
  
  <volume id="IBC2024V1.0_Vo1">
    <volume-titlegroup>
      <title>International Building Code</title>
    </volume-titlegroup>
    
    <body>
      <level-1 id="IBC2024V1.0_Vo1_Ch08" role="chapter">
        <titlegroup>
          <label>CHAPTER</label>
          <number>8</number>
          <title>INTERIOR FINISHES</title>
        </titlegroup>
        <body>
          <level-2 id="IBC2024V1.0_Vo1_Ch08_Sec801.1">
            <titlegroup>
              <number>801.1</number>
              <title>General</title>
            </titlegroup>
            <body>
              <p>This chapter applies to interior finishes.</p>
            </body>
          </level-2>
        </body>
      </level-1>
    </body>
  </volume>
</publication>
```

---

### Stage 5: ENRICH (Rule-Based)
**Process**: `XMLEnricher` applies 4 deterministic rules — missing `<body>` fix,
nested titlegroup flattening, correlated number splitting, where-list conversion.
No AI calls. Returns an `EnrichmentReport` logged to pipeline stats.

---

### Stage 6: VALIDATE
**XSD Validation**: ✅ PASS  
**Schematron Validation**: ✅ PASS  

**Final Report**:
```json
{
  "valid": true,
  "xsd_validation": {"passed": true, "errors": []},
  "schematron_validation": {"passed": true, "errors": []},
  "total_errors": 0,
  "total_warnings": 0
}
```

---

## Critical Considerations

### 1. ID Transformation is Non-Trivial

**Printing → Version Conversion**:
- ✅ P1 → V1.0
- ✅ P2 → V2.0
- ✅ P3 → V3.0

**Volume Inference**:
- If source has no volume, default to `_Vo1`
- If source has volume, preserve it

**`rid` vs `id` Handling**:
- **`id` attributes**: Will be refreshed on Content Hub upload (can leave as source values)
- **`rid` attributes**: Will NOT be refreshed (MUST be correct XML 2.0 Publication ID)

**Example**:
```xml
<!-- Source v1.0 -->
<a href="#IBC2024P1_Ch08">See Chapter 8</a>

<!-- Target v2.0 -->
<xref rid="IBC2024V1.0_Vo1_Ch08">See Chapter 8</xref>
```

---

### 2. MathML is Forbidden

**RULE**: Use image files for equations. Never generate MathML markup.

**Process**:
1. If source has `<img>` for equation → Copy image to `Images/` folder
2. If source has MathML but no image → **ESCALATE TO ICC** (flag for human review)
3. If source has both → Use image, ignore MathML

**Example**:
```xml
<!-- CORRECT (XML v2.0) -->
<equation id="IBC2024V1.0_Vo1_Ch16_Eq16-1">
  <titlegroup>
    <number>16-1</number>
  </titlegroup>
  <image href="Images/IBC2024V1.0_Vo1_Ch16_Eq16-1.png"/>
</equation>

<!-- NEVER DO THIS -->
<equation>
  <math xmlns="http://www.w3.org/1998/Math/MathML">
    <mrow>...</mrow>
  </math>
</equation>
```

---

### 3. Image Handling

**Rules**:
- ✅ **Copy, never modify**: Images go to `output/Images/` exactly as-is
- ✅ **MIME type detection**: Use Pillow to detect (not modify) image types
- ✅ **Filename matching**: Image filenames should match figure/equation IDs
- ✅ **Preserve directory structure**: If images are in subfolders, preserve that

**Example**:
```bash
# Source
uploads/IBC2024/
├── source.xml
└── Images/
    ├── IBC2024P1_Ch03_Fig303.1.png
    └── IBC2024P1_Ch03_Fig303.2.jpg

# Output
outputs/IBC2024_converted/
├── output.xml
└── Images/
    ├── IBC2024V1.0_Vo1_Ch03_Fig303.1.png  # Renamed to match new ID
    └── IBC2024V1.0_Vo1_Ch03_Fig303.2.jpg
```

**Image Detection with Pillow**:
```python
from PIL import Image
import mimetypes

def detect_image_mime(file_path: str) -> str:
    """Detect image MIME type without modifying the file"""
    try:
        with Image.open(file_path) as img:
            format_to_mime = {
                'PNG': 'image/png',
                'JPEG': 'image/jpeg',
                'GIF': 'image/gif',
                'TIFF': 'image/tiff'
            }
            return format_to_mime.get(img.format, 'image/png')
    except Exception:
        # Fallback to extension-based detection
        mime, _ = mimetypes.guess_type(file_path)
        return mime or 'image/png'
```

---

### 4. AI Batching Strategy

**Goal**: Minimize API costs while maintaining reasonable latency

**Strategy**:
- ✅ **Batch size**: 20 nodes per API call
- ✅ **Concurrency**: Process 5 batches in parallel using `asyncio.gather()`
- ✅ **Retry logic**: If AI returns invalid JSON, retry with examples (max 3 attempts)
- ✅ **Caching**: Cache classification results for identical node patterns

**Cost Estimation**:
```python
# Typical conversion file
total_nodes = 500
nodes_per_batch = 20
batches = ceil(500 / 20) = 25 batches

# Average tokens per batch
input_tokens_per_batch = 2000
output_tokens_per_batch = 400

# Total tokens
total_input = 25 * 2000 = 50,000 tokens
total_output = 25 * 400 = 10,000 tokens

# Cost (Claude Sonnet 4)
cost_input = (50000 / 1000000) * 3 = $0.15
cost_output = (10000 / 1000000) * 15 = $0.15
total_cost = $0.30
```

**Concurrency Implementation**:
```python
import asyncio
from anthropic import AsyncAnthropic

async def classify_batches(ci_nodes: List[CINode]) -> List[Classification]:
    """Classify nodes in parallel batches"""
    client = AsyncAnthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    
    # Split into batches of 20
    batches = [ci_nodes[i:i+20] for i in range(0, len(ci_nodes), 20)]
    
    # Process 5 batches concurrently
    results = []
    for chunk in chunks(batches, 5):  # Process 5 at a time
        tasks = [classify_batch(client, batch) for batch in chunk]
        chunk_results = await asyncio.gather(*tasks)
        results.extend(chunk_results)
    
    return flatten(results)
```

---

### 5. Schematron Rule Complexity

**BC01.00.07 Schematron**: 268+ validation rules

**Common Failure Patterns**:

1. **Missing `<body>` Element**
   ```xml
   <!-- INVALID -->
   <level-1 role="chapter">
     <titlegroup>...</titlegroup>
     <p>Content here</p>  <!-- Missing <body> wrapper -->
   </level-1>
   
   <!-- VALID -->
   <level-1 role="chapter">
     <titlegroup>...</titlegroup>
     <body>
       <p>Content here</p>
     </body>
   </level-1>
   ```

2. **Incorrect `role` Values**
   ```xml
   <!-- INVALID -->
   <level-1 role="Chapter">  <!-- Wrong casing -->
   
   <!-- VALID -->
   <level-1 role="chapter">  <!-- Lowercase -->
   ```

3. **Invalid `rid` References**
   ```xml
   <!-- INVALID -->
   <xref rid="IBC2024P1_Ch08">  <!-- Old ID format -->
   
   <!-- VALID -->
   <xref rid="IBC2024V1.0_Vo1_Ch08">  <!-- New ID format -->
   ```

4. **Titlegroup Structure**
   ```xml
   <!-- INVALID (out of order) -->
   <titlegroup>
     <title>General</title>
     <number>801.1</number>
   </titlegroup>
   
   <!-- VALID (correct order) -->
   <titlegroup>
     <number>801.1</number>
     <title>General</title>
   </titlegroup>
   ```

**Iterative Validation Strategy**:
- ✅ Run XSD validation after Stage 4 (Transform)
- ✅ Run Schematron validation after Stage 5 (Enrich)
- ✅ If validation fails, log errors and attempt auto-fix for common issues
- ✅ Re-validate after auto-fix
- ✅ If still failing, include errors in final report for manual review

---

## Development Phases

### Phase 1: Foundation ✅ (Current Phase)
1. ✅ Set up Python project with Poetry
2. ✅ Install core dependencies (lxml, FastAPI, Anthropic SDK, LangGraph)
3. ✅ Create project structure (backend/, frontend/, schemas/, tests/)
4. ✅ Configure environment variables (.env, .env.example)

**Deliverables**:
- `pyproject.toml` with all dependencies
- Folder structure
- `.env.example` template
- `README.md` with setup instructions

---

### Phase 2: Core Pipeline
5. Build XML parser (lxml)
6. Create CI tree normalizer (Pydantic models)
7. Implement classification prompts (Claude API integration)
8. Build transformation engine (CI → XML v2.0)
9. Add XSD/Schematron validation (lxml + pyschematron)

**Deliverables**:
- `parser.py` - XML v1.0 parsing
- `normalizer.py` - CI tree creation
- `classifier.py` - AI classification
- `transformer.py` - XML v2.0 generation
- `validator.py` - XSD + Schematron validation

**Testing**:
- Unit tests for each module
- Integration test with sample XML files

---

### Phase 3: API Layer
10. Create FastAPI endpoints (convert, status, download, validate)
11. Add background task processing (async conversion)
12. Implement file upload/download (multipart, ZIP bundling)

**Deliverables**:
- `main.py` - FastAPI application
- `endpoints/` - API route handlers
- `services/conversion.py` - Conversion orchestration

**Testing**:
- API endpoint tests (pytest + httpx)
- File upload/download tests

---

### Phase 4: Frontend
13. Build React UI (Vite + TypeScript setup)
14. Add file upload interface (React Dropzone)
15. Create progress tracking (polling or WebSocket)
16. Display validation results (error list with line numbers)

**Deliverables**:
- `App.tsx` - Main application
- `components/` - Reusable UI components
- `services/api.ts` - API client

**Testing**:
- Component tests (Vitest + React Testing Library)
- E2E tests (Playwright)

---

### Phase 5: Testing & Deployment
17. Write unit tests (pytest, 80%+ coverage)
18. End-to-end testing with sample files (xmlv1-sample.xml → xmlv2-sample.xml)
19. Create deployment scripts (Docker, docker-compose)
20. Documentation (API docs, user guide, developer docs)

**Deliverables**:
- `tests/` - Complete test suite
- `Dockerfile` - Backend container
- `docker-compose.yml` - Full stack orchestration
- `docs/` - Complete documentation

---

## Success Criteria

The application is considered successful when:

### 1. Conversion Accuracy
✅ **95%+ elements correctly transformed**
- Chapters → level-1 with role="chapter"
- Sections → sequential level-N
- Tables → CALS format with correct role
- Figures → With proper image references
- Lists → Correct type detection (disc, custom, none)

**Measurement**: Compare output with manually validated reference files

---

### 2. Schema Compliance
✅ **100% XSD validation pass rate**
- All required elements present
- Correct namespace declarations
- Valid attribute values
- Proper element nesting

**Measurement**: Run `lxml.etree.XMLSchema.validate()` on all outputs

---

### 3. Schematron Compliance
✅ **90%+ rules passing**
- Some rules may require manual review (correlated content, etc.)
- No critical errors (missing body, invalid roles)
- Warnings acceptable if documented

**Measurement**: Run pyschematron validation, categorize errors by severity

---

### 4. Performance
✅ **Convert 500KB XML file in < 60 seconds**
- Parsing: < 5 seconds
- Classification: < 20 seconds (AI calls)
- Transformation: < 10 seconds
- Validation: < 5 seconds
- Total overhead: < 20 seconds

**Measurement**: Time each pipeline stage with `time.perf_counter()`

---

### 5. Usability
✅ **Non-technical users can upload and download without training**
- Drag-and-drop file upload
- Real-time progress indicator
- Clear error messages
- One-click download of results

**Measurement**: User testing with ICC staff

---

### 6. Cost Efficiency
✅ **< $0.50 per conversion in API costs**
- Claude Sonnet 4: ~$0.30 per file (50K input + 10K output tokens)
- Infrastructure: Minimal (self-hosted or low-tier cloud)

**Measurement**: Track Anthropic API usage in production

---

## Current Status (as of 19 May 2026)

All 6 pipeline stages are implemented and fully tested. The system includes full JWT authentication, 3-tier role management, and a complete analytics dashboard.

### Pipeline

| Stage | Status | Notes |
|---|---|---|
| 1. Parse | ✅ Complete | lxml, XHTML namespace handling |
| 2. Normalize | ✅ Complete | CI tree, Pydantic CINode models |
| 3. Classify | ✅ Complete | GPT-5 Mini via proxy, batch 60 nodes, 15 concurrent, disk cache, rule pre-classification (91% AI node reduction) |
| 3b. Structure Validate | ✅ Complete | Post-classification 5-rule coherence check (S24) |
| 4. Transform | ✅ Complete | Source-driven `transform_v2`, CALS tables, ID conversion |
| 5. Enrich | ✅ Complete | Rule-based (no AI): body fix, titlegroup flatten, correlated numbers, where-lists |
| 6. Validate | ✅ Complete | XSD + Schematron (schemas optional — skips gracefully when absent) |

**Test suite: 215 tests, 0 failures.**

### Auth & User Management

| Feature | Status | Notes |
|---|---|---|
| JWT authentication | ✅ Complete | `python-jose`; tokens stored in `localStorage` |
| 3-tier roles | ✅ Complete | `super_admin` / `admin` / `user` |
| Per-user job scoping | ✅ Complete | Each role sees correct subset of jobs |
| Spend limits | ✅ Complete | Set by super_admin on admin accounts; shared by all users under that admin |
| UserManagement page | ✅ Complete | Drill-down: super_admin → AdminDetailPage → UserDashboard |
| Security hardening | ✅ Complete | Path traversal, SQL injection, self-demotion, stale auth all fixed (S23) |

### Frontend Pages

| Page | Status | Notes |
|---|---|---|
| Login | ✅ Complete | JWT form |
| Home / Landing | ✅ Complete | Stats overview |
| Upload | ✅ Complete | Drag-and-drop, duplicate detection |
| Jobs List | ✅ Complete | Polling, stage pips, token/cost (admin only) |
| Job Drawer | ✅ Complete | Live logs, stages, token/cost (admin only) |
| Activity | ✅ Complete | 4 tabs: Overview, Users (admin), Events, Deleted |
| Settings | ✅ Complete | Admin-only |
| User Management | ✅ Complete | Admin-only; 3-tier drill-down |

### Pipeline Status Values (`ConversionStatus`)

| Value | Meaning |
|---|---|
| `pending` | Job created, not started |
| `parsing` / `normalizing` / `classifying` / `transforming` / `enriching` / `validating` | In-progress stage |
| `completed` | All stages passed, validation clean |
| `completed_with_warnings` | All stages passed, validation has warnings |
| `failed` | Unrecoverable error in any stage |
| `cancelled` | User-cancelled (paused) |

### Remaining / Future Work

- End-to-end testing with real XSD/Schematron schemas
- Frontend component tests + E2E tests (Playwright)
- Auth unit tests
- Production Docker/nginx deployment
- Change default admin password before production deploy
