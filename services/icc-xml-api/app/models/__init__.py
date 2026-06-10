"""
Models Package

Exports all Pydantic models for easy importing.
"""

# Core configuration
from .ci_node import (
    CINode,
    ClassificationRequest,
    ClassificationResponse,
    ListType,
    NodeClassification,
    NodeType,
    TableRole,
    TitleInfo,
)

# Conversion job models
from .conversion import (
    ConversionJob,
    ConversionMetrics,
    ConversionStatus,
    PipelineStage,
    StageResult,
)

# API schemas
from .schemas import (
    ConvertRequest,
    ConvertResponse,
    ErrorDetail,
    ErrorResponse,
    FileUploadResponse,
    HealthResponse,
    InfoResponse,
    JobListResponse,
    JobStatusResponse,
    StatisticsResponse,
    ValidateRequest,
    ValidateResponse,
)

# Validation models
from .validation import (
    SchematronValidationResult,
    ValidationError,
    ValidationReport,
    ValidationSeverity,
    ValidationType,
    XSDValidationResult,
)

__all__ = [
    # CI Node models
    "CINode",
    "TitleInfo",
    "NodeType",
    "ListType",
    "TableRole",
    "ClassificationRequest",
    "ClassificationResponse",
    "NodeClassification",
    # Conversion models
    "ConversionJob",
    "ConversionStatus",
    "PipelineStage",
    "StageResult",
    "ConversionMetrics",
    # Validation models
    "ValidationReport",
    "XSDValidationResult",
    "SchematronValidationResult",
    "ValidationError",
    "ValidationSeverity",
    "ValidationType",
    # API schemas
    "ConvertRequest",
    "ConvertResponse",
    "JobStatusResponse",
    "JobListResponse",
    "ValidateRequest",
    "ValidateResponse",
    "HealthResponse",
    "InfoResponse",
    "ErrorResponse",
    "ErrorDetail",
    "FileUploadResponse",
    "StatisticsResponse",
]
