"""The vision-model interface every provider implements.

This single seam keeps the agent provider-agnostic: agent.py never imports
anthropic or openai directly, so swapping providers is a one-line config change.
"""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod

from ..image_loader import LoadedImage


class ModelError(RuntimeError):
    """A provider call failed (network, auth, rate-limit). Surfaced, never swallowed."""


class VisionModel(ABC):
    """Abstract vision LLM. Implementations: Claude, OpenAI, Gemini."""

    #: Human-readable model id, recorded in the report for traceability.
    name: str = "abstract"

    @abstractmethod
    def generate(self, *, system: str, user_text: str,
                 images: list[LoadedImage]) -> str:
        """Send a system prompt + user text + one or more images, return raw text.

        Multiple images enable before/after comparison (Level 2). Providers order
        the images as given; prompts label them (e.g. BASELINE, CURRENT).
        """

    def complete(self, *, system: str, user_text: str, image: LoadedImage) -> str:
        """Single-image convenience wrapper (Level 1)."""
        return self.generate(system=system, user_text=user_text, images=[image])

    # ── shared helper: robustly pull JSON out of a model response ──────────
    @staticmethod
    def parse_json(text: str) -> dict | list:
        """Extract the first JSON object/array from a model response.

        Models sometimes wrap JSON in prose or ```json fences. We strip those
        rather than trusting the response to be pure JSON.
        """
        # Strip code fences if present.
        fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
        candidate = fenced.group(1).strip() if fenced else text.strip()

        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass

        # Fallback: grab the outermost {...} or [...] block.
        match = re.search(r"(\{.*\}|\[.*\])", candidate, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(1))
            except json.JSONDecodeError as exc:
                raise ModelError(
                    f"Model did not return valid JSON. First 300 chars:\n{text[:300]}"
                ) from exc
        raise ModelError(
            f"Model did not return valid JSON. First 300 chars:\n{text[:300]}"
        )
