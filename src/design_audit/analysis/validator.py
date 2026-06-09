"""Pass 2 — the anti-hallucination gate.

Each proposed finding is re-examined against the same image by a skeptical
prompt whose only goal is to refute. Findings that cannot be verified are
removed and recorded as rejections (so the agent can *show* what it caught).
"""

from __future__ import annotations

import json
import logging

from ..image_loader import LoadedImage
from ..logging_setup import log_event
from ..models.base import VisionModel
from ..schema import Finding, RejectedFinding, VerificationMethod
from .prompts import VALIDATOR_SYSTEM, VALIDATOR_USER


def _findings_for_prompt(findings: list[Finding]) -> str:
    slim = [
        {
            "index": i,
            "principle": f.principle.value,
            "title": f.title,
            "location": f.location,
            "claimed_confidence": f.confidence,
        }
        for i, f in enumerate(findings)
    ]
    return json.dumps(slim, ensure_ascii=False, indent=2)


def validate(model: VisionModel, img: LoadedImage, findings: list[Finding], *,
             logger: logging.Logger | None = None
             ) -> tuple[list[Finding], list[RejectedFinding]]:
    """Return (kept_findings, rejected_findings).

    Findings that are pixel-measured (already proven by math) bypass the LLM gate
    — you do not ask an LLM to overrule arithmetic.
    """
    if not findings:
        return [], []

    # Math-proven findings are trusted outright.
    proven = [f for f in findings if f.verification is VerificationMethod.PIXEL_MEASURED]
    to_check = [f for f in findings if f.verification is not VerificationMethod.PIXEL_MEASURED]

    if not to_check:
        return proven, []

    user = VALIDATOR_USER.format(
        width=img.width, height=img.height,
        findings_json=_findings_for_prompt(to_check),
    )
    raw = model.complete(system=VALIDATOR_SYSTEM, user_text=user, image=img)
    data = VisionModel.parse_json(raw)
    verdicts = data.get("verdicts", []) if isinstance(data, dict) else []

    verdict_by_index = {}
    for v in verdicts:
        try:
            verdict_by_index[int(v["index"])] = v
        except (KeyError, ValueError, TypeError):
            continue

    kept: list[Finding] = list(proven)
    rejected: list[RejectedFinding] = []

    for i, f in enumerate(to_check):
        verdict = verdict_by_index.get(i)
        # No verdict returned for a finding -> fail closed (drop it). A missing
        # verdict is treated as "unverified", never as silent approval.
        if verdict is None:
            rejected.append(RejectedFinding(
                title=f.title, principle=f.principle,
                reason="no verification verdict returned; dropped to stay safe",
            ))
            continue

        if verdict.get("verified") is True:
            corrected = verdict.get("corrected_confidence", f.confidence)
            try:
                corrected = int(max(0, min(100, int(corrected))))
            except (ValueError, TypeError):
                corrected = f.confidence
            kept.append(f.model_copy(update={
                "verification": VerificationMethod.LLM_CONFIRMED,
                "confidence": corrected,
            }))
        else:
            rejected.append(RejectedFinding(
                title=f.title, principle=f.principle,
                reason=str(verdict.get("reason", "not verifiable in the image")),
            ))

    if logger:
        log_event(logger, "validation_complete", kept=len(kept),
                  rejected=len(rejected), pixel_proven=len(proven))
    return kept, rejected
