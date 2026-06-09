"""Level 3 orchestrator — autonomous before/after regression monitoring.

This is the autonomy layer that sits *on top of* the unchanged Level 2 core:

    derive page id
        -> CAPTURE current state            (capture.py — browser or static)
        -> first sight? save baseline, stop (baseline_store.py)
        -> load stored baseline             (the remembered "before")
        -> build mask: configured + auto-detected volatile regions (mask.py)
        -> mask BOTH images, feed compare() (regression_agent.compare — UNCHANGED)
        -> status from the verdict          (regression dominates, a11y dominates)
        -> optionally auto-promote baseline

The whole point: the comparison pipeline did not change. Level 3 is the capture
front-end, the baseline memory, and the noise gate that make Level 2 run with no
human in the loop — exactly the seam the architecture was shaped to leave.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

from ..config import Config, load_config
from ..image_loader import load_image
from ..logging_setup import get_logger, log_event
from ..regression_agent import RegressionAuditAgent
from ..schema import (
    ChangeDirection,
    MaskedRegion,
    MonitorRun,
    MonitorStatus,
    PageCheckResult,
)
from .baseline_store import BaselineStore, slugify_source
from .capture import Capturer, CaptureError, CaptureResult, build_capturer
from .mask import (
    MaskSpec,
    detect_dynamic_regions,
    masks_from_config,
    write_masked_png,
)


class RegressionMonitor:
    """Autonomously check pages for visual/accessibility regressions over time."""

    def __init__(self, agent: RegressionAuditAgent, store: BaselineStore,
                 config: Config, logger: logging.Logger | None = None):
        self.agent = agent
        self.store = store
        self.config = config
        self.log = logger or get_logger()

    @classmethod
    def from_config(cls, config: Config | None = None, *,
                    store_path: str | Path = "reports/baselines",
                    logger: logging.Logger | None = None) -> "RegressionMonitor":
        cfg = config or load_config()
        agent = RegressionAuditAgent.from_config(cfg, logger=logger)
        return cls(agent=agent, store=BaselineStore(store_path), config=cfg,
                   logger=logger)

    # ── single-page check ────────────────────────────────────────────────────
    def check(self, source: str, *, page_id: str | None = None,
              capture_prefer: str | None = None,
              volatility_probe: str | None = None,
              auto_mask: bool = True,
              extra_masks: list[MaskedRegion] | None = None,
              update_baseline: bool = False) -> PageCheckResult:
        """Capture ``source``, compare it to the stored baseline, and classify.

        Args:
            source: a live URL (browser capture) or a path to a rendered shot.
            page_id: stable id; derived from ``source`` if omitted.
            capture_prefer: force 'playwright' or 'static'.
            volatility_probe: a second same-state shot used to auto-detect
                volatile regions when the static backend can't re-capture.
            auto_mask: detect & mask volatile content automatically.
            extra_masks: additional caller-supplied mask regions.
            update_baseline: promote the current capture to baseline on a PASS.
        """
        pid = page_id or slugify_source(source)
        log_event(self.log, "monitor_check_started", page_id=pid, source=source)

        try:
            capturer = build_capturer(source, prefer=capture_prefer)
            current = self._capture(capturer, source, pid, "current")
        except CaptureError as exc:
            log_event(self.log, "monitor_capture_failed", page_id=pid, error=str(exc))
            return PageCheckResult(
                page_id=pid, source=str(source), status=MonitorStatus.ERROR,
                captured_at=_now(), message=str(exc))

        # First sight — establish the baseline and stop. Nothing to compare to.
        if not self.store.has_baseline(pid):
            rec = self.store.promote(pid, current)
            log_event(self.log, "baseline_established", page_id=pid, version=rec.version)
            return PageCheckResult(
                page_id=pid, source=str(source),
                status=MonitorStatus.BASELINE_ESTABLISHED,
                captured_at=current.captured_at, baseline_version=rec.version,
                capture_backend=current.backend,
                message=(f"No prior baseline - established v{rec.version}. "
                         "Future checks compare against this."))

        baseline = self.store.get_baseline(pid)
        assert baseline is not None

        # ── build the mask: configured + auto-detected volatile regions ──────
        masks = self._build_masks(pid, capturer, source, current,
                                   auto_mask=auto_mask,
                                   volatility_probe=volatility_probe,
                                   extra_masks=extra_masks)

        # ── mask both images, then run the UNCHANGED Level 2 compare core ────
        base_path, curr_path = self._materialize(pid, baseline.image_path,
                                                  current.image_path, masks)
        annotated = self.store._dir(pid) / "last_diff.png"
        report = self.agent.compare(base_path, curr_path, annotate_to=annotated)

        is_reg = (report.verdict.net is ChangeDirection.REGRESSION
                  or report.has_accessibility_regression)
        status = (MonitorStatus.REGRESSION_DETECTED if is_reg
                  else MonitorStatus.PASS)

        promoted_version = baseline.version
        if status is MonitorStatus.PASS and update_baseline:
            rec = self.store.promote(pid, current)
            promoted_version = rec.version
            log_event(self.log, "baseline_auto_promoted", page_id=pid,
                      version=rec.version)

        log_event(self.log, "monitor_check_complete", page_id=pid,
                  status=status.value, masked=len(masks),
                  net=report.verdict.net.value)

        return PageCheckResult(
            page_id=pid, source=str(source), status=status,
            captured_at=current.captured_at, baseline_version=promoted_version,
            masked_regions=masks.regions, regression=report,
            capture_backend=current.backend,
            message=self._message(status, report, masks))

    # ── multi-page sweep ─────────────────────────────────────────────────────
    def check_many(self, pages: list[dict | str], **defaults) -> MonitorRun:
        """Check a list of pages. Each item is a URL/path string or a dict with
        keys: source, page_id, masks, volatility_probe, update_baseline."""
        results: list[PageCheckResult] = []
        for page in pages:
            spec = {"source": page} if isinstance(page, str) else dict(page)
            source = spec.pop("source")
            mask_dicts = spec.pop("masks", None)
            extra = masks_from_config(mask_dicts) if mask_dicts else None
            kwargs = {**defaults, **spec}
            results.append(self.check(source, extra_masks=extra, **kwargs))
        return MonitorRun(
            results=results, store_path=str(self.store.root),
            model_used=self.agent.model.name, generated_at=_now())

    def run_watchlist(self, watchlist_path: str | Path, **defaults) -> MonitorRun:
        """Load a JSON watchlist ({"pages": [...]}) and check every page in it."""
        import json
        data = json.loads(Path(watchlist_path).read_text(encoding="utf-8"))
        pages = data.get("pages", data) if isinstance(data, dict) else data
        merged = {**data.get("defaults", {}), **defaults} if isinstance(data, dict) \
            else defaults
        return self.check_many(pages, **merged)

    # ── internals ────────────────────────────────────────────────────────────
    def _capture(self, capturer: Capturer, source: str, pid: str,
                 label: str) -> CaptureResult:
        out = self.store._dir(pid) / "captures" / f"{label}.png"
        return capturer.capture(source, out)

    def _build_masks(self, pid: str, capturer: Capturer, source: str,
                     current: CaptureResult, *, auto_mask: bool,
                     volatility_probe: str | None,
                     extra_masks: list[MaskedRegion] | None) -> MaskSpec:
        spec = MaskSpec()
        # 1. configured masks persisted with the page.
        cfg = self.store.get_config(pid)
        spec.extend(masks_from_config(cfg.get("mask_rects", [])))
        # 2. caller-supplied masks for this run.
        if extra_masks:
            spec.extend(extra_masks)
        # 3. auto-detected volatile regions via a same-state second capture.
        if auto_mask:
            probe = self._volatility_probe(capturer, source, pid, volatility_probe)
            if probe is not None:
                cur_rgb = load_image(current.image_path,
                                     max_edge=self.config.max_image_edge).rgb
                probe_rgb = load_image(probe.image_path,
                                       max_edge=self.config.max_image_edge).rgb
                dyn = detect_dynamic_regions(cur_rgb, probe_rgb)
                if dyn:
                    spec.extend(dyn)
                    log_event(self.log, "dynamic_regions_masked", page_id=pid,
                              count=len(dyn))
        return spec

    def _volatility_probe(self, capturer: Capturer, source: str, pid: str,
                          volatility_probe: str | None) -> CaptureResult | None:
        """Get a second same-state capture for volatility detection, or None."""
        if volatility_probe is not None:
            # Static backend: caller supplies a second instant of the same state.
            try:
                from .capture import StaticCapturer
                out = self.store._dir(pid) / "captures" / "probe.png"
                return StaticCapturer().capture(volatility_probe, out)
            except CaptureError as exc:
                log_event(self.log, "volatility_probe_failed", page_id=pid,
                          error=str(exc))
                return None
        if capturer.backend == "playwright":
            # Live backend: just capture the same URL a moment later.
            try:
                return self._capture(capturer, source, pid, "probe")
            except CaptureError:
                return None
        return None  # static with no probe — nothing volatile to learn

    def _materialize(self, pid: str, baseline_path: str, current_path: str,
                     masks: MaskSpec) -> tuple[str, str]:
        """Return (baseline_path, current_path) to feed compare(), masking if needed."""
        if not masks:
            return baseline_path, current_path
        work = self.store._dir(pid) / "work"
        base_rgb = load_image(baseline_path, max_edge=self.config.max_image_edge).rgb
        curr_rgb = load_image(current_path, max_edge=self.config.max_image_edge).rgb
        mb = write_masked_png(base_rgb, masks.regions, work / "baseline.masked.png")
        mc = write_masked_png(curr_rgb, masks.regions, work / "current.masked.png")
        return mb, mc

    @staticmethod
    def _message(status: MonitorStatus, report, masks: MaskSpec) -> str:
        masknote = (f" {len(masks)} region(s) auto-masked as volatile/configured."
                    if masks else "")
        if status is MonitorStatus.REGRESSION_DETECTED:
            return (f"Regression vs baseline: {report.verdict.summary}{masknote}")
        return (f"No regression vs baseline. {report.verdict.summary}{masknote}")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
