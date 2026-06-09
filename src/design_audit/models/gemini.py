"""Google Gemini implementation of the VisionModel interface.

Uses the current `google-genai` SDK (the older `google-generativeai` package is
deprecated).
"""

from __future__ import annotations

import time

from ..image_loader import LoadedImage
from .base import ModelError, VisionModel


class GeminiVisionModel(VisionModel):
    def __init__(self, api_key: str, model: str = "gemini-2.0-flash",
                 max_retries: int = 3):
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:  # pragma: no cover
            raise ModelError(
                "The 'google-genai' package is not installed. "
                "Run: pip install google-genai"
            ) from exc
        self._types = types
        self._client = genai.Client(api_key=api_key)
        self.model = model
        self.name = model
        self.max_retries = max_retries

    def generate(self, *, system: str, user_text: str,
                 images: list[LoadedImage]) -> str:
        types = self._types
        contents = [
            types.Part.from_bytes(data=img.png_bytes, mime_type=img.media_type)
            for img in images
        ]
        contents.append(user_text)
        config = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
        )

        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                resp = self._client.models.generate_content(
                    model=self.model, contents=contents, config=config,
                )
                return resp.text or ""
            except Exception as exc:  # SDK raises varied exception types
                last_exc = exc
                msg = str(exc).lower()
                transient = any(k in msg for k in
                                ("quota", "rate", "429", "500", "503", "deadline",
                                 "unavailable", "timeout"))
                if transient and attempt < self.max_retries - 1:
                    time.sleep(2 ** attempt)  # exponential backoff
                    continue
                raise ModelError(f"Gemini API error: {exc}") from exc

        raise ModelError(
            f"Gemini call failed after {self.max_retries} attempts: {last_exc}"
        )
