#!/usr/bin/env python3
"""Draws footprint-ai's icon: a bare footprint with a spark in its sole, on the
rounded tile the other GluonTools icons use. Standard library only.

    python3 make_icon.py            # writes icon.svg beside this script
"""

from pathlib import Path

TOP, BOTTOM = "#3584e4", "#1a5fb4"  # the tile's gradient

SOLE = ("M50 52 C58 44 76 45 81 57 C85 67 78 74 76 83 C74 91 77 97 73 104 "
        "C69 111 57 111 53 103 C49 95 52 88 49 79 C46 70 42 60 50 52 Z")

# The toes, from the big one to the little one: centre x, y, radii, tilt in degrees.
TOES = [
    (50.5, 32.5, 7.6, 9.6, -8),
    (64.5, 29.5, 5.0, 6.8, 2),
    (75.5, 33.0, 4.4, 6.0, 12),
    (84.5, 39.5, 3.9, 5.2, 24),
    (91.0, 48.0, 3.4, 4.5, 36),
]


def spark(x: float, y: float, r: float, waist: float = 0.16) -> str:
    """A four-pointed star around (x, y)."""
    w = r * waist
    return (f"M{x:g} {y - r:g} Q{x + w:g} {y - w:g} {x + r:g} {y:g} Q{x + w:g} {y + w:g} {x:g} {y + r:g} "
            f"Q{x - w:g} {y + w:g} {x - r:g} {y:g} Q{x - w:g} {y - w:g} {x:g} {y - r:g} Z")


def icon() -> str:
    toes = "\n    ".join(f'<ellipse cx="{x:g}" cy="{y:g}" rx="{rx:g}" ry="{ry:g}" transform="rotate({a} {x:g} {y:g})"/>'
                         for x, y, rx, ry, a in TOES)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">
  <title>footprint-ai</title>
  <defs><linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="{TOP}"/><stop offset="1" stop-color="{BOTTOM}"/></linearGradient></defs>
  <rect x="4" y="8" width="120" height="118" rx="28" fill="#000" opacity=".18"/>
  <rect x="4" y="4" width="120" height="118" rx="28" fill="url(#bg)"/>
  <rect x="4" y="4" width="120" height="118" rx="28" fill="none" stroke="#fff" stroke-opacity=".15" stroke-width="2"/>
  <g fill="#fff">
    <path d="{SOLE}"/>
    {toes}
  </g>
  <path d="{spark(64.5, 63, 12)}" fill="{BOTTOM}"/>
</svg>
"""


if __name__ == "__main__":
    out = Path(__file__).resolve().parent / "icon.svg"
    out.write_text(icon(), encoding="utf-8")
    print(f"Written: {out}")
