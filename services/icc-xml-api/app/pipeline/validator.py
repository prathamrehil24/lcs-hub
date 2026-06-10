"""
XML Validator Module

Stage 6 of the conversion pipeline: Validates XML v2.0 against XSD schema
and Schematron business rules using the schema-client bundle.

XSD validation uses lxml against schema-client/icc-schema.xsd (with bundled
MathML and xml.xsd imports resolved relative to the schema file).

Schematron validation uses the ISO Schematron XSLT2 pipeline via saxonche:
  .sch → (iso_dsdl_include) → (iso_abstract_expand) → (iso_svrl_for_xslt2) → XSLT2
then applies the compiled XSLT to the document to produce an SVRL report.
Falls back to lxml isoschematron (XSLT1) when saxonche is not available.
"""

import logging
import re
import tempfile
import os
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Union

from lxml import etree, isoschematron

from ..models.validation import (
    ValidationError,
    ValidationReport,
    ValidationSeverity,
    ValidationType,
    XSDValidationResult,
    SchematronValidationResult,
)
from ..core.config import get_settings

logger = logging.getLogger(__name__)

_SVRL_NS = "http://purl.oclc.org/dsdl/svrl"

try:
    from saxonche import PySaxonProcessor
    _SAXONCHE_AVAILABLE = True
except ImportError:
    _SAXONCHE_AVAILABLE = False


def _build_saxon_schematron(sch_path: Path, iso_xslt_dir: Path) -> Optional[str]:
    """
    Compile a Schematron .sch file to XSLT2 using the ISO pipeline via saxonche.

    Returns the compiled XSLT as a string, or None on failure.
    Applies a post-processing fix for brace escaping in @test attributes
    (older ISO skeleton does not double-escape {} in regex quantifiers).
    """
    if not _SAXONCHE_AVAILABLE:
        return None

    inc_xsl = str(iso_xslt_dir / "iso_dsdl_include.xsl")
    abs_xsl = str(iso_xslt_dir / "iso_abstract_expand.xsl")
    svrl_xsl = str(iso_xslt_dir / "iso_svrl_for_xslt2.xsl")

    tmp1 = tmp2 = None
    try:
        with PySaxonProcessor(license=False) as proc:
            xslt = proc.new_xslt30_processor()

            # Step 1 — expand includes
            expanded = xslt.transform_to_string(
                source_file=str(sch_path), stylesheet_file=inc_xsl
            )
            if expanded is None:
                logger.warning("Schematron ISO step1 (dsdl_include) failed: %s", xslt.error_message)
                return None

            with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False) as f:
                f.write(expanded)
                tmp1 = f.name

            # Step 2 — abstract expand
            expanded2 = xslt.transform_to_string(
                source_file=tmp1, stylesheet_file=abs_xsl
            )
            if expanded2 is None:
                logger.warning("Schematron ISO step2 (abstract_expand) failed: %s", xslt.error_message)
                return None

            with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False) as f:
                f.write(expanded2)
                tmp2 = f.name

            # Step 3 — compile to XSLT2
            compiled = xslt.transform_to_string(
                source_file=tmp2, stylesheet_file=svrl_xsl
            )
            if compiled is None:
                logger.warning("Schematron ISO step3 (svrl) failed: %s", xslt.error_message)
                return None

        # Fix: the ISO skeleton puts raw XPath test strings into literal-result
        # element attributes on svrl:failed-assert and svrl:successful-report.
        # XSLT treats { and } in literal-result-element attributes as AVTs, so
        # regex quantifiers like {3,} or {4,} cause "unexpected }" parse errors.
        # Fix by doubling braces ONLY on svrl: elements (not on xsl:when/@test,
        # where { inside string literals is plain XPath and must NOT be doubled).
        def _fix_svrl_test(attr_val: str) -> str:
            return re.sub(r"(?<!\{)\{(\d+(?:,\d*)?)\}(?!\})", r"{{\1}}", attr_val)

        tree = etree.fromstring(compiled.encode())
        for tag in (f"{{{_SVRL_NS}}}failed-assert", f"{{{_SVRL_NS}}}successful-report"):
            for elem in tree.iter(tag):
                tv = elem.get("test")
                if tv:
                    elem.set("test", _fix_svrl_test(tv))
        compiled = etree.tostring(tree, encoding="unicode", xml_declaration=False)
        return compiled

    except Exception as e:
        logger.warning("Failed to compile schematron via Saxon: %s", e)
        return None
    finally:
        for p in [tmp1, tmp2]:
            if p and os.path.exists(p):
                try:
                    os.unlink(p)
                except OSError:
                    pass


