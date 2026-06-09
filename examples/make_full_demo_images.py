"""Generate COMPREHENSIVE demo screenshots that exercise all 5 design principles.

Outputs (new files — nothing existing is overwritten):

  Level 1 (single screenshot, deliberate flaws in every principle):
    examples/audit_full.png

  Level 2 (before/after pair, changes spanning every principle + improvements):
    examples/baseline_full.png   (clean)
    examples/current_full.png    (regressed, with one improvement)

Flaws are deliberately obvious so a real agent run detects them across:
  Visual Hierarchy · Contrast (WCAG AA) · Spacing · Alignment · Consistency

Run:  python examples/make_full_demo_images.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).parent
W, H = 900, 780
LEFT = 200          # canonical left edge for aligned content
FIELD_W = 500


def _f(size: int, bold: bool = False):
    for name in (("arialbd.ttf" if bold else "arial.ttf"), "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _field(d, x, y, label, *, border, radius=6, border_w=2, label_color=(55, 65, 81)):
    d.text((x, y), label, fill=label_color, font=_f(15))
    d.rounded_rectangle([x, y + 22, x + FIELD_W, y + 58], radius=radius,
                        outline=border, width=border_w)


def render(*, subtitle_color, title_size, primary_solid, accent,
           email_x_offset, field_ys, confirm_mismatch, helper_color,
           field_border, center_heading=False) -> Image.Image:
    """Render the account card. Parameters control each principle's quality.

    field_ys: explicit Y for [Full name, Email, Password, Confirm] — controls
    SPACING rhythm. email_x_offset and center_heading control ALIGNMENT.
    """
    img = Image.new("RGB", (W, H), (245, 247, 250))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([150, 40, 750, 740], radius=16, fill=(255, 255, 255),
                        outline=(228, 231, 235), width=1)

    # Heading + subtitle. ALIGNMENT defect: when center_heading, the heading and
    # subtitle are centered while every field below is left-aligned — a clear
    # alignment inconsistency.
    head, sub = "Create your account", "Join 10,000+ teams already onboard"
    if center_heading:
        hx = (W - d.textlength(head, font=_f(title_size, bold=True))) / 2
        sx = (W - d.textlength(sub, font=_f(16))) / 2
    else:
        hx = sx = LEFT
    d.text((hx, 80), head, fill=(17, 24, 39), font=_f(title_size, bold=True))
    d.text((sx, 80 + title_size + 12), sub, fill=subtitle_color, font=_f(16))

    yn, ye, yp, yc = field_ys
    _field(d, LEFT, yn, "Full name", border=field_border)
    # Email — ALIGNMENT defect: label stays at LEFT, but the input box is shifted
    # right, so the box no longer lines up with its label or the other fields.
    if email_x_offset:
        d.text((LEFT, ye), "Email", fill=(55, 65, 81), font=_f(15))
        d.rounded_rectangle([LEFT + email_x_offset, ye + 22,
                             LEFT + email_x_offset + FIELD_W, ye + 58],
                            radius=6, outline=field_border, width=2)
    else:
        _field(d, LEFT, ye, "Email", border=field_border)
    _field(d, LEFT, yp, "Password", border=field_border)
    # Confirm — consistency mismatch (thick black border, big radius) when flawed
    cb = (20, 20, 20) if confirm_mismatch else field_border
    cr = 18 if confirm_mismatch else 6
    cw = 4 if confirm_mismatch else 2
    _field(d, LEFT, yc, "Confirm password", border=cb, radius=cr, border_w=cw)

    # Buttons — hierarchy (primary_solid) + consistency (shape/color mismatch)
    by = yc + 92
    if primary_solid:
        d.rounded_rectangle([LEFT, by, LEFT + 240, by + 50], radius=8, fill=accent)
        d.text((LEFT + 50, by + 15), "Create account", fill=(255, 255, 255), font=_f(17, bold=True))
    else:
        # primary reduced to a flat gray outline == same weight as secondary
        d.rounded_rectangle([LEFT, by, LEFT + 240, by + 50], radius=2, outline=(150, 150, 150), width=2)
        d.text((LEFT + 50, by + 15), "Create account", fill=(140, 140, 140), font=_f(17))
    # Secondary — when mismatch, a pill with teal border (clashes with primary's square gray)
    sec_radius = 25 if confirm_mismatch else 8
    sec_outline = (13, 148, 136) if confirm_mismatch else (150, 150, 150)
    d.rounded_rectangle([LEFT + 260, by, LEFT + 500, by + 50], radius=sec_radius,
                        outline=sec_outline, width=2)
    d.text((LEFT + 330, by + 15), "Cancel", fill=(120, 120, 120), font=_f(17))

    # Helper / legal text (contrast varies — used for a measurable improvement)
    d.text((LEFT, by + 78), "By continuing you agree to our Terms and Privacy Policy.",
           fill=helper_color, font=_f(13))
    return img


# Even rhythm (clean) vs. uneven rhythm (flawed): Password/Confirm jammed together.
EVEN_YS = (190, 290, 390, 490)
UNEVEN_YS = (190, 330, 430, 496)   # big gaps then Confirm crammed under Password


def main() -> None:
    # ── Level 1: every principle flawed in ONE screenshot ────────────────────
    audit_full = render(
        subtitle_color=(200, 200, 200),    # Contrast: light gray on white -> AA fail
        title_size=20,                     # Hierarchy: heading barely larger than body
        primary_solid=False,               # Hierarchy: primary == secondary weight
        accent=(37, 99, 235),
        email_x_offset=70,                 # Alignment: Email field clearly shifted right
        field_ys=UNEVEN_YS,                # Spacing: Confirm crammed under Password
        confirm_mismatch=True,             # Consistency: clashing borders/shapes/colors
        helper_color=(190, 190, 190),
        field_border=(196, 201, 208),
        center_heading=True,
    )
    audit_full.save(HERE / "audit_full.png")
    print("wrote", HERE / "audit_full.png")

    # ── Level 2 BASELINE: clean across every principle ───────────────────────
    baseline = render(
        subtitle_color=(75, 85, 99),       # good contrast
        title_size=30,                     # clear hierarchy
        primary_solid=True,                # strong primary action
        accent=(37, 99, 235),              # consistent blue
        email_x_offset=0,                  # aligned
        field_ys=EVEN_YS,                  # even spacing
        confirm_mismatch=False,            # consistent styles
        helper_color=(175, 175, 175),      # low-contrast helper (improves later)
        field_border=(156, 163, 175),
    )
    baseline.save(HERE / "baseline_full.png")
    print("wrote", HERE / "baseline_full.png")

    # ── Level 2 CURRENT: regressions in every principle + 1 improvement ───────
    current = render(
        subtitle_color=(200, 200, 200),    # Contrast REGRESSION
        title_size=20,                     # Hierarchy REGRESSION (heading shrank)
        primary_solid=False,               # Hierarchy REGRESSION (primary lost fill)
        accent=(13, 148, 136),             # Consistency: brand color swapped
        email_x_offset=70,                 # Alignment REGRESSION
        field_ys=UNEVEN_YS,                # Spacing REGRESSION (compressed)
        confirm_mismatch=True,             # Consistency REGRESSION
        helper_color=(85, 85, 85),         # Contrast IMPROVEMENT (helper darker)
        field_border=(156, 163, 175),
        center_heading=True,
    )
    current.save(HERE / "current_full.png")
    print("wrote", HERE / "current_full.png")


if __name__ == "__main__":
    main()
