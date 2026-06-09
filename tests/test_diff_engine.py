"""CV diff engine: pixel diff + contrast-delta measurement (Level 2 ground truth)."""

from design_audit.analysis.diff_engine import (
    compute_pixel_diff,
    is_accessibility_contrast_regression,
    measure_contrast_delta,
)
from design_audit.schema import BoundingBox
from conftest import make_image_with_text_block


def test_identical_images_have_no_change():
    img = make_image_with_text_block(fg=(0, 0, 0), bg=(255, 255, 255))
    diff = compute_pixel_diff(img.rgb, img.rgb)
    assert diff.changed_percent == 0.0
    assert diff.regions == []
    assert diff.size_mismatch is False


def test_detects_changed_region():
    base = make_image_with_text_block(fg=(0, 0, 0), bg=(255, 255, 255))
    curr = make_image_with_text_block(fg=(255, 0, 0), bg=(255, 255, 255))
    diff = compute_pixel_diff(base.rgb, curr.rgb)
    assert diff.changed_percent > 0
    assert len(diff.regions) >= 1


def test_size_mismatch_flagged_and_aligned():
    base = make_image_with_text_block(fg=(0, 0, 0), bg=(255, 255, 255))
    # Different size current — engine should align, not crash.
    import numpy as np
    small = base.rgb[::2, ::2].copy()
    diff = compute_pixel_diff(base.rgb, small)
    assert diff.size_mismatch is True


def test_contrast_regression_measured():
    bbox = BoundingBox(x=20, y=40, width=160, height=40)
    base = make_image_with_text_block(fg=(0, 0, 0), bg=(255, 255, 255))    # 21:1
    curr = make_image_with_text_block(fg=(200, 200, 200), bg=(255, 255, 255))  # ~1.6:1
    delta = measure_contrast_delta(base.rgb, curr.rgb, bbox)
    assert delta is not None
    assert delta.before > delta.after
    assert delta.dropped is True
    assert delta.became_failing is True
    assert is_accessibility_contrast_regression(delta) is True


def test_contrast_improvement_not_flagged_as_regression():
    bbox = BoundingBox(x=20, y=40, width=160, height=40)
    base = make_image_with_text_block(fg=(200, 200, 200), bg=(255, 255, 255))  # low
    curr = make_image_with_text_block(fg=(0, 0, 0), bg=(255, 255, 255))        # high
    delta = measure_contrast_delta(base.rgb, curr.rgb, bbox)
    assert delta is not None
    assert delta.after > delta.before
    assert is_accessibility_contrast_regression(delta) is False
