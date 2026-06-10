# ICC XML 2.0 Conversion — Technical Stack Specification

> **Version:** 1.0.0 | **Target:** Platform Engineering / Development Team
> **Purpose:** Complete technical specification for building the XML 1.0 → 2.0 conversion pipeline
>
> This document specifies every technology, library, tool, and configuration needed to implement the conversion system. Follow this exactly to ensure consistency across development, testing, and production environments.

---

## 1. Core Technology Stack

### 1.1 Programming Language

**Python 3.11+**

**Rationale:**
- Industry standard for XML/data processing
- Rich ecosystem for parsing (lxml, BeautifulSoup4)
- Excellent AI integration libraries (Anthropic SDK, LangChain/LangGraph)
- Strong typing support (Python 3.11+ with type hints)
- Native async/await for concurrent processing
- Superior debugging and profiling tools

**Version Lock:** Python 3.11.9 (current stable as of May 2026)

**Installation:**
```bash
# Ubuntu/Debian
sudo apt update
sudo apt install python3.11 python3.11-venv python3.11-dev

# macOS (via Homebrew)
brew install python@3.11

# Windows (via installer)
# Download from python.org/downloads/release/python-3119/
```

**Do NOT use:**
- Python 3.9 or earlier (missing key typing features)
- Python 3.13+ (too bleeding edge, dependency compatibility issues)

---

### 1.2 Dependency Management

**Poetry 1.8+**

**Rationale:**
- Deterministic dependency resolution (lock file)
- Virtual environment management built-in
- Separate dev/test/prod dependencies
- Better than pip + requirements.txt for team projects

**Installation:**
```bash
curl -sSL https://install.python-poetry.org | python3 -

# Verify
poetry --version
```

**pyproject.toml template:**
```toml
[tool.poetry]
name = "icc-xml-converter"
version = "1.0.0"
description = "ICC XML 1.0 to 2.0 conversion pipeline"
authors = ["Impelsys Platform Engineering <team@impelsys.com>"]
python = "^3.11"

[tool.poetry.dependencies]
python = "^3.11"
lxml = "^5.2.0"
beautifulsoup4 = "^4.12.0"
anthropic = "^0.25.0"
langgraph = "^0.0.55"
pydantic = "^2.7.0"
jsonschema = "^4.21.0"
rich = "^13.7.0"
typer = "^0.12.0"
httpx = "^0.27.0"
tenacity = "^8.2.0"

[tool.poetry.group.dev.dependencies]
pytest = "^8.2.0"
pytest-asyncio = "^0.23.0"
pytest-cov = "^5.0.0"
black = "^24.4.0"
ruff = "^0.4.0"
mypy = "^1.10.0"
ipython = "^8.24.0"

[tool.poetry.group.test.dependencies]
pytest-xdist = "^3.6.0"
faker = "^25.0.0"

[build-system]
requires = ["poetry-core"]
build-backend = "poetry.core.masonry.api"
```

---

### 1.3 XML Processing Libraries

#### Primary: lxml 5.2.0+

**Purpose:** XML construction, XPath, schema validation

**Why lxml over alternatives:**
- Native C library bindings (libxml2/libxslt) = 10-100x faster than pure Python
- Full namespace support (critical for ICC XML 2.0)
- XPath 1.0 support built-in
- Schema (XSD) validation built-in
- Schematron validation via lxml-schematron extension
- Streaming API for large files (iterparse)

**Installation:**
```bash
poetry add lxml
```

**Usage pattern:**
```python
from lxml import etree

# Parse XML
tree = etree.parse("source.xml")

# Create new element with namespace
NSMAP = {'': 'https://schema.iccsafe.org/book/schema/1.0'}
root = etree.Element("publication", nsmap=NSMAP)

# XPath with namespace
results = tree.xpath("//icc:level-1[@role='chapter']", 
                     namespaces={'icc': NSMAP['']})

# Validate against schema
schema = etree.XMLSchema(file="icc-schema.xsd")
is_valid = schema.validate(tree)
```

#### Secondary: BeautifulSoup4 4.12.0+

**Purpose:** HTML scraping (input track B only)

