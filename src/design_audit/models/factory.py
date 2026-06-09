"""Construct the right VisionModel from config — the only place providers are chosen."""

from __future__ import annotations

from ..config import Config, ConfigError
from .base import VisionModel
from .claude import ClaudeVisionModel
from .gemini import GeminiVisionModel
from .openai import OpenAIVisionModel


def build_model(config: Config) -> VisionModel:
    key = config.require_key()  # raises a clear error if the key is missing
    if config.provider == "claude":
        return ClaudeVisionModel(api_key=key, model=config.claude_model)
    if config.provider == "openai":
        return OpenAIVisionModel(api_key=key, model=config.openai_model)
    if config.provider == "gemini":
        return GeminiVisionModel(api_key=key, model=config.gemini_model)
    raise ConfigError(f"Unknown provider '{config.provider}'.")
