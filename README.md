# Design Audit Agent

An autonomous **UI/UX & accessibility reviewer** for screenshots. Give it an
image of a web page and it returns specific, evidence-backed design findings —
acting as an automated design reviewer in your development pipeline.

> **Design philosophy:** the LLM is treated as an *unreliable witness*. It
> proposes findings, but every measurable claim (contrast, spacing, alignment)
> is verified against the actual pixels before it reaches you.
> **The LLM describes; the math decides.**

This implements **Level 1** (single-screenshot analysis), **Level 2**
(before/after regression analysis), and **Level 3** (autonomous regression
monitoring) of the Aivar Design Audit Agent challenge. Level 3 reuses the Level 2
comparison core unchanged — it adds only the autonomy around it: a capture
front-end, a versioned baseline store, and a dynamic-content mask.

---

## What makes it different

Most design-audit agents are one LLM call with a prompt — and they confidently
hallucinate. This one has a verification spine:

| Differentiator | What it does |
|----------------|--------------|
| **Hybrid CV + LLM** | For contrast findings, it samples real pixel colors and computes the **official WCAG contrast ratio** in code. "Measured 1.58:1, AA needs 4.5:1" — not "looks low". |
| **Two-pass anti-hallucination** | A second, skeptical LLM pass re-checks every finding against the image and **drops anything it can't verify**. |
| **Visible rejections** | Rejected (hallucinated) findings are surfaced in the report, proving the agent catches itself. |
| **Annotated output** | Draws labeled, severity-colored boxes on the screenshot — visual proof of grounding. |
| **Self-benchmark** | Measures its own precision/recall against a labeled gold set. |
| **Autonomous (Level 3)** | Captures pages itself, remembers a versioned baseline, and **auto-masks volatile content** (clocks/spinners) so it never cries wolf — then runs the same verified comparison and gates CI. |

---

## Install

```bash
cd design-audit-agent
python -m venv .venv && . .venv/Scripts/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .                                     # exposes the `design-audit` command

cp .env.example .env                                 # then add your API key
```

