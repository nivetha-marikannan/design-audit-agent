"""Generate the Level 3 (autonomous monitoring) demo assets.

Produces three renders of the same "Acme Dashboard" page so the monitor demo can
show capture -> baseline -> mask -> compare with no live website:

  monitor_v1.png        BASELINE  — healthy: good subtitle contrast, solid CTA,
                                    clock reads 14:32:07
  monitor_v2.png        CURRENT   — a deploy regressed two things AND the clock
                                    moved to 14:35:11:
                                      * subtitle #444 -> #C8C8C8  (a11y contrast drop)
                                      * primary button solid -> outline (hierarchy lost)
  monitor_v2_probe.png  PROBE     — the SAME current state a moment later; only
                                    the clock ticked to 14:35:14

The clock is the trap: it differs between baseline and current, so a naive
monitor would flag it. The probe proves the clock is volatile (it changes with no
deploy), so Level 3 auto-masks it and reports only the two real regressions.

Run:  python examples/make_monitoring_demo.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).parent
W, H = 900, 560


def _font(size: int):
    for name in ("arialbd.ttf", "arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _render(*, subtitle_color, primary_solid, accent, clock_text) -> Image.Image:
    img = Image.new("RGB", (W, H), (243, 244, 246))
    d = ImageDraw.Draw(img)

    # Card
    d.rounded_rectangle([60, 60, W - 60, H - 60], radius=18, fill=(255, 255, 255),
                        outline=(229, 231, 235), width=2)

    # Top bar: title + a live "last updated" clock (the volatile widget)
    d.text((90, 92), "Acme Dashboard", fill=(17, 24, 39), font=_font(30))
    clock = f"Last updated {clock_text}"
    cf = _font(16)
    tw = d.textlength(clock, font=cf)
    d.rounded_rectangle([W - 90 - tw - 24, 92, W - 90, 122], radius=12,
                        fill=(243, 244, 246))
    d.text((W - 90 - tw - 12, 98), clock, fill=(107, 114, 128), font=cf)

    # Subtitle — contrast varies between baseline and current
    d.text((90, 150), "Welcome back — here is your account overview",
           fill=subtitle_color, font=_font(18))

    # Two metric tiles (kept constant — should not be flagged)
    for i, (label, val) in enumerate((("Active users", "12,481"),
                                      ("Revenue", "$48.2k"))):
        x = 90 + i * 360
        d.rounded_rectangle([x, 200, x + 320, 300], radius=12,
                            fill=(249, 250, 251), outline=(229, 231, 235), width=2)
        d.text((x + 20, 220), label, fill=(107, 114, 128), font=_font(16))
        d.text((x + 20, 248), val, fill=(17, 24, 39), font=_font(30))

    # Primary CTA — solid (strong) vs outline (hierarchy lost)
    by = 350
    if primary_solid:
        d.rounded_rectangle([90, by, 270, by + 52], radius=10, fill=accent)
        d.text((128, by + 15), "View report", fill=(255, 255, 255), font=_font(18))
    else:
        d.rounded_rectangle([90, by, 270, by + 52], radius=10,
                            outline=(156, 163, 175), width=2)
        d.text((128, by + 15), "View report", fill=(140, 140, 140), font=_font(18))
    # Secondary (constant)
    d.rounded_rectangle([290, by, 470, by + 52], radius=10,
                        outline=(156, 163, 175), width=2)
    d.text((322, by + 15), "Settings", fill=(120, 120, 120), font=_font(18))

    # Footer helper (constant, fine contrast)
    d.text((90, 440), "Data refreshes every 5 minutes.",
           fill=(75, 85, 99), font=_font(15))
    return img


def main() -> None:
    baseline = _render(subtitle_color=(68, 68, 68), primary_solid=True,
                       accent=(37, 99, 235), clock_text="14:32:07")
    baseline.save(HERE / "monitor_v1.png")

    current = _render(subtitle_color=(200, 200, 200),  # contrast REGRESSION
                      primary_solid=False,             # hierarchy LOST
                      accent=(37, 99, 235), clock_text="14:35:11")
    current.save(HERE / "monitor_v2.png")

    probe = _render(subtitle_color=(200, 200, 200), primary_solid=False,
                    accent=(37, 99, 235), clock_text="14:35:14")  # clock ticked
    probe.save(HERE / "monitor_v2_probe.png")

    for n in ("monitor_v1.png", "monitor_v2.png", "monitor_v2_probe.png"):
        print("wrote", HERE / n)


if __name__ == "__main__":
    main()
