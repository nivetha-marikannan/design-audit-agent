"""Level 2 LLM passes: propose differences (pass 1) and skeptically validate them.

Mirrors the Level 1 analyzer/validator split, but over a pair of images and with
a direction (improvement / regression / neutral) on every finding.
"""

from __future__ import annotations

import json
import logging

from ..image_loader import LoadedImage
from ..logging_setup import log_event
from ..models.base import VisionModel
from ..schema import (
    BoundingBox,
    ChangeDirection,
    DiffFinding,
    Principle,
    RejectedFinding,
    Severity,
    VerificationMethod,
)
from .prompts import (
    COMPARATOR_SYSTEM,
    COMPARATOR_USER,
    DIFF_VALIDATOR_SYSTEM,
    DIFF_VALIDATOR_USER,
)


def _coerce_bbox(raw: dict, w: int, h: int) -> BoundingBox | None:
    if not isinstance(raw, dict):
        return None
    try:
        x = max(0, min(int(raw["x"]), w - 1))
        y = max(0, min(int(raw["y"]), h - 1))
        bw = max(1, min(int(raw["width"]), w - x))
        bh = max(1, min(int(raw["height"]), h - y))
        return BoundingBox(x=x, y=y, width=bw, height=bh)
    except (KeyError, ValueError, TypeError):
        return None


def _coerce_diff(raw: dict, w: int, h: int) -> DiffFinding | None:
    try:
        direction = ChangeDirection(str(raw["direction"]).lower())
    except (KeyError, ValueError):
        return None

    principle = None
    rp = raw.get("principle")
    if rp and str(rp).lower() != "null":
        try:
            principle = Principle(rp)
        except ValueError:
            principle = None

    try:
        severity = Severity(str(raw.get("severity", "info")).lower())
    except ValueError:
        severity = Severity.INFO

    try:
        return DiffFinding(
            title=str(raw.get("title") or "Visual change"),
            principle=principle,
            location=str(raw.get("location", "unspecified")),
            direction=direction,
            severity=severity,
            user_impact=str(raw.get("user_impact", "")) or "Affects the experience.",
            reasoning=str(raw.get("reasoning", "")) or "Visible difference between states.",
            confidence=int(max(0, min(100, int(raw.get("confidence", 60))))),
            is_accessibility_regression=bool(raw.get("is_accessibility_regression", False)),
            verification=VerificationMethod.LLM_PROPOSED,
            bbox=_coerce_bbox(raw.get("bbox"), w, h),
        )
    except Exception:
        return None


def compare(model: VisionModel, baseline: LoadedImage, current: LoadedImage, *,
            logger: logging.Logger | None = None) -> list[DiffFinding]:
    """Pass 1 — propose differences between baseline and current."""
    user = COMPARATOR_USER.format(width=current.width, height=current.height)
    raw = model.generate(system=COMPARATOR_SYSTEM, user_text=user,
                         images=[baseline, current])
    data = VisionModel.parse_json(raw)
    items = data.get("differences", []) if isinstance(data, dict) else []

    results: list[DiffFinding] = []
    for item in items:
        f = _coerce_diff(item, current.width, current.height)
        if f is not None:
            results.append(f)
    if logger:
        log_event(logger, "compare_complete", raw=len(items), parsed=len(results))
    return results


def _slim(findings: list[DiffFinding]) -> str:
    return json.dumps([
        {
            "index": i, "title": f.title, "location": f.location,
            "direction": f.direction.value, "claimed_confidence": f.confidence,
        }
        for i, f in enumerate(findings)
    ], ensure_ascii=False, indent=2)


def validate_diffs(model: VisionModel, baseline: LoadedImage, current: LoadedImage,
                   findings: list[DiffFinding], *, logger: logging.Logger | None = None
                   ) -> tuple[list[DiffFinding], list[RejectedFinding]]:
    """Pass 2 — skeptical re-check. Pixel-measured findings bypass the LLM gate."""
    if not findings:
        return [], []

    proven = [f for f in findings if f.verification is VerificationMethod.PIXEL_MEASURED]
    to_check = [f for f in findings if f.verification is not VerificationMethod.PIXEL_MEASURED]
    if not to_check:
        return proven, []

    user = DIFF_VALIDATOR_USER.format(
        width=current.width, height=current.height, findings_json=_slim(to_check),
    )
    raw = model.generate(system=DIFF_VALIDATOR_SYSTEM, user_text=user,
                         images=[baseline, current])
    data = VisionModel.parse_json(raw)
    verdicts = data.get("verdicts", []) if isinstance(data, dict) else []
    by_index = {}
    for v in verdicts:
        try:
            by_index[int(v["index"])] = v
        except (KeyError, ValueError, TypeError):
            continue

    kept: list[DiffFinding] = list(proven)
    rejected: list[RejectedFinding] = []

    for i, f in enumerate(to_check):
        verdict = by_index.get(i)
        if verdict is None:
            rejected.append(RejectedFinding(
                title=f.title, principle=f.principle,
                reason="no verification verdict returned; dropped to stay safe",
            ))
            continue
        if verdict.get("verified") is True:
            update: dict = {"verification": VerificationMethod.LLM_CONFIRMED}
            cc = verdict.get("corrected_confidence", f.confidence)
            try:
                update["confidence"] = int(max(0, min(100, int(cc))))
            except (ValueError, TypeError):
                pass
            cd = verdict.get("corrected_direction")
            if cd and str(cd).lower() in {d.value for d in ChangeDirection}:
                update["direction"] = ChangeDirection(str(cd).lower())
            kept.append(f.model_copy(update=update))
        else:
            rejected.append(RejectedFinding(
                title=f.title, principle=f.principle,
                reason=str(verdict.get("reason", "not a real difference")),
            ))

    if logger:
        log_event(logger, "diff_validation_complete", kept=len(kept),
                  rejected=len(rejected), pixel_proven=len(proven))
    return kept, rejected