**Why BeautifulSoup for HTML:**
- Handles malformed HTML gracefully (lxml strict mode fails)
- Multiple parser backends (html.parser, lxml, html5lib)
- Simple API for traversal and extraction
- Not used for XML 2.0 generation (lxml handles that)

**Installation:**
```bash
poetry add beautifulsoup4 lxml html5lib
```

**Usage pattern:**
```python
from bs4 import BeautifulSoup

# Parse malformed HTML
soup = BeautifulSoup(html_content, 'lxml')  # lxml backend

# Extract content
headings = soup.find_all(['h1', 'h2', 'h3'])
tables = soup.find_all('table', class_='code')
```

---

### 1.4 AI Integration

#### Anthropic Python SDK 0.25.0+

**Purpose:** Claude API calls for classification and enrichment

**Installation:**
```bash
poetry add anthropic
```

**Usage pattern:**
```python
import anthropic

client = anthropic.Anthropic(
    api_key=os.environ.get("ANTHROPIC_API_KEY")
)

message = client.messages.create(
    model="claude-sonnet-4-20250514",
    max_tokens=4096,
    system=CLASSIFICATION_PROMPT,
    messages=[{"role": "user", "content": batch_json}]
)
```

**Environment variable:**
```bash
export ANTHROPIC_API_KEY="sk-ant-api03-..."
```

**Cost tracking:**
```python
# After each API call
input_tokens = message.usage.input_tokens
output_tokens = message.usage.output_tokens
cost = (input_tokens * 0.003 / 1000) + (output_tokens * 0.015 / 1000)
```

#### LangGraph 0.0.55+

**Purpose:** Multi-agent pipeline orchestration

**Why LangGraph over alternatives:**
- Native state management across pipeline stages
- Built for multi-step AI workflows
- Integrates with LangChain ecosystem
- Graph-based execution (can parallelize stages)
- Checkpoint/resume support for long-running conversions

**Installation:**
```bash
poetry add langgraph langchain-anthropic
```

**Pipeline graph structure:**
```python
from langgraph.graph import StateGraph

workflow = StateGraph(ConversionState)

workflow.add_node("normalize", normalize_node)
workflow.add_node("classify", classify_node)      # AI
workflow.add_node("transform", transform_node)
workflow.add_node("enrich", enrich_node)          # AI
workflow.add_node("validate", validate_node)

workflow.set_entry_point("normalize")
workflow.add_edge("normalize", "classify")
workflow.add_edge("classify", "transform")
workflow.add_edge("transform", "enrich")
workflow.add_edge("enrich", "validate")

app = workflow.compile()
```

---

### 1.5 Data Validation

#### Pydantic 2.7.0+

**Purpose:** Data models, type validation, JSON schema

**Why Pydantic:**
- Runtime type checking (catches errors early)
- Automatic JSON serialization/deserialization
- Generates JSON schemas from Python classes
- Field validation with custom validators
- Perfect for CI node schemas

**Installation:**
```bash
poetry add pydantic pydantic-settings
```

**Usage pattern:**
```python
from pydantic import BaseModel, Field, validator
from typing import List, Optional

class CINode(BaseModel):
    """Canonical Intermediate node representation"""
    node_id: str
    source_tag: str
    source_classes: List[str] = []
    source_attributes: dict = {}
    text_content: str = ""
    children: List['CINode'] = []
    
    # Populated by classification stage
    gen2_type: Optional[str] = None
    gen2_role: Optional[str] = None
    gen2_id: Optional[str] = None
    flags: List[str] = []
    
    @validator('gen2_type')
    def validate_type(cls, v):
        valid_types = ['level-1', 'level-2', 'table', 'figure', 'commentary']
        if v and v not in valid_types:
            raise ValueError(f'Invalid gen2_type: {v}')
        return v

# Usage
node = CINode(
    node_id="n001",
    source_tag="section",
    source_classes=["chapter"]
)
```

---

### 1.6 Schema Validation

#### lxml.etree.XMLSchema (built-in)

**Purpose:** XSD validation

