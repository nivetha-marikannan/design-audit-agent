"""The five design principles + the official WCAG contrast math.

The contrast functions here implement the W3C WCAG 2.1 relative-luminance and
contrast-ratio formulas exactly. This is the agent's "ground truth": when colors
can be sampled from the image, the verdict comes from arithmetic, not opinion.

Reference: https://www.w3.org/TR/WCAG21/#dfn-contrast-ratio
"""

from __future__ import annotations

from ..schema import Principle

PRINCIPLE_GUIDE: dict[Principle, str] = {
    Principle.VISUAL_HIERARCHY: (
        "Is the most important element the most visually prominent? Primary "
        "actions must outweigh secondary ones in size, weight, or color."
    ),
    Principle.CONTRAST: (
        "Does text meet WCAG AA contrast (4.5:1 for normal text, 3:1 for large "
        "text >=24px or >=19px bold)? Low contrast harms readability and is a "
        "legal accessibility risk."
    ),
    Principle.SPACING: (
        "Is spacing consistent and breathable? Cramped or wildly uneven gaps "
        "reduce scannability and feel unpolished."
    ),
    Principle.ALIGNMENT: (
        "Are related elements aligned to a shared edge or grid? Small "
        "misalignments read as sloppiness."
    ),
    Principle.CONSISTENCY: (
        "Do similar elements look the same? Inconsistent buttons, fonts, or "
        "colors increase cognitive load."
    ),
}

# WCAG AA thresholds.
WCAG_AA_NORMAL = 4.5
WCAG_AA_LARGE = 3.0


def _channel_to_linear(c: int) -> float:
    """Convert an 8-bit sRGB channel value to linear light (WCAG formula)."""
    cs = c / 255.0
    return cs / 12.92 if cs <= 0.03928 else ((cs + 0.055) / 1.055) ** 2.4


def relative_luminance(rgb: tuple[int, int, int]) -> float:
    """WCAG relative luminance of an sRGB color."""
    r, g, b = rgb
    return (
        0.2126 * _channel_to_linear(r)
        + 0.7152 * _channel_to_linear(g)
        + 0.0722 * _channel_to_linear(b)
    )


def contrast_ratio(fg: tuple[int, int, int], bg: tuple[int, int, int]) -> float:
    """WCAG contrast ratio between two sRGB colors, in the range [1, 21]."""
    l1 = relative_luminance(fg)
    l2 = relative_luminance(bg)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def passes_wcag_aa(ratio: float, *, large_text: bool = False) -> bool:
    threshold = WCAG_AA_LARGE if large_text else WCAG_AA_NORMAL
    return ratio >= threshold


def hex_to_rgb(value: str) -> tuple[int, int, int] | None:
    """Parse '#rrggbb' or '#rgb' to an (r, g, b) tuple, or None if invalid."""
    v = value.strip().lstrip("#")
    if len(v) == 3:
        v = "".join(ch * 2 for ch in v)
    if len(v) != 6:
        return None
    try:
        return (int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16))
    except ValueError:
        return None


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)
