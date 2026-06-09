"""Load and normalize input screenshots.

Handles the edge cases the challenge explicitly grades: wrong format, corrupt
files, and oversized images. Every failure raises a clear, actionable error
rather than crashing or silently returning garbage.
"""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, UnidentifiedImageError

SUPPORTED_FORMATS = {"PNG", "JPEG", "WEBP"}
# Map the user-facing extensions to PIL's internal format names.
_EXT_HINT = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}


class ImageLoadError(ValueError):
    """Raised when an image cannot be loaded or is unsupported — surfaced clearly."""


@dataclass
class LoadedImage:
    """A validated, model-ready image plus the raw pixels for CV verification."""

    path: str
    pil_format: str        # "PNG" | "JPEG" | "WEBP"
    width: int
    height: int
    rgb: np.ndarray        # H x W x 3 uint8 — ground truth for the CV layer
    png_bytes: bytes       # normalized PNG bytes sent to the model
    downscaled: bool

    @property
    def media_type(self) -> str:
        return "image/png"  # we always normalize to PNG for the model

    def base64(self) -> str:
        return base64.standard_b64encode(self.png_bytes).decode("ascii")


def load_image(path: str | Path, *, max_edge: int = 2000) -> LoadedImage:
    """Load, validate, and normalize an image file.

    Args:
        path: path to a PNG, JPG/JPEG, or WebP file.
        max_edge: longest side (px) sent to the model; larger images are
            downscaled to control token cost and respect model limits.

    Raises:
        ImageLoadError: missing file, unsupported format, or corrupt data.
    """
    p = Path(path)
    if not p.exists():
        raise ImageLoadError(f"File not found: {p}")
    if not p.is_file():
        raise ImageLoadError(f"Not a file: {p}")
    if p.stat().st_size == 0:
        raise ImageLoadError(f"File is empty: {p}")

    ext = p.suffix.lower()
    if ext not in _EXT_HINT:
        raise ImageLoadError(
            f"Unsupported extension '{ext}'. Supported: PNG, JPG, JPEG, WebP."
        )

    try:
        with Image.open(p) as im:
            im.load()  # force decode now so corruption fails here, clearly
            pil_format = im.format or _EXT_HINT[ext]
            if pil_format not in SUPPORTED_FORMATS:
                raise ImageLoadError(
                    f"Unsupported image format '{pil_format}'. "
                    "Supported: PNG, JPEG, WebP."
                )
            rgb_im = im.convert("RGB")
    except UnidentifiedImageError as exc:
        raise ImageLoadError(
            f"Could not decode '{p}' — file may be corrupt or not a real image."
        ) from exc
    except OSError as exc:
        raise ImageLoadError(f"Could not read '{p}': {exc}") from exc

    downscaled = False
    longest = max(rgb_im.width, rgb_im.height)
    if longest > max_edge:
        scale = max_edge / longest
        new_size = (round(rgb_im.width * scale), round(rgb_im.height * scale))
        rgb_im = rgb_im.resize(new_size, Image.LANCZOS)
        downscaled = True

    buf = io.BytesIO()
    rgb_im.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    return LoadedImage(
        path=str(p),
        pil_format=pil_format,
        width=rgb_im.width,
        height=rgb_im.height,
        rgb=np.asarray(rgb_im, dtype=np.uint8),
        png_bytes=png_bytes,
        downscaled=downscaled,
    )
