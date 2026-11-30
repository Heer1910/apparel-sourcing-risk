"""Tests for build_gold.py on a small synthetic silver table."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_gold as bg  # noqa: E402

COLS = ["month", "year", "CTY_CODE", "CTY_NAME", "is_aggregate", "I_COMMODITY", "I_COMMODITY_SDESC",
        "GEN_VAL_YR", "GEN_CIF_YR", "GEN_CHA_YR", "GEN_QY1_YR", "UNIT_QY1", "DUT_VAL_YR", "CAL_DUT_YR"]


def silver():
    r = [
        ["2024-12", 2024, "-",    "TOTAL FOR ALL COUNTRIES", True,  "6109100004", "T-SHIRTS", 1000, 1100, 100, 100, "DOZ", 800, 80],
        ["2024-12", 2024, "0003", "EUROPEAN UNION",          True,  "6109100004", "T-SHIRTS", 100, 110, 10, 10, "DOZ", 90, 9],
        ["2024-12", 2024, "5330", "INDIA",                   False, "6109100004", "T-SHIRTS", 600, 660, 60, 60, "DOZ", 500, 50],
        ["2024-12", 2024, "5380", "BANGLADESH",              False, "6109100004", "T-SHIRTS", 300, 330, 30, 30, "DOZ", 250, 25],
        ["2024-12", 2024, "5700", "CHINA",                   False, "6109100004", "T-SHIRTS", 100, 110, 10, 0,  "-",   0,   0],
        ["2024-12", 2024, "5330", "INDIA",                   False, "6104420010", "DRESS",    200, 220, 20, 10, "NO",  200, 40],
        ["2026-09", 2026, "5330", "INDIA",                   False, "6109100004", "T-SHIRTS", 50, 55, 5, 5, "DOZ", 40, 4],
    ]
    return pd.DataFrame(r, columns=COLS)


@pytest.mark.parametrize("code,family", [
    ("6109100004", "Tops"), ("6110200000", "Sweaters & knitwear"), ("6104420010", "Dresses & skirts"),
    ("6104520010", "Dresses & skirts"), ("6104620010", "Bottoms"), ("6104310010", "Tailoring & sets"),
    ("6203420010", "Bottoms"), ("6203310010", "Tailoring & sets"), ("6204620010", "Bottoms"),
    ("6211110000", "Activewear & swimwear"), ("6211430010", "Other apparel"),
    ("6115950000", "Hosiery & socks"), ("6210105000", "Protective & medical"), ("6210200010", "Outerwear"), ("6217100000", "Accessories"), ("6201930000", "Outerwear"),
])
def test_garment_family_mapping(code, family):
    assert bg.garment_family(code) == family


def test_aggregates_are_dropped_and_unit_value_blank_when_no_quantity():
    f = bg.build_fct(silver(), "YR")
    assert not f["country"].str.contains("Total|European", case=False).any()
    china = f[f["country"] == "China"].iloc[0]
    assert np.isnan(china["unit_value_usd"])                      # quantity 0 -> no price
    india = f[(f["country"] == "India") & (f["hs10"] == "6109100004") & (f["year"] == 2024)].iloc[0]
    assert india["unit_value_usd"] == pytest.approx(10.0)         # 600 / 60 dozen
    assert india["freight_pct_of_value"] == pytest.approx(0.10)
    assert india["effective_duty_rate"] == pytest.approx(0.10)    # 50 / 500


def test_partial_year_flag():
    f = bg.build_fct(silver(), "YR")
    assert f.loc[f["year"] == 2026, "is_partial_year"].all()
    assert not f.loc[f["year"] == 2024, "is_partial_year"].any()


def test_shares_sum_to_one_and_hhi_is_correct():
    m = bg.mart_family_country(bg.build_fct(silver(), "YR"))
    tops = m[(m["year"] == 2024) & (m["garment_family"] == "Tops")]
    assert tops["share_of_family"].sum() == pytest.approx(1.0)
    c = bg.mart_concentration(m)
    row = c[(c["year"] == 2024) & (c["garment_family"] == "Tops")].iloc[0]
    # India 600/1000, Bangladesh 300/1000, China 100/1000 -> 60^2 + 30^2 + 10^2
    assert row["hhi"] == pytest.approx(3600 + 900 + 100)
    assert row["top_supplier"] == "India" and row["top1_share"] == pytest.approx(0.6)
    assert row["share_india"] == pytest.approx(0.6) and row["share_china"] == pytest.approx(0.1)
    assert row["share_vietnam"] == 0


def test_unit_values_never_mix_units():
    uv = bg.mart_unit_value(bg.build_fct(silver(), "YR"))
    assert set(uv["unit"]) == {"DOZ", "NO"}
    w = uv[(uv["country"] == "World") & (uv["garment_family"] == "Tops") & (uv["year"] == 2024)].iloc[0]
    assert w["unit_value_usd"] == pytest.approx(900 / 90)         # India + Bangladesh only (China has no quantity)


def test_duty_freight_mart_and_outputs_written(tmp_path):
    t = bg.build_all(silver(), "YR", out=tmp_path)
    assert (tmp_path / "mart_concentration.csv").exists()
    d = t["mart_duty_freight"]
    row = d[(d["country"] == "India") & (d["garment_family"] == "Tops") & (d["year"] == 2024)].iloc[0]
    assert row["freight_pct_of_value"] == pytest.approx(0.10)


@pytest.mark.parametrize("raw,expected", [
    ("KOREA, SOUTH", "Korea, South"), ("BURMA (MYANMAR)", "Burma (Myanmar)"), ("TIMOR-LESTE", "Timor-Leste"),
    ("CÔTE D'IVOIRE", "Côte D'ivoire"), ("UNITED ARAB EMIRATES", "United Arab Emirates"),
])
def test_title_case_rule(raw, expected):
    assert bg.title_case(raw) == expected


def test_price_outliers_are_flagged_and_excluded_from_prices_only():
    rows = []
    for name, val, qty in [("INDIA", 600_000, 30_000), ("VIETNAM", 500_000, 25_000), ("PERU", 400_000, 20_000),
                           ("MEXICO", 900_000, 90_000_000),      # absurd quantity -> $0.01 per unit
                           ("CHINA", 50_000, 2)]:                # small row: never judged on price
        rows.append(["2024-12", 2024, "5000", name, False, "6109100004", "T-SHIRTS", val, val * 1.1, val * 0.1, qty, "DOZ", val, val * 0.1])
    df = pd.DataFrame(rows, columns=COLS)
    f = bg.build_fct(df, "YR")
    flagged = set(f.loc[f["is_price_outlier"], "country"])
    assert flagged == {"Mexico"}
    uv = bg.mart_unit_value(f)
    world = uv[(uv["country"] == "World")].iloc[0]
    assert world["quantity"] == 30_000 + 25_000 + 20_000 + 2        # Mexico left out, small China row kept
    assert "Mexico" not in set(uv["country"])
    fam = bg.mart_family_country(f)                                  # value tables still include Mexico
    assert "Mexico" in set(fam["country"])
