"""Central configuration. All tunables live here, loaded from environment.

Keeping config in one typed place (rather than scattered os.getenv calls) is a
deliberate "separation of concerns" choice — every module depends on this, not
on the environment directly, which makes the agent testable and deployable.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()  # read a local .env if present; real env vars still win


def _get_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Config:
    """Immutable runtime configuration for the agent."""

    provider: str = os.getenv("DESIGN_AUDIT_PROVIDER", "claude").lower()

    anthropic_api_key: str | None = os.getenv("ANTHROPIC_API_KEY")
    openai_api_key: str | None = os.getenv("OPENAI_API_KEY")
    gemini_api_key: str | None = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")

    claude_model: str = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-6")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")

    # Findings below this confidence are dropped from the final report.
    min_confidence: int = _get_int("DESIGN_AUDIT_MIN_CONFIDENCE", 55)

    # Number of independent analysis passes for self-consistency scoring.
    consistency_passes: int = _get_int("DESIGN_AUDIT_CONSISTENCY_PASSES", 1)

    # Largest image edge (px) we send to the model; bigger images are downscaled.
    max_image_edge: int = _get_int("DESIGN_AUDIT_MAX_IMAGE_EDGE", 2000)

    def require_key(self) -> str:
        """Return the API key for the selected provider, or raise a clear error."""
        if self.provider == "claude":
            if not self.anthropic_api_key:
                raise ConfigError(
                    "Provider is 'claude' but ANTHROPIC_API_KEY is not set. "
                    "Copy .env.example to .env and add your key."
                )
            return self.anthropic_api_key
        if self.provider == "openai":
            if not self.openai_api_key:
                raise ConfigError(
                    "Provider is 'openai' but OPENAI_API_KEY is not set. "
                    "Copy .env.example to .env and add your key."
                )
            return self.openai_api_key
        if self.provider == "gemini":
            if not self.gemini_api_key:
                raise ConfigError(
                    "Provider is 'gemini' but GEMINI_API_KEY is not set. "
                    "Copy .env.example to .env and add your key from "
                    "https://aistudio.google.com/apikey"
                )
            return self.gemini_api_key
        raise ConfigError(
            f"Unknown provider '{self.provider}'. Use 'claude', 'openai', or 'gemini'."
        )


class ConfigError(RuntimeError):
    """Raised when configuration is missing or invalid — surfaced clearly, never swallowed."""


def load_config() -> Config:
    return Config()
