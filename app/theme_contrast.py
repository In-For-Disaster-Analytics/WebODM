"""Colour helpers for the Theme tokens (UX-49, WS3.1).

Pure module: no Django imports, so the template tag, the admin and plain unit tests
can all use it. See docs/design/2026-12-05-theme-tokens.md, sections 3 and 5.
"""
from collections import namedtuple

_HEX_DIGITS = set('0123456789abcdefABCDEF')

# Text used on the fixed coloured buttons (--wo-on-accent in fork.css).
ON_ACCENT = '#ffffff'

# WCAG AA for normal text.
MIN_CONTRAST = 4.5

# The text/background pairs that actually render, as (text, background, label).
# "text" is either a Theme field name or the literal ON_ACCENT. Tertiary, button_default
# and button_danger are not here: no core rule uses them for text any more.
RENDERING_PAIRS = (
    ('primary', 'secondary', 'Text on the page background (Primary on Secondary)'),
    (ON_ACCENT, 'button_primary', 'Text on primary buttons (white on Button Primary)'),
    ('header_primary', 'header_background', 'Text in the header (Header Primary on Header Background)'),
    ('primary', 'highlight', 'Text on panels (Primary on Highlight)'),
    ('primary', 'success', 'Text on the success notice (Primary on Success)'),
    ('primary', 'failed', 'Text on the failed notice (Primary on Failed)'),
)

FailingPair = namedtuple('FailingPair', 'text background label ratio')


def normalize_hex(value):
    """Return value as '#rrggbb' (lower case), expanding 3-digit input, or None if invalid."""
    if not isinstance(value, str):
        return None
    color = value.strip()
    if color.startswith('#'):
        color = color[1:]
    if len(color) == 3 and all(ch in _HEX_DIGITS for ch in color):
        color = ''.join(ch * 2 for ch in color)
    if len(color) == 6 and all(ch in _HEX_DIGITS for ch in color):
        return '#' + color.lower()
    return None


def _channel(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(value):
    """WCAG 2.x relative luminance of a hex colour."""
    color = normalize_hex(value)
    if color is None:
        raise ValueError("Invalid hex colour: %r" % (value,))
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def contrast_ratio(fg, bg):
    """WCAG 2.x contrast ratio (1 to 21) between two hex colours."""
    a, b = relative_luminance(fg), relative_luminance(bg)
    lighter, darker = max(a, b), min(a, b)
    return (lighter + 0.05) / (darker + 0.05)


def failing_pairs(values):
    """Return the rendering pairs below 4.5:1.

    values maps Theme field names to hex strings. A pair is skipped when either colour
    is missing or not a valid hex colour.
    """
    failing = []
    for text, background, label in RENDERING_PAIRS:
        fg = text if text == ON_ACCENT else values.get(text)
        bg = values.get(background)
        if normalize_hex(fg) is None or normalize_hex(bg) is None:
            continue
        ratio = contrast_ratio(fg, bg)
        if ratio < MIN_CONTRAST:
            failing.append(FailingPair(text, background, label, ratio))
    return failing


def warning_message(pair):
    """Admin-facing sentence for one failing pair."""
    return "%s is %.1f:1, below the %.1f:1 needed for normal text." % (
        pair.label, pair.ratio, MIN_CONTRAST)
