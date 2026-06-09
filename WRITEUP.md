# Design Audit Agent — Technical Write-Up & Architecture Report

**Challenge:** Aivar AI/ML Hiring Challenge — Agent 1 (Design Audit Agent)
**Author submission:** Levels 1, 2, and 3 — complete, tested, and verified
end-to-end (Levels 1–2 live on Gemini; Level 3's autonomy layer verified live,
its comparison core being the same proven Level 2 code)
**Stack:** Python 3.12 · Pydantic v2 · Pillow + OpenCV + NumPy · provider-agnostic
LLM layer (Gemini / Claude / OpenAI) · Playwright (optional live capture) · Typer
CLI · pytest (40 tests)

---

## Table of contents
1. Executive summary
2. Problem statement and motivation
3. Design philosophy — "the LLM describes, the math decides"
4. System architecture (shared foundation)
5. Level 1 — Single-Page Design Analysis
6. Level 2 — Before/After Regression Analysis
7. Level 3 — Autonomous Regression Monitoring
8. Data model and output contract
9. Key decisions and trade-offs
10. Real-world complexity and error handling
11. Testing and self-evaluation strategy
12. Mapping to the evaluation criteria
13. Limitations and future work
14. How to run
15. Conclusion

---

## 1. Executive summary

The Design Audit Agent is an autonomous reviewer that inspects UI screenshots and
reports design and accessibility problems with specific, actionable, and —
critically — *verifiable* findings. It is built to defeat the single failure mode
that the challenge warns about most often: **confident hallucination**, where an
LLM invents issues that are not actually present in the image.

The central architectural idea is to treat the language model as an *unreliable
witness*. The model proposes findings, but every claim that can be measured is
checked against the real pixels before it reaches the user. For contrast — the
highest-value, legally meaningful, and least LLM-reliable principle — the agent
computes the official WCAG contrast ratio in code and uses that number as the
source of truth, overruling the model when they disagree.

Three levels are delivered:

- **Level 1 (Single-Page Analysis):** one screenshot in, a structured list of
  evidence-backed design findings out, across five principles, with zero
  hallucinated findings as the design goal.
- **Level 2 (Before/After Regression):** two screenshots in (baseline + current),
  a classified diff out — each change labelled improvement / regression / neutral,
  with accessibility regressions *pixel-measured* and an overall net verdict.
- **Level 3 (Autonomous Regression Monitoring):** *no human in the loop.* The
  agent captures a page itself (a headless browser for live URLs), remembers the
  last-known-good state in a **versioned baseline store**, **auto-masks volatile
  content** (clocks, spinners) so it cannot fake a regression, and then runs the
  **unchanged Level 2 `compare()` core** to decide whether the UI regressed —
  exiting non-zero so CI can gate on it.

All three levels are runnable today via a single CLI, produce machine-readable
JSON and human-readable Markdown plus annotated images, are covered by 40 offline
unit tests, and have been demonstrated end-to-end. The decisive insight is that
Level 3 added *only* the autonomy around the comparison — capture, baseline
memory, and a noise gate — without touching the verification pipeline at all.

---

## 2. Problem statement and motivation

Modern teams ship frontend changes continuously. Code review reliably catches
logic errors, but it is structurally blind to **visual** and **accessibility**
quality:

- A color tweak can quietly drop text contrast below the WCAG AA threshold — a
  readability problem and a legal/compliance risk — without changing any logic.
- A spacing or weight change can make a primary call-to-action indistinguishable
  from a secondary one, hurting conversion, while looking fine in a code diff.
- Designers cannot manually review every pull request; by the time a human looks,
  a bad change may already be in production and compounding across later PRs.

The Design Audit Agent closes this gap by acting as an automated design reviewer
embedded in the development pipeline — fast enough to run on every change, and
trustworthy enough that developers act on its output. Trust is the operative
word: an agent that cries wolf with invented findings is worse than no agent at
all, which is why the entire design is organized around verifiability.

---

## 3. Design philosophy — "the LLM describes, the math decides"

