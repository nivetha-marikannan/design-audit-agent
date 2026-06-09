# Benchmark — self-evaluation gold set

This folder lets the agent measure its own accuracy instead of asserting it.

## How it works
`labels.json` maps each image to the design principles a human reviewer expects
the agent to flag. An empty list means the image is clean — the agent should
flag nothing (and especially raise no `critical`).

Matching is at the **principle level** (objective and coarse): did the agent
surface the expected principle, and did it avoid flagging clean images?

## Run it
```bash
# 1. Put labeled images in this folder (the demo ones work out of the box):
python examples/make_demo_images.py
cp examples/bad_login.png examples/clean_form.png benchmark/

# 2. Run the benchmark (needs an API key):
design-audit benchmark benchmark/
```

Output reports `precision`, `recall`, `f1`, and `false_criticals` — the numbers
quoted in the write-up.

## Extending it
Add more screenshots and entries to `labels.json`. Aim for a mix of clearly-bad,
clearly-clean, and borderline images so the metric stresses both false positives
and false negatives.
