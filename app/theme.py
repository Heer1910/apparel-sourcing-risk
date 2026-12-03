"""Design tokens for the dashboard. Kept separate from app.py so a test can check their contrast."""

PAPER, INK, MUTED, GRID = "#F6F1E7", "#1B1B1B", "#5A5547", "#DCD4C1"
MADDER, INDIGO, OCHRE, SAGE, PLUM, TEAL, STONE = "#A63D2A", "#1F3A5F", "#8A5A00", "#3F6B4B", "#6F4A68", "#2F6F7E", "#6E675A"
COUNTRY_COLORS = {"China": MADDER, "Vietnam": INDIGO, "Bangladesh": OCHRE, "India": SAGE, "Cambodia": PLUM,
                  "Indonesia": TEAL, "World": INK}
FALLBACK = ["#7B5E3B", "#4F5D75", "#8C4A5E", "#5C6B3C", "#7F5B22", "#3E5F5A"]
BAR_COLORS = {"price": INDIGO, "duty": MADDER, "freight": OCHRE}   # white labels sit on these


def _lum(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio between two hex colours."""
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)
