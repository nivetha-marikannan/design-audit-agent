"""Draw labeled bounding boxes onto the screenshot — visual proof of grounding.

An annotated image makes the demo unforgettable and proves the agent is pointing
at real regions, not hand-waving. Severity drives the color so a reviewer can
scan the picture at a glance.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .image_loader import LoadedImage
from .schema import ChangeDirection, DiffFinding, Finding, Severity

_SEVERITY_COLOR = {
    Severity.CRITICAL: (220, 38, 38),    # red
    Severity.HIGH: (234, 88, 12),        # orange
    Severity.MEDIUM: (202, 138, 4),      # amber
    Severity.LOW: (37, 99, 235),         # blue
    Severity.INFO: (107, 114, 128),      # gray
}

_DIRECTION_COLOR = {
    ChangeDirection.REGRESSION: (220, 38, 38),    # red — worse
    ChangeDirection.IMPROVEMENT: (22, 163, 74),   # green — better
    ChangeDirection.NEUTRAL: (107, 114, 128),     # gray — neutral
}


def _font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.truetype("arial.ttf", size)
    except OSError:
        return ImageFont.load_default()


def annotate(img: LoadedImage, findings: list[Finding], out_path: str | Path) -> str | None:
    """Render boxes + numbered labels for findings that have a bbox.

    Returns the output path, or None if no finding had a bounding box.
    """
    boxed = [f for f in findings if f.bbox is not None]
    if not boxed:
        return None

    base = Image.fromarray(img.rgb).convert("RGB")
    draw = ImageDraw.Draw(base)
    font = _font(max(12, base.width // 90))

    for n, f in enumerate(boxed, start=1):
        b = f.bbox
        color = _SEVERITY_COLOR[f.severity]
        draw.rectangle([b.x, b.y, b.x + b.width, b.y + b.height],
                       outline=color, width=3)

        label = f"{n}. {f.severity.value.upper()}"
        tb = draw.textbbox((0, 0), label, font=font)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        ly = max(0, b.y - th - 6)
        draw.rectangle([b.x, ly, b.x + tw + 8, ly + th + 6], fill=color)
        draw.text((b.x + 4, ly + 3), label, fill=(255, 255, 255), font=font)

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    base.save(out, format="PNG")
    return str(out)


def annotate_diff(current: LoadedImage, findings: list[DiffFinding],
                  out_path: str | Path) -> str | None:
    """Annotate the CURRENT image with diff boxes, colored by direction
    (red=regression, green=improvement, gray=neutral). Returns path or None."""
    boxed = [f for f in findings if f.bbox is not None]
    if not boxed:
        return None

    base = Image.fromarray(current.rgb).convert("RGB")
    draw = ImageDraw.Draw(base)
    font = _font(max(12, base.width // 90))

    for n, f in enumerate(boxed, start=1):
        b = f.bbox
        color = _DIRECTION_COLOR[f.direction]
        draw.rectangle([b.x, b.y, b.x + b.width, b.y + b.height],
                       outline=color, width=3)
        tag = f.direction.value.upper()
        if f.is_accessibility_regression:
            tag += " (A11Y)"
        label = f"{n}. {tag}"
        tb = draw.textbbox((0, 0), label, font=font)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        ly = max(0, b.y - th - 6)
        draw.rectangle([b.x, ly, b.x + tw + 8, ly + th + 6], fill=color)
        draw.text((b.x + 4, ly + 3), label, fill=(255, 255, 255), font=font)

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    base.save(out, format="PNG")
    return str(out)
