"""Pass 1 — propose design findings from the screenshot.

This pass is intentionally generative: it casts a wide net. Precision is the job
of the downstream validation (pass 2) and pixel verification, not this stage.
Supports self-consistency: run N times and keep findings that recur, which makes
confidence reflect *real* agreement rather than a single sample.
"""

from __future__ import annotations

import logging

from ..image_loader import LoadedImage
from ..logging_setup import log_event
from ..models.base import VisionModel
from ..schema import BoundingBox, Finding, Principle, Severity, VerificationMethod
from .prompts import ANALYZER_SYSTEM, ANALYZER_USER


def _coerce_finding(raw: dict, img: LoadedImage) -> Finding | None:
    """Turn one raw LLM dict into a validated Finding, clamping a bbox to bounds."""
    try:
        principle = Principle(raw["principle"])
        severity = Severity(str(raw["severity"]).lower())
    except (KeyError, ValueError):
        return None

    bbox = None
    raw_bbox = raw.get("bbox")
    if isinstance(raw_bbox, dict):
        try:
            x = max(0, min(int(raw_bbox["x"]), img.width - 1))
            y = max(0, min(int(raw_bbox["y"]), img.height - 1))
            w = max(1, min(int(raw_bbox["width"]), img.width - x))
            h = max(1, min(int(raw_bbox["height"]), img.height - y))
            bbox = BoundingBox(x=x, y=y, width=w, height=h)
        except (KeyError, ValueError, TypeError):
            bbox = None

    try:
        return Finding(
            principle=principle,
            title=str(raw.get("title") or raw.get("issue") or "Design issue"),
            location=str(raw.get("location", "unspecified")),
            severity=severity,
            user_impact=str(raw.get("user_impact", "")) or "Affects usability.",
            recommendation=str(raw.get("recommendation", "")) or "Review and adjust.",
            confidence=int(max(0, min(100, int(raw.get("confidence", 60))))),
            evidence=str(raw.get("evidence", "")) or "Visible in the screenshot.",
            verification=VerificationMethod.LLM_PROPOSED,
            bbox=bbox,
        )
    except Exception:  # malformed beyond repair — skip rather than crash
        return None


def _finding_key(f: Finding) -> tuple[str, str]:
    """Coarse identity used to merge equivalent findings across passes."""
    return (f.principle.value, f.location.strip().lower()[:60])


def analyze(model: VisionModel, img: LoadedImage, *, passes: int = 1,
            logger: logging.Logger | None = None) -> list[Finding]:
    """Run pass 1 (optionally N times for self-consistency) and merge results."""
    user = ANALYZER_USER.format(width=img.width, height=img.height)

    merged: dict[tuple[str, str], Finding] = {}
    seen_counts: dict[tuple[str, str], int] = {}

    for i in range(max(1, passes)):
        raw = model.complete(system=ANALYZER_SYSTEM, user_text=user, image=img)
        data = VisionModel.parse_json(raw)
        items = data.get("findings", []) if isinstance(data, dict) else []
        if logger:
            log_event(logger, "analyze_pass_complete", pass_index=i,
                      raw_findings=len(items))
        for item in items:
            f = _coerce_finding(item, img)
            if f is None:
                continue
            key = _finding_key(f)
            seen_counts[key] = seen_counts.get(key, 0) + 1
            # Keep the highest-confidence variant of each merged finding.
            if key not in merged or f.confidence > merged[key].confidence:
                merged[key] = f

    # Self-consistency: scale confidence by how often a finding recurred.
    results: list[Finding] = []
    for key, f in merged.items():
        if passes > 1:
            agreement = seen_counts[key] / passes
            f = f.model_copy(update={
                "confidence": int(round(f.confidence * (0.5 + 0.5 * agreement)))
            })
        results.append(f)

    if logger:
        log_event(logger, "analyze_merged", unique_findings=len(results),
                  passes=passes)
    return results