**Usage:**
```python
from lxml import etree

# Load schema
with open('icc-schema.xsd', 'rb') as f:
    schema_doc = etree.parse(f)
    schema = etree.XMLSchema(schema_doc)

# Validate XML
xml_doc = etree.parse('output.xml')
is_valid = schema.validate(xml_doc)

if not is_valid:
    for error in schema.error_log:
        print(f"Line {error.line}: {error.message}")
```

#### pySchematron (for Schematron validation)

**Installation:**
```bash
poetry add pyschematron
```

**Usage:**
```python
from pyschematron import Schematron

# Load Schematron
sch = Schematron(file='bc-schematron.sch')

# Validate
result = sch.validate(etree.parse('output.xml'))
if not result:
    for error in sch.errors:
        print(f"{error.path}: {error.message}")
```

---

### 1.7 Image Processing

#### Pillow 10.3.0+ (Read-Only)

**Purpose:** MIME type detection, image inspection (no modification)

**Installation:**
```bash
poetry add Pillow
```

**Usage pattern:**
```python
from PIL import Image
import os

def detect_mime_type(image_path: str) -> str:
    """Detect image MIME type without modifying the file"""
    with Image.open(image_path) as img:
        format_map = {
            'JPEG': 'image/jpg',
            'PNG': 'image/png',
            'SVG': 'image/svg+xml'
        }
        return format_map.get(img.format, 'image/jpg')
```

**Rule:** Never modify images. Copy as-is.

---

### 1.8 Configuration Management

#### pydantic-settings 2.2.0+

**Purpose:** Environment variables, config files

**Installation:**
```bash
poetry add pydantic-settings
```

**Usage:**
```python
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    # API keys
    anthropic_api_key: str
    
    # Schema versions
    schema_version: str = "1.29.04"
    schematron_version: str = "BC01.00.07"
    
    # Processing
    batch_size: int = 20
    max_workers: int = 4
    
    # Paths
    input_dir: str = "./input"
    output_dir: str = "./output"
    images_dir: str = "./output/Images"
    
    class Config:
        env_file = ".env"
        env_file_encoding = 'utf-8'

# Usage
settings = Settings()
```

**.env file:**
```bash
ANTHROPIC_API_KEY=sk-ant-api03-...
SCHEMA_VERSION=1.29.04
SCHEMATRON_VERSION=BC01.00.07
BATCH_SIZE=20
MAX_WORKERS=4
INPUT_DIR=./input
OUTPUT_DIR=./output
IMAGES_DIR=./output/Images
```

---

### 1.9 CLI Interface

#### Typer 0.12.0+

**Purpose:** Command-line interface

**Installation:**
```bash
poetry add typer[all] rich
```

**CLI structure:**
```python
import typer
from rich.console import Console

app = typer.Typer()
console = Console()

@app.command()
def convert(
    input_file: str = typer.Argument(..., help="Path to XML 1.0 file"),
    output_file: str = typer.Argument(..., help="Path for XML 2.0 output"),
    validate: bool = typer.Option(True, help="Run validation after conversion"),
    verbose: bool = typer.Option(False, help="Verbose output")
):
    """Convert XML 1.0 to XML 2.0"""
    console.print(f"[green]Converting {input_file}...[/green]")
    # ... conversion logic
    
@app.command()
def validate(
    xml_file: str = typer.Argument(..., help="Path to XML 2.0 file"),
    schema_path: str = typer.Option("./schema/icc-schema.xsd")
):
    """Validate XML 2.0 file"""
    # ... validation logic

if __name__ == "__main__":
    app()
```

**Usage:**
```bash
poetry run python cli.py convert input.xml output.xml --validate
poetry run python cli.py validate output.xml
```

---

### 1.10 Logging & Monitoring

#### structlog 24.1.0+

**Purpose:** Structured logging (JSON format for parsing)

**Installation:**
```bash
poetry add structlog
```

**Configuration:**
```python
import structlog
import logging

structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.JSONRenderer()
    ],
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger()

# Usage
logger.info("conversion_started", 
    file="IBC2024V1.0.xml",
    pub_id="IBC2024V1.0"
)

logger.error("validation_failed",
    file="output.xml",
    error_count=5
)
```

