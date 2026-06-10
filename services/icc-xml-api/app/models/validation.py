"""
Validation Models

Models for XML schema validation results (XSD + Schematron).
"""

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class ValidationSeverity(str, Enum):
    """Severity level of validation issue."""
    
    ERROR = "error"  # Critical error (prevents schema compliance)
    WARNING = "warning"  # Warning (schema-compliant but potentially problematic)
    INFO = "info"  # Informational message


class ValidationType(str, Enum):
    """Type of validation performed."""
    
    XSD = "xsd"  # XML Schema Definition validation
    SCHEMATRON = "schematron"  # Schematron business rules validation


class ValidationError(BaseModel):
    """
    Single validation error or warning.
    
    Represents an issue found during XSD or Schematron validation.
    """
    
    severity: ValidationSeverity = Field(
        ...,
        description="Error severity level",
    )
    
    validation_type: ValidationType = Field(
        ...,
        description="Type of validation that found this issue",
    )
    
    message: str = Field(
        ...,
        description="Error message",
    )
    
    line: Optional[int] = Field(
        default=None,
        description="Line number in XML file",
    )
    
    column: Optional[int] = Field(
        default=None,
        description="Column number in XML file",
    )
    
    xpath: Optional[str] = Field(
        default=None,
        description="XPath location of error",
    )
    
    rule_id: Optional[str] = Field(
        default=None,
        description="Schematron rule ID (if applicable)",
    )
    
    element: Optional[str] = Field(
        default=None,
        description="Element name where error occurred",
    )
    
    context: Optional[str] = Field(
        default=None,
        description="Surrounding context (snippet of XML)",
    )
    
    suggestion: Optional[str] = Field(
        default=None,
        description="Suggested fix",
    )
    
    def __str__(self) -> str:
        """String representation of error."""
        location = ""
        if self.line:
            location = f" at line {self.line}"
            if self.column:
                location += f", column {self.column}"
        
        # Handle both enum and string values (Pydantic may convert to string)
        severity_str = self.severity if isinstance(self.severity, str) else self.severity.value
        return f"[{severity_str.upper()}] {self.message}{location}"
    
    class Config:
        """Pydantic configuration."""
        use_enum_values = True


class XSDValidationResult(BaseModel):
    """Result of XSD schema validation."""
    
    valid: bool = Field(
        ...,
        description="Whether XML is valid according to XSD",
    )
    
    schema_version: Optional[str] = Field(
        default=None,
        description="XSD schema version used",
    )
    
    errors: List[ValidationError] = Field(
        default_factory=list,
        description="XSD validation errors",
    )
    
    def has_errors(self) -> bool:
        """Check if there are any errors."""
        return len(self.errors) > 0


class SchematronValidationResult(BaseModel):
    """Result of Schematron validation."""
    
    valid: bool = Field(
        ...,
        description="Whether all Schematron rules passed",
    )
    
    schematron_version: Optional[str] = Field(
        default=None,
        description="Schematron ruleset version used",
    )
    
    total_rules_checked: int = Field(
        default=0,
        description="Total number of rules checked",
    )
    
    rules_passed: int = Field(
        default=0,
        description="Number of rules that passed",
    )
    
    rules_failed: int = Field(
        default=0,
        description="Number of rules that failed",
    )
    
    errors: List[ValidationError] = Field(
        default_factory=list,
        description="Schematron errors",
    )
    
    warnings: List[ValidationError] = Field(
        default_factory=list,
        description="Schematron warnings",
    )
    
    def has_errors(self) -> bool:
        """Check if there are any errors."""
        return len(self.errors) > 0
    
    def has_warnings(self) -> bool:
        """Check if there are any warnings."""
        return len(self.warnings) > 0
    
    @property
    def pass_rate(self) -> float:
        """Calculate pass rate percentage."""
        if self.total_rules_checked == 0:
            return 0.0
        return (self.rules_passed / self.total_rules_checked) * 100


class ValidationReport(BaseModel):
    """
    Complete validation report.
    
    Combines XSD and Schematron validation results.
    """
    
    valid: bool = Field(
        ...,
        description="Overall validation status",
    )
    
    xsd_validation: XSDValidationResult = Field(
        ...,
        description="XSD validation results",
    )
    
    schematron_validation: SchematronValidationResult = Field(
        ...,
        description="Schematron validation results",
    )
    
    total_errors: int = Field(
        default=0,
        description="Total number of errors (XSD + Schematron)",
    )
    
    total_warnings: int = Field(
        default=0,
        description="Total number of warnings",
    )
    
    validated_at: Optional[str] = Field(
        default=None,
        description="Timestamp of validation",
    )
    
    def __init__(self, **data):
        """Initialize and calculate totals."""
        super().__init__(**data)
        self.calculate_totals()
    
    def calculate_totals(self) -> None:
        """Calculate total errors and warnings."""
        # Count XSD errors
        xsd_errors = len([
            e for e in self.xsd_validation.errors
            if e.severity == ValidationSeverity.ERROR
        ])
        
        # Count Schematron errors and warnings
        schematron_errors = len([
            e for e in self.schematron_validation.errors
            if e.severity == ValidationSeverity.ERROR
        ])
        
        schematron_warnings = len([
            w for w in self.schematron_validation.warnings
            if w.severity == ValidationSeverity.WARNING
        ])
        
        self.total_errors = xsd_errors + schematron_errors
        self.total_warnings = schematron_warnings
        
        # Update overall validity
        self.valid = (
            self.xsd_validation.valid and
            self.schematron_validation.valid and
            self.total_errors == 0
        )
    
    def get_all_errors(self) -> List[ValidationError]:
        """Get all errors (XSD + Schematron)."""
        return (
            self.xsd_validation.errors +
            self.schematron_validation.errors
        )
    
    def get_all_warnings(self) -> List[ValidationError]:
        """Get all warnings."""
        return self.schematron_validation.warnings
    
    def get_errors_by_severity(
        self,
        severity: ValidationSeverity,
    ) -> List[ValidationError]:
        """Get errors filtered by severity."""
        all_issues = (
            self.xsd_validation.errors +
            self.schematron_validation.errors +
            self.schematron_validation.warnings
        )
        return [e for e in all_issues if e.severity == severity]
    
    def to_summary(self) -> dict:
        """Get summary for API response."""
        return {
            "valid": self.valid,
            "total_errors": self.total_errors,
            "total_warnings": self.total_warnings,
            "xsd": {
                "valid": self.xsd_validation.valid,
                "errors": len(self.xsd_validation.errors),
            },
            "schematron": {
                "valid": self.schematron_validation.valid,
                "errors": len(self.schematron_validation.errors),
                "warnings": len(self.schematron_validation.warnings),
                "pass_rate": self.schematron_validation.pass_rate,
            },
        }
    
    class Config:
        """Pydantic configuration."""
        use_enum_values = True
