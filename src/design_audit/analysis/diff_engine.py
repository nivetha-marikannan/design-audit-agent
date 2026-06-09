"""Pixel-level diffing for Level 2 — the ground truth for before/after analysis.

Two jobs:
  1. Locate *where* two screenshots actually differ (changed regions + a global
     change percentage), so the LLM's claimed differences can be cross-checked
     against real pixels.
  2. Measure the **WCAG contrast ratio in the same region of both images** and
     detect a drop — turning "looks worse" into "contrast fell 8.6:1 -> 2.0:1".

This is the Level 1 signature feature (math over opinion) applied to regression:
accessibility regressions become measured facts, not guesses.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from ..schema import BoundingBox
from .cv_verifier import measure_contrast
from .principles import WCAG_AA_NORMAL


@dataclass
class ChangedRegion:
    bbox: BoundingBox
    area_fraction: float  # fraction of the whole image this region covers


@dataclass
class PixelDiff:
    changed_percent: float            # % of pixels that changed beyond threshold
    regions: list[ChangedRegion]      # bounding boxes of contiguous changes
    size_mismatch: bool               # baseline and current differ in dimensions


def _align(baseline: np.ndarray, current: np.ndarray) -> tuple[np.ndarray, np.ndarray, bool]:
    """Resize current to baseline's size if they differ, reporting the mismatch."""
    if baseline.shape[:2] == current.shape[:2]:
        return baseline, current, False
    h, w = baseline.shape[:2]
    resized = cv2.resize(current, (w, h), interpolation=cv2.INTER_AREA)
    return baseline, resized, True


def compute_pixel_diff(baseline: np.ndarray, current: np.ndarray, *,
                       threshold: int = 30, min_region_area: int = 400) -> PixelDiff:
    """Find changed regions between two RGB images using a thresholded diff.

    Args:
        threshold: per-pixel intensity delta (0-255) to count as "changed".
        min_region_area: ignore change blobs smaller than this many pixels
            (suppresses anti-aliasing noise).
    """
    base, curr, mismatch = _align(baseline, current)

    diff = cv2.absdiff(base, curr)
    gray = cv2.cvtColor(diff, cv2.COLOR_RGB2GRAY)
    _, mask = cv2.threshold(gray, threshold, 255, cv2.THRESH_BINARY)

    total = mask.shape[0] * mask.shape[1]
    changed_percent = round(100.0 * int(np.count_nonzero(mask)) / total, 2)

    # Dilate so nearby changed pixels merge into coherent regions.
    kernel = np.ones((5, 5), np.uint8)
    dilated = cv2.dilate(mask, kernel, iterations=2)
    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)

    regions: list[ChangedRegion] = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if w * h < min_region_area:
            continue
        regions.append(ChangedRegion(
            bbox=BoundingBox(x=int(x), y=int(y), width=int(w), height=int(h)),
            area_fraction=round((w * h) / total, 4),
        ))
    regions.sort(key=lambda r: r.area_fraction, reverse=True)

    return PixelDiff(changed_percent=changed_percent, regions=regions,
                     size_mismatch=mismatch)


@dataclass
class ContrastDelta:
    before: float
    after: float
    before_passes_aa: bool
    after_passes_aa: bool
    dropped: bool                 # contrast went down meaningfully
    became_failing: bool          # crossed from passing to failing AA


def measure_contrast_delta(baseline: np.ndarray, current: np.ndarray,
                           bbox: BoundingBox, *, min_drop: float = 0.3
                           ) -> ContrastDelta | None:
    """Measure WCAG contrast in the same region of both images and compare.

    Returns None if either region isn't measurable (no clear text/background).
    """
    base, curr, _ = _align(baseline, current)
    m_before = measure_contrast(base, bbox)
    m_after = measure_contrast(curr, bbox)
    if m_before is None or m_after is None:
        return None

    dropped = (m_before.ratio - m_after.ratio) >= min_drop
    became_failing = m_before.passes_aa and not m_after.passes_aa
    return ContrastDelta(
        before=m_before.ratio,
        after=m_after.ratio,
        before_passes_aa=m_before.passes_aa,
        after_passes_aa=m_after.passes_aa,
        dropped=dropped,
        became_failing=became_failing,
    )


def is_accessibility_contrast_regression(delta: ContrastDelta) -> bool:
    """A contrast change counts as an accessibility regression when it drops and
    the resulting ratio fails WCAG AA (or it crossed the pass/fail line)."""
    return delta.dropped and (delta.became_failing or delta.after < WCAG_AA_NORMAL)