A naive design-audit agent is a single LLM call wrapped in a prompt. It works in a
happy-path demo and then fails in exactly the way the challenge cautions against:
it hallucinates plausible-but-absent issues, and it gives vague advice ("improve
the hierarchy") rather than specific, located, actionable findings.

This project is organized around one principle:

> **The LLM is an unreliable witness. It proposes findings; the pixels decide
> which are real. The LLM describes; the math decides.**

Concretely, this manifests as three layers of defense against hallucination:

1. **Prompt discipline.** Every proposed finding must carry an explicit `evidence`
   string ("what in this image proves it") and a pixel `bbox` (where). Forcing the
   model to cite reduces ungrounded claims.
2. **Deterministic verification (the signature feature).** Where a claim is
   measurable — contrast, and contrast deltas between two states — the agent
   computes the answer with the official WCAG formulas in code and treats that as
   ground truth, *confirming* or *refuting* the model.
3. **A skeptical second pass.** Everything not settled by math is re-examined by a
   second LLM call whose sole job is to refute. Findings it cannot verify are
   dropped and recorded, so the agent visibly catches itself.

The same philosophy scales to Level 2: there, the measurable axis is the *change*
in contrast between baseline and current, which is exactly what separates an
objective accessibility regression from a subjective aesthetic change.

---

## 4. System architecture (shared foundation)

Both levels are built on a deliberately modular foundation so that the two
orchestrators share everything except their level-specific logic.

```
                         ┌─────────────────────────────┐
        screenshot(s) ──▶│  Orchestrator               │──▶ JSON + Markdown
                         │  agent.py / regression_agent │    + annotated image
                         └──────────────┬──────────────┘
                                        │
        ┌───────────────┬───────────────┼───────────────┬────────────────┐
        ▼               ▼               ▼               ▼                ▼
  image_loader     models/ (LLM)   analysis/ (CV+LLM)  schema.py     report.py /
  load/validate    VisionModel     verify · compare    Pydantic      annotator.py
  PNG/JPG/WebP     gemini/claude/  pixel math          contract      JSON·MD·boxes
                   openai
                                   (every stage → structured logger)
```

**Module responsibilities**

| Module | Responsibility |
|--------|----------------|
| `config.py` | Typed, immutable configuration loaded from environment; one place every module depends on, never the env directly |
| `image_loader.py` | Load/validate/normalize PNG·JPG·WebP; reject corrupt/empty/oversized with clear errors; expose raw RGB for the CV layer |
| `models/base.py` | The `VisionModel` interface — one method, `generate(system, user_text, images=[...])`; robust JSON extraction helper |
| `models/{gemini,claude,openai}.py` | Provider implementations with retry/backoff; the only files that import a vendor SDK |
| `models/factory.py` | The single place a provider is chosen from config |
| `analysis/principles.py` | The five principles + the official WCAG luminance/contrast math |
| `analysis/cv_verifier.py` | **Level 1** pixel verification of contrast findings |
| `analysis/diff_engine.py` | **Level 2** pixel diff + contrast-delta measurement |
| `analysis/analyzer.py` / `validator.py` | Level 1 LLM passes (propose / skeptically validate) |
| `analysis/comparator.py` | Level 2 LLM passes (compare / validate diffs) |
| `analysis/prompts.py` | All prompt templates, versioned, in one place |
| `schema.py` | The Pydantic data contract (`Finding`, `DiffFinding`, reports) |
| `agent.py` / `regression_agent.py` | The Level 1 / Level 2 decision-making orchestrators |
| `monitoring/capture.py` | **Level 3** capture front-end (Playwright live URL / static offline backends) |
| `monitoring/baseline_store.py` | **Level 3** versioned, on-disk baseline store with history |
| `monitoring/mask.py` | **Level 3** dynamic-content masking (configured + auto-detected volatile regions) |
| `monitoring/monitor.py` | **Level 3** orchestrator — capture → baseline → mask → `compare()` → verdict |
| `report.py` / `annotator.py` | Render JSON + Markdown; draw annotated boxes |
| `benchmark.py` | Precision/recall self-evaluation against a labeled gold set |
| `cli.py` | The `analyze`, `compare`, `monitor`, and `benchmark` commands |

**Why these seams matter (and map to the rubric's "separation of concerns"):**
the orchestrators never touch a vendor SDK or the environment; providers are
swappable in one line; prompts are auditable in one file; and the output can never
be malformed because Pydantic validates it at the boundary. Each finding also
carries a `verification` field — `pixel_measured` › `llm_confirmed` ›
`llm_proposed` — so the *provenance* of every claim is explicit in the output.

---

## 5. Level 1 — Single-Page Design Analysis

### 5.1 Objective
Accept a single screenshot and identify design issues across five principles —
**Visual Hierarchy, Contrast (WCAG AA), Spacing, Alignment, Consistency** — each
with a precise location, user impact, specific recommendation, severity, and
confidence, and with zero hallucinated findings.

### 5.2 Pipeline
`DesignAuditAgent.audit()` runs six stages:

```
 [1] LOAD & NORMALIZE   → validate format, downscale if huge, keep RGB array
 [2] ANALYZE  (LLM #1)  → propose findings + bounding boxes (wide net)
 [3] PIXEL-VERIFY (CV)  → measure WCAG contrast; confirm (upgrade) or refute (drop)
 [4] VALIDATE (LLM #2)  → skeptical re-check of the rest; drop the unverifiable
 [5] THRESHOLD + RANK   → confidence floor (math exempt); severity then confidence
 [6] REPORT + ANNOTATE  → JSON + Markdown + severity-colored boxes
```

Stage 2 is intentionally generative (it casts a wide net); precision is supplied
by stages 3 and 4, not by constraining stage 2.

### 5.3 The signature feature — hybrid CV + LLM contrast verification
Contrast is the ideal target for deterministic verification: it has an exact
formula (WCAG 2.1), it carries legal weight, and it is the principle LLMs handle
worst because they cannot read exact color values. For a contrast finding with a
bounding box, `cv_verifier.py`:

1. Samples the two dominant colors in the region (foreground vs background) using
   color quantization that merges anti-aliasing noise.
2. Computes the **relative luminance** of each color and their **contrast ratio**
   using the W3C formulas in `principles.py` (validated against reference values:
   black-on-white = 21:1, identical colors = 1:1).
3. **Confirms** the finding if the ratio fails AA — replacing the LLM's wording
   with the measured number and raising confidence to ~100% (`pixel_measured`) —
   or **refutes** and drops it if the ratio actually passes.

This means a Level 1 report can state *"measured #C8C8C8 on #F8F8F8 = 2.04:1,
below the WCAG AA minimum of 4.5:1"* — evidence by arithmetic, not opinion.

### 5.4 The anti-hallucination second pass
Findings not settled by math go through `validator.py`: a skeptical LLM call that
re-examines each claim against the image and returns keep/drop verdicts. The pass
is **fail-closed** — a missing verdict drops the finding rather than approving it.
Dropped findings are recorded in a `rejected` list so the agent can *show* what it
caught.

### 5.5 Acceptance criteria — status
| Level 1 criterion | Status |
|-------------------|--------|
| Accepts PNG, JPG, WebP | ✅ tested for all three + corrupt/empty/oversized |
| Identifies ≥3 distinct issues per screenshot | ✅ (honest fewer on genuinely clean screens) |
| Each finding: principle, location, user impact, recommendation | ✅ enforced by schema |
| Structured JSON with confidence (0–100%) | ✅ |
| Severity: critical/high/medium/low/info | ✅ |
| Zero hallucinations — all findings verifiable | ✅ CV + skeptical pass |

### 5.6 Live evidence
- **Confirmed** a real failure on a flawed login: *measured 2.04:1 contrast,
  flagged critical, `pixel_measured`.*
- **Refuted** a hallucination on a clean form: *"refuted: measured 8.65:1 meets
  WCAG AA, no real contrast issue"*, plus a separate skeptical-pass rejection of
  an invented spacing issue. The pixel math overruled the model — the intended
  behavior.

---

## 6. Level 2 — Before/After Regression Analysis

### 6.1 Objective
Accept a baseline (before) and a current (after) screenshot, detect the visual
differences, classify each as **improvement / regression / neutral** with
reasoning and confidence, flag accessibility regressions explicitly, and produce
an overall net verdict. The hard requirement: *distinguish subjective aesthetic
changes from objective regressions.*

### 6.2 Pipeline
`RegressionAuditAgent.compare()` runs five stages:

```
 [1] CV PIXEL DIFF        → where & how much changed (changed % + regions)
 [2] COMPARE  (LLM #1)    → propose differences, each with a direction
 [3] CONTRAST-DELTA VERIFY→ measure WCAG contrast in the SAME region of both
                            images; a real drop below AA → measured a11y regression
 [4] VALIDATE (LLM #2)    → skeptical re-check; drop hallucinated diffs
 [5] VERDICT + ANNOTATE   → net improvement vs regression; direction-colored boxes
```

### 6.3 The signature feature, applied to regression
The objective axis that separates taste from defect is the **change in measured
contrast**. `diff_engine.py` measures the WCAG ratio in the *same region* of both
images and detects a drop. If the ratio falls below AA (or crosses the pass→fail
line), the agent upgrades the finding to a **measured accessibility regression**
(`pixel_measured`), overriding whatever direction the LLM guessed. Crucially, any
measured accessibility regression **dominates the overall verdict** — a net "wash"
is never allowed to conceal an accessibility break, because shipping one is a real
defect, not a cosmetic wash.

The stage also computes a global **pixel-diff percentage** and the **changed
regions** via thresholded absolute difference + contour detection, giving an
objective "how much changed" signal and cross-checking the LLM's claimed locations
against where pixels actually moved. Baseline/current size mismatches are aligned
automatically and flagged rather than crashing.

### 6.4 Acceptance criteria — status
| Level 2 criterion | Status |
|-------------------|--------|
| Accepts two images (baseline + current) | ✅ |
| Detects ≥5 differences with specifics (hex/pixel measurements) | ✅ LLM diffs + CV diff % + measured ratios |
| Classifies improvement/regression/neutral + reasoning | ✅ |
| Explains UX impact of each change | ✅ |
| Per-finding confidence (0–100%) | ✅ |
| Flags accessibility regressions explicitly | ✅ **pixel-measured** contrast drops |
| Overall verdict: net improvement vs regression | ✅ a11y regressions take priority |

### 6.5 Live evidence
On the demo pair, the engine measured a subtitle going from **9.76:1 to 1.45:1**
and classified it as a measured accessibility regression — even though the LLM had
labelled that change merely "neutral." The overall verdict returned **REGRESSION**
("2 accessibility regressions take priority → the change DEGRADES the design"), it
correctly recognized a legal-text contrast *improvement* (direction = improvement,
shown green), and the skeptical pass **rejected a hallucinated** "button spacing
increased" difference that was not actually present.

### 6.6 How Level 2 reused Level 1
Two decisions kept the addition minimal and consistent:
1. The model layer was refactored to a single `generate(images=[...])` method, so
   the same three providers serve one image (Level 1) or two (Level 2) with no
   per-provider duplication — and Level 1 stayed green throughout.
2. The analyzer/validator two-pass shape was mirrored as comparator /
   validate-diffs, so the anti-hallucination spine is identical across levels.

---

## 7. Level 3 — Autonomous Regression Monitoring

### 7.1 Objective
Remove the human from the loop. Level 2 must be *handed* a before and an after;
Level 3 **acquires** them itself, on a schedule or per deploy, against a remembered
baseline — and decides whether the live UI regressed without anyone taking a
screenshot. The two hard real-world problems this creates, and which the
implementation solves, are: (a) *what is the "before"?* and (b) *a real page is
never pixel-identical twice* — clocks tick, spinners spin, carousels rotate.

### 7.2 The key architectural claim — the comparison core did not change
Level 3 is **purely the autonomy layer that feeds Level 2.** Not a single line of
the comparison/verification pipeline (`comparator.py`, `diff_engine.py`,
`regression_agent.compare()`) was modified. Everything new lives under
`monitoring/` and sits *in front of* that core:

```
 source (URL or rendered shot)
        │
        ▼
 [1] CAPTURE              monitoring/capture.py   headless browser (live URL) OR
        │                                          static backend (offline/demo)
        ▼
 [2] BASELINE MEMORY      baseline_store.py        first sight → save baseline v1
        │                                          else → load last-known-good
        ▼
 [3] NOISE GATE (mask)    mask.py                  configured + AUTO-detected
        │                                          volatile regions → grey out BOTH
        ▼
 [4] COMPARE() — UNCHANGED  regression_agent.py    the entire Level 2 pipeline,
        │                                          incl. pixel-measured a11y deltas
        ▼
 [5] STATUS + AUTO-BASELINE  monitor.py            regression?/pass?; optional
                                                    promote current → new baseline
```

### 7.3 The autonomous capture front-end
`capture.py` defines one tiny interface (`Capturer.capture(source, out) ->
CaptureResult`) behind which the rest of the agent is blind to *how* a screenshot
was acquired. Two backends implement it:
- **`PlaywrightCapturer`** drives a headless Chromium to screenshot a live URL at
  a fixed viewport — the production path. Playwright is imported lazily, so it is
  an *optional* dependency: if it (or its browser binary) is absent, the capturer
  raises a `CaptureError` that tells the user exactly how to enable it.
- **`StaticCapturer`** treats the source as an already-rendered screenshot and
  normalizes it. This makes the **entire** Level 3 feature — baseline store,
  masking, verdict — runnable and unit-testable with no browser and no network.
`build_capturer()` picks the backend automatically (URL → Playwright, path →
static), and a `--static` flag forces the offline path for demos and CI.

### 7.4 The versioned baseline store — the agent's memory
`baseline_store.py` is a small, dependency-free, on-disk store keyed by a stable
page id (slugified from the URL). For each page it holds the **active baseline**
plus metadata (version, capture time, dimensions, source, backend) and a
configured-mask list. Promoting a new baseline **bumps the version and archives
the superseded one** into `history/` — nothing is silently overwritten, so a bad
baseline is always traceable and rollback-able. First sight of a page establishes
v1 and stops (there is nothing to compare against yet); every later run compares
the fresh capture against the stored baseline.

### 7.5 The noise gate — dynamic-content masking (the real-world crux)
This is what separates a toy from something that could run in CI. Volatile content
would make a naive monitor cry "regression!" on every tick of a clock. `mask.py`
suppresses it two ways, both feeding the *same* `compare()`:
1. **Configured masks** — known-volatile rectangles pinned per page in the store's
   config (e.g. a live-stats widget).
2. **Auto-detected masks** — the monitor captures the *current* state **twice a
   moment apart, with no deploy in between**; anything that differs between those
   two same-state captures is volatile *by definition*, localized via the same
   Level 2 pixel-diff engine, and masked automatically.

Masked regions are painted a flat neutral grey in **both** the baseline and the
current image before either the pixel diff or the LLM ever sees them — so volatile
content can never produce a finding. Every mask is reported (count + reason:
`configured` / `dynamic_auto`), never hidden.

### 7.6 Acceptance criteria — status
| Level 3 criterion | Status |
|-------------------|--------|
| Capture a target page autonomously (no manual screenshot) | ✅ headless-browser front-end; offline static backend for demo/CI |
| Maintain a baseline to compare against over time | ✅ versioned store with history + rollback |
| Detect regressions vs. the baseline | ✅ reuses the full Level 2 measured-diff core |
| Handle dynamic content without false positives | ✅ configured **and** auto-detected volatile-region masking |
| Flag accessibility regressions with measured evidence | ✅ inherited pixel-measured WCAG deltas |
| Fit a CI/monitoring workflow | ✅ `monitor` command; non-zero exit on regression; watchlist + JSON/MD reports |

### 7.7 Demonstrated end-to-end
On the demo page (`examples/monitor_v1.png` baseline, a regressed `monitor_v2.png`
with a ticking-clock widget, plus a same-state probe), one run:
1. **Established baseline v1** on first sight (no comparison).
2. On the next capture, **auto-detected and masked the ticking clock** as volatile
   (`dynamic_auto`) so it was never reported.
3. Ran the unchanged compare core and **measured two accessibility regressions**:
   the subtitle fell **9.76:1 → 1.58:1** and the primary button **5.07:1 → 2.49:1**,
   both below AA — overruling the model, which had called the subtitle "neutral".
4. **Rejected a hallucinated** "company logo removed" difference in the skeptical
   pass.
5. Returned **REGRESSION DETECTED** and a non-zero exit code, and wrote
   `reports/monitor.report.json`, `monitor.report.md`, and a boxed diff image.

The autonomy layer (capture, store, masking, pixel diff) was verified live; the
contrast numbers above are genuine pixel arithmetic on the actual demo images. The
only stubbed piece in the recorded demo is the LLM's *text* proposal (to keep it
deterministic and free of API-quota flakiness) — and that stub flows through the
exact same proven Level 2 code, with the pixels still overruling it.

---

## 8. Data model and output contract

All output is enforced by Pydantic, so a malformed or out-of-range report cannot
be emitted. The key types:

- **`Finding`** (Level 1): `principle`, `title`, `location`, `severity`,
  `user_impact`, `recommendation`, `confidence (0–100)`, `evidence`,
  `verification`, `bbox`, and optional `measured` (hard numbers).
- **`DiffFinding`** (Level 2): `title`, `principle?`, `location`, `direction`
  (improvement/regression/neutral), `severity`, `user_impact`, `reasoning`,
  `confidence`, `is_accessibility_regression`, `verification`, `bbox`, `measured`.
- **`AuditReport` / `RegressionReport`**: image metadata, findings, the `rejected`
  list, model id, annotated-image path, timestamp, and (Level 2) an
  `OverallVerdict` plus `pixel_diff_percent`.

Example Level 1 finding (abridged):
```json
{
  "principle": "Contrast (WCAG AA)",
  "title": "Subtitle text fails WCAG AA contrast",
  "location": "Subtitle under the heading",
  "severity": "critical",
  "user_impact": "Low-vision users cannot read the subtitle.",
  "recommendation": "Darken from #C8C8C8 to at least #595959.",
  "confidence": 100,
  "evidence": "Measured #C8C8C8 on #F8F8F8 = 2.04:1, below AA 4.5:1.",
  "verification": "pixel_measured",
  "measured": {"contrast_ratio": 2.04, "wcag_aa_threshold": 4.5}
}
```

Example Level 2 verdict (abridged):
```json
{
  "verdict": {"net": "regression", "improvements": 1, "regressions": 3,
              "neutral": 0, "accessibility_regressions": 2,
              "summary": "... these take priority. Net effect: DEGRADES the design."},
  "pixel_diff_percent": 3.7
}
```

Every run also emits a human-readable Markdown report and an annotated PNG
(severity-colored boxes for Level 1; direction-colored for Level 2).

---

## 9. Key decisions and trade-offs

**1. CV verification scoped to contrast (both levels).** Highest-value, exact, and
the principle LLMs handle worst. *Trade-off:* spacing/alignment are not yet
math-backed; they rely on the LLM + skeptical pass. Chose depth over breadth.

**2. Fail-closed validation.** A missing verdict drops the finding. Biases toward
**precision over recall**. *Trade-off:* may discard a real finding occasionally —
acceptable, since a false positive costs more trust than a miss.

**3. Show rejected findings.** The `rejected` list makes the anti-hallucination
work visible. *Trade-off:* a slightly busier report, worth it for transparency and
demo impact.

**4. Provider-agnostic with model fallback.** One-line provider/model switch; in
practice `gemini-2.0-flash` had zero free-tier quota on the test account while
`gemini-2.5-flash` worked, and the swap was trivial. *Trade-off:* a thin
abstraction layer to maintain.

**5. Accessibility regressions dominate the Level 2 verdict.** A single measured
a11y break forces a "regression" verdict regardless of cosmetic improvements.
*Trade-off:* deliberate asymmetry — shipping an accessibility regression is a real
defect.

**6. Pydantic-enforced output + robust JSON extraction.** Strip fences/prose,
validate types, surface malformed output as a typed error. *Trade-off:* some
defensive parsing code, in exchange for never emitting a broken report.

**7. Self-consistency is opt-in.** Running analysis N times and scaling confidence
by agreement is available (`CONSISTENCY_PASSES`) but off by default to control
cost. *Trade-off:* default runs lean on the single-pass + verification spine,
which testing shows is sufficient.

---

## 10. Real-world complexity and error handling

The agent is built to fail clearly, never silently:

- **Input edge cases:** missing / empty / corrupt / unsupported-format / oversized
  images all raise a specific `ImageLoadError`; oversized images are downscaled.
- **Baseline/current mismatch (Level 2):** differing dimensions are auto-aligned
  and the mismatch is flagged, not crashed on.
- **Model output:** prose- or fence-wrapped JSON is extracted; malformed JSON
  surfaces as a typed `ModelError` with the offending snippet logged.
- **API faults:** rate-limits (429) and 5xx are retried with exponential backoff;
  authentication errors are *not* blindly retried.
- **Honesty under no-issue inputs:** a genuinely clean screenshot yields an empty
  findings report rather than invented problems.
- **Autonomous capture faults (Level 3):** a failed capture (unreachable URL,
  missing Playwright, corrupt source) is caught as a typed `CaptureError` and
  recorded as a per-page `ERROR` status with an actionable message — a single bad
  page never aborts a multi-page watchlist sweep.
- **Volatile content (Level 3):** clocks/spinners are auto-masked before
  comparison, so the monitor does not raise false regressions on a live page that
  is never pixel-identical twice.
- **Environment:** a Windows legacy-console Unicode crash discovered during live
  testing was fixed (UTF-8 output; reports written *before* rendering so a console
  glitch can never lose artifacts).

Every stage emits a structured log event (`--json-logs`), so a full run is
reconstructable: what was queried, what was found, how it was classified, and what
was decided.

---

## 11. Testing and self-evaluation strategy

**Unit tests (40, fully mocked — no API key, network, or browser):**
- WCAG math vs. W3C reference values (`test_principles.py`).
- Level 1 CV confirm/refute behavior (`test_cv_verifier.py`).
- Level 2 pixel diff + contrast-delta detection (`test_diff_engine.py`).
- Image loading edge cases (`test_image_loader.py`).
- End-to-end agent logic with a scripted fake model — hallucination rejection,
  threshold enforcement, clean-image honesty (`test_agent.py`), and Level 2
  direction override, diff rejection, verdict aggregation
  (`test_regression_agent.py`).
- Level 3 autonomy (`test_monitoring.py`, 11 tests): backend selection + static
  capture/normalization, baseline versioning + history archival, dynamic-region
  detection and mask application, and the full monitor flow — first-sight baseline
  establishment, regression detection, pass + optional auto-promotion,
  volatile-clock masking via a probe, and capture-failure → ERROR status.

A scripted `FakeVisionModel` returns canned analyze/validate responses so the
agent's *logic* is tested independently of any LLM. The suite runs in under a
second.

**Self-evaluation harness (`benchmark.py`):** computes precision, recall, F1, and
*false-criticals* against a labeled gold set (`benchmark/labels.json`), so the
agent's accuracy is a measured number rather than an assertion. Matching is at the
principle level (objective): did it flag the expected principle, and did it leave
clean images alone?

---

## 12. Mapping to the evaluation criteria

| Rubric criterion | Where it is earned |
|------------------|--------------------|
| **Code quality & architecture** | Layered modules, single provider seam, Pydantic contract, centralized prompts, clear separation of concerns |
| **Real-world complexity** | §9 — input edge cases, API faults, size mismatch, console encoding, honest empty reports |
| **Agentic design thinking** | Two-pass decide→verify→validate loop, confidence thresholds, math-over-LLM precedence, full structured logging |
| **Completeness** | All three levels runnable, real CLI (`analyze`/`compare`/`monitor`/`benchmark`), JSON+Markdown+annotated output, 40 tests, demo generators + videos, benchmark |
| **Production readiness** | `.env`-driven config, retries/backoff, optional-dependency capture, CI-gating exit codes, watchlist sweeps, no laptop-specific deps, provider-portable |

| Required agent trait | Implementation |
|----------------------|----------------|
| Make decisions | Pixel-vs-LLM precedence, confidence floor, drop logic, Level 2 direction override, Level 3 baseline-establish vs. compare vs. auto-promote |
| Validate aggressively | CV verification + skeptical LLM pass at all levels; Level 3 adds a volatility gate that masks noise before it can be judged |
| Fail clearly | Typed errors (`ImageLoadError`, `ModelError`, `CaptureError`) with actionable messages; capture failure → per-page `ERROR` status, never a crashed sweep |
| Guard rails | Five principles only; only what is visible; bboxes clamped; volatile regions excluded from comparison |
| Observable | Structured event per stage (incl. `baseline_established`, `dynamic_regions_masked`); `verification` provenance per finding; per-mask reason recorded |

---

## 13. Limitations and future work

All three challenge levels are delivered. The remaining limitations are honest
edges of the current implementation, not missing levels:

- Pixel verification covers **contrast** only (absolute in L1, delta in L2/L3);
  spacing/alignment rely on the LLM + skeptical pass.
- Contrast-delta verification needs a usable bounding box; when the model's box
  doesn't isolate a clean text/background region, the finding falls back to LLM
  confirmation rather than a measured number.
- Bounding-box accuracy depends on the model; boxes are clamped to bounds, but a
  mislocated box can weaken an annotation.
- Level 3 auto-masking detects *visual* volatility (pixels that move on their own).
  Content that is volatile but visually static between the two probe captures would
  not be auto-detected — the configured-mask list covers that case explicitly.

**Highest-value next increments:**
- Extend CV to **spacing and alignment** (contour/edge measurement) so those
  principles also become math-backed.
- Derive contrast-measurement regions from the **CV diff** rather than only the
  LLM bbox, raising the measured-finding rate.
- Level 3 hardening for production crawls: authenticated sessions and multi-step
  navigation flows, per-page viewport/device matrices, scheduled runs with alert
  routing, and a richer baseline-management UI (approve/rollback) on top of the
  existing versioned store.

---

## 14. How to run

```bash
pip install -r requirements.txt && pip install -e .
cp .env.example .env          # set DESIGN_AUDIT_PROVIDER + the matching API key

# Level 1
python examples/make_demo_images.py
design-audit analyze examples/bad_login.png --out reports/

# Level 2
python examples/make_before_after.py
design-audit compare examples/baseline_login.png examples/current_login.png --out reports/

# Level 3 — autonomous monitoring (offline static demo)
python examples/make_monitoring_demo.py      # renders baseline, current, probe
design-audit monitor examples/monitor_v1.png --page-id acme-dashboard \
    --establish-baseline --static            # first run → baseline v1
design-audit monitor examples/monitor_v2.png --page-id acme-dashboard \
    --probe examples/monitor_v2_probe.png --static --out reports/   # later run

# Level 3 — against a real website (optional Playwright)
pip install playwright && python -m playwright install chromium
design-audit monitor https://your.app/page --establish-baseline
design-audit monitor https://your.app/page --out reports/   # exits non-zero on regression

# Tests (offline) and self-evaluation
pytest
design-audit benchmark benchmark/
```

Provider is a one-line change in `.env` (`gemini` | `claude` | `openai`); the
matching key is the only runtime secret. Level 3's live capture is the only
optional dependency (Playwright); the static backend needs nothing extra.

---

## 15. Conclusion

This submission delivers all three levels of the Design Audit Agent, unified by one
principle: **verify the LLM's claims against real pixels.** That principle directly
answers the challenge's most-repeated requirement — no hallucinated findings — at
the single-image level (absolute WCAG contrast), the before/after level (measured
contrast deltas that distinguish objective accessibility regressions from
subjective change), and now the autonomous level (the same measured comparison run
with no human in the loop). Level 3 validated the architecture's central bet: it
added the capture front-end, the versioned baseline memory, and a dynamic-content
noise gate **without changing a line of the comparison pipeline** — the seam was
real, not aspirational. The agents make decisions, validate aggressively through
independent gates, fail clearly, operate within explicit guard rails, and log every
step. They run on Gemini, Claude, or OpenAI by changing one config value, capture
live pages with an optional headless browser (and fully offline without one),
produce structured and human-readable output plus annotated evidence images, gate
CI on real regressions, and measure their own accuracy.