Set **one** key in `.env`:
- `GEMINI_API_KEY=...`    with `DESIGN_AUDIT_PROVIDER=gemini` (from [aistudio.google.com/apikey](https://aistudio.google.com/apikey)), or
- `ANTHROPIC_API_KEY=...` with `DESIGN_AUDIT_PROVIDER=claude`, or
- `OPENAI_API_KEY=...`    with `DESIGN_AUDIT_PROVIDER=openai`.

## Usage

```bash
# LEVEL 1 — audit a single screenshot, print a rich table
design-audit analyze path/to/screenshot.png

# Write JSON + Markdown + annotated PNG to ./reports/
design-audit analyze path/to/screenshot.png --out reports/

# LEVEL 2 — compare a baseline (before) and current (after) screenshot
design-audit compare baseline.png current.png --out reports/

# LEVEL 3 — autonomously capture a page, compare it to its stored baseline
design-audit monitor https://your.app/page --establish-baseline   # first run → baseline v1
design-audit monitor https://your.app/page --out reports/         # later runs → flag regressions
design-audit monitor shot.png --static --probe shot2.png          # offline, with auto-mask probe

# Machine-readable JSON only / structured logs / provider override
design-audit analyze screenshot.png --json
design-audit compare before.png after.png --json-logs
design-audit analyze screenshot.png --provider openai
```

### Try the built-in demo
```bash
# Level 1
python examples/make_demo_images.py     # creates bad_login.png + clean_form.png
design-audit analyze examples/bad_login.png --out reports/

# Level 2 (before/after with deliberate regressions)
python examples/make_before_after.py    # creates baseline_login.png + current_login.png
design-audit compare examples/baseline_login.png examples/current_login.png --out reports/

# Level 3 (autonomous monitoring, fully offline)
python examples/make_monitoring_demo.py # renders baseline v1, a regressed v2, and a probe
python examples/run_monitoring_demo.py  # establishes baseline, masks the clock, flags 2 a11y regressions
#   → reports/monitor.report.json + monitor.report.md + monitor_acme-dashboard.diff.png
```

---

## How it works

```
 screenshot
     │
     ▼
 [1] load & normalize        image_loader.py   (PNG/JPG/WebP, edge cases)
     │
     ▼
 [2] analyze  (LLM pass 1)   analyzer.py       propose findings + bboxes
     │
     ▼
 [3] pixel-verify (CV)       cv_verifier.py    ⭐ measure real WCAG contrast
     │                                            confirm → upgrade, or refute → drop
     ▼
 [4] validate (LLM pass 2)   validator.py      skeptical re-check, drop hallucinations
     │
     ▼
 [5] threshold + rank        agent.py          confidence floor, severity order
     │
     ▼
 [6] report + annotate       report.py         JSON + Markdown + boxed image
```

Each finding carries a **`verification`** field showing how it was established:
`pixel_measured` (math, strongest) › `llm_confirmed` (survived pass 2) ›
`llm_proposed` (weakest).

### Level 2 — before/after regression analysis

```
 baseline + current
        │
        ▼
 [1] CV pixel diff          diff_engine.py    where & how much changed
        │
        ▼
 [2] compare (LLM pass 1)   comparator.py     propose differences + direction
        │                                       (improvement/regression/neutral)
        ▼
 [3] contrast-delta verify  diff_engine.py  ⭐ measure WCAG contrast in the SAME
        │                                       region of both images; a real drop
        │                                       below AA → measured a11y regression
        ▼
 [4] validate (LLM pass 2)  comparator.py     skeptical re-check; drop fake diffs
        │
        ▼
 [5] verdict + annotate     regression_agent  net improvement vs regression;
                                               boxes colored by direction
```

Accessibility regressions (contrast drops) are **pixel-measured**: a finding can
read *"contrast fell 9.76:1 → 1.45:1, below AA"* — proven, not guessed. Any
measured accessibility regression dominates the overall verdict.

### Level 3 — autonomous monitoring

```
 URL or rendered shot
        │
        ▼
 [1] capture            monitoring/capture.py     headless browser (live URL) OR
        │                                          static backend (offline/demo)
        ▼
 [2] baseline memory    baseline_store.py         first sight → save baseline v1;
        │                                          else load last-known-good
        ▼
 [3] mask the noise     mask.py               ⭐ configured + AUTO-detected volatile
        │                                          regions (clock/spinner) greyed out
        ▼
 [4] compare()          regression_agent.py       the UNCHANGED Level 2 pipeline
        │                                          (incl. pixel-measured a11y deltas)
        ▼
 [5] status + baseline  monitor.py                regression? → exit 3 (CI gate);
                                                   optional auto-promote on pass
```

Nothing in the comparison pipeline changed — Level 3 is purely the autonomy that
feeds it. Volatile content is detected by capturing the page **twice a moment
apart**: whatever differs with no deploy in between is masked in both images, so a
ticking clock can never fake a regression. First run establishes the baseline;
later runs flag regressions and **exit non-zero so CI can gate on them**.

---

## Output shape

```json
{
  "image": {"path": "...", "format": "PNG", "width": 800, "height": 600},
  "findings": [
    {
      "principle": "Contrast (WCAG AA)",
      "title": "Subtitle text fails WCAG AA contrast",
      "location": "Subtitle under the heading",
      "severity": "high",
      "user_impact": "Low-vision users cannot read the subtitle.",
      "recommendation": "Darken from #C8C8C8 to at least #595959.",
      "confidence": 97,
      "evidence": "Measured foreground #C8C8C8 on #F8F8F8 = 1.58:1, below AA 4.5:1.",
      "verification": "pixel_measured",
      "bbox": {"x": 250, "y": 140, "width": 300, "height": 30},
      "measured": {"contrast_ratio": 1.58, "wcag_aa_threshold": 4.5}
    }
  ],
  "rejected": [
    {"title": "Logo competes with CTA", "reason": "no logo present in the image"}
  ],
  "summary": "1 issue found (0 critical, 1 high). 1 proposed finding rejected.",
  "model_used": "claude-sonnet-4-6"
}
```

---

## The five principles audited
Visual Hierarchy · Contrast (WCAG AA) · Spacing · Alignment · Consistency.

## Testing

```bash
pytest            # 40 tests, fully mocked — no API key, network, or browser needed
```

Tests cover the WCAG math, the CV verifier (confirm/refute), the Level 2 diff
engine, image edge cases, the agents' decision logic (hallucination rejection,
thresholds, verdict aggregation), and the Level 3 autonomy layer (capture backend
selection, baseline versioning/history, dynamic-region masking, and the full
monitor flow incl. capture-failure handling).

## Project layout
```
src/design_audit/
  agent.py            Level 1 orchestrator (single screenshot)
  regression_agent.py Level 2 orchestrator (before/after)
  config.py           typed config from env
  image_loader.py     load/validate/normalize images
  schema.py           Pydantic data contract (Finding + DiffFinding)
  report.py           JSON + Markdown rendering (both levels)
  annotator.py        draw bounding boxes (severity & direction colored)
  benchmark.py        precision/recall self-evaluation
  models/             provider-agnostic LLM layer (gemini, claude, openai)
  analysis/
    principles.py     5 principles + WCAG contrast math
    cv_verifier.py    ⭐ Level 1 pixel-level contrast verification
    diff_engine.py    ⭐ Level 2 pixel diff + contrast-delta measurement
    analyzer.py       Level 1 LLM pass 1 (propose)
    validator.py      Level 1 LLM pass 2 (anti-hallucination)
    comparator.py     Level 2 LLM passes (compare + validate diffs)
    prompts.py        all prompt templates
  monitoring/         ⭐ Level 3 autonomous monitoring
    capture.py        capture front-end (Playwright live / static offline)
    baseline_store.py versioned baseline store (+ history/rollback)
    mask.py           dynamic-content masking (configured + auto-detected)
    monitor.py        orchestrator: capture → baseline → mask → compare → verdict
tests/                mocked, offline test suite (40 tests)
examples/             demo image generators + demo scripts + video renderers
benchmark/            gold set + labels.json
```

## Limitations (honest trade-offs)
- Pixel verification covers **contrast** (Level 1 single-image, and Level 2
  before/after deltas); spacing/alignment still rely on the LLM + validation pass.
- Contrast-delta verification depends on the model returning a usable bounding
  box; when a box doesn't isolate a clean text/background region, the finding
  falls back to LLM confirmation instead of a measured number.
- Bounding-box accuracy depends on the model; boxes are clamped to image bounds.
- Level 3 auto-masking detects *visual* volatility (content that moves on its own
  between two same-state captures); content that is volatile but visually static is
  covered by the per-page configured-mask list instead.
- Level 3 live capture needs Playwright (`pip install playwright && python -m
  playwright install chromium`); the offline static backend needs nothing extra.

See [`WRITEUP.md`](WRITEUP.md) for architecture decisions and trade-offs.
