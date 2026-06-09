"""Anthropic Claude implementation of the VisionModel interface."""

from __future__ import annotations

import time

from ..image_loader import LoadedImage
from .base import ModelError, VisionModel


class ClaudeVisionModel(VisionModel):
    def __init__(self, api_key: str, model: str = "claude-sonnet-4-6",
                 max_tokens: int = 4096, max_retries: int = 3):
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover
            raise ModelError(
                "The 'anthropic' package is not installed. "
                "Run: pip install anthropic"
            ) from exc
        self._anthropic = anthropic
        self._client = anthropic.Anthropic(api_key=api_key)
        self.model = model
        self.name = model
        self.max_tokens = max_tokens
        self.max_retries = max_retries

    def generate(self, *, system: str, user_text: str,
                 images: list[LoadedImage]) -> str:
        content: list = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": img.media_type,
                    "data": img.base64(),
                },
            }
            for img in images
        ]
        content.append({"type": "text", "text": user_text})
        message = {"role": "user", "content": content}

        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                resp = self._client.messages.create(
                    model=self.model,
                    max_tokens=self.max_tokens,
                    system=system,
                    messages=[message],
                )
                return "".join(
                    block.text for block in resp.content
                    if getattr(block, "type", None) == "text"
                )
            except self._anthropic.RateLimitError as exc:
                last_exc = exc
                time.sleep(2 ** attempt)  # exponential backoff on 429
            except self._anthropic.APIStatusError as exc:
                # 4xx/5xx other than rate-limit: don't blindly retry auth errors.
                raise ModelError(f"Claude API error ({exc.status_code}): {exc}") from exc
            except self._anthropic.APIConnectionError as exc:
                last_exc = exc
                time.sleep(2 ** attempt)

        raise ModelError(
            f"Claude call failed after {self.max_retries} attempts: {last_exc}"
        )
