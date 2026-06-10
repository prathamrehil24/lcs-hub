"""
Application Configuration Module

Loads configuration from environment variables using Pydantic Settings.
This ensures type safety and validation for all configuration values.
"""

from functools import lru_cache
from pathlib import Path
from typing import List, Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Get the root directory (3 levels up from this file: backend/app/core/config.py -> root)
ROOT_DIR = Path(__file__).parent.parent.parent.parent
ENV_FILE = ROOT_DIR / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ==============================================================================
    # AI / API Configuration
    # ==============================================================================
    
    openai_api_key: Optional[str] = Field(
        default=None,
        description="OpenAI API key (or company proxy API key)",
    )
    
    openai_base_url: Optional[str] = Field(
        default=None,
        description="OpenAI base URL (company proxy URL for OpenAI-compatible API)",
    )
    
    ai_model: str = Field(
        default="gpt-5-mini",
        description="AI model to use for classification (sent to proxy)",
    )
    
    ai_max_tokens: int = Field(
        default=8192,
        description="Maximum tokens for AI responses",
        ge=1,
        le=200000,
    )

    # ==============================================================================
    # Application Configuration
    # ==============================================================================
    
    environment: str = Field(
        default="development",
        description="Environment: development | staging | production",
    )
    
    app_name: str = Field(
        default="ICC XML Converter",
        description="Application name",
    )
    
    api_host: str = Field(
        default="0.0.0.0",
        description="API host address",
    )
    
    api_port: int = Field(
        default=8000,
        description="API port",
        ge=1024,
        le=65535,
    )
    
    debug: bool = Field(
        default=False,
        description="Enable debug mode (development only)",
    )

    # ==============================================================================
    # File Storage Configuration
    # ==============================================================================
    
    upload_dir: Path = Field(
        default=Path("uploads"),
        description="Upload directory for input XML v1.0 files",
    )
    
    output_dir: Path = Field(
        default=Path("outputs"),
        description="Output directory for converted XML v2.0 files",
    )
    
    schema_dir: Path = Field(
        default=Path("../schema-client"),
        description="Schema directory for XSD and Schematron files",
    )
    
    max_upload_size: int = Field(
        default=52428800,  # 50MB
        description="Maximum file upload size in bytes",
        ge=1024,
    )

    # ==============================================================================
    # Conversion Pipeline Configuration
    # ==============================================================================
    
    classification_batch_size: int = Field(
        default=60,
        description="Number of nodes to classify per AI API call",
        ge=1,
        le=200,
    )

    max_concurrent_batches: int = Field(
        default=15,
        description="Maximum concurrent AI API calls",
        ge=1,
        le=50,
    )
    
    ai_retry_attempts: int = Field(
        default=3,
        description="Retry attempts for failed AI calls",
        ge=1,
        le=10,
    )
    
    ai_timeout: int = Field(
        default=120,
        description="Timeout for AI API calls in seconds",
        ge=10,
        le=600,
    )

    # ==============================================================================
    # Validation Configuration
    # ==============================================================================
    
    xsd_schema_file: str = Field(
        default="icc-schema.xsd",
        description="XSD schema filename (relative to schema_dir)",
    )
    
    schematron_file: str = Field(
        default="bc-schematron.sch",
        description="Schematron schema filename (relative to schema_dir)",
    )
    
    strict_validation: bool = Field(
        default=False,
        description="Enable strict validation (fail on warnings)",
    )

    # ==============================================================================
    # Scraper Configuration (URL input)
    # ==============================================================================

    scraper_user_agent: str = Field(
        default="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        description="User-Agent for scraping",
    )

    scraper_timeout_ms: int = Field(
        default=120000,
        description="Navigation timeout in milliseconds for scraping",
        ge=10000,
    )

    scraper_prefer_api: bool = Field(
        default=True,
        description="Prefer ICC content API over DOM scraping",
    )

    scraper_concurrency: int = Field(
        default=6,
        description="Maximum concurrent chapter fetches during API scraping",
        ge=1,
        le=20,
    )

    scraper_delay_ms: int = Field(
        default=120,
        description="Delay between sequential chapter fetches in ms",
        ge=0,
    )

    scraper_output_dir: Path = Field(
        default=Path("scraped"),
        description="Output directory for scraped book data",
    )

    # ==============================================================================
    # Logging Configuration
    # ==============================================================================
    
    log_level: str = Field(
        default="INFO",
        description="Log level: DEBUG | INFO | WARNING | ERROR | CRITICAL",
    )
    
    log_file: Optional[Path] = Field(
        default=Path("logs/app.log"),
        description="Log file location (None for stdout only)",
    )
    
    json_logs: bool = Field(
        default=False,
        description="Enable JSON logging format",
    )

    # ==============================================================================
    # Authentication Configuration
    # ==============================================================================

    jwt_secret_key: str = Field(
        default="icc-xml-change-me-in-production-use-a-long-random-secret",
        description="Secret key for signing JWT tokens",
    )

    jwt_algorithm: str = Field(
        default="HS256",
        description="JWT signing algorithm",
    )

    jwt_expire_minutes: int = Field(
        default=480,
        description="JWT token expiry in minutes (default 8 hours)",
        ge=5,
    )

    admin_username: str = Field(
        default="admin",
        description="Default admin username (created on first startup)",
    )

    admin_password: str = Field(
        default="admin123",
        description="Default admin password (change after first login)",
    )

    # ==============================================================================
    # S3 Storage Configuration
    # ==============================================================================

    aws_access_key_id: Optional[str] = Field(
        default=None,
        description="AWS access key ID for S3 storage",
    )

    aws_secret_access_key: Optional[str] = Field(
        default=None,
        description="AWS secret access key for S3 storage",
    )

    aws_s3_bucket_name: str = Field(
        default="icc-xml-conversions",
        description="S3 bucket name for storing job files",
    )

    aws_s3_region: str = Field(
        default="us-east-1",
        description="AWS region for S3 bucket",
    )

    aws_s3_endpoint_url: Optional[str] = Field(
        default=None,
        description="Custom endpoint URL for S3-compatible services (MinIO, etc.)",
    )

    s3_presigned_url_expiry: int = Field(
        default=3600,
        description="Presigned URL expiry in seconds",
        ge=60,
        le=604800,  # max 7 days
    )

    s3_upload_enabled: bool = Field(
        default=True,
        description="Enable/disable S3 uploads (false = local disk only)",
    )

    # ==============================================================================
    # CORS Configuration
    # ==============================================================================
    
    cors_origins: str = Field(
        default="http://localhost:3000,http://localhost:5173",
        description="Allowed CORS origins (comma-separated)",
    )
    
    cors_allow_credentials: bool = Field(
        default=True,
        description="Allow credentials in CORS requests",
    )

    # ==============================================================================
    # Validators
    # ==============================================================================
    
    @field_validator("environment")
    @classmethod
    def validate_environment(cls, v: str) -> str:
        """Validate environment value."""
        allowed = {"development", "staging", "production"}
        if v.lower() not in allowed:
            raise ValueError(f"environment must be one of: {allowed}")
        return v.lower()
    
    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        """Validate log level value."""
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if v.upper() not in allowed:
            raise ValueError(f"log_level must be one of: {allowed}")
        return v.upper()
    
    @field_validator("upload_dir", "output_dir", "schema_dir", "scraper_output_dir")
    @classmethod
    def ensure_dir_exists(cls, v: Path) -> Path:
        """Ensure directory exists, create if it doesn't."""
        v.mkdir(parents=True, exist_ok=True)
        return v
    
    @field_validator("log_file")
    @classmethod
    def ensure_log_dir_exists(cls, v: Optional[Path]) -> Optional[Path]:
        """Ensure log directory exists."""
        if v is not None:
            v.parent.mkdir(parents=True, exist_ok=True)
        return v

    # ==============================================================================
    # Computed Properties
    # ==============================================================================
    
    @property
    def cors_origins_list(self) -> List[str]:
        """Parse CORS origins from comma-separated string."""
        if not self.cors_origins:
            return ["http://localhost:3000", "http://localhost:5173"]
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]
    
    @property
    def xsd_schema_path(self) -> Path:
        """Full path to XSD schema file."""
        return self.schema_dir / self.xsd_schema_file
    
    @property
    def schematron_path(self) -> Path:
        """Full path to Schematron file."""
        return self.schema_dir / self.schematron_file
    
    @property
    def is_development(self) -> bool:
        """Check if running in development mode."""
        return self.environment == "development"
    
    @property
    def is_production(self) -> bool:
        """Check if running in production mode."""
        return self.environment == "production"
    
    @property
    def uploads_dir(self) -> Path:
        """Alias for upload_dir for consistency."""
        return self.upload_dir
    
    @property
    def outputs_dir(self) -> Path:
        """Alias for output_dir for consistency."""
        return self.output_dir

    @property
    def scraped_dir(self) -> Path:
        """Alias for scraper_output_dir for consistency."""
        return self.scraper_output_dir
    
    @property
    def logs_dir(self) -> Path:
        """Get logs directory path."""
        if self.log_file:
            return self.log_file.parent
        return Path("logs")

    @property
    def s3_configured(self) -> bool:
        """True when S3 credentials and bucket are properly configured."""
        return bool(
            self.s3_upload_enabled
            and self.aws_access_key_id
            and self.aws_secret_access_key
            and self.aws_s3_bucket_name
        )


@lru_cache()
def get_settings() -> Settings:
    """
    Get application settings (cached singleton).
    
    This function is cached to ensure we only load settings once.
    Use this function instead of instantiating Settings directly.
    
    Returns:
        Settings: Application configuration
        
    Raises:
        ValidationError: If required environment variables are missing
    """
    return Settings()


# Convenience exports
settings = get_settings()
