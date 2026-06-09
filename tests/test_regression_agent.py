"""End-to-end Level 2 logic with a mocked model: contrast-regression measurement,
direction correction, hallucination rejection, and verdict aggregation."""

from design_audit.regression_agent import RegressionAuditAgent
from design_audit.schema import ChangeDirection, VerificationMethod
from conftest import FakeVisionModel, make_image_with_text_block


def _run(config, compare_response, validate_response, baseline, current):
    model = FakeVisionModel(compare_response, validate_response)
    agent = RegressionAuditAgent(model=model, config=config)
    import design_audit.regression_agent as mod
    original = mod.load_image
    seq = iter([baseline, current])
    mod.load_image = lambda *a, **k: next(seq)
    try:
        return agent.compare("<baseline>", "<current>")
    finally:
        mod.load_image = original


def test_contrast_drop_becomes_measured_accessibility_regression(config):
    base = make_image_with_text_block(fg=(0, 0, 0), bg=(255, 255, 255))      # 21:1
    curr = make_image_with_text_block(fg=(200, 200, 200), bg=(255, 255, 255))  # ~1.6:1
    # LLM only calls it "neutral"; the pixels must override to a regression.
    compare = {"differences": [{
        "title": "Subtitle color changed", "principle": "Contrast (WCAG AA)",
        "location": "subtitle", "direction": "neutral", "severity": "low",
        "user_impact": "looks lighter", "reasoning": "color shifted",
        "confidence": 50, "is_accessibility_regression": False,
        "bbox": {"x": 20, "y": 40, "width": 160, "height": 40},
    }]}
    validate = {"verdicts": [{"index": 0, "verified": True}]}
    report = _run(config, compare, validate, base, curr)

    assert len(report.findings) == 1
    f = report.findings[0]
    assert f.direction is ChangeDirection.REGRESSION
    assert f.is_accessibility_regression is True
    assert f.verification is VerificationMethod.PIXEL_MEASURED
    assert f.measured["contrast_before"] > f.measured["contrast_after"]
    assert report.verdict.net is ChangeDirection.REGRESSION
    assert report.verdict.accessibility_regressions == 1


def test_hallucinated_difference_is_rejected(config):
    img = make_image_with_text_block(fg=(0, 0, 0), bg=(255, 255, 255))
    compare = {"differences": [{
        "title": "Logo moved", "location": "top-left", "direction": "regression",
        "severity": "high", "user_impact": "confusing", "reasoning": "logo shifted",
        "confidence": 70, "bbox": {"x": 1, "y": 1, "width": 10, "height": 10},
    }]}
    # No real diff there; validator refutes it.
    validate = {"verdicts": [{"index": 0, "verified": False,
                              "reason": "images identical in that region"}]}
    report = _run(config, compare, validate, img, img)
    assert report.findings == []
    assert len(report.rejected) == 1
    assert "identical" in report.rejected[0].reason


def test_verdict_improvement_when_more_improvements(config):
    img = make_image_with_text_block(fg=(0, 0, 0), bg=(255, 255, 255))
    compare = {"differences": [
        {"title": "Better CTA", "location": "btn", "direction": "improvement",
         "severity": "info", "user_impact": "clearer", "reasoning": "stronger",
         "confidence": 80},
        {"title": "Nicer spacing", "location": "form", "direction": "improvement",
         "severity": "info", "user_impact": "cleaner", "reasoning": "roomier",
         "confidence": 75},
    ]}
    validate = {"verdicts": [
        {"index": 0, "verified": True}, {"index": 1, "verified": True},
    ]}
    report = _run(config, compare, validate, img, img)
    assert report.verdict.net is ChangeDirection.IMPROVEMENT
    assert report.verdict.improvements == 2
