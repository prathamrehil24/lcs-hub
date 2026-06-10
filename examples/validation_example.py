"""
Validation Examples

Practical examples of using XSD and Schematron validation
in the ICC XML v2.0 conversion system.

Run this script to test validation:
    python examples/validation_example.py
"""

import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

from app.pipeline.validator import XMLValidator, validate_xml_file
from lxml import etree


def example_1_basic_validation():
    """Example 1: Basic file validation"""
    print("\n" + "="*80)
    print("EXAMPLE 1: Basic File Validation")
    print("="*80)
    
    # Initialize validator
    validator = XMLValidator()
    
    # Validate a file
    xml_path = Path("outputs/sample_converted.xml")
    
    if xml_path.exists():
        report = validator.validate_file(xml_path)
        
        print(f"\n📄 File: {xml_path.name}")
        print(f"✅ Valid: {report.valid}")
        print(f"📊 XSD: {'PASS' if report.xsd_validation.valid else 'FAIL'}")
        print(f"📊 Schematron: {'PASS' if report.schematron_validation.valid else 'FAIL'}")
        print(f"❌ Errors: {report.total_errors}")
        print(f"⚠️  Warnings: {report.total_warnings}")
        
        if not report.valid:
            print("\n🔍 Error Details:")
            for error in report.get_all_errors()[:5]:  # Show first 5
                print(f"  • {error}")
    else:
        print(f"❌ File not found: {xml_path}")


def example_2_validate_string():
    """Example 2: Validate XML string"""
    print("\n" + "="*80)
    print("EXAMPLE 2: Validate XML String")
    print("="*80)
    
    # Sample XML v2.0 content
    xml_content = """<?xml version="1.0" encoding="UTF-8"?>
<publication xmlns="https://schema.iccsafe.org/book/schema/1.0"
             xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
             schema-version="1.29.04"
             schematron-version="BC01.00.07">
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
          <p>This chapter applies to interior finishes.</p>
        </body>
      </level-1>
    </body>
  </volume>
</publication>
"""
    
    validator = XMLValidator()
    report = validator.validate_string(xml_content)
    
    print(f"\n✅ Valid: {report.valid}")
    print(f"📊 XSD: {'PASS' if report.xsd_validation.valid else 'FAIL'}")
    print(f"📊 Schematron: {'PASS' if report.schematron_validation.valid else 'FAIL'}")
    
    if not report.valid:
        for error in report.get_all_errors():
            print(f"  ❌ {error}")


def example_3_xsd_vs_schematron():
    """Example 3: Show difference between XSD and Schematron errors"""
    print("\n" + "="*80)
    print("EXAMPLE 3: XSD vs Schematron Errors")
    print("="*80)
    
    # Invalid XML (missing namespace - XSD error)
    invalid_xsd = """<?xml version="1.0" encoding="UTF-8"?>
<publication>
  <level-1>
    <titlegroup>
      <number>8</number>
      <title>Test</title>
    </titlegroup>
  </level-1>
</publication>
"""
    
    # Valid XSD but invalid Schematron (missing body - Schematron error)
    invalid_schematron = """<?xml version="1.0" encoding="UTF-8"?>
<publication xmlns="https://schema.iccsafe.org/book/schema/1.0"
             schema-version="1.29.04">
  <volume id="IBC2024V1.0_Vo1">
    <volume-titlegroup>
      <title>Test</title>
    </volume-titlegroup>
    <body>
      <level-1 id="IBC2024V1.0_Vo1_Ch08" role="chapter">
        <titlegroup>
          <label>CHAPTER</label>
          <number>8</number>
          <title>Test Chapter</title>
        </titlegroup>
        <!-- Missing <body> element - Schematron will catch this -->
        <p>Content directly in level-1</p>
      </level-1>
    </body>
  </volume>
</publication>
"""
    
    validator = XMLValidator()
    
    # Test XSD error
    print("\n🔴 XSD Error Example:")
    print("  (Missing namespace)")
    try:
        report = validator.validate_string(invalid_xsd)
        if not report.xsd_validation.valid:
            print(f"  ❌ XSD validation failed:")
            for error in report.xsd_validation.errors[:2]:
                print(f"     {error.message}")
    except Exception as e:
        print(f"  ❌ Error: {e}")
    
    # Test Schematron error
    print("\n🔴 Schematron Error Example:")
    print("  (Missing <body> in level-1)")
    try:
        report = validator.validate_string(invalid_schematron)
        print(f"  XSD: {'PASS' if report.xsd_validation.valid else 'FAIL'}")
        print(f"  Schematron: {'PASS' if report.schematron_validation.valid else 'FAIL'}")
        
        if not report.schematron_validation.valid:
            print(f"  ❌ Schematron errors:")
            for error in report.schematron_validation.errors[:2]:
                print(f"     [{error.rule_id}] {error.message}")
    except Exception as e:
        print(f"  ❌ Error: {e}")


