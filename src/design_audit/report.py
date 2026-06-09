"""Render an AuditReport as machine-readable JSON and a human-readable Markdown digest."""

from __future__ import annotations

import json
from pathlib import Path

from .schema import (
    AuditReport,
    DiffFinding,
    Finding,
    MonitorRun,
    MonitorStatus,
    RegressionReport,
)

_SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
_DIRECTION_ICON = {"regression": "🔻", "improvement": "🔺", "neutral": "▪"}
_STATUS_ICON = {
    "regression_detected": "🔴",
    "pass": "🟢",
    "baseline_established": "🔵",
    "error": "⚠️",
}


def sort_findings(findings: list[Finding]) -> list[Finding]:
    """Highest-impact first: by severity, then by confidence."""
    return sorted(
        findings,
        key=lambda f: (_SEVERITY_ORDER[f.severity.value], -f.confidence),
    )


def to_json(report: AuditReport, *, indent: int = 2) -> str:
    return report.model_dump_json(indent=indent)


def write_json(report: AuditReport, path: str | Path) -> str:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(to_json(report), encoding="utf-8")
    return str(p)


def to_markdown(report: AuditReport) -> str:
    counts = report.severity_counts
    lines: list[str] = []
    lines.append(f"# Design Audit Report — `{Path(report.image.path).name}`")
    lines.append("")
    lines.append(f"- **Image:** {report.image.width}×{report.image.height} "
                 f"{report.image.format}")
    lines.append(f"- **Model:** {report.model_used}")
    lines.append(f"- **Generated:** {report.generated_at}")
    if report.annotated_image_path:
        lines.append(f"- **Annotated image:** `{report.annotated_image_path}`")
    lines.append("")
    lines.append(
        "**Severity totals:** "
        + ", ".join(f"{k}: {counts[k]}" for k in _SEVERITY_ORDER)
    )
    lines.append("")
    lines.append(f"> {report.summary}")
    lines.append("")

    if report.findings:
        lines.append("## Findings")
        for i, f in enumerate(sort_findings(report.findings), start=1):
            lines.append("")
            lines.append(f"### {i}. [{f.severity.value.upper()}] {f.title}")
            lines.append(f"- **Principle:** {f.principle.value}")
            lines.append(f"- **Location:** {f.location}")
            lines.append(f"- **User impact:** {f.user_impact}")
            lines.append(f"- **Recommendation:** {f.recommendation}")
            lines.append(f"- **Confidence:** {f.confidence}%  "
                         f"(_{f.verification.value}_)")
            lines.append(f"- **Evidence:** {f.evidence}")
            if f.measured:
                lines.append(f"- **Measured:** `{json.dumps(f.measured)}`")
    else:
        lines.append("## Findings")
        lines.append("")
        lines.append("_No design issues detected with sufficient confidence._")

    if report.rejected:
        lines.append("")
        lines.append("## Rejected (caught & discarded — anti-hallucination)")
        for r in report.rejected:
            principle = f" ({r.principle.value})" if r.principle else ""
            lines.append(f"- ~~{r.title}~~{principle} — {r.reason}")

    lines.append("")
    return "\n".join(lines)


def write_markdown(report: AuditReport, path: str | Path) -> str:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(to_markdown(report), encoding="utf-8")
    return str(p)


# ── Level 2: regression report rendering ───────────────────────────────────
def regression_to_json(report: RegressionReport, *, indent: int = 2) -> str:
    return report.model_dump_json(indent=indent)


def write_regression_json(report: RegressionReport, path: str | Path) -> str:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(regression_to_json(report), encoding="utf-8")
    return str(p)


