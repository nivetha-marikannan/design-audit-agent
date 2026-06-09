"""WCAG math must match the W3C reference values exactly."""

from design_audit.analysis.principles import (
    contrast_ratio,
    hex_to_rgb,
    passes_wcag_aa,
    relative_luminance,
)


def test_black_on_white_is_max_contrast():
    ratio = contrast_ratio((0, 0, 0), (255, 255, 255))
    assert round(ratio, 1) == 21.0


def test_identical_colors_is_min_contrast():
    assert contrast_ratio((120, 120, 120), (120, 120, 120)) == 1.0


def test_luminance_endpoints():
    assert relative_luminance((0, 0, 0)) == 0.0
    assert round(relative_luminance((255, 255, 255)), 4) == 1.0


def test_known_failing_gray():
    # #AAAAAA on white is a classic WCAG AA failure for normal text.
    ratio = contrast_ratio(hex_to_rgb("#AAAAAA"), (255, 255, 255))
    assert ratio < 4.5
    assert passes_wcag_aa(ratio) is False


def test_large_text_threshold_is_lower():
    ratio = contrast_ratio((130, 130, 130), (255, 255, 255))  # ~3.8:1
    assert 3.0 <= ratio < 4.5
    assert passes_wcag_aa(ratio, large_text=False) is False
    assert passes_wcag_aa(ratio, large_text=True) is True


def test_hex_parsing():
    assert hex_to_rgb("#ffffff") == (255, 255, 255)
    assert hex_to_rgb("fff") == (255, 255, 255)
    assert hex_to_rgb("not-a-color") is None
