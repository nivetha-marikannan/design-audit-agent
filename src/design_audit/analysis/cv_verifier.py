"""The signature feature: verify LLM claims against real pixels.

The LLM proposes findings and points to a region (bbox). For CONTRAST findings,
this module samples the actual foreground/background colors inside that region
and computes the *real* WCAG contrast ratio. The result either:

  * confirms the finding and replaces the LLM's guess with a measured number, or
  * refutes it (the contrast actually passes), so the agent can drop it.

This is what turns "contrast looks low" into "measured 2.1:1, AA requires 4.5:1".
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..schema import BoundingBox, Finding, Principle, VerificationMethod
from .principles import (
    WCAG_AA_NORMAL,
    contrast_ratio,
    passes_wcag_aa,
    rgb_to_hex,
)


@dataclass
class ContrastMeasurement:
    foreground: tuple[int, int, int]
    background: tuple[int, int, int]
    ratio: float
    passes_aa: bool
    large_text: bool


def _dominant_two_colors(region: np.ndarray) -> tuple[tuple[int, int, int],
                                                       tuple[int, int, int]] | None:
    """Find the two most distinct color clusters in a region.

    Text regions are bimodal: ink vs. paper. We quantize to reduce noise, take
    the most common color as background (paper usually dominates by area), then
    the most common color that is sufficiently *far* from it as foreground (ink).
    """
    pixels = region.reshape(-1, 3)
    if pixels.shape[0] < 25:  # too small to be meaningful
        return None

    # Quantize to 5-bit per channel to merge anti-aliasing noise.
    quant = (pixels // 8) * 8
    colors, counts = np.unique(quant, axis=0, return_counts=True)
    order = np.argsort(counts)[::-1]
    colors, counts = colors[order], counts[order]

    background = tuple(int(c) for c in colors[0])

    # Foreground = most frequent color far enough from background.
    bg = np.array(background, dtype=np.int16)
    for c in colors[1:]:
        dist = np.linalg.norm(c.astype(np.int16) - bg)
        if dist >= 40:  # perceptually distinct enough to be ink, not a shade
            return (int(c[0]), int(c[1]), int(c[2])), background
    return None  # essentially one flat color — no text/background pair


def measure_contrast(rgb_image: np.ndarray, bbox: BoundingBox, *,
                     large_text: bool = False) -> ContrastMeasurement | None:
    """Measure the WCAG contrast ratio inside a bounding box, or None if not measurable."""
    h, w = rgb_image.shape[:2]
    x0 = max(0, min(bbox.x, w - 1))
    y0 = max(0, min(bbox.y, h - 1))
    x1 = max(x0 + 1, min(bbox.x + bbox.width, w))
    y1 = max(y0 + 1, min(bbox.y + bbox.height, h))

    region = rgb_image[y0:y1, x0:x1]
    pair = _dominant_two_colors(region)
    if pair is None:
        return None

    foreground, background = pair
    ratio = contrast_ratio(foreground, background)
    return ContrastMeasurement(
        foreground=foreground,
        background=background,
        ratio=round(ratio, 2),
        passes_aa=passes_wcag_aa(ratio, large_text=large_text),
        large_text=large_text,
    )


@dataclass
class VerificationOutcome:
    finding: Finding              # possibly upgraded with measured evidence
    keep: bool                    # False => refuted by the pixels, drop it
    note: str                     # human-readable reason


def verify_finding(finding: Finding, rgb_image: np.ndarray) -> VerificationOutcome:
    """Verify a single finding against pixels where the principle allows it.

    Only CONTRAST findings with a bbox are measurable today; everything else is
    passed through unchanged (the LLM validation pass is its safety net).
    """
    if finding.principle is not Principle.CONTRAST or finding.bbox is None:
        return VerificationOutcome(finding, keep=True, note="not pixel-verifiable")

    measurement = measure_contrast(rgb_image, finding.bbox)
    if measurement is None:
        return VerificationOutcome(
            finding, keep=True,
            note="region not measurable; relying on LLM validation",
        )

    # The pixels are now the source of truth.
    if measurement.passes_aa:
        # LLM claimed a contrast problem, but the math says it passes -> refute.
        return VerificationOutcome(
            finding, keep=False,
            note=(
                f"refuted: measured {measurement.ratio}:1 meets WCAG AA "
                f"({WCAG_AA_NORMAL}:1), no real contrast issue"
            ),
        )

    # Confirmed failure: replace the LLM's words with hard numbers.
    fg = rgb_to_hex(measurement.foreground)
    bg = rgb_to_hex(measurement.background)
    upgraded = finding.model_copy(update={
        "verification": VerificationMethod.PIXEL_MEASURED,
        "confidence": max(finding.confidence, 97),  # math is near-certain
        "evidence": (
            f"Measured foreground {fg} on background {bg} = "
            f"{measurement.ratio}:1 contrast ratio, below the WCAG AA "
            f"minimum of {WCAG_AA_NORMAL}:1."
        ),
        "measured": {
            "contrast_ratio": measurement.ratio,
            "foreground_hex": fg,
            "background_hex": bg,
            "wcag_aa_threshold": WCAG_AA_NORMAL,
        },
    })
    return VerificationOutcome(
        upgraded, keep=True,
        note=f"confirmed by pixels: {measurement.ratio}:1",
    )
