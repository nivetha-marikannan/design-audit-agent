"""The versioned baseline store — Level 3's memory of "last known good".

For autonomous monitoring the agent has to remember what the page *used* to look
like, across runs and deployments. This is a small, dependency-free, on-disk
store keyed by a stable page id:

    <store>/<page_id>/
        page.json            id, source, configured masks, created/updated time
        baseline.png         the ACTIVE baseline (what current is compared to)
        baseline.json        version, captured_at, dimensions, source, backend
        history/
            v1_<ts>.png      every superseded baseline, kept for audit/rollback
            v2_<ts>.png

Promoting a new baseline bumps the version and archives the old one — nothing is
silently overwritten, so a bad baseline can always be traced and rolled back.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from .capture import CaptureResult


def slugify_source(source: str) -> str:
    """Derive a stable, filesystem-safe page id from a URL or path."""
    s = str(source)
    parsed = urlparse(s)
    if parsed.scheme in {"http", "https"}:
        base = (parsed.netloc + parsed.path).rstrip("/") or parsed.netloc
    else:
        base = Path(s).stem
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", base).strip("-").lower()
    return slug or "page"


@dataclass
class BaselineRecord:
    """Metadata for the active baseline of one page."""

    page_id: str
    source: str
    version: int
    captured_at: str
    width: int
    height: int
    backend: str
    image_path: str


class BaselineStore:
    """A directory-backed, versioned store of page baselines."""

    def __init__(self, root: str | Path):
        self.root = Path(root)

    # ── paths ────────────────────────────────────────────────────────────────
    def _dir(self, page_id: str) -> Path:
        return self.root / page_id

    def _baseline_png(self, page_id: str) -> Path:
        return self._dir(page_id) / "baseline.png"

    def _baseline_meta(self, page_id: str) -> Path:
        return self._dir(page_id) / "baseline.json"

    def _page_config(self, page_id: str) -> Path:
        return self._dir(page_id) / "page.json"

    # ── queries ──────────────────────────────────────────────────────────────
    def has_baseline(self, page_id: str) -> bool:
        return self._baseline_png(page_id).exists() and \
            self._baseline_meta(page_id).exists()

    def get_baseline(self, page_id: str) -> BaselineRecord | None:
        if not self.has_baseline(page_id):
            return None
        meta = json.loads(self._baseline_meta(page_id).read_text(encoding="utf-8"))
        return BaselineRecord(
            page_id=page_id,
            source=meta.get("source", ""),
            version=int(meta.get("version", 1)),
            captured_at=meta.get("captured_at", ""),
            width=int(meta.get("width", 0)),
            height=int(meta.get("height", 0)),
            backend=meta.get("backend", ""),
            image_path=str(self._baseline_png(page_id)),
        )

    def get_config(self, page_id: str) -> dict:
        p = self._page_config(page_id)
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
        return {}

    # ── mutations ────────────────────────────────────────────────────────────
    def set_config(self, page_id: str, *, source: str = "",
                   mask_rects: list[dict] | None = None) -> None:
        d = self._dir(page_id)
        d.mkdir(parents=True, exist_ok=True)
        existing = self.get_config(page_id)
        cfg = {
            "page_id": page_id,
            "source": source or existing.get("source", ""),
            "mask_rects": mask_rects if mask_rects is not None
            else existing.get("mask_rects", []),
            "created_at": existing.get("created_at",
                                       datetime.now(timezone.utc).isoformat(
                                           timespec="seconds")),
            "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        self._page_config(page_id).write_text(
            json.dumps(cfg, indent=2), encoding="utf-8")

    def promote(self, page_id: str, capture: CaptureResult) -> BaselineRecord:
        """Make ``capture`` the active baseline, archiving any prior one.

        Returns the new active ``BaselineRecord``. The version increments; the
        superseded baseline is moved into ``history/`` rather than deleted.
        """
        d = self._dir(page_id)
        (d / "history").mkdir(parents=True, exist_ok=True)

        prior = self.get_baseline(page_id)
        new_version = (prior.version + 1) if prior else 1

        # Archive the prior active baseline before overwriting.
        if prior and self._baseline_png(page_id).exists():
            stamp = re.sub(r"[^0-9]", "", prior.captured_at) or "0"
            archived = d / "history" / f"v{prior.version}_{stamp}.png"
            shutil.copy2(self._baseline_png(page_id), archived)

        shutil.copy2(capture.image_path, self._baseline_png(page_id))
        meta = {
            "page_id": page_id,
            "source": capture.source,
            "version": new_version,
            "captured_at": capture.captured_at,
            "width": capture.width,
            "height": capture.height,
            "backend": capture.backend,
        }
        self._baseline_meta(page_id).write_text(
            json.dumps(meta, indent=2), encoding="utf-8")
        # Keep the page config's source in sync.
        self.set_config(page_id, source=capture.source)
        return self.get_baseline(page_id)  # type: ignore[return-value]

    def history(self, page_id: str) -> list[str]:
        h = self._dir(page_id) / "history"
        if not h.exists():
            return []
        return sorted(str(p) for p in h.glob("*.png"))
