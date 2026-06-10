"""
API Request/Response Schemas

Pydantic models for FastAPI endpoint request and response bodies.
"""

from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from .conversion import ConversionStatus, PipelineStage
from .validation import ValidationReport


# ==============================================================================
# Conversion Endpoints
# ==============================================================================


class ConvertRequest(BaseModel):
    """Request body for conversion endpoint (if using JSON instead of file upload)."""
    
    xml_content: str = Field(
        ...,
        description="XML v1.0 content as string",
    )
    
    filename: str = Field(
        default="upload.xml",
        description="Filename for the uploaded content",
    )
    
    options: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Conversion options",
    )


class ConvertResponse(BaseModel):
    """Response from conversion initiation."""
    
    job_id: UUID = Field(
        ...,
        description="Unique job identifier for tracking",
    )
    
    status: ConversionStatus = Field(
        ...,
        description="Initial job status",
    )
    
    message: str = Field(
        default="Conversion job created successfully",
        description="Status message",
    )
    
    class Config:
        """Pydantic configuration."""
        use_enum_values = True
        json_encoders = {UUID: str}


class JobStatusResponse(BaseModel):
    """Response for job status check."""
    
    job_id: UUID = Field(
        ...,
        description="Job identifier",
    )
    
    status: ConversionStatus = Field(
        ...,
        description="Current job status",
    )
    
    current_stage: Optional[PipelineStage] = Field(
        default=None,
        description="Current pipeline stage",
    )
    
    progress_percent: float = Field(
        ...,
        description="Progress percentage (0-100)",
    )
    
    input_filename: str = Field(
        ...,
        description="Input filename",
    )
    
    output_filename: Optional[str] = Field(
        default=None,
        description="Output filename (if completed)",
    )
    
    created_at: str = Field(
        ...,
        description="Job creation timestamp (ISO format)",
    )
    
    updated_at: str = Field(
        ...,
        description="Last update timestamp (ISO format)",
    )
    
    error_message: Optional[str] = Field(
        default=None,
        description="Error message if job failed",
    )
    
    metrics: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Conversion metrics (if completed)",
    )
    
    class Config:
        """Pydantic configuration."""
        use_enum_values = True
        json_encoders = {UUID: str}


class JobListResponse(BaseModel):
    """Response for listing all jobs."""
    
    jobs: List[JobStatusResponse] = Field(
        ...,
        description="List of conversion jobs",
    )
    
    total: int = Field(
        ...,
        description="Total number of jobs",
    )


# ==============================================================================
# Validation Endpoints
# ==============================================================================


class ValidateRequest(BaseModel):
    """Request body for validation endpoint."""
    
    xml_content: Optional[str] = Field(
        default=None,
        description="XML v2.0 content as string",
    )
    
    job_id: Optional[UUID] = Field(
        default=None,
        description="Job ID to validate (alternative to xml_content)",
    )
    
    strict: bool = Field(
        default=False,
        description="Fail on warnings as well as errors",
    )
    
    class Config:
        """Pydantic configuration."""
        json_encoders = {UUID: str}


class ValidateResponse(BaseModel):
    """Response from validation endpoint."""
    
    valid: bool = Field(
        ...,
        description="Overall validation status",
    )
    
    report: ValidationReport = Field(
        ...,
        description="Detailed validation report",
    )
    
    summary: Dict[str, Any] = Field(
        ...,
        description="Validation summary",
    )


# ==============================================================================
# Health/Status Endpoints
# ==============================================================================


class HealthResponse(BaseModel):
    """Health check response."""
    
    status: str = Field(
        default="ok",
        description="Service status",
    )
    
    version: str = Field(
        default="1.0.0",
        description="API version",
    )
    
    environment: str = Field(
        ...,
        description="Current environment",
    )
    
    checks: Dict[str, bool] = Field(
        default_factory=dict,
        description="Health check results for dependencies",
    )


class InfoResponse(BaseModel):
    """API information response."""
    
    name: str = Field(
        ...,
        description="Application name",
    )
    
    version: str = Field(
        ...,
        description="Application version",
    )
    
    description: str = Field(
        ...,
        description="Application description",
    )
    
    supported_features: List[str] = Field(
        default_factory=list,
        description="List of supported features",
    )
    
    pipeline_stages: List[str] = Field(
        default_factory=lambda: [
            "parse",
            "normalize",
            "classify",
            "transform",
            "enrich",
            "validate",
        ],
        description="Available pipeline stages",
    )


# ==============================================================================
# Error Responses
# ==============================================================================


class ErrorDetail(BaseModel):
    """Detailed error information."""
    
    field: Optional[str] = Field(
        default=None,
        description="Field that caused the error (for validation errors)",
    )
    
    message: str = Field(
        ...,
        description="Error message",
    )
    
    error_type: Optional[str] = Field(
        default=None,
        description="Error type/code",
    )


class ErrorResponse(BaseModel):
    """Standard error response."""
    
    error: bool = Field(
        default=True,
        description="Error flag",
    )
    
    message: str = Field(
        ...,
        description="Error message",
    )
    
    details: Optional[List[ErrorDetail]] = Field(
        default=None,
        description="Detailed error information",
    )
    
    status_code: int = Field(
        ...,
        description="HTTP status code",
    )
    
    request_id: Optional[str] = Field(
        default=None,
        description="Request ID for tracking",
    )


# ==============================================================================
# File Upload Responses
# ==============================================================================


class FileUploadResponse(BaseModel):
    """Response from file upload."""
    
    filename: str = Field(
        ...,
        description="Uploaded filename",
    )
    
    size: int = Field(
        ...,
        description="File size in bytes",
    )
    
    content_type: Optional[str] = Field(
        default=None,
        description="MIME content type",
    )
    
    message: str = Field(
        default="File uploaded successfully",
        description="Status message",
    )


# ==============================================================================
# Statistics/Metrics Endpoints
# ==============================================================================


class StatisticsResponse(BaseModel):
    """Response for conversion statistics."""
    
    total_conversions: int = Field(
        default=0,
        description="Total number of conversions",
    )
    
    successful_conversions: int = Field(
        default=0,
        description="Number of successful conversions",
    )
    
    failed_conversions: int = Field(
        default=0,
        description="Number of failed conversions",
    )
    
    average_duration_seconds: float = Field(
        default=0.0,
        description="Average conversion duration",
    )
    
    total_tokens_used: int = Field(
        default=0,
        description="Total AI tokens used",
    )
    
    total_cost_usd: float = Field(
        default=0.0,
        description="Total estimated cost in USD",
    )
    
    success_rate: float = Field(
        default=0.0,
        description="Success rate percentage",
    )
