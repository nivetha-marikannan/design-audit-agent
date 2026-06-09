"""Level 3 — Autonomous regression monitoring.

Level 2 needs a human to hand it a before and an after. Level 3 removes the
human from the loop: it *captures* the page itself, remembers the last-known-good
state in a versioned baseline store, masks volatile content (clocks, spinners,
carousels) so it can't fake a regression, and then runs the **same Level 2
`compare()` core** to decide whether the UI regressed.

    capture (front-end)  ->  baseline store (memory)  ->  dynamic mask (noise gate)
                         ->  compare() core (unchanged)  ->  verdict + auto-baseline

Nothing in the comparison pipeline changed — Level 3 is purely the autonomy that
feeds it. The capture front-end is pluggable: a real headless browser
(Playwright) for live URLs, or a static backend that treats an already-rendered
screenshot as the capture, so the whole feature runs and tests offline.
"""

from __future__ import annotations

from .baseline_store import BaselineStore
from .capture import (
    CaptureError,
    CaptureResult,
    Capturer,
    PlaywrightCapturer,
    StaticCapturer,
    build_capturer,
)
from .mask import MaskSpec, apply_masks, detect_dynamic_regions
from .monitor import RegressionMonitor

__all__ = [
    "BaselineStore",
    "CaptureError",
    "CaptureResult",
    "Capturer",
    "PlaywrightCapturer",
    "StaticCapturer",
    "build_capturer",
    "MaskSpec",
    "apply_masks",
    "detect_dynamic_regions",
    "RegressionMonitor",
]
