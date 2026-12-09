#!/usr/bin/env python3
"""Contrast of the themes as Home Assistant's frontend draws them.

    theme_contrast.py      a table for every scene

Since Home Assistant 2026.12 controls follow a theme's primary-color: the frontend pulls the colour's relative
luminance into 0.3-0.6 by its OKLCH lightness, derives the tones ha-color-primary-05 to -95 from it and fills buttons
with tone 40, writing on it in ha-color-on-primary-loud (frontend 20261125.5, modules 42252 and 83126). This module
replays that in plain Python, so the tests can hold every scene to WCAG contrast without a browser.
"""
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'custom_components' / 'moin_hamburg'))

from render.palette import PALETTES, THEME_COLORS  # noqa: E402


def rgb(hex_color):
    h = hex_color.lstrip('#')
    return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]


def to_hex(c):
    return '#' + ''.join(f'{max(0, min(255, round(v * 255))):02x}' for v in c)


def _lin(v):
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _gamma(v):
    return 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055


def luminance(c):
    r, g, b = (_lin(v) for v in c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a, b):
    """WCAG 2 contrast ratio of two colours given as [r, g, b] in 0..1."""
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _oklch(c):
    r, g, b = (_lin(v) for v in c)
    lms = [0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b,
           0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b,
           0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b]
    l, m, s = (math.copysign(abs(x) ** (1 / 3), x) for x in lms)
    L = 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s
    A = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
    B = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
    return [L, math.hypot(A, B), math.atan2(B, A)]


def _rgb_from_oklch(L, C, H):
    A, B = C * math.cos(H), C * math.sin(H)
    l = (L + 0.3963377774 * A + 0.2158037573 * B) ** 3
    m = (L - 0.1055613458 * A - 0.0638541728 * B) ** 3
    s = (L - 0.0894841775 * A - 1.2914855480 * B) ** 3
    linear = [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
              -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
              -0.0041960863 * l - 0.7034186147 * m + 1.7076724919 * s]
    return [min(1, max(0, _gamma(v))) for v in linear]


def normalised(c):
    """The frontend's base colour: relative luminance outside 0.3-0.6 is moved to the nearer end."""
    y = luminance(c)
    if 0.3 <= y <= 0.6:
        return c
    L, C, H = _oklch(c)
    target, lo, hi, mid = (0.3 if y < 0.3 else 0.6), 0.0, 1.0, L
    for _ in range(10):
        mid = (lo + hi) / 2
        y = luminance(_rgb_from_oklch(mid, C, H))
        if abs(y - target) < .01:
            break
        lo, hi = (mid, hi) if y < target else (lo, mid)
    return _rgb_from_oklch(mid, C, H)


def tone(base, t):
    """ha-color-primary-<t> for a normalised base colour, as the frontend derives it."""
    L, C, H = _oklch(base)
    if t == 50:
        return base
    if t < 50:
        return _rgb_from_oklch(L * t / 50, C * (.9 + .1 * t / 50), H)
    k = (t - 50) / 45
    return _rgb_from_oklch(min(1, L + (1 - L) * k), C * max(0, 1 - .7 * k), H)


def over(rgba, behind):
    """A CSS rgba() colour laid over an opaque one."""
    *c, a = (float(x) for x in rgba[rgba.index('(') + 1:-1].split(','))
    return [a * c[i] / 255 + (1 - a) * behind[i] for i in range(3)]


def scene(name):
    """The contrasts that matter for one scene."""
    top, card, accent, ground = THEME_COLORS[name]
    button = tone(normalised(rgb(accent)), 40)
    sky = rgb(PALETTES[name]['sky'][-1][1])           # the lightest part of the sky, right above the skyline
    return {'text on button': ratio(rgb(ground), button), 'text on accent': ratio(rgb(ground), rgb(accent)),
            'accent on card': ratio(rgb(accent), over(card, rgb(ground))),
            'accent on card over sky': ratio(rgb(accent), over(card, sky)), 'button': to_hex(button)}


def main():
    print(f'{"scene":13} button   text/button text/accent accent/card accent/card over sky')
    for name in THEME_COLORS:
        c = scene(name)
        print(f'{name:13} {c["button"]} {c["text on button"]:8.2f} {c["text on accent"]:10.2f} '
              f'{c["accent on card"]:10.2f} {c["accent on card over sky"]:12.2f}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