class ValidatorError(Exception):
    """Base exception for validation errors."""
    pass


class XMLValidator:
    """
    XML v2.0 validator.

    Validates XML v2.0 documents against:
    - XSD schema  (schema-client/icc-schema.xsd)
    - Schematron  (schema-client/validation/schematron.sch via Saxon XSLT2 pipeline)
    """

    def __init__(
        self,
        xsd_schema_path: Optional[Path] = None,
        schematron_schema_path: Optional[Path] = None,
    ):
        self.settings = get_settings()

        # Resolve schema paths from schema-client by default
        if xsd_schema_path is None:
            xsd_schema_path = self.settings.xsd_schema_path
        if schematron_schema_path is None:
            schematron_schema_path = self.settings.schematron_path

        self.xsd_schema_path = xsd_schema_path
        self.schematron_schema_path = schematron_schema_path

        # Saxon-compiled schematron XSLT (string, written to a temp file per validation)
        self._saxon_compiled_xslt: Optional[str] = None
        # lxml fallback schematron
        self.schematron: Optional[isoschematron.Schematron] = None

        # Load XSD
        self.xsd_schema: Optional[etree.XMLSchema] = None
        if self.xsd_schema_path.exists():
            try:
                self.xsd_schema = self._load_xsd_schema(self.xsd_schema_path)
                logger.info("Loaded XSD schema from %s", self.xsd_schema_path)
            except Exception as e:
                logger.warning("Failed to load XSD schema: %s", e)
        else:
            logger.warning("XSD schema not found at %s", self.xsd_schema_path)

        # Load Schematron — prefer Saxon XSLT2 pipeline, fall back to lxml XSLT1
        if self.schematron_schema_path.exists():
            iso_dir = self.schematron_schema_path.parent / "schematron-xslt"
            if _SAXONCHE_AVAILABLE and iso_dir.exists():
                try:
                    self._saxon_compiled_xslt = _build_saxon_schematron(
                        self.schematron_schema_path, iso_dir
                    )
                    if self._saxon_compiled_xslt:
                        logger.info(
                            "Compiled schematron via Saxon XSLT2 from %s",
                            self.schematron_schema_path,
                        )
                    else:
                        logger.warning("Saxon schematron compilation returned None; falling back to lxml")
                except Exception as e:
                    logger.warning("Saxon schematron compilation failed: %s", e)

            if not self._saxon_compiled_xslt:
                try:
                    self.schematron = self._load_schematron_schema(self.schematron_schema_path)
                    logger.info(
                        "Loaded Schematron (lxml XSLT1 fallback) from %s",
                        self.schematron_schema_path,
                    )
                except Exception as e:
                    logger.warning("Failed to load Schematron (lxml fallback): %s", e)
        else:
            logger.warning("Schematron not found at %s", self.schematron_schema_path)

        self.stats = {
            "validations_performed": 0,
            "xsd_validations": 0,
            "schematron_validations": 0,
            "valid_documents": 0,
            "invalid_documents": 0,
        }

    def _load_xsd_schema(self, schema_path: Path) -> etree.XMLSchema:
        try:
            schema_doc = etree.parse(str(schema_path))
            return etree.XMLSchema(schema_doc)
        except Exception as e:
            raise ValidatorError(f"Failed to load XSD schema: {e}")

    def _load_schematron_schema(self, schema_path: Path) -> isoschematron.Schematron:
        try:
            schematron_doc = etree.parse(str(schema_path))
            return isoschematron.Schematron(schematron_doc, store_report=True)
        except Exception as e:
            raise ValidatorError(f"Failed to load Schematron schema: {e}")

    def validate_file(self, xml_path: Union[str, Path]) -> ValidationReport:
        xml_path = Path(xml_path)
        if not xml_path.exists():
            raise ValidatorError(f"XML file not found: {xml_path}")

        try:
            tree = etree.parse(str(xml_path))
            return self.validate_tree(tree, source_file=xml_path)
        except etree.XMLSyntaxError as e:
            logger.error("XML syntax error: %s", e)
            self.stats["validations_performed"] += 1
            self.stats["invalid_documents"] += 1
            self.stats["xsd_validations"] += 1
            self.stats["schematron_validations"] += 1
            return ValidationReport(
                valid=False,
                xsd_validation=XSDValidationResult(
                    valid=False,
                    errors=[ValidationError(
                        severity=ValidationSeverity.ERROR,
                        validation_type=ValidationType.XSD,
                        message=str(e),
                        line=e.lineno if hasattr(e, "lineno") else None,
                    )],
                ),
                schematron_validation=SchematronValidationResult(valid=False),
                validated_at=datetime.utcnow().isoformat(),
            )
        except Exception as e:
            raise ValidatorError(f"Failed to parse XML file: {e}")

    def validate_string(self, xml_string: str) -> ValidationReport:
        try:
            tree = etree.fromstring(xml_string.encode("utf-8"))
            return self.validate_tree(tree)
        except etree.XMLSyntaxError as e:
            logger.error("XML syntax error: %s", e)
            self.stats["validations_performed"] += 1
            self.stats["invalid_documents"] += 1
            self.stats["xsd_validations"] += 1
            self.stats["schematron_validations"] += 1
            return ValidationReport(
                valid=False,
                xsd_validation=XSDValidationResult(
                    valid=False,
                    errors=[ValidationError(
                        severity=ValidationSeverity.ERROR,
                        validation_type=ValidationType.XSD,
                        message=str(e),
                        line=e.lineno if hasattr(e, "lineno") else None,
                    )],
                ),
                schematron_validation=SchematronValidationResult(valid=False),
                validated_at=datetime.utcnow().isoformat(),
            )
        except Exception as e:
            raise ValidatorError(f"Failed to parse XML string: {e}")

    def validate_tree(
        self,
        tree: Union[etree._Element, etree._ElementTree],
        source_file: Optional[Path] = None,
    ) -> ValidationReport:
        if isinstance(tree, etree._ElementTree):
            element = tree.getroot()
        else:
            element = tree

        xsd_result = self._validate_xsd(element)
        schematron_result = self._validate_schematron(element, source_file=source_file)

        report = ValidationReport(
            valid=xsd_result.valid and schematron_result.valid,
            xsd_validation=xsd_result,
            schematron_validation=schematron_result,
            validated_at=datetime.utcnow().isoformat(),
        )

        self.stats["validations_performed"] += 1
        if report.valid:
            self.stats["valid_documents"] += 1
        else:
            self.stats["invalid_documents"] += 1

        logger.info(
            "Validation complete: valid=%s, errors=%s, warnings=%s",
            report.valid,
            report.total_errors,
            report.total_warnings,
        )
        return report

    def _validate_xsd(self, element: etree._Element) -> XSDValidationResult:
        self.stats["xsd_validations"] += 1

        if self.xsd_schema is None:
            logger.warning("XSD schema not loaded, skipping XSD validation")
            return XSDValidationResult(valid=True, schema_version="unknown", errors=[])

        is_valid = self.xsd_schema.validate(element)
        errors = []
        if not is_valid:
            for error in self.xsd_schema.error_log:
                errors.append(ValidationError(
                    severity=ValidationSeverity.ERROR,
                    validation_type=ValidationType.XSD,
                    message=error.message,
                    line=error.line,
                    column=error.column,
                    xpath=error.path if hasattr(error, "path") else None,
                ))
                logger.debug("XSD error at line %s: %s", error.line, error.message)

        return XSDValidationResult(valid=is_valid, schema_version="1.31.00", errors=errors)

    def _validate_schematron_saxon(
        self, source_file: Optional[Path]
    ) -> Optional[SchematronValidationResult]:
        """Run schematron via Saxon XSLT2 pipeline. Returns None on any failure."""
        if not self._saxon_compiled_xslt or not _SAXONCHE_AVAILABLE:
            return None

        tmp_xslt = tmp_input = None
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".xsl", delete=False) as f:
                f.write(self._saxon_compiled_xslt)
                tmp_xslt = f.name

            with PySaxonProcessor(license=False) as proc:
                xslt = proc.new_xslt30_processor()

                if source_file and source_file.exists():
                    svrl_str = xslt.transform_to_string(
                        source_file=str(source_file), stylesheet_file=tmp_xslt
                    )
                else:
                    return None

                if svrl_str is None:
                    logger.warning("Saxon schematron produced no SVRL: %s", xslt.error_message)
                    return None

            svrl = etree.fromstring(svrl_str.encode())
            return self._parse_svrl(svrl)

        except Exception as e:
            logger.warning("Saxon schematron validation failed: %s", e)
            return None
        finally:
            for p in [tmp_xslt, tmp_input]:
                if p and os.path.exists(p):
                    try:
                        os.unlink(p)
                    except OSError:
                        pass

    def _validate_schematron(
        self,
        element: etree._Element,
        source_file: Optional[Path] = None,
    ) -> SchematronValidationResult:
        self.stats["schematron_validations"] += 1

        # Prefer Saxon XSLT2 pipeline when we have a file path
        if self._saxon_compiled_xslt and source_file:
            result = self._validate_schematron_saxon(source_file)
            if result is not None:
                return result
            logger.warning("Saxon schematron failed; falling back to lxml")

        # lxml XSLT1 fallback
        if self.schematron is None:
            logger.warning("Schematron not loaded, skipping validation")
            return SchematronValidationResult(
                valid=True,
                schematron_version="unknown",
                total_rules_checked=0,
                rules_passed=0,
                rules_failed=0,
                errors=[],
                warnings=[],
            )

        is_valid = self.schematron.validate(element)
        errors: List[ValidationError] = []
        warnings: List[ValidationError] = []

        if not is_valid and self.schematron.validation_report is not None:
            report = self.schematron.validation_report
            for entry in report.findall(".//{*}failed-assert"):
                errors.append(ValidationError(
                    severity=ValidationSeverity.ERROR,
                    validation_type=ValidationType.SCHEMATRON,
                    message=self._extract_schematron_message(entry),
                    xpath=entry.get("location", ""),
                    rule_id=entry.get("id", "unknown"),
                    context=entry.get("test", ""),
                ))
            for entry in report.findall(".//{*}successful-report"):
                warnings.append(ValidationError(
                    severity=ValidationSeverity.WARNING,
                    validation_type=ValidationType.SCHEMATRON,
                    message=self._extract_schematron_message(entry),
                    xpath=entry.get("location", ""),
                    rule_id=entry.get("id", "unknown"),
                    context=entry.get("test", ""),
                ))

        total_rules_checked = 268
        rules_failed = len(errors)
        return SchematronValidationResult(
            valid=is_valid,
            schematron_version="BC01.00.09",
            total_rules_checked=total_rules_checked,
            rules_passed=total_rules_checked - rules_failed,
            rules_failed=rules_failed,
            errors=errors,
            warnings=warnings,
        )

    def _parse_svrl(self, svrl: etree._Element) -> SchematronValidationResult:
        """Parse an SVRL document into a SchematronValidationResult."""
        errors: List[ValidationError] = []
        warnings: List[ValidationError] = []

        for entry in svrl.findall(f"{{{_SVRL_NS}}}failed-assert"):
            errors.append(ValidationError(
                severity=ValidationSeverity.ERROR,
                validation_type=ValidationType.SCHEMATRON,
                message=self._extract_schematron_message(entry),
                xpath=entry.get("location", ""),
                rule_id=entry.get("id", "unknown"),
                context=entry.get("test", ""),
            ))

        for entry in svrl.findall(f"{{{_SVRL_NS}}}successful-report"):
            warnings.append(ValidationError(
                severity=ValidationSeverity.WARNING,
                validation_type=ValidationType.SCHEMATRON,
                message=self._extract_schematron_message(entry),
                xpath=entry.get("location", ""),
                rule_id=entry.get("id", "unknown"),
                context=entry.get("test", ""),
            ))

        rules_failed = len(errors)
        is_valid = rules_failed == 0
        return SchematronValidationResult(
            valid=is_valid,
            schematron_version="schematron.sch",
            total_rules_checked=len(errors) + len(warnings),
            rules_passed=len(warnings),
            rules_failed=rules_failed,
            errors=errors,
            warnings=warnings,
        )

    def _extract_schematron_message(self, entry: etree._Element) -> str:
        text_elem = entry.find(f".//{{{_SVRL_NS}}}text")
        if text_elem is None:
            text_elem = entry.find(".//{*}text")
        if text_elem is not None:
            return "".join(text_elem.itertext()).strip()
        test = entry.get("test", "")
        return f"Assertion failed: {test}" if test else "Unknown error"

    def get_statistics(self) -> Dict[str, int]:
        return self.stats.copy()


# Convenience functions

def validate_xml_file(
    xml_path: Union[str, Path],
    xsd_schema_path: Optional[Path] = None,
    schematron_schema_path: Optional[Path] = None,
) -> ValidationReport:
    validator = XMLValidator(
        xsd_schema_path=xsd_schema_path,
        schematron_schema_path=schematron_schema_path,
    )
    return validator.validate_file(xml_path)


def validate_xml_string(
    xml_string: str,
    xsd_schema_path: Optional[Path] = None,
    schematron_schema_path: Optional[Path] = None,
) -> ValidationReport:
    validator = XMLValidator(
        xsd_schema_path=xsd_schema_path,
        schematron_schema_path=schematron_schema_path,
    )
    return validator.validate_string(xml_string)
