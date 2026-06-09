"""The capture front-end — what makes Level 3 autonomous.

Level 2 is handed two images. Level 3 *acquires* them itself. This module turns a
source (a live URL or an already-rendered screenshot) into a normalized PNG plus
metadata, behind one small interface so the rest of the agent never knows or
cares which backend ran:

  * ``PlaywrightCapturer`` drives a real headless browser to screenshot a live
    URL — the production path. It can also capture the same URL twice (with a
    settle delay) so the monitor can self-diff for volatile regions.
  * ``StaticCapturer`` treats ``source`` as a path to a pre-rendered screenshot
    and normalizes it into the store. This keeps the entire Level 3 feature —
    monitor, baseline store, masking, verdict — runnable and testable with no
    browser, no network, and no flaky page loads.

Every failure raises ``CaptureError`` with an actionable message (fail clearly),
never a bare stack trace.
"""

from __future__ import annotations

import shutil
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image, UnidentifiedImageError


class CaptureError(RuntimeError):
    """A screenshot could not be acquired — surfaced clearly, never swallowed."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class CaptureResult:
    """A normalized screenshot of a page at a point in time."""

    source: str          # the URL or file path that was captured
    image_path: str      # where the captured PNG was written
    width: int
    height: int
    captured_at: str     # ISO-8601 UTC
    backend: str         # "playwright" | "static"


def is_url(source: str) -> bool:
    """True if ``source`` looks like an http(s) URL rather than a local path."""
    scheme = urlparse(str(source)).scheme.lower()
    return scheme in {"http", "https"}


class Capturer(ABC):
    """Acquires a screenshot of ``source`` and writes it to ``out_path`` as PNG."""

    backend: str = "abstract"

    @abstractmethod
    def capture(self, source: str, out_path: str | Path) -> CaptureResult:
        ...

    @staticmethod
    def _finalize_png(img: Image.Image, source: str, out_path: str | Path,
                      backend: str) -> CaptureResult:
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        rgb = img.convert("RGB")
        rgb.save(out, format="PNG")
        return CaptureResult(
            source=str(source), image_path=str(out),
            width=rgb.width, height=rgb.height,
            captured_at=_now_iso(), backend=backend,
        )


class StaticCapturer(Capturer):
    """Use an already-rendered screenshot as the capture.

    The autonomous capability is identical from the monitor's point of view — it
    asked for "the current state of this page" and got a normalized PNG. This
    backend just sources that PNG from disk instead of a browser, which is what
    lets Level 3 be demoed and unit-tested without Playwright or a network.
    """

    backend = "static"

    def capture(self, source: str, out_path: str | Path) -> CaptureResult:
        src = Path(source)
        if not src.exists():
            raise CaptureError(
                f"Static capture source not found: {src}. Provide a path to a "
                "rendered PNG/JPG, or install Playwright to capture a live URL."
            )
        try:
            with Image.open(src) as im:
                im.load()
                return self._finalize_png(im, source, out_path, self.backend)
        except UnidentifiedImageError as exc:
            raise CaptureError(
                f"Could not decode '{src}' as an image — corrupt or not a "
                "screenshot."
            ) from exc
        except OSError as exc:
            raise CaptureError(f"Could not read '{src}': {exc}") from exc


class PlaywrightCapturer(Capturer):
    """Screenshot a live URL with a headless Chromium browser.

    This is the real autonomous front-end. It is imported lazily so the rest of
    Level 3 has no hard dependency on Playwright — if it (or its browser binary)
    isn't installed, ``capture`` raises a ``CaptureError`` that tells the user
    exactly how to enable it.
    """

    backend = "playwright"

    def __init__(self, *, viewport: tuple[int, int] = (1280, 800),
                 full_page: bool = True, settle_ms: int = 600,
                 timeout_ms: int = 20000, wait_until: str = "networkidle"):
        self.viewport = viewport
        self.full_page = full_page
        self.settle_ms = settle_ms
        self.timeout_ms = timeout_ms
        self.wait_until = wait_until

    def capture(self, source: str, out_path: str | Path) -> CaptureResult:
        try:
            from playwright.sync_api import sync_playwright  # lazy import
        except ImportError as exc:
            raise CaptureError(
                "Live-URL capture needs Playwright, which isn't installed. "
                "Run:  pip install playwright  &&  python -m playwright install "
                "chromium\nOr pass an already-rendered screenshot as the source "
                "to use the offline static backend."
            ) from exc

        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                try:
                    page = browser.new_page(
                        viewport={"width": self.viewport[0],
                                  "height": self.viewport[1]})
                    page.goto(str(source), wait_until=self.wait_until,
                              timeout=self.timeout_ms)
                    # Let late layout/fonts settle so the shot is stable.
                    page.wait_for_timeout(self.settle_ms)
                    page.screenshot(path=str(out), full_page=self.full_page)
                finally:
                    browser.close()
        except CaptureError:
            raise
        except Exception as exc:  # Playwright raises many concrete types
            raise CaptureError(
                f"Failed to capture '{source}': {exc}"
            ) from exc

        with Image.open(out) as im:
            im.load()
            w, h = im.width, im.height
        return CaptureResult(source=str(source), image_path=str(out),
                             width=w, height=h, captured_at=_now_iso(),
                             backend=self.backend)


def build_capturer(source: str, *, prefer: str | None = None, **kwargs) -> Capturer:
    """Pick a capture backend for ``source``.

    * ``prefer='static'`` or ``prefer='playwright'`` forces a backend.
    * Otherwise: a URL gets Playwright (the live front-end); a local path gets
      the static backend. This keeps the common offline/demo path zero-config
      while still enabling real autonomous capture when a URL is given.
    """
    if prefer == "static":
        return StaticCapturer()
    if prefer == "playwright":
        return PlaywrightCapturer(**kwargs)
    if is_url(source):
        return PlaywrightCapturer(**kwargs)
    return StaticCapturer()
