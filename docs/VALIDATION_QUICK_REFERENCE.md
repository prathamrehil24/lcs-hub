# XSD & Schematron Validation Quick Reference

> **Quick lookup for validation commands and common errors**

---

## Quick Validation Commands

### Validate a File
```python
from backend.app.pipeline.validator import XMLValidator

validator = XMLValidator()
report = validator.validate_file("output.xml")

if report.valid:
    print("✅ VALID")
else:
    print(f"❌ INVALID: {report.total_errors} errors")
```

### Validate a String
```python
from backend.app.pipeline.validator import validate_xml_string

xml_content = """<?xml version="1.0"?>..."""
report = validate_xml_string(xml_content)
```

### Check Validation Results
```python
# Overall status
report.valid  # True/False

# XSD results
report.xsd_validation.valid
report.xsd_validation.errors  # List[ValidationError]

# Schematron results
report.schematron_validation.valid
report.schematron_validation.errors  # List[ValidationError]
report.schematron_validation.warnings  # List[ValidationError]

# Totals
report.total_errors
report.total_warnings
```

---

## XSD vs Schematron

| Aspect | XSD | Schematron |
|--------|-----|------------|
| **What it validates** | Structure | Business rules |
| **Checks** | Element presence, order, types, attributes | Context-dependent logic |
| **File** | `icc-schema.xsd` v1.29.04 | `bc-schematron.sch` BC01.00.07 |
| **Library** | `lxml.etree.XMLSchema` | `lxml.isoschematron` |
| **Run order** | First | Second (after XSD passes) |

---

## Common XSD Errors

### Missing Required Element
```xml
❌ <titlegroup>
     <title>Test</title>
   </titlegroup>

✅ <titlegroup>
     <number>8</number>
     <title>Test</title>
   </titlegroup>
```

### Wrong Element Order
```xml
❌ <titlegroup>
     <title>Test</title>
     <number>8</number>
   </titlegroup>

✅ <titlegroup>
     <number>8</number>
     <title>Test</title>
   </titlegroup>
```

### Invalid Attribute Value
```xml
❌ <level-1 role="Chapter">

✅ <level-1 role="chapter">
```

### Missing Namespace
```xml
❌ <publication>

✅ <publication xmlns="https://schema.iccsafe.org/book/schema/1.0">
```

---

## Common Schematron Errors

### Missing Body Element (BC-R0023)
```xml
❌ <level-1 role="chapter">
     <titlegroup>...</titlegroup>
     <p>Content</p>
   </level-1>

✅ <level-1 role="chapter">
     <titlegroup>...</titlegroup>
     <body>
       <p>Content</p>
     </body>
   </level-1>
```

### List Type Mismatch (BC-R0089)
```xml
❌ <list type="custom">
     <list-item>
       <para>No label</para>
     </list-item>
   </list>

✅ <list type="custom">
     <list-item>
       <label>A.</label>
       <para>With label</para>
     </list-item>
   </list>
```

### Invalid Cross-Reference (BC-R0156)
```xml
❌ <xref rid="NonExistentID">

✅ <xref rid="IBC2024V1.0_Vo1_Ch08">
   <!-- ID must exist in document -->
```

### Table Role Requirements (BC-R0134)
```xml
❌ <table role="code">
     <table-html>...</table-html>
   </table>

✅ <table role="code">
     <tgroup cols="2">
       <thead>...</thead>
       <tbody>...</tbody>
     </tgroup>
   </table>
```

---

## Validation Report Structure

```python
ValidationReport(
    valid=False,                    # Overall status
    xsd_validation=XSDValidationResult(
        valid=True,
        schema_version="1.29.04",
        errors=[]
    ),
    schematron_validation=SchematronValidationResult(
        valid=False,
        schematron_version="BC01.00.07",
        total_rules_checked=268,
        rules_passed=266,
        rules_failed=2,
        errors=[...],
        warnings=[...]
    ),
    total_errors=2,
    total_warnings=0,
    validated_at="2026-05-15T10:30:00Z"
)
```

---

## Error Object Structure

