"""
In-memory configuration store with defaults.
A persistent backend (e.g. Redis or SQLite) can replace this later.
"""
import sys
import os
from pathlib import Path
from typing import Optional

# Allow importing from parent project directory
_PARENT = str(Path(__file__).resolve().parents[2])
if _PARENT not in sys.path:
    sys.path.insert(0, _PARENT)

from models.config import AppConfig, ModelConfig, LengthConfig, ProcessingConfig, PromptsConfig, S3Config

# Singleton config instance
_config: AppConfig = AppConfig()


def get_config() -> AppConfig:
    return _config


def update_config(partial: dict) -> AppConfig:
    global _config
    merged = _config.model_copy(update=partial, deep=True)
    _config = merged
    return _config


def get_model_config() -> ModelConfig:
    return _config.model


def update_model_config(data: dict) -> ModelConfig:
    global _config
    updated = _config.model.model_copy(update=data)
    _config = _config.model_copy(update={"model": updated})
    return updated


def get_length_config() -> LengthConfig:
    return _config.length


def update_length_config(data: dict) -> LengthConfig:
    global _config
    updated = _config.length.model_copy(update=data)
    _config = _config.model_copy(update={"length": updated})
    return updated


def get_processing_config() -> ProcessingConfig:
    return _config.processing


def update_processing_config(data: dict) -> ProcessingConfig:
    global _config
    updated = _config.processing.model_copy(update=data)
    _config = _config.model_copy(update={"processing": updated})
    return updated


def get_prompts_config() -> PromptsConfig:
    return _config.prompts


def update_prompts_config(data: dict) -> PromptsConfig:
    global _config
    updated = _config.prompts.model_copy(update=data)
    _config = _config.model_copy(update={"prompts": updated})
    return updated


def get_s3_config() -> S3Config:
    return _config.s3


def update_s3_config(data: dict) -> S3Config:
    global _config
    updated = _config.s3.model_copy(update=data)
    _config = _config.model_copy(update={"s3": updated})
    return updated


def resolve_prompts() -> dict:
    """
    Return the effective prompt strings, merging overrides with the built-in defaults.
    Imports from the parent project's prompts.py.
    """
    import prompts as base_prompts

    cfg = _config.prompts
    return {
        "core_guidelines": cfg.core_guidelines or base_prompts.CORE_GUIDELINES,
        "symbol_rules": cfg.symbol_rules or base_prompts.SYMBOL_RULES,
        "word_substitution_rules": cfg.word_substitution_rules or base_prompts.WORD_SUBSTITUTION_RULES,
        "formatting_rules": cfg.formatting_rules or base_prompts.FORMATTING_RULES,
    }
