"""OpenAI GPT implementation of the VisionModel interface."""

from __future__ import annotations

import time

from ..image_loader import LoadedImage
from .base import ModelError, VisionModel


class OpenAIVisionModel(VisionModel):
    def __init__(self, api_key: str, model: str = "gpt-4o",
                 max_tokens: int = 4096, max_retries: int = 3):
        try:
            import openai
        except ImportError as exc:  # pragma: no cover
            raise ModelError(
                "The 'openai' package is not installed. Run: pip install openai"
            ) from exc
        self._openai = openai
        self._client = openai.OpenAI(api_key=api_key)
        self.model = model
        self.name = model
        self.max_tokens = max_tokens
        self.max_retries = max_retries

    def generate(self, *, system: str, user_text: str,
                 images: list[LoadedImage]) -> str:
        content: list = [{"type": "text", "text": user_text}]
        for img in images:
            data_url = f"data:{img.media_type};base64,{img.base64()}"
            content.append({"type": "image_url", "image_url": {"url": data_url}})
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": content},
        ]

        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                resp = self._client.chat.completions.create(
                    model=self.model,
                    max_tokens=self.max_tokens,
                    messages=messages,
                )
                return resp.choices[0].message.content or ""
            except self._openai.RateLimitError as exc:
                last_exc = exc
                time.sleep(2 ** attempt)
            except self._openai.APIConnectionError as exc:
                last_exc = exc
                time.sleep(2 ** attempt)
            except self._openai.APIStatusError as exc:
                raise ModelError(f"OpenAI API error: {exc}") from exc

        raise ModelError(
            f"OpenAI call failed after {self.max_retries} attempts: {last_exc}"
        )
