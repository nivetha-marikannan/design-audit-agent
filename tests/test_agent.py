"""End-to-end agent logic with a mocked model: verification, rejection, thresholds."""

from design_audit.agent import DesignAuditAgent
from design_audit.schema import VerificationMethod
from conftest import FakeVisionModel, make_image_with_text_block


def _run(config, analyze_response, validate_response, image):
    model = FakeVisionModel(analyze_response, validate_response)
    agent = DesignAuditAgent(model=model, config=config)
    # Patch load_image so the agent uses our in-memory image.
    import design_audit.agent as agent_mod
    original = agent_mod.load_image
    agent_mod.load_image = lambda *a, **k: image
    try:
        return agent.audit("<memory>")
    finally:
        agent_mod.load_image = original


def test_pixel_measured_contrast_bypasses_llm_and_is_kept(config):
    img = make_image_with_text_block(fg=(170, 170, 170), bg=(255, 255, 255))
    analyze = {"findings": [{
        "principle": "Contrast (WCAG AA)", "title": "Low contrast subtitle",
        "location": "subtitle", "severity": "high",
        "user_impact": "unreadable", "recommendation": "darken",
        "confidence": 65, "evidence": "looks light",
        "bbox": {"x": 20, "y": 40, "width": 160, "height": 40},
    }]}
    # Even if the LLM validator tried to reject it, math wins.
    validate = {"verdicts": [{"index": 0, "verified": False, "reason": "unsure"}]}
    report = _run(config, analyze, validate, img)

    assert len(report.findings) == 1
    f = report.findings[0]
    assert f.verification is VerificationMethod.PIXEL_MEASURED
    assert f.measured["contrast_ratio"] < 4.5


def test_hallucinated_finding_is_rejected(config):
    img = make_image_with_text_block(fg=(0, 0, 0), bg=(255, 255, 255))
    analyze = {"findings": [{
        "principle": "Visual Hierarchy", "title": "Logo competes with CTA",
        "location": "top-left logo", "severity": "medium",
        "user_impact": "confusing", "recommendation": "shrink logo",
        "confidence": 80, "evidence": "the logo is large",
    }]}
    # Validator says it's not visible -> must be rejected, not reported.
    validate = {"verdicts": [{"index": 0, "verified": False,
                              "reason": "no logo present in the image"}]}
    report = _run(config, analyze, validate, img)

    assert len(report.findings) == 0
    assert len(report.rejected) == 1
    assert "no logo" in report.rejected[0].reason


def test_low_confidence_finding_dropped_by_threshold(config):
    img = make_image_with_text_block(fg=(0, 0, 0), bg=(255, 255, 255))
    analyze = {"findings": [{
        "principle": "Spacing", "title": "Slightly tight gap",
        "location": "between fields", "severity": "low",
        "user_impact": "minor", "recommendation": "add 8px",
        "confidence": 30, "evidence": "fields close together",
    }]}
    validate = {"verdicts": [{"index": 0, "verified": True,
                              "corrected_confidence": 30, "reason": "ok"}]}
    report = _run(config, analyze, validate, img)
    assert len(report.findings) == 0
    assert any("threshold" in r.reason for r in report.rejected)


def test_clean_image_produces_no_invented_findings(config):
    img = make_image_with_text_block(fg=(0, 0, 0), bg=(255, 255, 255))
    analyze = {"findings": []}
    validate = {"verdicts": []}
    report = _run(config, analyze, validate, img)
    assert report.findings == []
    assert "No design issues" in report.summary