def example_4_batch_validation():
    """Example 4: Validate multiple files"""
    print("\n" + "="*80)
    print("EXAMPLE 4: Batch Validation")
    print("="*80)
    
    # Find all XML files in outputs directory
    outputs_dir = Path("outputs")
    
    if not outputs_dir.exists():
        print(f"❌ Directory not found: {outputs_dir}")
        return
    
    xml_files = list(outputs_dir.glob("*.xml"))
    
    if not xml_files:
        print(f"❌ No XML files found in {outputs_dir}")
        return
    
    validator = XMLValidator()
    results = []
    
    print(f"\n📂 Validating {len(xml_files)} files...")
    
    for xml_file in xml_files:
        try:
            report = validator.validate_file(xml_file)
            results.append({
                "file": xml_file.name,
                "valid": report.valid,
                "errors": report.total_errors,
                "warnings": report.total_warnings,
            })
            
            status = "✅ PASS" if report.valid else "❌ FAIL"
            print(f"  {status} {xml_file.name} ({report.total_errors} errors)")
            
        except Exception as e:
            print(f"  ❌ ERROR {xml_file.name}: {e}")
            results.append({
                "file": xml_file.name,
                "valid": False,
                "errors": 1,
                "warnings": 0,
            })
    
    # Summary
    print(f"\n📊 Summary:")
    total = len(results)
    passed = sum(1 for r in results if r["valid"])
    failed = total - passed
    
    print(f"  Total files: {total}")
    print(f"  ✅ Passed: {passed}")
    print(f"  ❌ Failed: {failed}")
    
    # Show validator statistics
    stats = validator.get_statistics()
    print(f"\n📈 Validator Statistics:")
    print(f"  Validations performed: {stats['validations_performed']}")
    print(f"  Valid documents: {stats['valid_documents']}")
    print(f"  Invalid documents: {stats['invalid_documents']}")


def example_5_custom_schemas():
    """Example 5: Use custom schema paths"""
    print("\n" + "="*80)
    print("EXAMPLE 5: Custom Schema Paths")
    print("="*80)
    
    # Custom schema paths
    custom_xsd = Path("schemas/icc-schema.xsd")
    custom_sch = Path("schemas/bc-schematron.sch")
    
    print(f"\n📂 Schema paths:")
    print(f"  XSD: {custom_xsd} {'✅' if custom_xsd.exists() else '❌ NOT FOUND'}")
    print(f"  Schematron: {custom_sch} {'✅' if custom_sch.exists() else '❌ NOT FOUND'}")
    
    if custom_xsd.exists() and custom_sch.exists():
        validator = XMLValidator(
            xsd_schema_path=custom_xsd,
            schematron_schema_path=custom_sch,
        )
        
        print(f"\n✅ Validator initialized with custom schemas")
    else:
        print(f"\n⚠️  Custom schemas not found, using defaults")
        validator = XMLValidator()


