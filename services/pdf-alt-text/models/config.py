from pydantic import BaseModel, Field
from typing import Optional
from enum import Enum


class OutputLanguage(str, Enum):
    english = "english"
    italian = "italian"


class ModelConfig(BaseModel):
    generation_model: str = Field(
        default="gpt-4o-mini",
        description="OpenAI model used for alt text generation",
    )
    review_model: str = Field(
        default="gpt-4o-mini",
        description="OpenAI model used for alt text review",
    )
    translation_model: str = Field(
        default="gpt-4o-mini",
        description="OpenAI model used for context translation (bilingual mode)",
    )
    max_retries: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Maximum number of retries on rate-limit or transient errors",
    )
    initial_backoff: float = Field(
        default=2.0,
        ge=0.5,
        le=30.0,
        description="Initial backoff in seconds for exponential retry",
    )


class LengthConfig(BaseModel):
    short_min_words: int = Field(default=25, ge=1, description="Minimum words for short alt text")
    short_max_words: int = Field(default=30, ge=1, description="Maximum words for short alt text")
    short_min_chars: int = Field(
        default=60,
        ge=1,
        description="Minimum characters for short alt text (bilingual mode)",
    )
    short_max_chars: int = Field(
        default=150,
        ge=1,
        description="Maximum characters for short alt text (bilingual mode)",
    )


class ProcessingConfig(BaseModel):
    output_language: OutputLanguage = Field(
        default=OutputLanguage.english,
        description="Language for generated alt text",
    )
    alt_workers: int = Field(
        default=16,
        ge=1,
        le=64,
        description="Number of parallel workers for alt text generation",
    )
    thumbnail_size: tuple[int, int] = Field(
        default=(320, 320),
        description="Thumbnail size (width, height) for Excel report",
    )


class PromptsConfig(BaseModel):
    core_guidelines: Optional[str] = Field(
        default=None,
        description="Override the CORE_GUIDELINES prompt. Leave null to use the built-in default.",
    )
    symbol_rules: Optional[str] = Field(
        default=None,
        description="Override the SYMBOL_RULES prompt. Leave null to use the built-in default.",
    )
    word_substitution_rules: Optional[str] = Field(
        default=None,
        description="Override the WORD_SUBSTITUTION_RULES prompt. Leave null to use the built-in default.",
    )
    formatting_rules: Optional[str] = Field(
        default=None,
        description="Override the FORMATTING_RULES prompt. Leave null to use the built-in default.",
    )


class S3Config(BaseModel):
    bucket_name: str = Field(default="pdf-images-extracted", description="S3 bucket name")
    aws_region: str = Field(default="us-east-1", description="AWS region")
    s3_workers: int = Field(
        default=4,
        ge=1,
        le=16,
        description="Number of parallel workers for S3 batch processing",
    )


class AppConfig(BaseModel):
    model: ModelConfig = Field(default_factory=ModelConfig)
    length: LengthConfig = Field(default_factory=LengthConfig)
    processing: ProcessingConfig = Field(default_factory=ProcessingConfig)
    prompts: PromptsConfig = Field(default_factory=PromptsConfig)
    s3: S3Config = Field(default_factory=S3Config)
