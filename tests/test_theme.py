"""Theme contrast: every scene stays readable as Home Assistant's frontend draws it (tools/theme_contrast.py).

Runs with pytest or on its own: python3 tests/test_theme.py
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / 'custom_components' / 'moin_hamburg'), str(ROOT / 'tools')]
sys.dont_write_bytecode = True

import render  # noqa: E402
import theme_contrast as tc  # noqa: E402


def test_text_on_buttons_and_accents():
    """Text on filled buttons and on accent-coloured areas: 4.5:1, WCAG AA for normal text."""
    for name in render.THEME_COLORS:
        c = tc.scene(name)
        assert c['text on button'] >= 4.5, (name, c)
        assert c['text on accent'] >= 4.5, (name, c)


def test_accent_on_cards():
    """Switches, icons and links in the accent colour on a card: 3:1 (WCAG for controls), also over a light sky."""
    for name in render.THEME_COLORS:
        c = tc.scene(name)
        assert c['accent on card'] >= 3 and c['accent on card over sky'] >= 3, (name, c)


def test_the_theme_writes_dark_text_on_accents():
    top, card, accent, ground = render.THEME_COLORS['day-clear']
    text = render.theme_yaml('day-clear', '/a.svg', '/b.svg', ('moin-hamburg', 'moin-hamburg-still'))
    for variable in ('text-primary-color', 'text-accent-color', 'ha-color-on-primary-loud'):
        assert text.count(f"      {variable}: '{ground}'") == 2, variable


def test_replay_of_the_frontend():
    """Spot checks against Home Assistant's own numbers: its default blue keeps its tone, a light colour is pulled
    down to a relative luminance of 0.6, a dark one up to 0.3."""
    assert tc.normalised(tc.rgb('#03a9f4')) == tc.rgb('#03a9f4')
    assert abs(tc.luminance(tc.normalised(tc.rgb('#ffe0c0'))) - 0.6) < .011
    assert abs(tc.luminance(tc.normalised(tc.rgb('#102030'))) - 0.3) < .011
    assert tc.to_hex(tc.tone(tc.rgb('#03a9f4'), 50)) == '#03a9f4'
    assert tc.luminance(tc.tone(tc.rgb('#03a9f4'), 40)) < tc.luminance(tc.rgb('#03a9f4'))


if __name__ == '__main__':
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith('test_') and callable(f)]
    failed = 0
    for name, f in tests:
        try:
            f()
        except AssertionError as e:
            failed += 1
            print(f'FAIL {name}: {e}')
    print(f'{len(tests) - failed} of {len(tests)} tests passed')
    sys.exit(1 if failed else 0)