**Output format (JSON for log aggregation):**
```json
{"event": "conversion_started", "file": "IBC2024V1.0.xml", "pub_id": "IBC2024V1.0", "timestamp": "2026-05-13T16:30:00.123456", "level": "info"}
```

---

## 2. Development Environment

### 2.1 IDE Recommendation

**VS Code 1.89+** with extensions:

```json
{
  "recommendations": [
    "ms-python.python",
    "ms-python.vscode-pylance",
    "ms-python.black-formatter",
    "charliermarsh.ruff",
    "redhat.vscode-xml",
    "dotenv.dotenv-vscode",
    "GitHub.copilot"
  ]
}
```

### 2.2 Code Formatting

**Black 24.4.0+** (opinionated, no config needed)

```bash
poetry add --group dev black
```

**pyproject.toml:**
```toml
[tool.black]
line-length = 100
target-version = ['py311']
include = '\.pyi?$'
```

**Pre-commit hook:**
```bash
poetry run black .
```

### 2.3 Linting

**Ruff 0.4.0+** (fast Python linter, replaces flake8/pylint/isort)

```bash
poetry add --group dev ruff
```

**pyproject.toml:**
```toml
[tool.ruff]
line-length = 100
target-version = "py311"
select = [
    "E",   # pycodestyle errors
    "W",   # pycodestyle warnings
    "F",   # pyflakes
    "I",   # isort
    "B",   # flake8-bugbear
    "C4",  # flake8-comprehensions
    "UP",  # pyupgrade
]
ignore = ["E501"]  # line too long (black handles this)
```

**Run:**
```bash
poetry run ruff check .
poetry run ruff check . --fix  # auto-fix
```

### 2.4 Type Checking

**mypy 1.10.0+**

```bash
poetry add --group dev mypy types-lxml types-beautifulsoup4
```

**pyproject.toml:**
```toml
[tool.mypy]
python_version = "3.11"
warn_return_any = true
warn_unused_configs = true
disallow_untyped_defs = true
disallow_incomplete_defs = true
check_untyped_defs = true
disallow_untyped_calls = true
warn_redundant_casts = true
warn_unused_ignores = true
warn_no_return = true
strict_equality = true
```

**Run:**
```bash
poetry run mypy src/
```

---

## 3. Testing Stack

### 3.1 Test Framework

**pytest 8.2.0+**

```bash
poetry add --group dev pytest pytest-asyncio pytest-cov pytest-xdist
```

**Project structure:**
```
tests/
├── unit/
│   ├── test_normalizer.py
│   ├── test_element_mapper.py
│   └── test_id_generator.py
├── integration/
│   ├── test_json_pipeline.py
│   └── test_html_pipeline.py
├── e2e/
│   └── test_full_conversion.py
├── fixtures/
│   ├── xml1_samples/
│   │   ├── IBC2024P1_Ch08.xml
│   │   └── IMC2021P2_AppxC.xml
│   └── xml2_expected/
│       ├── IBC2024V1.0_Ch08.xml
│       └── IMC2021V3.0_AppxC.xml
└── conftest.py
```

**conftest.py:**
```python
import pytest
from pathlib import Path

@pytest.fixture
def fixtures_dir():
    return Path(__file__).parent / "fixtures"

@pytest.fixture
def xml1_sample(fixtures_dir):
    return fixtures_dir / "xml1_samples" / "IBC2024P1_Ch08.xml"

@pytest.fixture
def xml2_expected(fixtures_dir):
    return fixtures_dir / "xml2_expected" / "IBC2024V1.0_Ch08.xml"
```

**pytest.ini:**
```ini
[pytest]
testpaths = tests
python_files = test_*.py
python_classes = Test*
python_functions = test_*
addopts = 
    --strict-markers
    --cov=src
    --cov-report=html
    --cov-report=term-missing
    -n auto
```

### 3.2 Test Categories

**Unit tests (fast, no I/O, no AI):**
```python
def test_id_generator():
    """Test P-to-V ID conversion"""
    assert convert_id("IBC2024P1_Ch08") == "IBC2024V1.0_Vo1_Ch08"
    
def test_element_mapper():
    """Test span.italic → emphasis"""
    source = '<span class="italic">text</span>'
    result = map_inline_element(source)
    assert result == '<emphasis>text</emphasis>'
```

