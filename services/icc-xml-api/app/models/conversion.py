"""
Conversion Job Models

Models for tracking XML conversion jobs through the pipeline.
"""

from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class ConversionStatus(str, Enum):
    """Status of a conversion job."""
    
    PENDING = "pending"  # Job created, not started
    PARSING = "parsing"  # Stage 1: Parsing XML v1.0
    NORMALIZING = "normalizing"  # Stage 2: Creating CI tree
    CLASSIFYING = "classifying"  # Stage 3: AI classification
    TRANSFORMING = "transforming"  # Stage 4: Building XML v2.0
    ENRICHING = "enriching"  # Stage 5: AI enrichment
    VALIDATING = "validating"  # Stage 6: XSD + Schematron validation
    COMPLETED = "completed"  # Successfully completed
    COMPLETED_WITH_WARNINGS = "completed_with_warnings"  # Completed, validation has warnings
    FAILED = "failed"  # Failed with errors
    CANCELLED = "cancelled"  # Cancelled by user


class PipelineStage(str, Enum):
    """Pipeline stage identifier."""
    
    PARSE = "parse"
    NORMALIZE = "normalize"
    CLASSIFY = "classify"
    TRANSFORM = "transform"
    ENRICH = "enrich"
    VALIDATE = "validate"


class StageResult(BaseModel):
    """Result of a single pipeline stage."""
    
    stage: PipelineStage = Field(
        ...,
        description="Pipeline stage",
    )
    
    status: str = Field(
        ...,
        description="Stage status: success | failed | skipped",
    )
    
    started_at: datetime = Field(
        default_factory=datetime.utcnow,
        description="Stage start time",
    )
    
    completed_at: Optional[datetime] = Field(
        default=None,
        description="Stage completion time",
    )
    
    duration_seconds: Optional[float] = Field(
        default=None,
        description="Stage duration in seconds",
    )
    
    error_message: Optional[str] = Field(
        default=None,
        description="Error message if stage failed",
    )
    
    metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="Stage-specific metadata",
    )
    
    def complete(self, success: bool = True, error: Optional[str] = None) -> None:
        """Mark stage as complete."""
        self.completed_at = datetime.utcnow()
        self.duration_seconds = (
            self.completed_at - self.started_at
        ).total_seconds()
        self.status = "success" if success else "failed"
        if error:
            self.error_message = error


class ConversionMetrics(BaseModel):
    """Metrics collected during conversion."""
    
    # File metrics
    input_file_size: int = Field(
        default=0,
        description="Input file size in bytes",
    )
    
    output_file_size: int = Field(
        default=0,
        description="Output file size in bytes",
    )
    
    # Element counts
    total_elements: int = Field(
        default=0,
        description="Total elements in source XML",
    )
    
    transformed_elements: int = Field(
        default=0,
        description="Elements successfully transformed",
    )
    
    # AI metrics
    ai_calls_made: int = Field(
        default=0,
        description="Number of AI API calls",
    )
    
    total_tokens_used: int = Field(
        default=0,
        description="Total tokens used (input + output)",
    )
    
    estimated_cost: float = Field(
        default=0.0,
        description="Estimated API cost in USD",
    )
    
    # Validation metrics
    xsd_errors: int = Field(
        default=0,
        description="Number of XSD validation errors",
    )
    
    schematron_errors: int = Field(
        default=0,
        description="Number of Schematron errors",
    )
    
    schematron_warnings: int = Field(
        default=0,
        description="Number of Schematron warnings",
    )
    
    # Image metrics
    images_found: int = Field(
        default=0,
        description="Number of images in source",
    )
    
    images_copied: int = Field(
        default=0,
        description="Number of images successfully copied",
    )


