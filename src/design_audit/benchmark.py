"""Self-evaluation harness — quantify the agent's own accuracy.

Most submissions never measure themselves. This computes precision/recall against
a small labeled gold set, so the write-up can state real numbers like
"94% precision, 0 false criticals" instead of vibes.

A gold set is a directory containing image files plus a `labels.json`:

    {
      "bad_login.png": {"expected_principles": ["Contrast (WCAG AA)",
                                                "Visual Hierarchy"]},
      "clean_form.png": {"expected_principles": []}
    }

Matching is at the principle level (coarse but objective): did the agent flag the
principle we expected, and did it avoid flagging a clean image?
"""

from __future__ import annotations

import json
from pathlib import Path

from .agent import DesignAuditAgent


def run_benchmark(agent: DesignAuditAgent, directory: str | Path) -> dict:
    d = Path(directory)
    labels_path = d / "labels.json"
    if not labels_path.exists():
        raise FileNotFoundError(f"No labels.json found in {d}")

    labels: dict[str, dict] = json.loads(labels_path.read_text(encoding="utf-8"))

    tp = fp = fn = 0
    false_criticals = 0
    per_image = []

    for filename, spec in labels.items():
        image_path = d / filename
        if not image_path.exists():
            per_image.append({"image": filename, "error": "missing file"})
            continue

        expected = set(spec.get("expected_principles", []))
        report = agent.audit(image_path)
        found = {f.principle.value for f in report.findings}

        img_tp = len(expected & found)
        img_fp = len(found - expected)
        img_fn = len(expected - found)
        tp += img_tp
        fp += img_fp
        fn += img_fn

        # A "false critical" is a critical finding on an image we labeled clean.
        if not expected and report.has_critical:
            false_criticals += 1

        per_image.append({
            "image": filename,
            "expected": sorted(expected),
            "found": sorted(found),
            "true_positive": img_tp,
            "false_positive": img_fp,
            "false_negative": img_fn,
        })

    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = (2 * precision * recall / (precision + recall)
          if (precision + recall) else 0.0)

    return {
        "summary": {
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(f1, 3),
            "false_criticals": false_criticals,
            "images": len(labels),
        },
        "per_image": per_image,
    }
