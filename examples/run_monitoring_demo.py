"""Run the Level 3 (autonomous monitoring) demo end-to-end and write real artifacts.

This exercises the WHOLE Level 3 pipeline for real — autonomous capture, the
versioned baseline store, automatic dynamic-region masking, the pixel diff, the
*real* WCAG contrast-delta measurement on the actual demo images, verdict
aggregation, annotation, and report writing. The only thing scripted is the two
LLM text responses (compare + validate), so the demo is deterministic and needs
no API key or quota — identical in spirit to the offline test suite.

Everything that decides the outcome is genuine arithmetic on the pixels:
  * the subtitle contrast drop is MEASURED (#444 -> #C8C8C8) and overrides the
    LLM's "neutral" guess into an accessibility regression,
  * the ticking clock is auto-masked (proven volatile by the probe) so it is
    never reported,
  * a hallucinated "logo removed" difference is caught and rejected.

    python examples/make_monitoring_demo.py     # 1) make the three renders
    python examples/run_monitoring_demo.py      # 2) -> reports/monitor.report.json + .md
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from design_audit.config import Config
from design_audit.image_loader import LoadedImage
from design_audit.models.base import VisionModel
from design_audit.monitoring import RegressionMonitor
from design_audit.monitoring.baseline_store import BaselineStore
from design_audit.regression_agent import RegressionAuditAgent
from design_audit.report import write_monitor_json, write_monitor_markdown
from design_audit.schema import MonitorRun

ROOT = Path(__file__).resolve().parent.parent
EX = ROOT / "examples"
REPORTS = ROOT / "reports"
STORE = REPORTS / "baselines"
PAGE = "acme-dashboard"


class DemoVisionModel(VisionModel):
    """Scripted Level-2 responses for the demo pair. The pixel math still rules."""

    name = "scripted-demo (offline)"

    # Subtitle region in the rendered demo (x=90,y=150, the welcome line).
    _COMPARE = {
        "differences": [
            {
                "title": "Subtitle color lightened",
                "principle": "Contrast (WCAG AA)", "location": "Welcome subtitle",
                "direction": "neutral", "severity": "low",
                "user_impact": "Subtitle looks a bit lighter.",
                "reasoning": "The subtitle text color changed.",
                "confidence": 45, "is_accessibility_regression": False,
                "bbox": {"x": 90, "y": 150, "width": 540, "height": 26},
            },
            {
                "title": "Primary 'View report' button lost its solid fill",
                "principle": "Visual Hierarchy", "location": "Primary CTA",
                "direction": "regression", "severity": "high",
                "user_impact": "The main action no longer stands out from secondary.",
                "reasoning": "Solid blue fill became a thin grey outline.",
                "confidence": 86, "is_accessibility_regression": False,
                "bbox": {"x": 90, "y": 350, "width": 180, "height": 52},
            },
            {
                "title": "Company logo removed from the header",
                "principle": "Consistency", "location": "Top-left header",
                "direction": "regression", "severity": "high",
                "user_impact": "Brand identity lost.",
                "reasoning": "The logo is gone.",
                "confidence": 64, "is_accessibility_regression": False,
                "bbox": {"x": 90, "y": 88, "width": 60, "height": 36},
            },
        ]
    }
    # Only findings NOT already pixel-proven reach the skeptical pass, and the
    # validator re-indexes them from 0. Here the two contrast findings are
    # pixel-measured and bypass it, so the lone un-proven "logo" claim arrives at
    # local index 0 — where the skeptical pass refutes it.
    _VALIDATE = {
        "verdicts": [
            {"index": 0, "verified": False,
             "reason": "no logo is present in either image at the header"},
        ]
    }

    def generate(self, *, system: str, user_text: str,
                 images: list[LoadedImage]) -> str:
        if "hallucinat" in system.lower() or "skeptical" in system.lower():
            return json.dumps(self._VALIDATE)
        return json.dumps(self._COMPARE)


def main() -> None:
    for n in ("monitor_v1.png", "monitor_v2.png", "monitor_v2_probe.png"):
        if not (EX / n).exists():
            raise SystemExit("Run  python examples/make_monitoring_demo.py  first.")

    # Fresh baseline for a clean, repeatable demo.
    if (STORE / PAGE).exists():
        shutil.rmtree(STORE / PAGE)

    cfg = Config(provider="claude", anthropic_api_key="offline-demo",
                 min_confidence=50, consistency_passes=1)
    agent = RegressionAuditAgent(model=DemoVisionModel(), config=cfg)
    mon = RegressionMonitor(agent=agent, store=BaselineStore(STORE), config=cfg)

    # 1) First sight — establish the baseline (no comparison, no LLM).
    r1 = mon.check(str(EX / "monitor_v1.png"), page_id=PAGE,
                   capture_prefer="static")
    print(f"[1] {r1.status.value}: {r1.message}")

    # 2) A deploy lands — capture, auto-mask the clock, compare, decide.
    r2 = mon.check(str(EX / "monitor_v2.png"), page_id=PAGE,
                   capture_prefer="static",
                   volatility_probe=str(EX / "monitor_v2_probe.png"))
    print(f"[2] {r2.status.value}: {r2.message}")
    masked = ", ".join(f"{m.reason}" for m in r2.masked_regions) or "none"
    print(f"    masked regions: {len(r2.masked_regions)} ({masked})")
    if r2.regression:
        for f in r2.regression.findings:
            tag = "A11Y " if f.is_accessibility_regression else ""
            extra = ""
            if f.measured and "contrast_after" in (f.measured or {}):
                extra = (f"  [{f.measured['contrast_before']}:1 -> "
                         f"{f.measured['contrast_after']}:1]")
            print(f"      - {tag}{f.direction.value}: {f.title} "
                  f"({f.verification.value}){extra}")
        for rej in r2.regression.rejected:
            print(f"      x rejected: {rej.title} — {rej.reason}")

    run = MonitorRun(results=[r1, r2], store_path=str(STORE),
                     model_used=agent.model.name, generated_at=r2.captured_at)
    jp = write_monitor_json(run, REPORTS / "monitor.report.json")
    mp = write_monitor_markdown(run, REPORTS / "monitor.report.md")
    diff = r2.regression.annotated_image_path if r2.regression else None
    if diff and Path(diff).exists():
        shutil.copy2(diff, REPORTS / "monitor_acme-dashboard.diff.png")
    print(f"\nWrote {jp}\nWrote {mp}")
    if diff:
        print(f"Wrote {REPORTS / 'monitor_acme-dashboard.diff.png'}")


if __name__ == "__main__":
    main()
