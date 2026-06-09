"""Generate a BASELINE/CURRENT pair for the Level 2 regression demo.

The CURRENT version introduces 5+ deliberate, recognizable changes vs. BASELINE:

  1. Subtitle contrast REGRESSION   (#444 -> #C8C8C8)  ← pixel-measurable a11y drop
  2. Primary button hierarchy LOST  (solid blue -> gray outline)
  3. Heading font-size REDUCTION    (34px -> 24px)
  4. Field spacing COMPRESSION      (90px pitch -> 64px pitch)
  5. Accent/brand color SWAP        (blue -> teal, similar contrast => neutral)
  6. Helper text contrast IMPROVED  (#AAA -> #555)            ← a measurable improvement

Run:  python examples/make_before_after.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).parent
W, H = 800, 640


def _font(size: int):
    for name in ("arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _render(*, title_size, subtitle_color, field_pitch, primary_solid,
            accent, helper_color) -> Image.Image:
    img = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)

    # Heading
    d.text((260, 60), "Welcome Back", fill=(17, 24, 39), font=_font(title_size))
    # Subtitle (contrast varies between versions)
    d.text((260, 60 + title_size + 8), "Please sign in to continue",
           fill=subtitle_color, font=_font(18))

    # Fields (vertical pitch varies between versions)
    top = 180
    for i, label in enumerate(("Email", "Password")):
        y = top + i * field_pitch
        d.text((250, y), label, fill=(55, 65, 81), font=_font(15))
        d.rectangle([250, y + 22, 550, y + 60], outline=(156, 163, 175), width=2)

    # Primary button (solid vs outline = hierarchy change), accent color swap
    by = top + 2 * field_pitch + 20
    if primary_solid:
        d.rectangle([250, by, 410, by + 46], fill=accent)
        d.text((290, by + 13), "Sign In", fill=(255, 255, 255), font=_font(18))
    else:
        d.rectangle([250, by, 410, by + 46], outline=(140, 140, 140), width=2)
        d.text((290, by + 13), "Sign In", fill=(120, 120, 120), font=_font(18))
    # Secondary action (kept constant)
    d.rectangle([430, by, 590, by + 46], outline=(140, 140, 140), width=2)
    d.text((445, by + 14), "Forgot password?", fill=(120, 120, 120), font=_font(14))

    # Helper text (contrast varies — used to show a measurable improvement)
    d.text((250, by + 70), "By continuing you agree to our Terms.",
           fill=helper_color, font=_font(13))
    return img


def make_pair() -> None:
    baseline = _render(
        title_size=34,
        subtitle_color=(68, 68, 68),     # #444 — good contrast
        field_pitch=90,                  # roomy spacing
        primary_solid=True,              # strong primary action
        accent=(37, 99, 235),            # blue
        helper_color=(170, 170, 170),    # #AAA — low contrast helper
    )
    baseline.save(HERE / "baseline_login.png")
    print("wrote", HERE / "baseline_login.png")

    current = _render(
        title_size=24,                   # 3) heading shrank
        subtitle_color=(200, 200, 200),  # 1) #C8C8C8 — contrast REGRESSION
        field_pitch=64,                  # 4) spacing COMPRESSED
        primary_solid=False,             # 2) primary hierarchy LOST
        accent=(13, 148, 136),           # 5) teal swap (neutral)
        helper_color=(85, 85, 85),       # 6) #555 — helper contrast IMPROVED
    )
    current.save(HERE / "current_login.png")
    print("wrote", HERE / "current_login.png")


if __name__ == "__main__":
    make_pair()
