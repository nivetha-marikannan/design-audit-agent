"""Image loading edge cases — graded explicitly by the challenge."""

import io

import numpy as np
import pytest
from PIL import Image

from design_audit.image_loader import ImageLoadError, load_image


def _write(tmp_path, name, fmt, size=(50, 40), color=(10, 20, 30)):
    p = tmp_path / name
    arr = np.full((size[1], size[0], 3), color, dtype=np.uint8)
    Image.fromarray(arr).save(p, format=fmt)
    return p


def test_loads_png(tmp_path):
    p = _write(tmp_path, "a.png", "PNG")
    img = load_image(p)
    assert img.width == 50 and img.height == 40
    assert img.rgb.shape == (40, 50, 3)


def test_loads_jpg_and_webp(tmp_path):
    for name, fmt in [("a.jpg", "JPEG"), ("a.webp", "WEBP")]:
        img = load_image(_write(tmp_path, name, fmt))
        assert img.width == 50


def test_missing_file():
    with pytest.raises(ImageLoadError, match="not found"):
        load_image("does_not_exist.png")


def test_empty_file(tmp_path):
    p = tmp_path / "empty.png"
    p.write_bytes(b"")
    with pytest.raises(ImageLoadError, match="empty"):
        load_image(p)


def test_unsupported_extension(tmp_path):
    p = tmp_path / "a.gif"
    p.write_bytes(b"GIF89a")
    with pytest.raises(ImageLoadError, match="Unsupported extension"):
        load_image(p)


def test_corrupt_file(tmp_path):
    p = tmp_path / "broken.png"
    p.write_bytes(b"\x89PNG\r\n\x1a\n garbage not a real png")
    with pytest.raises(ImageLoadError):
        load_image(p)


def test_downscales_large_image(tmp_path):
    p = _write(tmp_path, "big.png", "PNG", size=(4000, 1000))
    img = load_image(p, max_edge=2000)
    assert img.downscaled is True
    assert max(img.width, img.height) == 2000
