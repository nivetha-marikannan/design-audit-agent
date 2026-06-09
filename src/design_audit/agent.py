"""The agent orchestrator — the decision-making core.

Pipeline:  load -> analyze (pass 1) -> pixel-verify (CV) -> validate (pass 2)
           -> threshold -> rank -> annotate -> report

Embodies the five required agent traits:
  * Make decisions  — confidence thresholds, pixel-vs-LLM precedence, drop logic
  * Validate        — CV verification + the skeptical second pass
  * Fail clearly    — typed errors with actionable messages, nothing swallowed
  * Guard rails     — only the five principles, only what is visible
  * Observable      — every step emits a structured log event
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

from .analysis import analyzer, validator
from .analysis.cv_verifier import verify_finding
from .annotator import annotate
from .config import Config, load_config
from .image_loader import LoadedImage, load_image
from .logging_setup import get_logger, log_event
from .models.base import VisionModel
from .models.factory import build_model
from .report import sort_findings
from .schema import (
    AuditReport,
    Finding,
    ImageMeta,
    RejectedFinding,
    VerificationMethod,
)


class DesignAuditAgent:
    def __init__(self, model: VisionModel, config: Config,
                 logger: logging.Logger | None = None):
        self.model = model
        self.config = config
        self.log = logger or get_logger()

    # ── factory ────────────────────────────────────────────────────────────
    @classmethod
    def from_config(cls, config: Config | None = None, *,
                    logger: logging.Logger | None = None) -> "DesignAuditAgent":
        cfg = config or load_config()
        return cls(model=build_model(cfg), config=cfg, logger=logger)

    # ── main entry point ─────────────────────────────────────────────────────
    def audit(self, image_path: str | Path, *,
              annotate_to: str | Path | None = None) -> AuditReport:
        """Run a full single-screenshot audit and return a structured report."""
        log_event(self.log, "audit_started", image=str(image_path),
                  provider=self.config.provider, model=self.model.name)

        img = load_image(image_path, max_edge=self.config.max_image_edge)
        log_event(self.log, "image_loaded", width=img.width, height=img.height,
                  format=img.pil_format, downscaled=img.downscaled)

        # Pass 1 — propose.
        proposed = analyzer.analyze(
            self.model, img, passes=self.config.consistency_passes, logger=self.log
        )

        # CV verification — let arithmetic override opinion where possible.
        cv_verified, cv_rejected = self._pixel_verify(img, proposed)

        # Pass 2 — skeptical LLM gate for everything not already pixel-proven.
        kept, llm_rejected = validator.validate(
            self.model, img, cv_verified, logger=self.log
        )

        # Decision: enforce the confidence floor.
        final, low_conf_rejected = self._apply_threshold(kept)

        all_rejected = cv_rejected + llm_rejected + low_conf_rejected
        final = sort_findings(final)

        annotated_path = None
        if annotate_to is not None:
            annotated_path = annotate(img, final, annotate_to)
            if annotated_path:
                log_event(self.log, "annotated_image_written", path=annotated_path)

        report = AuditReport(
            image=ImageMeta(path=img.path, format=img.pil_format,
                            width=img.width, height=img.height),
            findings=final,
            rejected=all_rejected,
            summary=self._summarize(final, all_rejected),
            model_used=self.model.name,
            annotated_image_path=annotated_path,
            generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )
        log_event(self.log, "audit_complete", findings=len(final),
                  rejected=len(all_rejected), has_critical=report.has_critical)
        return report

    # ── internals ────────────────────────────────────────────────────────────
    def _pixel_verify(self, img: LoadedImage, findings: list[Finding]
                      ) -> tuple[list[Finding], list[RejectedFinding]]:
        kept: list[Finding] = []
        rejected: list[RejectedFinding] = []
        for f in findings:
            outcome = verify_finding(f, img.rgb)
            if outcome.keep:
                kept.append(outcome.finding)
                if outcome.finding.verification is VerificationMethod.PIXEL_MEASURED:
                    log_event(self.log, "pixel_confirmed", title=f.title,
                              note=outcome.note)
            else:
                rejected.append(RejectedFinding(
                    title=f.title, principle=f.principle, reason=outcome.note,
                ))
                log_event(self.log, "pixel_refuted", title=f.title,
                          note=outcome.note)
        return kept, rejected

    def _apply_threshold(self, findings: list[Finding]
                         ) -> tuple[list[Finding], list[RejectedFinding]]:
        keep, drop = [], []
        for f in findings:
            # Pixel-measured findings bypass the floor — math is authoritative.
            if (f.verification is VerificationMethod.PIXEL_MEASURED
                    or f.confidence >= self.config.min_confidence):
                keep.append(f)
            else:
                drop.append(RejectedFinding(
                    title=f.title, principle=f.principle,
                    reason=(f"confidence {f.confidence}% below threshold "
                            f"{self.config.min_confidence}%"),
                ))
        return keep, drop

    @staticmethod
    def _summarize(findings: list[Finding], rejected: list[RejectedFinding]) -> str:
        if not findings:
            base = "No design issues detected with sufficient confidence."
        else:
            crit = sum(1 for f in findings if f.severity.value == "critical")
            high = sum(1 for f in findings if f.severity.value == "high")
            base = (f"{len(findings)} issue(s) found "
                    f"({crit} critical, {high} high).")
        if rejected:
            base += f" {len(rejected)} proposed finding(s) rejected during verification."
        return base