class ConversionJob(BaseModel):
    """
    Conversion job model.
    
    Tracks a single XML v1.0 → v2.0 conversion through the pipeline.
    """
    
    # ==============================================================================
    # Job Identity
    # ==============================================================================
    
    job_id: UUID = Field(
        default_factory=uuid4,
        description="Unique job identifier",
    )
    
    created_at: datetime = Field(
        default_factory=datetime.utcnow,
        description="Job creation timestamp",
    )
    
    updated_at: datetime = Field(
        default_factory=datetime.utcnow,
        description="Last update timestamp",
    )
    
    # ==============================================================================
    # Status
    # ==============================================================================
    
    status: ConversionStatus = Field(
        default=ConversionStatus.PENDING,
        description="Current job status",
    )
    
    current_stage: Optional[PipelineStage] = Field(
        default=None,
        description="Current pipeline stage",
    )
    
    progress_percent: float = Field(
        default=0.0,
        description="Overall progress percentage",
        ge=0.0,
        le=100.0,
    )
    
    # ==============================================================================
    # Files
    # ==============================================================================
    
    input_filename: str = Field(
        ...,
        description="Original input filename",
    )
    
    input_path: Optional[Path] = Field(
        default=None,
        description="Path to uploaded input file",
    )
    
    output_filename: Optional[str] = Field(
        default=None,
        description="Generated output filename",
    )
    
    output_path: Optional[Path] = Field(
        default=None,
        description="Path to output file",
    )
    
    output_images_dir: Optional[Path] = Field(
        default=None,
        description="Path to output images directory",
    )
    
    # ==============================================================================
    # Pipeline Results
    # ==============================================================================
    
    stages: List[StageResult] = Field(
        default_factory=list,
        description="Results from each pipeline stage",
    )
    
    metrics: ConversionMetrics = Field(
        default_factory=ConversionMetrics,
        description="Conversion metrics",
    )
    
    # ==============================================================================
    # Error Handling
    # ==============================================================================
    
    error_message: Optional[str] = Field(
        default=None,
        description="Error message if job failed",
    )
    
    error_details: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Detailed error information",
    )
    
    # ==============================================================================
    # Helper Methods
    # ==============================================================================
    
    def update_status(
        self,
        status: ConversionStatus,
        stage: Optional[PipelineStage] = None,
        progress: Optional[float] = None,
    ) -> None:
        """Update job status."""
        self.status = status
        self.updated_at = datetime.utcnow()
        
        if stage:
            self.current_stage = stage
        
        if progress is not None:
            self.progress_percent = progress
    
    def add_stage_result(self, stage_result: StageResult) -> None:
        """Add a stage result."""
        self.stages.append(stage_result)
        self.updated_at = datetime.utcnow()
    
    def get_stage_result(self, stage: PipelineStage) -> Optional[StageResult]:
        """Get result for a specific stage."""
        for stage_result in self.stages:
            if stage_result.stage == stage:
                return stage_result
        return None
    
    def mark_failed(self, error: str, details: Optional[Dict[str, Any]] = None) -> None:
        """Mark job as failed."""
        self.status = ConversionStatus.FAILED
        self.error_message = error
        self.error_details = details
        self.updated_at = datetime.utcnow()
    
    def mark_completed(self) -> None:
        """Mark job as successfully completed."""
        self.status = ConversionStatus.COMPLETED
        self.progress_percent = 100.0
        self.updated_at = datetime.utcnow()
    
    def get_duration_seconds(self) -> float:
        """Get total job duration in seconds."""
        return (self.updated_at - self.created_at).total_seconds()
    
    def to_summary(self) -> Dict[str, Any]:
        """Get job summary for API response."""
        return {
            "job_id": str(self.job_id),
            "status": self.status.value,
            "progress_percent": self.progress_percent,
            "current_stage": self.current_stage.value if self.current_stage else None,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "input_filename": self.input_filename,
            "output_filename": self.output_filename,
            "error_message": self.error_message,
        }
    
    class Config:
        """Pydantic configuration."""
        use_enum_values = True
        json_encoders = {
            Path: str,
            UUID: str,
            datetime: lambda v: v.isoformat(),
        }
