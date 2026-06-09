"""The data contract for the whole agent.

Every finding that leaves the agent is a validated `Finding`. Pydantic guarantees
the structured-JSON requirement: malformed or out-of-range output cannot escape.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field, field_validator


class Principle(str, Enum):
    """The five design principles the agent audits against."""

    VISUAL_HIERARCHY = "Visual Hierarchy"
    CONTRAST = "Contrast (WCAG AA)"
    SPACING = "Spacing"
    ALIGNMENT = "Alignment"
    CONSISTENCY = "Consistency"


class Severity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class VerificationMethod(str, Enum):
    """How a finding's evidence was established — the trust signal."""

    PIXEL_MEASURED = "pixel_measured"   # backed by real CV/WCAG math (strongest)
    LLM_CONFIRMED = "llm_confirmed"     # survived the second validation pass
    LLM_PROPOSED = "llm_proposed"       # first-pass only (weakest)


class BoundingBox(BaseModel):
    """Region of the image a finding refers to, in pixels (top-left origin)."""

    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)


class Finding(BaseModel):
    """A single, evidence-backed design issue."""

    principle: Principle
    title: str = Field(min_length=1, description="One-line specific summary.")
    location: str = Field(min_length=1, description="Where on the page, in words.")
    severity: Severity
    user_impact: str = Field(min_length=1, description="Why it matters to users.")
    recommendation: str = Field(min_length=1, description="Specific, actionable fix.")
    confidence: int = Field(ge=0, le=100)
    evidence: str = Field(min_length=1, description="What in the image proves this.")
    verification: VerificationMethod = VerificationMethod.LLM_PROPOSED
    bbox: BoundingBox | None = None
    measured: dict | None = Field(
        default=None,
        description="Hard numbers from the CV layer, e.g. {'contrast_ratio': 2.1}.",
    )

    @field_validator("title", "location", "user_impact", "recommendation", "evidence")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class RejectedFinding(BaseModel):
    """A proposed finding the agent threw out — surfaced, not hidden.

    Showing these is a feature: it proves the agent catches its own hallucinations.
    """

    title: str
    principle: Principle | None = None
    reason: str = Field(description="Why it was rejected (e.g. not visible in image).")


class ImageMeta(BaseModel):
    path: str
    format: str
    width: int
    height: int


# ── Level 2: Before/After regression analysis ──────────────────────────────
class ChangeDirection(str, Enum):
    IMPROVEMENT = "improvement"
    REGRESSION = "regression"
    NEUTRAL = "neutral"


class DiffFinding(BaseModel):
    """A single detected difference between baseline and current screenshots."""

    title: str = Field(min_length=1, description="What changed, specifically.")
    principle: Principle | None = None  # which design principle it touches, if any
    location: str = Field(min_length=1, description="Where the change appears.")
    direction: ChangeDirection
    severity: Severity = Severity.INFO  # meaningful mainly for regressions
    user_impact: str = Field(min_length=1, description="UX impact of the change.")
    reasoning: str = Field(min_length=1, description="Why it's improvement/regression/neutral.")
    confidence: int = Field(ge=0, le=100)
    is_accessibility_regression: bool = False
    verification: VerificationMethod = VerificationMethod.LLM_PROPOSED
    bbox: BoundingBox | None = None
    measured: dict | None = Field(
        default=None,
        description="Hard before/after numbers, e.g. "
                    "{'contrast_before': 8.6, 'contrast_after': 2.0}.",
    )

    @field_validator("title", "location", "user_impact", "reasoning")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class OverallVerdict(BaseModel):
    """Net assessment across all detected differences."""

    net: ChangeDirection
    improvements: int = 0
    regressions: int = 0
    neutral: int = 0
    accessibility_regressions: int = 0
    summary: str = ""


class RegressionReport(BaseModel):
    """The complete result of comparing two screenshots (Level 2)."""

    baseline: ImageMeta
    current: ImageMeta
    findings: list[DiffFinding] = Field(default_factory=list)
    rejected: list[RejectedFinding] = Field(default_factory=list)
    verdict: OverallVerdict
    model_used: str = ""
    annotated_image_path: str | None = None
    pixel_diff_percent: float | None = None
    generated_at: str = ""

    @property
    def has_accessibility_regression(self) -> bool:
        return any(f.is_accessibility_regression for f in self.findings)


# ── Level 3: Autonomous regression monitoring ──────────────────────────────
class MonitorStatus(str, Enum):
    """Outcome of checking one page against its stored baseline."""

    BASELINE_ESTABLISHED = "baseline_established"  # first sight — baseline saved
    PASS = "pass"                                  # no regression vs baseline
    REGRESSION_DETECTED = "regression_detected"    # a regression was measured
    ERROR = "error"                                # capture/compare failed


class MaskedRegion(BaseModel):
    """A region excluded from comparison so volatile content can't fake a regression."""

    bbox: BoundingBox
    reason: str = Field(description="Why it was masked, e.g. 'configured' or "
                                    "'dynamic_auto' (detected as volatile).")


class PageCheckResult(BaseModel):
    """The result of one autonomous check of a single page."""

    page_id: str
    source: str                       # URL or image path that was captured
    status: MonitorStatus
    captured_at: str = ""
    baseline_version: int | None = None
    masked_regions: list[MaskedRegion] = Field(default_factory=list)
    regression: RegressionReport | None = None  # full Level 2 report when compared
    message: str = ""
    capture_backend: str = ""         # "playwright" | "static"

    @property
    def is_regression(self) -> bool:
        return self.status is MonitorStatus.REGRESSION_DETECTED


class MonitorRun(BaseModel):
    """The result of one monitoring sweep across one or more pages (Level 3)."""

    results: list[PageCheckResult] = Field(default_factory=list)
    store_path: str = ""
    model_used: str = ""
    generated_at: str = ""

    @property
    def pages_checked(self) -> int:
        return len(self.results)

    @property
    def regressions(self) -> int:
        return sum(1 for r in self.results
                   if r.status is MonitorStatus.REGRESSION_DETECTED)

    @property
    def passed(self) -> int:
        return sum(1 for r in self.results if r.status is MonitorStatus.PASS)

    @property
    def baselines_established(self) -> int:
        return sum(1 for r in self.results
                   if r.status is MonitorStatus.BASELINE_ESTABLISHED)

    @property
    def errors(self) -> int:
        return sum(1 for r in self.results if r.status is MonitorStatus.ERROR)

    @property
    def has_regression(self) -> bool:
        return self.regressions > 0


class AuditReport(BaseModel):
    """The complete result of auditing one screenshot."""

    image: ImageMeta
    findings: list[Finding] = Field(default_factory=list)
    rejected: list[RejectedFinding] = Field(default_factory=list)
    summary: str = ""
    model_used: str = ""
    annotated_image_path: str | None = None
    generated_at: str = ""

    # ── convenience rollups ────────────────────────────────────────────────
    @property
    def severity_counts(self) -> dict[str, int]:
        counts = {s.value: 0 for s in Severity}
        for f in self.findings:
            counts[f.severity.value] += 1
        return counts

    @property
    def has_critical(self) -> bool:
        return any(f.severity is Severity.CRITICAL for f in self.findings)