**Integration tests (with file I/O, no AI):**
```python
def test_json_parser_to_normalizer(xml1_sample):
    """Test JSON parsing → normalization"""
    json_data = parse_json_input(xml1_sample)
    ci_tree = normalize(json_data)
    assert ci_tree.root.node_id == "n001"
    assert ci_tree.root.source_tag == "section"
```

**E2E tests (full pipeline, with AI):**
```python
@pytest.mark.slow
def test_full_conversion(xml1_sample, xml2_expected):
    """Full XML 1.0 → 2.0 conversion"""
    result = convert_file(xml1_sample)
    expected = etree.parse(xml2_expected)
    assert_xml_equal(result, expected)
```

**Run tests:**
```bash
# All tests
poetry run pytest

# Unit only (fast)
poetry run pytest tests/unit/

# With coverage
poetry run pytest --cov=src --cov-report=html

# Parallel execution
poetry run pytest -n 8
```

---

## 4. Version Control

### 4.1 Git Configuration

**.gitignore:**
```
# Python
__pycache__/
*.py[cod]
*$py.class
*.so
.Python
env/
venv/
ENV/
build/
dist/
*.egg-info/
.pytest_cache/
.coverage
htmlcov/
.mypy_cache/
.ruff_cache/

# IDEs
.vscode/
.idea/
*.swp
*.swo
*~

# Environment
.env
.env.local

# Output
output/
*.xml
Images/

# Logs
*.log
logs/
```

**.gitattributes:**
```
*.xml text eol=lf
*.py text eol=lf
*.md text eol=lf
*.toml text eol=lf
```

### 4.2 Branch Strategy

```
main         → Production-ready code
develop      → Integration branch
feature/*    → Feature development
bugfix/*     → Bug fixes
release/*    → Release preparation
```

### 4.3 Commit Convention

Use Conventional Commits:

```
feat: add HTML scraper for input track B
fix: correct table align priority rule
docs: update conversion playbook with edge cases
test: add unit tests for ID generator
refactor: extract classification logic to separate module
perf: optimize batch processing for large files
```

---

## 5. CI/CD Pipeline

### 5.1 GitHub Actions

**.github/workflows/test.yml:**
```yaml
name: Test

on:
  push:
    branches: [main, develop]
  pull_request:
    branches: [main, develop]

jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        python-version: ["3.11"]
    
    steps:
      - uses: actions/checkout@v4
      
      - name: Install Poetry
        run: pipx install poetry
      
      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python-version }}
          cache: 'poetry'
      
      - name: Install dependencies
        run: poetry install
      
      - name: Run linting
        run: |
          poetry run black . --check
          poetry run ruff check .
          poetry run mypy src/
      
      - name: Run tests
        run: poetry run pytest --cov=src --cov-report=xml
      
      - name: Upload coverage
        uses: codecov/codecov-action@v4
        with:
          file: ./coverage.xml
```

### 5.2 Pre-commit Hooks

**Install pre-commit:**
```bash
poetry add --group dev pre-commit
poetry run pre-commit install
```

**.pre-commit-config.yaml:**
```yaml
repos:
  - repo: https://github.com/psf/black
    rev: 24.4.0
    hooks:
      - id: black
        language_version: python3.11
  
  - repo: https://github.com/charliermarsh/ruff-pre-commit
    rev: v0.4.0
    hooks:
      - id: ruff
        args: [--fix, --exit-non-zero-on-fix]
  
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v4.5.0
    hooks:
      - id: trailing-whitespace
      - id: end-of-file-fixer
      - id: check-yaml
      - id: check-added-large-files
```

---

## 6. Database & Tracking

### 6.1 SQLite (for conversion tracking)

**Purpose:** Track conversion status, escalations, validation results

