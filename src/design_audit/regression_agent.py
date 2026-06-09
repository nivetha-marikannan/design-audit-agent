"""Level 2 orchestrator — Before/After Regression Analysis.

Pipeline:  load(baseline, current) -> compare (LLM pass 1)
           -> pixel-verify each diff (CV: contrast delta on the change region)
           -> validate (LLM pass 2) -> verdict -> annotate -> report

Reuses the Level 1 philosophy: the LLM proposes differences; the pixel math
decides accessibility regressions (contrast drops) with measured before/after
numbers, and a skeptical pass drops hallucinated diffs.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

from .analysis import comparator
from .analysis.diff_engine import (
    compute_pixel_diff,
    is_accessibility_contrast_regression,
    measure_contrast_delta,
)
from .annotator import annotate_diff
from .config import Config, load_config
from .image_loader import LoadedImage, load_image
from .logging_setup import get_logger, log_event
from .models.base import VisionModel
from .models.factory import build_model
from .schema import (
    ChangeDirection,
    DiffFinding,
    ImageMeta,
    OverallVerdict,
    RegressionReport,
    RejectedFinding,
    Severity,
    VerificationMethod,
)

# Severity ranking used to order regressions first, worst at the top.
_SEV_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
_DIR_ORDER = {"regression": 0, "neutral": 1, "improvement": 2}


class RegressionAuditAgent:
    def __init__(self, model: VisionModel, config: Config,
                 logger: logging.Logger | None = None):
        self.model = model
        self.config = config
        self.log = logger or get_logger()

    @classmethod
    def from_config(cls, config: Config | None = None, *,
                    logger: logging.Logger | None = None) -> "RegressionAuditAgent":
        cfg = config or load_config()
        return cls(model=build_model(cfg), config=cfg, logger=logger)

    # ── main entry point ─────────────────────────────────────────────────────
    def compare(self, baseline_path: str | Path, current_path: str | Path, *,
                annotate_to: str | Path | None = None) -> RegressionReport:
        log_event(self.log, "regression_started", baseline=str(baseline_path),
                  current=str(current_path), model=self.model.name)

        baseline = load_image(baseline_path, max_edge=self.config.max_image_edge)
        current = load_image(current_path, max_edge=self.config.max_image_edge)

        # CV pixel diff — global change signal + where things changed.
        pixel = compute_pixel_diff(baseline.rgb, current.rgb)
        log_event(self.log, "pixel_diff", changed_percent=pixel.changed_percent,
                  regions=len(pixel.regions), size_mismatch=pixel.size_mismatch)

        # Pass 1 — LLM proposes differences.
        proposed = comparator.compare(self.model, baseline, current, logger=self.log)

        # Pixel-verify accessibility (contrast) claims with measured deltas.
        proposed = self._pixel_verify_contrast(baseline, current, proposed)

        # Pass 2 — skeptical validation of everything not pixel-proven.
        kept, rejected = comparator.validate_diffs(
            self.model, baseline, current, proposed, logger=self.log)

        kept = self._rank(kept)
        verdict = self._build_verdict(kept)

        annotated_path = None
        if annotate_to is not None:
            annotated_path = annotate_diff(current, kept, annotate_to)
            if annotated_path:
                log_event(self.log, "annotated_image_written", path=annotated_path)

        report = RegressionReport(
            baseline=ImageMeta(path=baseline.path, format=baseline.pil_format,
                               width=baseline.width, height=baseline.height),
            current=ImageMeta(path=current.path, format=current.pil_format,
                              width=current.width, height=current.height),
            findings=kept,
            rejected=rejected,
            verdict=verdict,
            model_used=self.model.name,
            annotated_image_path=annotated_path,
            pixel_diff_percent=pixel.changed_percent,
            generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )
        log_event(self.log, "regression_complete", findings=len(kept),
                  rejected=len(rejected), net=verdict.net.value)
        return report

    # ── internals ────────────────────────────────────────────────────────────
    def _pixel_verify_contrast(self, baseline: LoadedImage, current: LoadedImage,
                               findings: list[DiffFinding]) -> list[DiffFinding]:
        """For diffs that touch a region, measure contrast before/after and, when
        a real drop is found, upgrade the finding to a measured accessibility
        regression. Math overrides the LLM's direction guess."""
        out: list[DiffFinding] = []
        for f in findings:
            if f.bbox is None:
                out.append(f)
                continue
            delta = measure_contrast_delta(baseline.rgb, current.rgb, f.bbox)
            if delta is None:
                out.append(f)
                continue

            if is_accessibility_contrast_regression(delta):
                out.append(f.model_copy(update={
                    "direction": ChangeDirection.REGRESSION,
                    "is_accessibility_regression": True,
                    "verification": VerificationMethod.PIXEL_MEASURED,
                    "severity": (Severity.CRITICAL if delta.became_failing
                                 else max(f.severity, Severity.HIGH, key=lambda s: -_SEV_ORDER[s.value])),
                    "confidence": max(f.confidence, 97),
                    "reasoning": (
                        f"Measured contrast fell from {delta.before}:1 to "
                        f"{delta.after}:1 in this region — below the WCAG AA "
                        f"4.5:1 minimum. Objective accessibility regression."
                    ),
                    "measured": {
                        "contrast_before": delta.before,
                        "contrast_after": delta.after,
                        "wcag_aa_threshold": 4.5,
                    },
                }))
                log_event(self.log, "contrast_regression_measured", title=f.title,
                          before=delta.before, after=delta.after)
            elif delta.after - delta.before >= 0.3 and not delta.before_passes_aa \
                    and delta.after_passes_aa:
                # Contrast measurably improved across the AA line.
                out.append(f.model_copy(update={
                    "direction": ChangeDirection.IMPROVEMENT,
                    "verification": VerificationMethod.PIXEL_MEASURED,
                    "confidence": max(f.confidence, 97),
                    "reasoning": (
                        f"Measured contrast rose from {delta.before}:1 to "
                        f"{delta.after}:1, now meeting WCAG AA. Objective improvement."
                    ),
                    "measured": {
                        "contrast_before": delta.before,
                        "contrast_after": delta.after,
                        "wcag_aa_threshold": 4.5,
                    },
                }))
            else:
                out.append(f)
        return out

    @staticmethod
    def _rank(findings: list[DiffFinding]) -> list[DiffFinding]:
        return sorted(findings, key=lambda f: (
            _DIR_ORDER[f.direction.value],
            _SEV_ORDER[f.severity.value],
            -f.confidence,
        ))

    @staticmethod
    def _build_verdict(findings: list[DiffFinding]) -> OverallVerdict:
        imp = sum(1 for f in findings if f.direction is ChangeDirection.IMPROVEMENT)
        reg = sum(1 for f in findings if f.direction is ChangeDirection.REGRESSION)
        neu = sum(1 for f in findings if f.direction is ChangeDirection.NEUTRAL)
        a11y = sum(1 for f in findings if f.is_accessibility_regression)

        # Any accessibility regression dominates the verdict — it's not a wash.
        if a11y > 0 or reg > imp:
            net = ChangeDirection.REGRESSION
        elif imp > reg:
            net = ChangeDirection.IMPROVEMENT
        else:
            net = ChangeDirection.NEUTRAL

        parts = [f"{imp} improvement(s), {reg} regression(s), {neu} neutral"]
        if a11y:
            parts.append(f"{a11y} accessibility regression(s) — these take priority")
        if net is ChangeDirection.REGRESSION:
            parts.append("Net effect: the change DEGRADES the design.")
        elif net is ChangeDirection.IMPROVEMENT:
            parts.append("Net effect: the change IMPROVES the design.")
        else:
            parts.append("Net effect: roughly neutral.")
        return OverallVerdict(net=net, improvements=imp, regressions=reg,
                              neutral=neu, accessibility_regressions=a11y,
                              summary=" ".join(parts))
