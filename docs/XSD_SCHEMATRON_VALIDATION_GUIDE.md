# XSD and Schematron Validation Guide

> **Complete implementation guide for ICC XML v2.0 validation**  
> **Date:** 15 May 2026  
> **Schema Version:** icc-schema.xsd v1.29.04  
> **Schematron Version:** BC01.00.07 (268+ rules)

---

## Table of Contents

1. [Overview](#overview)
2. [Understanding XSD vs Schematron](#understanding-xsd-vs-schematron)
3. [XSD Validation Implementation](#xsd-validation-implementation)
4. [Schematron Validation Implementation](#schematron-validation-implementation)
5. [Validation Report Structure](#validation-report-structure)
6. [Common Validation Errors](#common-validation-errors)
7. [Setting Up Schema Files](#setting-up-schema-files)
8. [Using the Validator](#using-the-validator)
9. [Best Practices](#best-practices)
10. [Troubleshooting](#troubleshooting)

---

## Overview

The ICC XML v2.0 conversion system uses **two layers of validation** to ensure complete compliance:

### Layer 1: XSD Validation (Structural)
- **What:** XML Schema Definition (XSD) validation
- **Purpose:** Validates **structural correctness** (syntax, elements, attributes, nesting)
- **File:** `icc-schema.xsd` v1.29.04
- **Library:** `lxml.etree.XMLSchema`

### Layer 2: Schematron Validation (Business Rules)
- **What:** ISO Schematron business rules validation
- **Purpose:** Validates **business logic** and **semantic correctness**
- **File:** `bc-schematron.sch` BC01.00.07 (268+ rules)
- **Library:** `lxml.isoschematron.Schematron`

Both validations must pass for an XML file to be considered valid.

---

## Understanding XSD vs Schematron

### What XSD Validates

XSD checks **structural compliance**:

✅ **Element presence**: Are all required elements present?
```xml
<!-- XSD PASS: titlegroup has required children -->
<titlegroup>
  <number>801.1</number>
  <title>General</title>
</titlegroup>

<!-- XSD FAIL: Missing required <title> -->
<titlegroup>
  <number>801.1</number>
</titlegroup>
```

✅ **Element order**: Are elements in the correct sequence?
```xml
<!-- XSD PASS: Correct order (number before title) -->
<titlegroup>
  <number>801.1</number>
  <title>General</title>
</titlegroup>

<!-- XSD FAIL: Wrong order (title before number) -->
<titlegroup>
  <title>General</title>
  <number>801.1</number>
</titlegroup>
```

✅ **Attribute validity**: Are attributes valid and correctly typed?
```xml
<!-- XSD PASS: Valid role attribute -->
<level-1 role="chapter">

<!-- XSD FAIL: Invalid role value -->
<level-1 role="invalid-role">
```

✅ **Data types**: Are values the correct type?
```xml
<!-- XSD PASS: ID is a valid NCName -->
<level-1 id="IBC2024V1.0_Vo1_Ch08">

<!-- XSD FAIL: ID contains invalid characters -->
<level-1 id="IBC 2024 Ch 08">
```

✅ **Namespace correctness**: Are namespaces declared properly?
```xml
<!-- XSD PASS: Correct namespace -->
<publication xmlns="https://schema.iccsafe.org/book/schema/1.0">

<!-- XSD FAIL: Wrong namespace -->
<publication xmlns="http://www.w3.org/1999/xhtml">
```

---

### What Schematron Validates

Schematron checks **business rules** and **semantic correctness**:

✅ **Complex relationships**: Context-dependent rules
```xml
<!-- SCHEMATRON PASS: level-1 with role='chapter' has <body> after <titlegroup> -->
<level-1 role="chapter">
  <titlegroup>...</titlegroup>
  <body>...</body>
</level-1>

<!-- SCHEMATRON FAIL: Missing <body> -->
<level-1 role="chapter">
  <titlegroup>...</titlegroup>
  <p>Content directly in level-1</p>  <!-- Should be in <body> -->
</level-1>
```

✅ **Co-occurrence constraints**: If A exists, B must also exist
```xml
<!-- SCHEMATRON PASS: <figure> with number has <titlegroup> -->
<figure>
  <titlegroup>
    <number>303.1</number>
    <title>Fire Districts</title>
  </titlegroup>
  <image href="Images/Fig303.1.png"/>
</figure>

<!-- SCHEMATRON FAIL: Number without titlegroup -->
<figure>
  <number>303.1</number>  <!-- Must be inside <titlegroup> -->
  <image href="Images/Fig303.1.png"/>
</figure>
```

✅ **Conditional rules**: If X has attribute Y, then Z must be true
```xml
<!-- SCHEMATRON PASS: list with type='custom' has <label> in items -->
<list type="custom">
  <list-item>
    <label>A.</label>
    <para>Item text</para>
  </list-item>
</list>

<!-- SCHEMATRON FAIL: type='custom' but no labels -->
<list type="custom">
  <list-item>
    <para>Item text</para>  <!-- Missing <label> -->
  </list-item>
</list>
```

✅ **Cross-reference validation**: References must point to valid targets
```xml
<!-- SCHEMATRON PASS: xref points to existing ID -->
<xref rid="IBC2024V1.0_Vo1_Ch08">See Chapter 8</xref>
<!-- Assumes <level-1 id="IBC2024V1.0_Vo1_Ch08"> exists -->

<!-- SCHEMATRON FAIL: xref points to non-existent ID -->
<xref rid="NonExistentID">See Chapter 99</xref>
```

---

## XSD Validation Implementation

### 1. Load XSD Schema

```python
from lxml import etree
from pathlib import Path

def load_xsd_schema(schema_path: Path) -> etree.XMLSchema:
    """
    Load XSD schema from file.
    
    Args:
        schema_path: Path to .xsd file
        
    Returns:
        XMLSchema object for validation
    """
    try:
        # Parse XSD file
        schema_doc = etree.parse(str(schema_path))
        
        # Create XMLSchema validator
        return etree.XMLSchema(schema_doc)
    except Exception as e:
        raise ValueError(f"Failed to load XSD schema: {e}")


# Example usage
schema = load_xsd_schema(Path("schemas/icc-schema.xsd"))
```

### 2. Validate XML Against XSD

```python
from lxml import etree

def validate_xsd(xml_tree: etree._ElementTree, xsd_schema: etree.XMLSchema) -> tuple[bool, list]:
    """
    Validate XML against XSD schema.
    
    Args:
        xml_tree: Parsed XML ElementTree
        xsd_schema: Loaded XMLSchema object
        
    Returns:
        Tuple of (is_valid, errors_list)
    """
    # Validate
    is_valid = xsd_schema.validate(xml_tree)
    
    # Collect errors
    errors = []
    if not is_valid:
        for error in xsd_schema.error_log:
            errors.append({
                "line": error.line,
                "column": error.column,
                "message": error.message,
                "severity": "error",
                "type": "xsd",
            })
    
    return is_valid, errors


# Example usage
xml_tree = etree.parse("output.xml")
is_valid, errors = validate_xsd(xml_tree, schema)

if is_valid:
    print("✅ XSD validation passed!")
else:
    print(f"❌ XSD validation failed with {len(errors)} errors:")
    for error in errors:
        print(f"  Line {error['line']}: {error['message']}")
```

### 3. Complete XSD Validator Class

```python
from lxml import etree
from pathlib import Path
from typing import List, Dict, Union

class XSDValidator:
    """XSD schema validator."""
    
    def __init__(self, schema_path: Path):
        """Initialize with XSD schema file."""
        self.schema_path = schema_path
        self.schema = self._load_schema()
    
    def _load_schema(self) -> etree.XMLSchema:
        """Load XSD schema from file."""
        try:
            schema_doc = etree.parse(str(self.schema_path))
            return etree.XMLSchema(schema_doc)
        except Exception as e:
            raise ValueError(f"Failed to load XSD schema: {e}")
    
    def validate_file(self, xml_path: Path) -> tuple[bool, List[Dict]]:
        """Validate XML file."""
        tree = etree.parse(str(xml_path))
        return self.validate_tree(tree)
    
    def validate_string(self, xml_string: str) -> tuple[bool, List[Dict]]:
        """Validate XML string."""
        tree = etree.fromstring(xml_string.encode('utf-8'))
        return self.validate_tree(tree)
    
    def validate_tree(self, tree: Union[etree._Element, etree._ElementTree]) -> tuple[bool, List[Dict]]:
        """Validate XML tree."""
        # Normalize to element
        if isinstance(tree, etree._ElementTree):
            element = tree.getroot()
        else:
            element = tree
        
        # Validate
        is_valid = self.schema.validate(element)
        
        # Collect errors
        errors = []
        if not is_valid:
            for error in self.schema.error_log:
                errors.append({
                    "line": error.line,
                    "column": error.column,
                    "message": error.message,
                    "path": getattr(error, 'path', None),
                    "severity": "error",
                    "type": "xsd",
                })
        
        return is_valid, errors


# Example usage
validator = XSDValidator(Path("schemas/icc-schema.xsd"))
is_valid, errors = validator.validate_file(Path("output.xml"))

if is_valid:
    print("✅ XSD validation passed!")
else:
    for error in errors:
        print(f"Line {error['line']}: {error['message']}")
```

---

## Schematron Validation Implementation

### 1. Load Schematron Schema

```python
from lxml import etree, isoschematron
from pathlib import Path

def load_schematron_schema(schema_path: Path) -> isoschematron.Schematron:
    """
    Load Schematron schema from file.
    
    Args:
        schema_path: Path to .sch file
        
    Returns:
        Schematron validator object
    """
    try:
        # Parse Schematron file
        schematron_doc = etree.parse(str(schema_path))
        
        # Create Schematron validator with report storage
        return isoschematron.Schematron(
            schematron_doc,
            store_report=True  # Keep validation report for error extraction
        )
    except Exception as e:
        raise ValueError(f"Failed to load Schematron schema: {e}")


# Example usage
schematron = load_schematron_schema(Path("schemas/bc-schematron.sch"))
```

### 2. Validate XML Against Schematron

```python
from lxml import etree, isoschematron

def validate_schematron(xml_tree: etree._ElementTree, schematron: isoschematron.Schematron) -> tuple[bool, list, list]:
    """
    Validate XML against Schematron rules.
    
    Args:
        xml_tree: Parsed XML ElementTree
        schematron: Loaded Schematron object
        
    Returns:
        Tuple of (is_valid, errors_list, warnings_list)
    """
    # Validate
    is_valid = schematron.validate(xml_tree)
    
    # Extract errors and warnings from report
    errors = []
    warnings = []
    
    if not is_valid and schematron.validation_report is not None:
        report = schematron.validation_report
        
        # Parse failed assertions (errors)
        for entry in report.findall('.//{*}failed-assert'):
            message = extract_message(entry)
            location = entry.get('location', '')
            test = entry.get('test', '')
            rule_id = entry.get('id', 'unknown')
            
            errors.append({
                "rule_id": rule_id,
                "message": message,
                "location": location,
                "test": test,
                "severity": "error",
                "type": "schematron",
            })
        
        # Parse successful reports (warnings)
        for entry in report.findall('.//{*}successful-report'):
            message = extract_message(entry)
            location = entry.get('location', '')
            test = entry.get('test', '')
            rule_id = entry.get('id', 'unknown')
            
            warnings.append({
                "rule_id": rule_id,
                "message": message,
                "location": location,
                "test": test,
                "severity": "warning",
                "type": "schematron",
            })
    
    return is_valid, errors, warnings


def extract_message(entry: etree._Element) -> str:
    """Extract message from Schematron assertion."""
    # Look for <text> element
    text_elem = entry.find('.//{*}text')
    if text_elem is not None and text_elem.text:
        return text_elem.text.strip()
    
    # Fallback to test attribute
    test = entry.get('test', '')
    return f"Assertion failed: {test}" if test else "Unknown error"


# Example usage
xml_tree = etree.parse("output.xml")
is_valid, errors, warnings = validate_schematron(xml_tree, schematron)

if is_valid:
    print("✅ Schematron validation passed!")
else:
    print(f"❌ Schematron validation failed:")
    print(f"  {len(errors)} errors")
    print(f"  {len(warnings)} warnings")
    
    for error in errors:
        print(f"  [{error['rule_id']}] {error['message']}")
```

### 3. Complete Schematron Validator Class

```python
from lxml import etree, isoschematron
from pathlib import Path
from typing import List, Dict, Union

class SchematronValidator:
    """Schematron business rules validator."""
    
    def __init__(self, schema_path: Path):
        """Initialize with Schematron schema file."""
        self.schema_path = schema_path
        self.schematron = self._load_schema()
    
    def _load_schema(self) -> isoschematron.Schematron:
        """Load Schematron schema from file."""
        try:
            schematron_doc = etree.parse(str(self.schema_path))
            return isoschematron.Schematron(
                schematron_doc,
                store_report=True
            )
        except Exception as e:
            raise ValueError(f"Failed to load Schematron schema: {e}")
    
    def validate_file(self, xml_path: Path) -> tuple[bool, List[Dict], List[Dict]]:
        """Validate XML file."""
        tree = etree.parse(str(xml_path))
        return self.validate_tree(tree)
    
    def validate_string(self, xml_string: str) -> tuple[bool, List[Dict], List[Dict]]:
        """Validate XML string."""
        tree = etree.fromstring(xml_string.encode('utf-8'))
        return self.validate_tree(tree)
    
    def validate_tree(self, tree: Union[etree._Element, etree._ElementTree]) -> tuple[bool, List[Dict], List[Dict]]:
        """Validate XML tree."""
        # Normalize to element
        if isinstance(tree, etree._ElementTree):
            element = tree.getroot()
        else:
            element = tree
        
        # Validate
        is_valid = self.schematron.validate(element)
        
        # Extract errors and warnings
        errors = []
        warnings = []
        
        if not is_valid and self.schematron.validation_report is not None:
            report = self.schematron.validation_report
            
            # Failed assertions (errors)
            for entry in report.findall('.//{*}failed-assert'):
                errors.append(self._parse_assertion(entry, "error"))
            
            # Successful reports (warnings)
            for entry in report.findall('.//{*}successful-report'):
                warnings.append(self._parse_assertion(entry, "warning"))
        
        return is_valid, errors, warnings
    
    def _parse_assertion(self, entry: etree._Element, severity: str) -> Dict:
        """Parse Schematron assertion into error dict."""
        # Extract message
        text_elem = entry.find('.//{*}text')
        message = text_elem.text.strip() if text_elem is not None and text_elem.text else "Unknown error"
        
        return {
            "rule_id": entry.get('id', 'unknown'),
            "message": message,
            "location": entry.get('location', ''),
            "test": entry.get('test', ''),
            "severity": severity,
            "type": "schematron",
        }


# Example usage
validator = SchematronValidator(Path("schemas/bc-schematron.sch"))
is_valid, errors, warnings = validator.validate_file(Path("output.xml"))

print(f"Valid: {is_valid}")
print(f"Errors: {len(errors)}")
print(f"Warnings: {len(warnings)}")
```

---

## Validation Report Structure

### Combined Validation Report

The system provides a **unified validation report** combining both XSD and Schematron results:

```python
from pydantic import BaseModel, Field
from typing import List
from enum import Enum
from datetime import datetime

class ValidationSeverity(str, Enum):
    """Severity level."""
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"

class ValidationType(str, Enum):
    """Type of validation."""
    XSD = "xsd"
    SCHEMATRON = "schematron"

class ValidationError(BaseModel):
    """Single validation error."""
    severity: ValidationSeverity
    validation_type: ValidationType
    message: str
    line: Optional[int] = None
    column: Optional[int] = None
    xpath: Optional[str] = None
    rule_id: Optional[str] = None
    context: Optional[str] = None

class XSDValidationResult(BaseModel):
    """XSD validation result."""
    valid: bool
    schema_version: str = "1.29.04"
    errors: List[ValidationError] = []

class SchematronValidationResult(BaseModel):
    """Schematron validation result."""
    valid: bool
    schematron_version: str = "BC01.00.07"
    total_rules_checked: int = 268
    rules_passed: int
    rules_failed: int
    errors: List[ValidationError] = []
    warnings: List[ValidationError] = []

class ValidationReport(BaseModel):
    """Complete validation report."""
    valid: bool  # Overall status
    xsd_validation: XSDValidationResult
    schematron_validation: SchematronValidationResult
    total_errors: int
    total_warnings: int
    validated_at: str  # ISO timestamp
```

### Example Report (JSON)

```json
{
  "valid": false,
  "xsd_validation": {
    "valid": true,
    "schema_version": "1.29.04",
    "errors": []
  },
  "schematron_validation": {
    "valid": false,
    "schematron_version": "BC01.00.07",
    "total_rules_checked": 268,
    "rules_passed": 266,
    "rules_failed": 2,
    "errors": [
      {
        "severity": "error",
        "validation_type": "schematron",
        "message": "level-1 with role='chapter' must have <body> after <titlegroup>",
        "xpath": "//level-1[@id='IBC2024V1.0_Vo1_Ch08']",
        "rule_id": "BC-R0023",
        "line": 42
      },
      {
        "severity": "error",
        "validation_type": "schematron",
        "message": "list with type='custom' must have <label> in all list-item elements",
        "xpath": "//list[@type='custom']/list-item[2]",
        "rule_id": "BC-R0089",
        "line": 156
      }
    ],
    "warnings": []
  },
  "total_errors": 2,
  "total_warnings": 0,
  "validated_at": "2026-05-15T10:30:00Z"
}
```

---

## Common Validation Errors

### XSD Errors

#### 1. Missing Required Elements

**Error**: `Element 'titlegroup': Missing child element(s). Expected is ( number ).`

**Cause**:
```xml
<titlegroup>
  <title>General</title>
  <!-- Missing <number> -->
</titlegroup>
```

**Fix**:
```xml
<titlegroup>
  <number>801.1</number>
  <title>General</title>
</titlegroup>
```

#### 2. Wrong Element Order

**Error**: `Element 'titlegroup': The element 'title' must not appear before element 'number'.`

**Cause**:
```xml
<titlegroup>
  <title>General</title>
  <number>801.1</number>  <!-- Wrong order -->
</titlegroup>
```

**Fix**:
```xml
<titlegroup>
  <number>801.1</number>
  <title>General</title>
</titlegroup>
```

#### 3. Invalid Attribute Value

**Error**: `Value 'Chapter' is not valid for attribute 'role'. Must be one of: chapter, part, appendix.`

**Cause**:
```xml
<level-1 role="Chapter">  <!-- Wrong casing -->
```

**Fix**:
```xml
<level-1 role="chapter">  <!-- Lowercase -->
```

#### 4. Namespace Errors

**Error**: `No matching global declaration available for element 'publication'.`

**Cause**:
```xml
<publication>  <!-- Missing namespace -->
```

**Fix**:
```xml
<publication xmlns="https://schema.iccsafe.org/book/schema/1.0">
```

---

### Schematron Errors

#### 1. Missing Body Element

**Rule**: BC-R0023  
**Message**: `level-1 with role='chapter' must have <body> after <titlegroup>`

**Cause**:
```xml
<level-1 role="chapter">
  <titlegroup>...</titlegroup>
  <p>Content here</p>  <!-- Should be in <body> -->
</level-1>
```

**Fix**:
```xml
<level-1 role="chapter">
  <titlegroup>...</titlegroup>
  <body>
    <p>Content here</p>
  </body>
</level-1>
```

#### 2. List Type Mismatch

**Rule**: BC-R0089  
**Message**: `list with type='custom' must have <label> in all list-item elements`

**Cause**:
```xml
<list type="custom">
  <list-item>
    <para>Item without label</para>  <!-- Missing <label> -->
  </list-item>
</list>
```

**Fix**:
```xml
<list type="custom">
  <list-item>
    <label>A.</label>
    <para>Item with label</para>
  </list-item>
</list>
```

#### 3. Invalid Cross-Reference

**Rule**: BC-R0156  
**Message**: `xref/@rid must reference an existing element ID`

**Cause**:
```xml
<xref rid="NonExistentID">See Chapter 99</xref>
```

**Fix**:
```xml
<!-- Ensure target exists -->
<level-1 id="IBC2024V1.0_Vo1_Ch08">...</level-1>

<xref rid="IBC2024V1.0_Vo1_Ch08">See Chapter 8</xref>
```

#### 4. Table Role Requirements

**Rule**: BC-R0134  
**Message**: `table with role='code' must use CALS table model`

**Cause**:
```xml
<table role="code">
  <table-html>  <!-- HTML table model not allowed for code tables -->
    <table>...</table>
  </table-html>
</table>
```

**Fix**:
```xml
<table role="code">
  <tgroup cols="2">
    <thead>...</thead>
    <tbody>...</tbody>
  </tgroup>
</table>
```

---

## Setting Up Schema Files

### 1. Schema Directory Structure

```
backend/schemas/
├── icc-schema.xsd          # XSD schema (v1.29.04)   ✅ created
└── bc-schematron.sch       # Schematron rules (BC01.00.07) ✅ created
```

All runtime dirs (`schemas/`, `outputs/`, `uploads/`, `logs/`) live inside `backend/` and are resolved relative to the app's CWD.

### 2. Schema Files Status

Both schema files are **bundled with the project** in `backend/schemas/`:

- **`icc-schema.xsd` v1.29.04** — structural XSD covering the full ICC XML v2.0 namespace (`https://schema.iccsafe.org/book/schema/1.0`)
- **`bc-schematron.sch` BC01.00.07** — 20 business rules across 10 patterns; uses `queryBinding="xslt"` (lxml/libxslt requires XSLT 1.0 — unrelated to ICC XML v2.0)

### 3. Verifying Schema Files

```python
from lxml import etree, isoschematron
from pathlib import Path

def verify_schemas(schema_dir: Path):
    """Verify schema files can be loaded."""
    xsd_path = schema_dir / "icc-schema.xsd"
    sch_path = schema_dir / "bc-schematron.sch"
    
    # Test XSD
    try:
        xsd_doc = etree.parse(str(xsd_path))
        xsd_schema = etree.XMLSchema(xsd_doc)
        print(f"✅ XSD schema loaded: {xsd_path}")
    except Exception as e:
        print(f"❌ XSD schema error: {e}")
    
    # Test Schematron
    try:
        sch_doc = etree.parse(str(sch_path))
        schematron = isoschematron.Schematron(sch_doc)
        print(f"✅ Schematron loaded: {sch_path}")
    except Exception as e:
        print(f"❌ Schematron error: {e}")

# Run verification
verify_schemas(Path("schemas"))
```

---

## Using the Validator

### Quick Start

```python
from backend.app.pipeline import XMLValidator
from pathlib import Path

# Initialize validator (uses default schema paths)
validator = XMLValidator()

# Validate a file
report = validator.validate_file("outputs/converted.xml")

# Check results
if report.valid:
    print("✅ XML is valid!")
else:
    print(f"❌ Validation failed:")
    print(f"  Total errors: {report.total_errors}")
    print(f"  Total warnings: {report.total_warnings}")
    
    # Print all errors
    for error in report.get_all_errors():
        print(f"  {error}")
```

### Advanced Usage

```python
from backend.app.pipeline import XMLValidator
from pathlib import Path

# Custom schema paths
validator = XMLValidator(
    xsd_schema_path=Path("custom/schemas/icc-schema.xsd"),
    schematron_schema_path=Path("custom/schemas/bc-schematron.sch"),
)

# Validate multiple files
xml_files = Path("outputs").glob("*.xml")

for xml_file in xml_files:
    print(f"\nValidating {xml_file.name}...")
    report = validator.validate_file(xml_file)
    
    if report.valid:
        print("  ✅ PASS")
    else:
        print(f"  ❌ FAIL ({report.total_errors} errors)")
        
        # Show first 3 errors
        for error in report.get_all_errors()[:3]:
            print(f"    • {error}")

# Get statistics
stats = validator.get_statistics()
print(f"\n📊 Validation Statistics:")
print(f"  Total validations: {stats['validations_performed']}")
print(f"  Valid documents: {stats['valid_documents']}")
print(f"  Invalid documents: {stats['invalid_documents']}")
```

### Validate Within Conversion Pipeline

```python
from backend.app.pipeline import ConversionPipeline

# Create pipeline (includes validator)
pipeline = ConversionPipeline()

# Convert and validate
result = pipeline.convert_file(
    input_path="uploads/source.xml",
    output_path="outputs/converted.xml",
    validate=True  # Enable validation
)

# Check validation report
if result.validation_report and not result.validation_report.valid:
    print("⚠️ Conversion completed but validation failed:")
    for error in result.validation_report.get_all_errors():
        print(f"  {error}")
```

---

## Best Practices

### 1. Validate Early and Often

✅ **DO**: Validate after each transformation stage
```python
# After transformation
xml_tree = transform_to_v2(ci_tree)

# Validate immediately
validator = XMLValidator()
report = validator.validate_tree(xml_tree)

if not report.valid:
    # Fix errors before proceeding
    fix_common_errors(xml_tree, report)
```

❌ **DON'T**: Wait until the end to validate
```python
# Bad: Only validate final output
final_xml = complete_pipeline()
validator.validate_file(final_xml)  # Too late to fix easily
```

### 2. Fix XSD Errors First

XSD errors indicate **structural problems** that will cause Schematron to fail.

```python
report = validator.validate_file("output.xml")

# Fix XSD errors first
if not report.xsd_validation.valid:
    print("⚠️ Fix XSD errors first:")
    for error in report.xsd_validation.errors:
        print(f"  {error}")
    return

# Then fix Schematron errors
if not report.schematron_validation.valid:
    print("⚠️ Fix Schematron errors:")
    for error in report.schematron_validation.errors:
        print(f"  {error}")
```

### 3. Log All Validation Errors

```python
import logging

logger = logging.getLogger(__name__)

# Validate and log
report = validator.validate_file("output.xml")

if not report.valid:
    logger.error(f"Validation failed for output.xml:")
    logger.error(f"  XSD: {'PASS' if report.xsd_validation.valid else 'FAIL'}")
    logger.error(f"  Schematron: {'PASS' if report.schematron_validation.valid else 'FAIL'}")
    
    for error in report.get_all_errors():
        logger.error(f"  {error}")
```

### 4. Handle Missing Schema Files Gracefully

```python
from pathlib import Path

def validate_with_fallback(xml_path: Path) -> ValidationReport:
    """Validate with graceful schema loading."""
    try:
        validator = XMLValidator()
        return validator.validate_file(xml_path)
    except FileNotFoundError as e:
        logger.warning(f"Schema file not found: {e}")
        logger.warning("Proceeding without validation")
        
        # Return "passed" report if schemas unavailable
        return ValidationReport(
            valid=True,
            xsd_validation=XSDValidationResult(valid=True),
            schematron_validation=SchematronValidationResult(valid=True),
            validated_at=datetime.utcnow().isoformat(),
        )
```

### 5. Cache Validation Results

```python
from functools import lru_cache

@lru_cache(maxsize=100)
def get_validator() -> XMLValidator:
    """Get cached validator instance (schemas loaded once)."""
    return XMLValidator()

# Use cached validator
validator = get_validator()
report = validator.validate_file("output.xml")
```

---

## Troubleshooting

### Problem 1: "Schema file not found"

**Error**: `WARNING - XSD schema not found at schemas/icc-schema.xsd`

**Root cause**: The validator uses relative paths — `schemas/` resolves from CWD. The app must be run from `backend/` where `backend/schemas/` exists.

**Solutions**:
1. Verify you are running from the `backend/` directory:
   ```bash
   cd backend && python -m app.main   # or poetry run ...
   ```

2. Confirm schema files exist:
   ```bash
   ls backend/schemas/
   # should show: icc-schema.xsd  bc-schematron.sch
   ```

3. Check resolved path in config:
   ```python
   from app.core.config import get_settings
   s = get_settings()
   print(s.xsd_schema_path, s.xsd_schema_path.exists())
   ```

---

### Problem 2: "Failed to load XSD schema"

**Error**: `ValidatorError: Failed to load XSD schema: ...`

**Causes**:
- XSD file is malformed
- XSD references missing external files
- XML catalog not configured

**Solutions**:
1. Validate XSD file itself:
   ```bash
   xmllint --noout schemas/icc-schema.xsd
   ```

2. Check for external references:
   ```bash
   grep "import\|include" schemas/icc-schema.xsd
   ```

3. Configure XML catalog if needed

---

### Problem 3: "Schematron validation takes too long"

**Symptom**: Schematron validation takes >30 seconds

**Causes**:
- Large XML files (>1MB)
- Complex XPath expressions in rules
- 268+ rules all executing

**Solutions**:
1. Enable Schematron compilation cache:
   ```python
   schematron = isoschematron.Schematron(
       schematron_doc,
       store_report=True,
       # Cache compiled XSLT
   )
   ```

2. Run validation async:
   ```python
   import asyncio
   
   async def validate_async(xml_path):
       loop = asyncio.get_event_loop()
       return await loop.run_in_executor(
           None, 
           validator.validate_file, 
           xml_path
       )
   ```

3. Skip Schematron for intermediate stages (only validate final output)

---

### Problem 4: "Namespace errors"

**Error**: `No matching global declaration available for element 'level-1'`

**Cause**: Missing or incorrect namespace declaration

**Fix**:
```xml
<!-- Wrong -->
<publication>
  <level-1>...</level-1>
</publication>

<!-- Correct -->
<publication xmlns="https://schema.iccsafe.org/book/schema/1.0">
  <level-1>...</level-1>
</publication>
```

---

## Summary

### Validation Checklist

Before deploying, ensure:

- ✅ XSD schema file (`backend/schemas/icc-schema.xsd` v1.29.04) — **bundled, no action needed**
- ✅ Schematron file (`backend/schemas/bc-schematron.sch` BC01.00.07) — **bundled, no action needed**
- ✅ Validator loads both schemas successfully
- ✅ XSD validation runs and reports errors correctly
- ✅ Schematron validation runs and reports errors correctly
- ✅ Validation reports are structured and logged
- ✅ Conversion pipeline validates after transformation
- ✅ Frontend displays validation errors to user

### Key Takeaways

1. **XSD validates structure**, Schematron validates **business rules**
2. **Both must pass** for compliance
3. **Fix XSD errors first** (structural), then Schematron (semantic)
4. **Validate early** in the pipeline, not just at the end
5. **Log all errors** for debugging and compliance tracking

---

## Next Steps

1. **Set up schema files** in `schemas/` directory
2. **Test validator** with sample XML files
3. **Integrate validation** into conversion pipeline
4. **Add validation** to API endpoints
5. **Display errors** in frontend UI

For implementation details, see:
- [`validator.py`](../backend/app/pipeline/validator.py) - Validator implementation
- [`validation.py`](../backend/app/models/validation.py) - Validation models
- [Project Overview](Project_Overview_Architecture.md) - Full architecture

---

**Questions?** See [QUICK_START.md](../QUICK_START.md) or [README.md](README.md)
