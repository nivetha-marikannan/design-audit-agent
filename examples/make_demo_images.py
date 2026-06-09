"""Generate synthetic demo screenshots so the agent can be demoed without
hunting for real screenshots. Produces:

  examples/bad_login.png   — deliberate low-contrast subtitle + weak hierarchy
  examples/clean_form.png  — a tidy form the agent should leave mostly alone

Run:  python examples/make_demo_images.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).parent


def _font(size: int):
    for name in ("arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def make_bad_login() -> None:
    w, h = 800, 600
    img = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(img)

    d.text((300, 80), "Welcome Back", fill=(20, 20, 20), font=_font(36))
    # Deliberate WCAG failure: light gray subtitle on white (~1.6:1).
    d.text((250, 140), "Please sign in to continue",
           fill=(200, 200, 200), font=_font(20))

    # Inputs
    for label, y in [("Email", 220), ("Password", 320)]:
        d.text((250, y), label, fill=(60, 60, 60), font=_font(16))
        d.rectangle([250, y + 25, 550, y + 65], outline=(180, 180, 180), width=2)

    # Two buttons with identical visual weight -> weak hierarchy.
    d.rectangle([250, 430, 380, 480], outline=(120, 120, 120), width=2)
    d.text((280, 445), "Sign In", fill=(80, 80, 80), font=_font(18))
    d.rectangle([400, 430, 550, 480], outline=(120, 120, 120), width=2)
    d.text((415, 445), "Forgot password?", fill=(80, 80, 80), font=_font(16))

    img.save(HERE / "bad_login.png")
    print("wrote", HERE / "bad_login.png")


def make_clean_form() -> None:
    w, h = 800, 600
    img = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(img)

    d.text((300, 80), "Create Account", fill=(17, 24, 39), font=_font(34))
    d.text((300, 130), "It only takes a minute", fill=(75, 85, 99), font=_font(18))

    for label, y in [("Full name", 200), ("Email", 290), ("Password", 380)]:
        d.text((250, y), label, fill=(55, 65, 81), font=_font(16))
        d.rectangle([250, y + 25, 550, y + 65], outline=(156, 163, 175), width=2)

    # Single, prominent primary action (filled, high contrast).
    d.rectangle([250, 470, 550, 520], fill=(37, 99, 235))
    d.text((360, 485), "Sign Up", fill=(255, 255, 255), font=_font(20))

    img.save(HERE / "clean_form.png")
    print("wrote", HERE / "clean_form.png")


if __name__ == "__main__":
    make_bad_login()
    make_clean_form()
