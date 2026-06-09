"""Shared test fixtures: a fake VisionModel and synthetic images.

Tests never hit a real API — they are fast, free, and deterministic. The fake
model returns scripted JSON so we can assert the agent's *logic* (verification,
thresholds, hallucination rejection) independently of any LLM.
"""

from __future__ import annotations

import io
import json

import numpy as np
import pytest
from PIL import Image

from design_audit.config import Config
from design_audit.image_loader import LoadedImage
from design_audit.models.base import VisionModel


class FakeVisionModel(VisionModel):
    """Returns canned responses based on which prompt (analyze vs validate) it sees."""

    def __init__(self, analyze_response: dict, validate_response: dict):
        self.name = "fake-model"
        self._analyze = json.dumps(analyze_response)
        self._validate = json.dumps(validate_response)
        self.calls: list[str] = []

    def generate(self, *, system: str, user_text: str,
                 images: list[LoadedImage]) -> str:
        if "hallucination" in system.lower() or "skeptical" in system.lower():
            self.calls.append("validate")
            return self._validate
        self.calls.append("analyze")
        return self._analyze


def _solid_image(rgb: tuple[int, int, int], size=(200, 120)) -> LoadedImage:
    arr = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    arr[:, :] = rgb
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    return LoadedImage(
        path="<memory>", pil_format="PNG", width=size[0], height=size[1],
        rgb=arr, png_bytes=buf.getvalue(), downscaled=False,
    )


def make_image_with_text_block(fg: tuple[int, int, int], bg: tuple[int, int, int]
                               ) -> LoadedImage:
    """An image with a clear two-color region for contrast measurement."""
    w, h = 200, 120
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    arr[:, :] = bg
    # paint a block of "text" pixels (foreground) inside a region
    arr[40:80, 20:180] = bg
    arr[50:70, 30:170] = fg
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    return LoadedImage(
        path="<memory>", pil_format="PNG", width=w, height=h,
        rgb=arr, png_bytes=buf.getvalue(), downscaled=False,
    )


@pytest.fixture
def config() -> Config:
    return Config(provider="claude", anthropic_api_key="test-key",
                  min_confidence=55, consistency_passes=1)


@pytest.fixture
def solid_image():
    return _solid_image