**Schema:**
```sql
CREATE TABLE conversion_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    input_file TEXT NOT NULL,
    output_file TEXT,
    pub_id TEXT,
    status TEXT CHECK(status IN ('pending', 'processing', 'complete', 'failed')),
    started_at TIMESTAMP,
    completed_at TIMESTAMP,
    error_message TEXT
);

CREATE TABLE escalations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER REFERENCES conversion_jobs(id),
    flag_type TEXT,
    node_id TEXT,
    context TEXT,
    resolved BOOLEAN DEFAULT FALSE,
    resolution_notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE validation_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER REFERENCES conversion_jobs(id),
    check_name TEXT,
    passed BOOLEAN,
    error_details TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE ai_api_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER REFERENCES conversion_jobs(id),
    stage TEXT,
    model TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    cost_usd REAL,
    latency_ms INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

**Access:**
```python
import sqlite3
from datetime import datetime

class ConversionDB:
    def __init__(self, db_path: str = "./conversion.db"):
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()
    
    def create_job(self, input_file: str, pub_id: str) -> int:
        cursor = self.conn.execute(
            """INSERT INTO conversion_jobs 
               (input_file, pub_id, status, started_at)
               VALUES (?, ?, 'pending', ?)""",
            (input_file, pub_id, datetime.now())
        )
        self.conn.commit()
        return cursor.lastrowid
    
    def record_ai_call(self, job_id: int, stage: str, 
                       tokens_in: int, tokens_out: int):
        cost = (tokens_in * 0.003 / 1000) + (tokens_out * 0.015 / 1000)
        self.conn.execute(
            """INSERT INTO ai_api_calls 
               (job_id, stage, model, input_tokens, output_tokens, cost_usd)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (job_id, stage, "claude-sonnet-4", tokens_in, tokens_out, cost)
        )
        self.conn.commit()
```

---

## 7. Performance & Scalability

### 7.1 Concurrency

**asyncio for I/O-bound operations:**
```python
import asyncio
from typing import List

async def process_batch(nodes: List[CINode]) -> List[CINode]:
    """Classify batch of nodes concurrently"""
    tasks = [classify_node(node) for node in nodes]
    return await asyncio.gather(*tasks)

# Run
results = asyncio.run(process_batch(node_batch))
```

**multiprocessing for CPU-bound operations:**
```python
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import cpu_count

def convert_file(input_path: str) -> str:
    # ... conversion logic
    pass

with ProcessPoolExecutor(max_workers=cpu_count()) as executor:
    futures = [executor.submit(convert_file, f) for f in file_list]
    results = [f.result() for f in futures]
```

### 7.2 Caching

**functools.lru_cache for repeated operations:**
```python
from functools import lru_cache

@lru_cache(maxsize=1000)
def determine_mime_type(extension: str) -> str:
    """Cache MIME type lookups"""
    return MIME_MAP.get(extension, 'application/octet-stream')

@lru_cache(maxsize=500)
def classify_structure(pattern: str) -> str:
    """Cache classification for repeated patterns"""
    # ... AI call or complex logic
    pass
```

### 7.3 Memory Management

**Stream large files:**
```python
from lxml import etree

def process_large_xml(filepath: str):
    """Use iterparse for streaming"""
    context = etree.iterparse(filepath, events=('start', 'end'))
    
    for event, elem in context:
        if event == 'end' and elem.tag == 'section':
            # Process section
            process_section(elem)
            # Clear to free memory
            elem.clear()
            while elem.getprevious() is not None:
                del elem.getparent()[0]
```

---

## 8. Security

### 8.1 Secrets Management

**Never commit:**
- API keys
- Database credentials
- Any sensitive configuration

**Use environment variables + .env:**
```bash
# .env (git-ignored)
ANTHROPIC_API_KEY=sk-ant-api03-...
DATABASE_URL=postgresql://user:pass@host/db
```

**Load via pydantic-settings:**
```python
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    anthropic_api_key: str
    database_url: str
    
    class Config:
        env_file = ".env"
```

### 8.2 Input Validation

**Always validate external input:**
```python
from pydantic import BaseModel, validator

class ConversionRequest(BaseModel):
    input_file: str
    output_file: str
    
    @validator('input_file')
    def validate_input(cls, v):
        if not v.endswith('.xml'):
            raise ValueError('Input must be XML file')
        if not Path(v).exists():
            raise ValueError('Input file does not exist')
        return v
```

---

## 9. Documentation

### 9.1 Code Documentation

**Docstring format (Google style):**
```python
def convert_id(source_id: str) -> str:
    """Convert XML 1.0 ID to XML 2.0 format.
    
    Replaces P-notation (P1, P2) with V-notation (V1.0, V2.0).
    
    Args:
        source_id: Source XML 1.0 ID (e.g., "IBC2024P1_Ch08")
    
    Returns:
        XML 2.0 ID with V-notation (e.g., "IBC2024V1.0_Vo1_Ch08")
    
    Raises:
        ValueError: If source_id is not in expected format
    
    Example:
        >>> convert_id("IBC2024P1_Ch08")
        'IBC2024V1.0_Vo1_Ch08'
    """
    # Implementation
```

### 9.2 API Documentation

**FastAPI for review UI (optional):**
```bash
poetry add fastapi uvicorn
```

**Auto-generated docs at /docs endpoint:**
```python
from fastapi import FastAPI

app = FastAPI(title="ICC XML Converter API")

@app.post("/convert")
async def convert_endpoint(
    input_file: str,
    validate: bool = True
) -> dict:
    """Convert XML 1.0 to XML 2.0"""
    # ... conversion logic
    return {"status": "success", "output_file": "..."}
```

---

## 10. Deployment

### 10.1 Docker

**Dockerfile:**
```dockerfile
FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    libxml2-dev \
    libxslt-dev \
    && rm -rf /var/lib/apt/lists/*

# Install Poetry
RUN pip install poetry

# Copy dependency files
COPY pyproject.toml poetry.lock ./

# Install dependencies (no dev packages)
RUN poetry config virtualenvs.create false \
    && poetry install --no-dev --no-interaction --no-ansi

# Copy application
COPY . .

# Run
CMD ["poetry", "run", "python", "cli.py"]
```

**docker-compose.yml:**
```yaml
version: '3.8'

services:
  converter:
    build: .
    volumes:
      - ./input:/app/input
      - ./output:/app/output
      - ./schema:/app/schema
    environment:
      - ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY}
      - SCHEMA_VERSION=1.29.04
      - SCHEMATRON_VERSION=BC01.00.07
    command: poetry run python cli.py convert input/IBC2024P1.xml output/IBC2024V1.0.xml
```

### 10.2 Production Checklist

- [ ] Environment variables configured
- [ ] Secrets stored securely (not in code)
- [ ] Schema files (XSD, Schematron) in schema/ folder
- [ ] Test fixtures in tests/fixtures/
- [ ] All tests passing
- [ ] Coverage > 80%
- [ ] Documentation complete
- [ ] Error handling for all external calls
- [ ] Logging configured for production
- [ ] Resource limits set (memory, CPU)
- [ ] Backup strategy for conversion database

---

## 11. Development Workflow

### 11.1 Initial Setup (one-time)

```bash
# Clone repository
git clone <repo-url>
cd icc-xml-converter

# Install Poetry
curl -sSL https://install.python-poetry.org | python3 -

# Install dependencies
poetry install

# Setup pre-commit
poetry run pre-commit install

# Create .env file
cat > .env << EOF
ANTHROPIC_API_KEY=sk-ant-api03-...
SCHEMA_VERSION=1.29.04
SCHEMATRON_VERSION=BC01.00.07
EOF

# Download schema files
mkdir -p schema
# (place icc-schema.xsd and bc-schematron.sch in schema/)

# Run tests to verify setup
poetry run pytest
```

### 11.2 Daily Development

```bash
# Create feature branch
git checkout -b feature/add-html-scraper

# Make changes
# ... edit files ...

# Format and lint (automatic with pre-commit)
poetry run black .
poetry run ruff check . --fix

# Type check
poetry run mypy src/

# Run tests
poetry run pytest

# Commit (pre-commit hooks run automatically)
git add .
git commit -m "feat: add HTML scraper for input track B"

# Push and create PR
git push origin feature/add-html-scraper
```

### 11.3 Adding New Dependencies

```bash
# Add production dependency
poetry add requests

# Add dev dependency
poetry add --group dev pytest-mock

# Update lock file
poetry lock --no-update

# Install
poetry install
```

---

## 12. Monitoring & Observability

### 12.1 Metrics to Track

**Conversion metrics:**
- Files processed per hour
- Average conversion time
- Success/failure rate
- Validation pass rate

**AI metrics:**
- API calls per document
- Total tokens used
- Cost per document
- Classification accuracy (sampled)

**System metrics:**
- Memory usage
- CPU usage
- Disk I/O

### 12.2 Logging Strategy

**Log levels:**
- DEBUG: Detailed diagnostic info
- INFO: General progress (file started, completed)
- WARNING: Unexpected but handled (missing optional fields)
- ERROR: Conversion failed, validation failed
- CRITICAL: System failure

**What to log:**
```python
# Start of conversion
logger.info("conversion_started",
    file=input_file,
    pub_id=pub_id
)

# AI API calls
logger.debug("ai_classification_request",
    batch_size=len(nodes),
    model="claude-sonnet-4"
)

# Validation results
logger.warning("validation_warning",
    file=output_file,
    check="metadata_complete",
    details="Missing publication-abbrev"
)

# Errors
logger.error("conversion_failed",
    file=input_file,
    stage="transform",
    error=str(exc)
)
```

---

## 13. Cost Management

### 13.1 AI Cost Tracking

**Model:** Claude Sonnet 4 (claude-sonnet-4-20250514)

**Pricing (as of May 2026):**
- Input: $3 per 1M tokens
- Output: $15 per 1M tokens

**Expected costs:**
```
Classification stage:  ~4K input, ~1K output per batch  → $0.027 per batch
Enrichment stage:     ~2K input, ~500 output per item  → $0.014 per item
Validation stage:     ~3K input, ~1K output per file   → $0.024 per file

Total per document: $0.20 - $0.55
```

**Cost optimization strategies:**
1. Batch nodes for classification (20-50 per call)
2. Cache classifications for repeated patterns
3. Use deterministic code where possible (no AI for mechanical mappings)
4. Pre-classify obvious cases before AI call (e.g., `class="chapter"` → always `level-1, role=chapter`)

### 13.2 Budget Tracking

```python
class CostTracker:
    def __init__(self, db: ConversionDB):
        self.db = db
    
    def daily_cost(self) -> float:
        """Get total AI cost for today"""
        result = self.db.conn.execute(
            """SELECT SUM(cost_usd) FROM ai_api_calls 
               WHERE DATE(created_at) = DATE('now')"""
        ).fetchone()
        return result[0] or 0.0
    
    def monthly_cost(self) -> float:
        """Get total AI cost for this month"""
        result = self.db.conn.execute(
            """SELECT SUM(cost_usd) FROM ai_api_calls 
               WHERE strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now')"""
        ).fetchone()
        return result[0] or 0.0
