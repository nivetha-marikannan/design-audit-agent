#!/usr/bin/env bash
# One-command demo for the video walkthrough.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "==> Generating demo screenshots"
python examples/make_demo_images.py

echo
echo "==> 1) CLEAN form — agent should find few/no issues (proves it doesn't invent problems)"
design-audit analyze examples/clean_form.png --out reports/

echo
echo "==> 2) BAD login — measured contrast failure + weak hierarchy, with annotated image"
design-audit analyze examples/bad_login.png --out reports/

echo
echo "==> Reports written to ./reports/  (JSON + Markdown + annotated PNG)"
