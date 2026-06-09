"""Level 3 (autonomous monitoring) logic, fully offline.

No browser, no network, no API key: the static capture backend + a fake vision
model let us assert the autonomy layer — baseline memory, versioning, dynamic
masking, and the capture→compare→verdict flow — deterministically.
"""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from design_audit.monitoring.baseline_store import BaselineStore, slugify_source
from design_audit.monitoring.capture import (
    CaptureError,
    StaticCapturer,
    build_capturer,
    is_url,
)
from design_audit.monitoring.mask import (
    apply_masks,
    detect_dynamic_regions,
    masks_from_config,
)
from design_audit.monitoring.monitor import RegressionMonitor
from design_audit.regression_agent import RegressionAuditAgent
from design_audit.schema import BoundingBox, MonitorStatus
from conftest import FakeVisionModel


# ── helpers ──────────────────────────────────────────────────────────────────
def _png(path, color=(255, 255, 255), size=(200, 160), clock=None):
    arr = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    arr[:, :] = color
    if clock is not None:  # a small "volatile" block in the top-right corner
        arr[8:28, 150:190] = clock
    Image.fromarray(arr).save(path)
    return str(path)


def _monitor(tmp_path, compare_resp, validate_resp):
    model = FakeVisionModel(compare_resp, validate_resp)
    from design_audit.config import Config
    cfg = Config(provider="claude", anthropic_api_key="k", min_confidence=55,
                 consistency_passes=1)
    agent = RegressionAuditAgent(model=model, config=cfg)
    store = BaselineStore(tmp_path / "baselines")
    return RegressionMonitor(agent=agent, store=store, config=cfg)


# ── capture backend ──────────────────────────────────────────────────────────
def test_is_url_and_backend_selection():
    assert is_url("https://example.com")
    assert not is_url("examples/shot.png")
    assert build_capturer("examples/shot.png").backend == "static"
    assert build_capturer("https://x.com").backend == "playwright"
    assert build_capturer("https://x.com", prefer="static").backend == "static"


def test_static_capturer_normalizes_and_errors(tmp_path):
    src = _png(tmp_path / "src.png", color=(10, 20, 30))
    out = tmp_path / "out" / "cap.png"
    res = StaticCapturer().capture(src, out)
    assert res.backend == "static" and res.width == 200 and res.height == 160
    assert out.exists()
    with pytest.raises(CaptureError):
        StaticCapturer().capture(tmp_path / "missing.png", out)


# ── baseline store ───────────────────────────────────────────────────────────
def test_slugify_source():
    assert slugify_source("https://acme.io/pricing/") == "acme-io-pricing"
    assert slugify_source("examples/home.png") == "home"


def test_store_promote_versions_and_archives(tmp_path):
    store = BaselineStore(tmp_path / "s")
    cap1 = StaticCapturer().capture(_png(tmp_path / "a.png"), tmp_path / "c1.png")
    cap2 = StaticCapturer().capture(_png(tmp_path / "b.png", color=(0, 0, 0)),
                                    tmp_path / "c2.png")
    assert not store.has_baseline("pg")
    r1 = store.promote("pg", cap1)
    assert r1.version == 1 and store.has_baseline("pg")
    r2 = store.promote("pg", cap2)
    assert r2.version == 2
    # the superseded v1 is archived, not lost.
    assert len(store.history("pg")) == 1


# ── masking ──────────────────────────────────────────────────────────────────
def test_detect_dynamic_regions_finds_the_volatile_block():
    a = np.full((160, 200, 3), 255, np.uint8)
    b = a.copy()
    b[8:28, 150:190] = (0, 0, 0)   # a "clock" changed between two same-state shots
    regions = detect_dynamic_regions(a, b)
    assert len(regions) >= 1
    assert all(m.reason == "dynamic_auto" for m in regions)


def test_apply_masks_paints_region_flat():
    img = np.full((40, 40, 3), 200, np.uint8)
    masks = masks_from_config([{"x": 5, "y": 5, "width": 10, "height": 10}])
    out = apply_masks(img, masks)
    assert tuple(out[7, 7]) == (128, 128, 128)   # masked
    assert tuple(out[30, 30]) == (200, 200, 200)  # untouched


# ── monitor end-to-end ───────────────────────────────────────────────────────
def test_first_check_establishes_baseline(tmp_path):
    mon = _monitor(tmp_path, {"differences": []}, {"verdicts": []})
    src = _png(tmp_path / "home.png")
    res = mon.check(src, capture_prefer="static")
    assert res.status is MonitorStatus.BASELINE_ESTABLISHED
    assert res.baseline_version == 1
    assert res.regression is None  # nothing to compare to yet


def test_second_check_detects_regression(tmp_path):
    compare = {"differences": [{
        "title": "Primary button lost its fill", "location": "CTA",
        "direction": "regression", "severity": "high",
        "user_impact": "CTA no longer stands out", "reasoning": "fill removed",
        "confidence": 88,
    }]}
    validate = {"verdicts": [{"index": 0, "verified": True}]}
    mon = _monitor(tmp_path, compare, validate)
    base = _png(tmp_path / "home.png", color=(255, 255, 255))
    mon.check(base, capture_prefer="static")  # establish v1
    curr = _png(tmp_path / "home_v2.png", color=(250, 250, 250))
    res = mon.check(curr, page_id="home", capture_prefer="static")
    assert res.status is MonitorStatus.REGRESSION_DETECTED
    assert res.regression is not None
    assert any(f.direction.value == "regression" for f in res.regression.findings)


def test_pass_and_optional_baseline_promotion(tmp_path):
    compare = {"differences": [{
        "title": "Helper text darker", "location": "footer",
        "direction": "improvement", "severity": "info",
        "user_impact": "more readable", "reasoning": "contrast up",
        "confidence": 80,
    }]}
    validate = {"verdicts": [{"index": 0, "verified": True}]}
    mon = _monitor(tmp_path, compare, validate)
    base = _png(tmp_path / "p.png")
    mon.check(base, page_id="p", capture_prefer="static")  # v1
    curr = _png(tmp_path / "p2.png", color=(250, 250, 250))
    res = mon.check(curr, page_id="p", capture_prefer="static",
                    update_baseline=True)
    assert res.status is MonitorStatus.PASS
    assert res.baseline_version == 2  # promoted because it passed


def test_dynamic_region_is_masked_via_probe(tmp_path):
    """A volatile clock differing between current and its probe must be masked,
    so it can never be reported as a change."""
    compare = {"differences": []}
    validate = {"verdicts": []}
    mon = _monitor(tmp_path, compare, validate)
    base = _png(tmp_path / "d.png")
    mon.check(base, page_id="d", capture_prefer="static")  # v1

    curr = _png(tmp_path / "d_now.png", clock=(0, 0, 0))
    probe = _png(tmp_path / "d_probe.png", clock=(90, 90, 90))  # clock ticked
    res = mon.check(curr, page_id="d", capture_prefer="static",
                    volatility_probe=probe)
    assert any(m.reason == "dynamic_auto" for m in res.masked_regions)


def test_capture_error_surfaces_as_error_status(tmp_path):
    mon = _monitor(tmp_path, {"differences": []}, {"verdicts": []})
    res = mon.check(str(tmp_path / "nope.png"), capture_prefer="static")
    assert res.status is MonitorStatus.ERROR
    assert "not found" in res.message.lower()