```

---

## Summary: Core Technology Stack

| Category | Technology | Version | Purpose |
|----------|-----------|---------|---------|
| **Language** | Python | 3.11.9 | Core implementation |
| **Package Manager** | Poetry | 1.8+ | Dependency management |
| **XML Processing** | lxml | 5.2.0+ | XML construction, validation |
| **HTML Parsing** | BeautifulSoup4 | 4.12.0+ | HTML scraping (input track B) |
| **AI Integration** | Anthropic SDK | 0.25.0+ | Claude API calls |
| **Orchestration** | LangGraph | 0.0.55+ | Multi-agent pipeline |
| **Data Validation** | Pydantic | 2.7.0+ | Type checking, models |
| **Image Processing** | Pillow | 10.3.0+ | MIME detection (read-only) |
| **CLI** | Typer | 0.12.0+ | Command-line interface |
| **Logging** | structlog | 24.1.0+ | Structured logging |
| **Testing** | pytest | 8.2.0+ | Test framework |
| **Formatting** | Black | 24.4.0+ | Code formatting |
| **Linting** | Ruff | 0.4.0+ | Fast Python linter |
| **Type Checking** | mypy | 1.10.0+ | Static type checking |
| **Database** | SQLite | Built-in | Tracking, escalations |
| **Containerization** | Docker | 24+ | Deployment packaging |

---

*End of Technical Stack Specification. Version 1.0.0.*