def example_6_error_details():
    """Example 6: Detailed error information"""
    print("\n" + "="*80)
    print("EXAMPLE 6: Detailed Error Information")
    print("="*80)
    
    # XML with multiple errors
    invalid_xml = """<?xml version="1.0" encoding="UTF-8"?>
<publication xmlns="https://schema.iccsafe.org/book/schema/1.0">
  <volume id="IBC2024V1.0_Vo1">
    <volume-titlegroup>
      <title>Test</title>
    </volume-titlegroup>
    <body>
      <level-1 id="IBC2024V1.0_Vo1_Ch08" role="chapter">
        <titlegroup>
          <!-- Wrong order: title before number -->
          <title>Test Chapter</title>
          <number>8</number>
        </titlegroup>
        <body>
          <!-- Invalid list type -->
          <list type="invalid-type">
            <list-item>
              <para>Item 1</para>
            </list-item>
          </list>
        </body>
      </level-1>
    </body>
  </volume>
</publication>
"""
    
    validator = XMLValidator()
    
    try:
        report = validator.validate_string(invalid_xml)
        
        print(f"\n📋 Validation Report:")
        print(f"  Overall: {'✅ VALID' if report.valid else '❌ INVALID'}")
        print(f"  Timestamp: {report.validated_at}")
        
        # XSD errors
        if report.xsd_validation.errors:
            print(f"\n🔴 XSD Errors ({len(report.xsd_validation.errors)}):")
            for i, error in enumerate(report.xsd_validation.errors, 1):
                print(f"\n  Error {i}:")
                print(f"    Severity: {error.severity}")
                print(f"    Message: {error.message}")
                if error.line:
                    print(f"    Line: {error.line}")
                if error.column:
                    print(f"    Column: {error.column}")
                if error.xpath:
                    print(f"    Location: {error.xpath}")
        
        # Schematron errors
        if report.schematron_validation.errors:
            print(f"\n🔴 Schematron Errors ({len(report.schematron_validation.errors)}):")
            for i, error in enumerate(report.schematron_validation.errors, 1):
                print(f"\n  Error {i}:")
                print(f"    Rule ID: {error.rule_id}")
                print(f"    Message: {error.message}")
                print(f"    Location: {error.xpath}")
                if error.context:
                    print(f"    Context: {error.context}")
        
        # Schematron warnings
        if report.schematron_validation.warnings:
            print(f"\n⚠️  Schematron Warnings ({len(report.schematron_validation.warnings)}):")
            for i, warning in enumerate(report.schematron_validation.warnings, 1):
                print(f"\n  Warning {i}:")
                print(f"    Rule ID: {warning.rule_id}")
                print(f"    Message: {warning.message}")
    
    except Exception as e:
        print(f"❌ Error: {e}")


def example_7_convenience_functions():
    """Example 7: Use convenience functions"""
    print("\n" + "="*80)
    print("EXAMPLE 7: Convenience Functions")
    print("="*80)
    
    # Use convenience function (one-liner validation)
    xml_path = Path("outputs/sample_converted.xml")
    
    if xml_path.exists():
        print(f"\n📄 Validating {xml_path.name}...")
        
        # One-line validation
        report = validate_xml_file(xml_path)
        
        print(f"  Result: {'✅ PASS' if report.valid else '❌ FAIL'}")
        print(f"  Errors: {report.total_errors}")
        print(f"  Warnings: {report.total_warnings}")
    else:
        print(f"\n⚠️  File not found: {xml_path}")
        print(f"  Demonstrating with sample XML string...")
        
        from app.pipeline.validator import validate_xml_string
        
        sample_xml = """<?xml version="1.0" encoding="UTF-8"?>
<publication xmlns="https://schema.iccsafe.org/book/schema/1.0">
  <volume id="IBC2024V1.0_Vo1">
    <volume-titlegroup>
      <title>Test</title>
    </volume-titlegroup>
    <body>
      <p>Test content</p>
    </body>
  </volume>
</publication>
"""
        
        report = validate_xml_string(sample_xml)
        print(f"  Result: {'✅ PASS' if report.valid else '❌ FAIL'}")


def main():
    """Run all examples"""
    print("\n")
    print("="*80)
    print(" ICC XML V2.0 VALIDATION EXAMPLES")
    print("="*80)
    
    examples = [
        example_1_basic_validation,
        example_2_validate_string,
        example_3_xsd_vs_schematron,
        example_4_batch_validation,
        example_5_custom_schemas,
        example_6_error_details,
        example_7_convenience_functions,
    ]
    
    for example_func in examples:
        try:
            example_func()
        except Exception as e:
            print(f"\n❌ Example failed: {e}")
            import traceback
            traceback.print_exc()
    
    print("\n" + "="*80)
    print(" Examples complete!")
    print("="*80 + "\n")


if __name__ == "__main__":
    main()
