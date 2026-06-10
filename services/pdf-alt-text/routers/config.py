"""
Configuration router — endpoints to view and update all runtime settings.
"""
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from models.config import (
    AppConfig,
    ModelConfig,
    LengthConfig,
    ProcessingConfig,
    PromptsConfig,
    S3Config,
)
from services.config_store import (
    get_config,
    update_model_config,
    update_length_config,
    update_processing_config,
    update_prompts_config,
    update_s3_config,
    resolve_prompts,
)

router = APIRouter(prefix="/config", tags=["Configuration"])


# ──────────────────────────────────────────────────────────────────────────────
# Full config
# ──────────────────────────────────────────────────────────────────────────────

@router.get("/", summary="Get full configuration", response_model=AppConfig)
def get_full_config():
    """Return the complete current configuration."""
    return get_config()


# ──────────────────────────────────────────────────────────────────────────────
# Model settings
# ──────────────────────────────────────────────────────────────────────────────

@router.get("/model", summary="Get model configuration", response_model=ModelConfig)
def get_model():
    return get_config().model


@router.put("/model", summary="Update model configuration", response_model=ModelConfig)
def put_model(body: ModelConfig):
    """
    Update OpenAI model names and retry settings.

    **generation_model** — model used to generate alt text (e.g. `gpt-4o`, `gpt-4o-mini`)  
    **review_model** — model used for the review / QA pass  
    **translation_model** — model used for Italian→English context translation (bilingual mode)  
    **max_retries** — max retry attempts on rate-limit / transient errors  
    **initial_backoff** — initial backoff seconds for exponential retry  
    """
    return update_model_config(body.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# Length constraints
# ──────────────────────────────────────────────────────────────────────────────

@router.get("/length", summary="Get alt text length constraints", response_model=LengthConfig)
def get_length():
    return get_config().length


@router.put("/length", summary="Update alt text length constraints", response_model=LengthConfig)
def put_length(body: LengthConfig):
    """
    Configure the word/character limits applied to generated alt text.

    - **short_min_words / short_max_words** — word window for the short alt text (standard mode)  
    - **short_min_chars / short_max_chars** — character window for the short alt text (bilingual mode)  
    """
    return update_length_config(body.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# Processing settings
# ──────────────────────────────────────────────────────────────────────────────

@router.get("/processing", summary="Get processing configuration", response_model=ProcessingConfig)
def get_processing():
    return get_config().processing


@router.put("/processing", summary="Update processing configuration", response_model=ProcessingConfig)
def put_processing(body: ProcessingConfig):
    """
    Configure runtime processing parameters.

    - **output_language** — `english` or `italian`  
    - **alt_workers** — number of concurrent threads for OpenAI calls  
    - **thumbnail_size** — `[width, height]` for thumbnails embedded in the Excel report  
    """
    return update_processing_config(body.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# Prompt overrides
# ──────────────────────────────────────────────────────────────────────────────

@router.get("/prompts", summary="Get effective prompts (including defaults)")
def get_prompts():
    """
    Returns the *effective* prompts that will be used for generation,
    merging any custom overrides with the built-in defaults.
    """
    return resolve_prompts()


@router.get("/prompts/overrides", summary="Get prompt overrides only", response_model=PromptsConfig)
def get_prompt_overrides():
    """Return only the user-supplied prompt overrides (null means default is used)."""
    return get_config().prompts


@router.put("/prompts", summary="Set prompt overrides", response_model=PromptsConfig)
def put_prompts(body: PromptsConfig):
    """
    Override one or more of the system prompts used during generation.

    Pass `null` for any field to revert to the built-in default for that prompt.

    Available overrides:
    - **core_guidelines** — main rules applied to every image type  
    - **symbol_rules** — how to handle symbols in alt text  
    - **word_substitution_rules** — word replacement rules  
    - **formatting_rules** — output formatting rules  
    """
    return update_prompts_config(body.model_dump())


@router.delete("/prompts", summary="Reset all prompt overrides to defaults")
def reset_prompts():
    """Clear all prompt overrides, reverting to built-in defaults."""
    update_prompts_config(PromptsConfig().model_dump())
    return {"message": "All prompt overrides cleared — using built-in defaults."}


# ──────────────────────────────────────────────────────────────────────────────
# S3 settings
# ──────────────────────────────────────────────────────────────────────────────

@router.get("/s3", summary="Get S3 configuration", response_model=S3Config)
def get_s3():
    return get_config().s3


@router.put("/s3", summary="Update S3 configuration", response_model=S3Config)
def put_s3(body: S3Config):
    """
    Configure AWS S3 connection used for batch processing.

    - **bucket_name** — S3 bucket containing pre-extracted images  
    - **aws_region** — AWS region  
    - **s3_workers** — number of parallel book/chapter workers  
    """
    return update_s3_config(body.model_dump())
