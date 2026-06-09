"""Dynamic-content masking — the noise gate for autonomous monitoring.

A real page is never pixel-identical twice: clocks tick, spinners spin, carousels
rotate, "2 minutes ago" becomes "3 minutes ago". Without a filter, an autonomous
monitor would scream "regression!" on every one of those. This module suppresses
volatile content two ways, both feeding the *same* comparison core:

  1. **Configured masks** — known-volatile rectangles a user pins per page
     (e.g. a live-stats widget), carried in the baseline store's page config.
  2. **Auto-detected masks** — capture the current page twice a moment apart and
     diff the two: anything that changed *with no deploy in between* is volatile
     by definition. Those regions are masked automatically.

Masked regions are painted a flat neutral grey in BOTH the baseline and the
current image before they reach ``compare()``, so neither the pixel diff nor the
LLM ever sees them — and every mask is reported, never hidden.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from ..analysis.diff_engine import compute_pixel_diff
from ..schema import BoundingBox, MaskedRegion

_MASK_FILL = (128, 128, 128)  # flat neutral grey — identical in both images


@dataclass
class MaskSpec:
    """The full set of regions to exclude from a comparison."""

    regions: list[MaskedRegion] = field(default_factory=list)

    def add(self, bbox: BoundingBox, reason: str) -> None:
        self.regions.append(MaskedRegion(bbox=bbox, reason=reason))

    def extend(self, regions: list[MaskedRegion]) -> None:
        self.regions.extend(regions)

    def __bool__(self) -> bool:
        return bool(self.regions)

    def __len__(self) -> int:
        return len(self.regions)


def masks_from_config(mask_rects: list[dict]) -> list[MaskedRegion]:
    """Turn a page config's ``mask_rects`` (list of {x,y,width,height}) into masks."""
    out: list[MaskedRegion] = []
    for r in mask_rects or []:
        try:
            bbox = BoundingBox(x=int(r["x"]), y=int(r["y"]),
                               width=int(r["width"]), height=int(r["height"]))
        except (KeyError, ValueError, TypeError):
            continue
        out.append(MaskedRegion(bbox=bbox, reason="configured"))
    return out


def detect_dynamic_regions(rgb_a: np.ndarray, rgb_b: np.ndarray, *,
                           min_area: int = 300) -> list[MaskedRegion]:
    """Volatile regions = whatever differs between two same-state captures.

    Both inputs are captures of the *current* page with no change between them,
    so any difference is inherently dynamic (a clock, a spinner, an animation).
    We reuse the Level 2 pixel-diff engine to localize those regions.
    """
    diff = compute_pixel_diff(rgb_a, rgb_b, threshold=24,
                              min_region_area=min_area)
    return [MaskedRegion(bbox=r.bbox, reason="dynamic_auto") for r in diff.regions]


def apply_masks(rgb: np.ndarray, regions: list[MaskedRegion]) -> np.ndarray:
    """Return a copy of ``rgb`` with every masked region painted flat grey."""
    if not regions:
        return rgb
    out = rgb.copy()
    h, w = out.shape[:2]
    for m in regions:
        b = m.bbox
        x0, y0 = max(0, b.x), max(0, b.y)
        x1, y1 = min(w, b.x + b.width), min(h, b.y + b.height)
        if x1 > x0 and y1 > y0:
            out[y0:y1, x0:x1] = _MASK_FILL
    return out


def write_masked_png(rgb: np.ndarray, regions: list[MaskedRegion],
                     out_path: str | Path) -> str:
    """Apply masks and write the result to ``out_path`` as PNG; return the path."""
    masked = apply_masks(rgb, regions)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(masked).convert("RGB").save(out, format="PNG")
    return str(out)
