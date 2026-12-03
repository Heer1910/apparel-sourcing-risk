"""The dashboard's colours must stay readable on its paper background."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import theme  # noqa: E402

TEXT_ON_PAPER = {"ink": theme.INK, "muted": theme.MUTED, "madder": theme.MADDER, "indigo": theme.INDIGO,
                 "ochre": theme.OCHRE, "sage": theme.SAGE, "plum": theme.PLUM, "teal": theme.TEAL, "stone": theme.STONE}


@pytest.mark.parametrize("name,colour", TEXT_ON_PAPER.items())
def test_text_colours_meet_wcag_aa_on_paper(name, colour):
    assert theme.contrast(colour, theme.PAPER) >= 4.5, f"{name} {colour} is too faint on the paper background"


def test_every_country_and_fallback_colour_is_readable_as_a_label():
    for colour in list(theme.COUNTRY_COLORS.values()) + theme.FALLBACK:
        assert theme.contrast(colour, theme.PAPER) >= 4.5, colour


@pytest.mark.parametrize("name,colour", theme.BAR_COLORS.items())
def test_white_labels_are_readable_on_bars(name, colour):
    assert theme.contrast("#FFFFFF", colour) >= 4.5, name


def test_gridlines_are_subtle_but_present():
    assert 1.1 < theme.contrast(theme.GRID, theme.PAPER) < 2.0


def test_streamlit_theme_matches_the_design_tokens():
    cfg = (Path(__file__).resolve().parents[1] / ".streamlit" / "config.toml").read_text().lower()
    assert theme.PAPER.lower() in cfg and theme.INK.lower() in cfg and theme.MADDER.lower() in cfg and 'base = "light"' in cfg
