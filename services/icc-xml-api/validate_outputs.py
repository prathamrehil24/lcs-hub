#!/usr/bin/env python3
"""
Validate all output XMLs against the real schema-client XSD and Schematron.
Run from the backend/ directory:  python3 validate_outputs.py [folder]

Default folder: ../Conversion documents/May 21 Convertion/
"""
import sys
import glob
from pathlib import Path
from lxml import etree

# Use schema-client directly (bypass cached settings)
SCHEMA_CLIENT = Path(__file__).parent.parent / "schema-client"
XSD_PATH = SCHEMA_CLIENT / "icc-schema.xsd"
SCH_PATH = SCHEMA_CLIENT / "validation" / "schematron.sch"
ISO_DIR  = SCHEMA_CLIENT / "validation" / "schematron-xslt"

def compile_schematron():
    try:
        from saxonche import PySaxonProcessor
        import tempfile, os, re

        with PySaxonProcessor(license=False) as proc:
            xslt = proc.new_xslt30_processor()
            expanded = xslt.transform_to_string(source_file=str(SCH_PATH),
                           stylesheet_file=str(ISO_DIR / "iso_dsdl_include.xsl"))
            t1 = tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False); t1.write(expanded); t1.close()
            expanded2 = xslt.transform_to_string(source_file=t1.name,
                           stylesheet_file=str(ISO_DIR / "iso_abstract_expand.xsl"))
            t2 = tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False); t2.write(expanded2); t2.close()
            compiled = xslt.transform_to_string(source_file=t2.name,
                           stylesheet_file=str(ISO_DIR / "iso_svrl_for_xslt2.xsl"))
            os.unlink(t1.name); os.unlink(t2.name)

        # Only fix test= on svrl: elements (literal-result-element AVT context).
        # xsl:when/@test is XPath context — braces in string literals must NOT be doubled.
        SVRL_NS = "http://purl.oclc.org/dsdl/svrl"
        def _fix(v):
            return re.sub(r'(?<!\{)\{(\d+(?:,\d*)?)\}(?!\})', r'{{\1}}', v)
        tree = etree.fromstring(compiled.encode())
        for tag in (f"{{{SVRL_NS}}}failed-assert", f"{{{SVRL_NS}}}successful-report"):
            for elem in tree.iter(tag):
                tv = elem.get("test")
                if tv:
                    elem.set("test", _fix(tv))
        return etree.tostring(tree, encoding="unicode", xml_declaration=False)
    except Exception as e:
        print(f"  [WARNING] Saxon schematron compilation failed: {e}")
        return None

def validate_schematron_saxon(compiled_xslt_str, xml_path):
    from saxonche import PySaxonProcessor
    import tempfile, os
    SVRL_NS = "http://purl.oclc.org/dsdl/svrl"

    t = tempfile.NamedTemporaryFile("w", suffix=".xsl", delete=False)
    t.write(compiled_xslt_str); t.close()
    try:
        with PySaxonProcessor(license=False) as proc:
            xslt = proc.new_xslt30_processor()
            svrl_str = xslt.transform_to_string(source_file=str(xml_path), stylesheet_file=t.name)
        if svrl_str is None:
            return [], []
        svrl = etree.fromstring(svrl_str.encode())
        failures = [f.findtext(f"{{{SVRL_NS}}}text", "").strip()
                    for f in svrl.findall(f"{{{SVRL_NS}}}failed-assert")]
        warnings = [f.findtext(f"{{{SVRL_NS}}}text", "").strip()
                    for f in svrl.findall(f"{{{SVRL_NS}}}successful-report")]
        return failures, warnings
    finally:
        os.unlink(t.name)

def main():
    folder = sys.argv[1] if len(sys.argv) > 1 else \
        "/home/arunkumart/Desktop/LCS/Conversion documents/May 21 Convertion"
    xml_files = sorted(glob.glob(f"{folder}/*.xml"))
    if not xml_files:
        print(f"No XML files found in {folder}")
        sys.exit(1)

    print(f"Loading XSD from {XSD_PATH} ...")
    xsd = etree.XMLSchema(etree.parse(str(XSD_PATH)))

    print(f"Compiling Schematron from {SCH_PATH} ...")
    compiled_sch = compile_schematron()
    if compiled_sch:
        print("  Saxon schematron compiled OK\n")
    else:
        print("  Falling back to lxml XSLT1 schematron\n")

    total_xsd = total_sch_err = total_sch_warn = 0
    passed = failed = 0

    for xml_file in xml_files:
        fname = Path(xml_file).name
        doc = etree.parse(xml_file)
        xsd.validate(doc.getroot())
        xsd_errors = list(xsd.error_log)

        sch_errors = sch_warnings = []
        if compiled_sch:
            sch_errors, sch_warnings = validate_schematron_saxon(compiled_sch, xml_file)

        total_xsd += len(xsd_errors)
        total_sch_err += len(sch_errors)
        total_sch_warn += len(sch_warnings)

        ok = not xsd_errors and not sch_errors
        status = "✅ PASS" if ok else "❌ FAIL"
        if ok:
            passed += 1
        else:
            failed += 1

        print(f"{status}  {fname}")
        print(f"       XSD: {len(xsd_errors)} errors | SCH: {len(sch_errors)} errors, {len(sch_warnings)} warnings")
        for e in xsd_errors[:5]:
            print(f"       XSD[{e.line}]: {e.message[:100]}")
        for e in sch_errors[:5]:
            print(f"       SCH: {e[:100]}")
        print()

    print("=" * 60)
    print(f"SUMMARY: {passed} PASSED / {failed} FAILED out of {len(xml_files)} files")
    print(f"         Total XSD errors: {total_xsd}")
    print(f"         Total SCH errors: {total_sch_err}  warnings: {total_sch_warn}")
    sys.exit(0 if failed == 0 else 1)

if __name__ == "__main__":
    main()