def regression_to_markdown(report: RegressionReport) -> str:
    v = report.verdict
    lines: list[str] = []
    lines.append("# Before/After Regression Report")
    lines.append("")
    lines.append(f"- **Baseline:** `{Path(report.baseline.path).name}` "
                 f"({report.baseline.width}×{report.baseline.height})")
    lines.append(f"- **Current:** `{Path(report.current.path).name}` "
                 f"({report.current.width}×{report.current.height})")
    lines.append(f"- **Model:** {report.model_used}")
    if report.pixel_diff_percent is not None:
        lines.append(f"- **Pixels changed:** {report.pixel_diff_percent}%")
    if report.annotated_image_path:
        lines.append(f"- **Annotated image:** `{report.annotated_image_path}`")
    lines.append("")
    lines.append(f"## Overall verdict: **{v.net.value.upper()}**")
    lines.append("")
    lines.append(f"- Improvements: {v.improvements} · Regressions: {v.regressions} "
                 f"· Neutral: {v.neutral}")
    lines.append(f"- Accessibility regressions: {v.accessibility_regressions}")
    lines.append("")
    lines.append(f"> {v.summary}")
    lines.append("")

    if report.findings:
        lines.append("## Differences")
        for i, f in enumerate(report.findings, start=1):
            icon = _DIRECTION_ICON.get(f.direction.value, "")
            a11y = " ⚠️ accessibility" if f.is_accessibility_regression else ""
            lines.append("")
            lines.append(f"### {i}. {icon} [{f.direction.value.upper()}] "
                         f"{f.title}{a11y}")
            if f.principle:
                lines.append(f"- **Principle:** {f.principle.value}")
            lines.append(f"- **Location:** {f.location}")
            lines.append(f"- **Severity:** {f.severity.value}")
            lines.append(f"- **User impact:** {f.user_impact}")
            lines.append(f"- **Reasoning:** {f.reasoning}")
            lines.append(f"- **Confidence:** {f.confidence}%  "
                         f"(_{f.verification.value}_)")
            if f.measured:
                lines.append(f"- **Measured:** `{json.dumps(f.measured)}`")
    else:
        lines.append("## Differences")
        lines.append("")
        lines.append("_No significant differences detected._")

    if report.rejected:
        lines.append("")
        lines.append("## Rejected (caught & discarded — anti-hallucination)")
        for r in report.rejected:
            lines.append(f"- ~~{r.title}~~ — {r.reason}")

    lines.append("")
    return "\n".join(lines)


def write_regression_markdown(report: RegressionReport, path: str | Path) -> str:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(regression_to_markdown(report), encoding="utf-8")
    return str(p)


# ── Level 3: monitoring-run report rendering ───────────────────────────────
def monitor_to_json(run: MonitorRun, *, indent: int = 2) -> str:
    return run.model_dump_json(indent=indent)


def write_monitor_json(run: MonitorRun, path: str | Path) -> str:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(monitor_to_json(run), encoding="utf-8")
    return str(p)


def monitor_to_markdown(run: MonitorRun) -> str:
    lines: list[str] = []
    lines.append("# Autonomous Monitoring Run")
    lines.append("")
    lines.append(f"- **Pages checked:** {run.pages_checked}")
    lines.append(f"- **Regressions:** {run.regressions} · **Passed:** {run.passed} "
                 f"· **Baselines established:** {run.baselines_established} "
                 f"· **Errors:** {run.errors}")
    lines.append(f"- **Baseline store:** `{run.store_path}`")
    lines.append(f"- **Model:** {run.model_used}")
    lines.append(f"- **Generated:** {run.generated_at}")
    lines.append("")
    headline = ("🔴 REGRESSION(S) DETECTED" if run.has_regression
                else "🟢 ALL CLEAR")
    lines.append(f"## {headline}")
    lines.append("")

    for r in run.results:
        icon = _STATUS_ICON.get(r.status.value, "")
        lines.append(f"### {icon} `{r.page_id}` — {r.status.value.upper()}")
        lines.append(f"- **Source:** {r.source}")
        lines.append(f"- **Captured:** {r.captured_at}  "
                     f"(backend: {r.capture_backend or 'n/a'})")
        if r.baseline_version is not None:
            lines.append(f"- **Baseline version:** v{r.baseline_version}")
        if r.masked_regions:
            reasons: dict[str, int] = {}
            for m in r.masked_regions:
                reasons[m.reason] = reasons.get(m.reason, 0) + 1
            detail = ", ".join(f"{n}× {why}" for why, n in reasons.items())
            lines.append(f"- **Masked regions:** {len(r.masked_regions)} "
                         f"({detail})")
        lines.append(f"- **Result:** {r.message}")
        if r.regression is not None and r.regression.findings:
            v = r.regression.verdict
            lines.append(f"- **Verdict:** {v.net.value.upper()} — "
                         f"{v.improvements} improvement(s), {v.regressions} "
                         f"regression(s), {v.accessibility_regressions} a11y")
            for f in r.regression.findings:
                if f.direction.value == "regression":
                    meas = ""
                    if f.measured and "contrast_after" in (f.measured or {}):
                        meas = (f" (contrast {f.measured['contrast_before']}:1 → "
                                f"{f.measured['contrast_after']}:1)")
                    lines.append(f"  - 🔻 {f.title}{meas}")
        lines.append("")
    return "\n".join(lines)


def write_monitor_markdown(run: MonitorRun, path: str | Path) -> str:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(monitor_to_markdown(run), encoding="utf-8")
    return str(p)
