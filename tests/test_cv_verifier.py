"""The signature feature: pixels must confirm real issues and refute fake ones."""

from design_audit.analysis.cv_verifier import measure_contrast, verify_finding
from design_audit.schema import (
    BoundingBox,
    Finding,
    Principle,
    Severity,
    VerificationMethod,
)
from conftest import make_image_with_text_block


def _contrast_finding(bbox: BoundingBox) -> Finding:
    return Finding(
        principle=Principle.CONTRAST, title="Low contrast text",
        location="text block", severity=Severity.HIGH,
        user_impact="hard to read", recommendation="darken text",
        confidence=70, evidence="looks light", bbox=bbox,
    )


def test_measures_low_contrast_pair():
    # Light gray text (#AAAAAA) on white -> should fail AA.
    img = make_image_with_text_block(fg=(170, 170, 170), bg=(255, 255, 255))
    m = measure_contrast(img.rgb, BoundingBox(x=20, y=40, width=160, height=40))
    assert m is not None
    assert m.passes_aa is False
    assert m.ratio < 4.5


def test_confirms_and_upgrades_real_contrast_failure():
    img = make_image_with_text_block(fg=(170, 170, 170), bg=(255, 255, 255))
    finding = _contrast_finding(BoundingBox(x=20, y=40, width=160, height=40))
    outcome = verify_finding(finding, img.rgb)
    assert outcome.keep is True
    assert outcome.finding.verification is VerificationMethod.PIXEL_MEASURED
    assert outcome.finding.measured["contrast_ratio"] < 4.5
    assert outcome.finding.confidence >= 97


def test_refutes_false_contrast_claim():
    # Black text on white passes AA easily; an LLM claim of low contrast is wrong.
    img = make_image_with_text_block(fg=(0, 0, 0), bg=(255, 255, 255))
    finding = _contrast_finding(BoundingBox(x=20, y=40, width=160, height=40))
    outcome = verify_finding(finding, img.rgb)
    assert outcome.keep is False
    assert "refuted" in outcome.note


def test_non_contrast_finding_passes_through():
    img = make_image_with_text_block(fg=(0, 0, 0), bg=(255, 255, 255))
    finding = Finding(
        principle=Principle.SPACING, title="cramped", location="form",
        severity=Severity.LOW, user_impact="x", recommendation="y",
        confidence=60, evidence="z", bbox=BoundingBox(x=1, y=1, width=5, height=5),
    )
    outcome = verify_finding(finding, img.rgb)
    assert outcome.keep is True
    assert outcome.finding.verification is VerificationMethod.LLM_PROPOSED