```python
ValidationError(
    severity="error",              # "error" | "warning" | "info"
    validation_type="schematron",  # "xsd" | "schematron"
    message="Error description",
    line=42,                       # Line number
    column=15,                     # Column number (XSD only)
    xpath="//level-1[@id='...']",  # XPath location
    rule_id="BC-R0023",            # Schematron rule ID
    context="...",                 # Test context
)
```

---

## Fix Validation Errors

### 1. Fix XSD Errors First
```python
if not report.xsd_validation.valid:
    # Fix structural errors first
    for error in report.xsd_validation.errors:
        print(error.message)
```

### 2. Then Fix Schematron Errors
```python
if not report.schematron_validation.valid:
    for error in report.schematron_validation.errors:
        print(f"[{error.rule_id}] {error.message}")
```

---

## Batch Validation

```python
from pathlib import Path

validator = XMLValidator()
xml_files = Path("outputs").glob("*.xml")

for xml_file in xml_files:
    report = validator.validate_file(xml_file)
    status = "✅" if report.valid else "❌"
    print(f"{status} {xml_file.name} ({report.total_errors} errors)")
```

---

## Custom Schema Paths

```python
validator = XMLValidator(
    xsd_schema_path=Path("custom/icc-schema.xsd"),
    schematron_schema_path=Path("custom/bc-schematron.sch"),
)
```

---

## Troubleshooting

### Schema Not Found
```python
# Check schema directory (resolves relative to CWD = backend/)
from app.core.config import get_settings
settings = get_settings()
print(settings.schema_dir)        # → schemas  (relative, resolves to backend/schemas/)
print(settings.xsd_schema_path)   # → schemas/icc-schema.xsd
print(settings.xsd_schema_path.exists())  # → True (if run from backend/)
```
> Always run from the `backend/` directory — that is where `schemas/`, `outputs/`, `uploads/` and `logs/` all live.

### Validation Too Slow
- Run XSD only for intermediate validation
- Run Schematron only on final output
- Use async validation for large batches

### Memory Issues
- Validate in batches
- Clear validator cache periodically
- Use streaming for very large files

---

## Best Practices

✅ **DO**:
- Validate after each transformation stage
- Fix XSD errors before Schematron errors
- Log all validation errors
- Cache validator instances
- Handle missing schemas gracefully

❌ **DON'T**:
- Skip validation during development
- Ignore warnings (they may become errors)
- Modify schema files
- Run Schematron before XSD passes
- Hard-code schema paths

---

## Example: Complete Validation

```python
from backend.app.pipeline.validator import XMLValidator
from pathlib import Path

# Initialize validator
validator = XMLValidator()

# Validate file
xml_path = Path("outputs/converted.xml")
report = validator.validate_file(xml_path)

# Check results
print(f"Valid: {report.valid}")
print(f"XSD: {'PASS' if report.xsd_validation.valid else 'FAIL'}")
print(f"Schematron: {'PASS' if report.schematron_validation.valid else 'FAIL'}")

# Show errors
if not report.valid:
    print(f"\nErrors ({report.total_errors}):")
    for error in report.get_all_errors():
        print(f"  {error}")

# Get statistics
stats = validator.get_statistics()
print(f"\nStatistics:")
print(f"  Validations: {stats['validations_performed']}")
print(f"  Valid: {stats['valid_documents']}")
print(f"  Invalid: {stats['invalid_documents']}")
```

---

## Required Files

```
backend/schemas/
├── icc-schema.xsd          # XSD schema v1.29.04   ✅ created
└── bc-schematron.sch       # Schematron BC01.00.07 ✅ created
```

---

## Schema Versions

- **XSD**: v1.29.04 (ICC XML Schema)
- **Schematron**: BC01.00.07 (268+ rules)

---

## Resources

- Full Guide: [XSD_SCHEMATRON_VALIDATION_GUIDE.md](XSD_SCHEMATRON_VALIDATION_GUIDE.md)
- Examples: [examples/validation_example.py](../examples/validation_example.py)
- Implementation: [backend/app/pipeline/validator.py](../backend/app/pipeline/validator.py)
- Models: [backend/app/models/validation.py](../backend/app/models/validation.py)

---

**Last Updated:** 15 May 2026
