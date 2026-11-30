"""Tests for app/analysis.py on a tiny synthetic gold dataset."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import analysis as an  # noqa: E402


def fc_table():
    rows = []
    # (year, partial, family, country, value)
    data = {
        2013: {"China": 600, "Vietnam": 200, "India": 100, "Peru": 100},
        2014: {"China": 400, "Vietnam": 300, "India": 200, "Peru": 100},
        2026: {"China": 100, "Vietnam": 100, "India": 100, "Peru": 100},      # partial year
    }
    for y, d in data.items():
        for c, v in d.items():
            rows.append([y, y == 2026, "Tops", c, float(v), 0.0, 0.0, 0])
    df = pd.DataFrame(rows, columns=["year", "is_partial_year", "garment_family", "country", "value_usd",
                                     "family_value_usd", "share_of_family", "rank_in_family"])
    other = df.copy()
    other["garment_family"] = "Bottoms"
    other["value_usd"] = other["value_usd"] / 2
    return pd.concat([df, other], ignore_index=True)


def test_full_years_exclude_partial():
    assert an.full_years(fc_table()) == [2013, 2014]


def test_families_start_with_all_and_sort_by_value():
    assert an.families(fc_table()) == ["All apparel", "Tops", "Bottoms"]


def test_share_wide_sums_to_one_and_groups_the_rest():
    w = an.share_wide(fc_table(), "Tops", top_n=2)
    assert list(w.index) == [2013, 2014]
    assert w.sum(axis=1).tolist() == pytest.approx([1.0, 1.0])
    assert w.columns[-1] == "All other"
    assert w.loc[2013, "All other"] == pytest.approx(0.2)           # India + Peru in 2013, top 2 are Vietnam, China


def test_hhi_known_value():
    h = an.hhi_series(fc_table(), "Tops")
    assert h.loc[2013] == pytest.approx(60 ** 2 + 20 ** 2 + 10 ** 2 + 10 ** 2)


def test_share_change_signs_and_all_apparel_matches_family():
    ch = an.share_change(fc_table(), "Tops", 2013, 2014)
    assert ch.loc["China", "change_pp"] == pytest.approx(-20.0)
    assert ch.loc["Vietnam", "change_pp"] == pytest.approx(10.0)
    assert ch.index[0] == "China"                                   # biggest loser first
    # all apparel has the same shares because Bottoms is Tops scaled by half
    assert an.hhi_series(fc_table(), "All apparel").loc[2013] == pytest.approx(an.hhi_series(fc_table(), "Tops").loc[2013])


def test_headline_stats():
    s = an.headline_stats(fc_table())
    assert (s["first_year"], s["last_year"]) == (2013, 2014)
    assert s["china_first"] == pytest.approx(0.6) and s["china_last"] == pytest.approx(0.4)
    assert s["top_loser"] == "China"
    assert s["top_gainer"] in {"Vietnam", "India"}                  # both gain 10 points in this fixture
    assert s["top_gainer_pp"] == pytest.approx(10.0)


def uv_df():
    rows = [[2014, False, "Tops", "DOZ", c, 0, 0, p] for c, p in [("China", 30.0), ("Vietnam", 36.0)]]
    return pd.DataFrame(rows, columns=["year", "is_partial_year", "garment_family", "unit", "country", "value_usd", "quantity", "unit_value_usd"])


def duty_df():
    rows = [[2014, False, "Tops", "China", 0, 0, 0, 0, 0.10, 0.20, 0, 0],
            [2014, False, "Tops", "Vietnam", 0, 0, 0, 0, 0.05, 0.10, 0, 0]]
    return pd.DataFrame(rows, columns=["year", "is_partial_year", "garment_family", "country", "value_usd", "freight_usd",
                                       "dutiable_value_usd", "calculated_duty_usd", "freight_pct_of_value",
                                       "duty_pct_of_value", "effective_duty_rate", "dutiable_share_of_value"])


def test_landed_cost_arithmetic():
    lc = an.landed_cost(uv_df(), duty_df(), "Tops", "DOZ", "China", 2014)
    assert lc["landed"] == pytest.approx(30.0 * (1 + 0.20 + 0.10))
    up = an.landed_cost(uv_df(), duty_df(), "Tops", "DOZ", "China", 2014, extra_tariff_pts=25, freight_multiplier=2)
    assert up["landed"] == pytest.approx(30.0 * (1 + 0.45 + 0.20))
    assert up["landed_base"] == pytest.approx(39.0)


def test_scenario_switch_and_missing_data():
    s = an.scenario(uv_df(), duty_df(), "Tops", "DOZ", "China", "Vietnam", 2014)
    assert s["to"]["landed"] == pytest.approx(36.0 * 1.15)
    assert s["change_pct"] == pytest.approx(36.0 * 1.15 / 39.0 - 1)
    assert an.scenario(uv_df(), duty_df(), "Tops", "DOZ", "China", "Peru", 2014) is None


def test_unit_value_series_hides_partial_year_by_default():
    uv = uv_df()
    extra = uv.iloc[[0]].assign(year=2026, is_partial_year=True, unit_value_usd=99.0)
    uv = pd.concat([uv, extra], ignore_index=True)
    assert 2026 not in an.unit_value_series(uv, "Tops", "DOZ", ["China"]).index
    assert 2026 in an.unit_value_series(uv, "Tops", "DOZ", ["China"], include_partial=True).index


def test_all_apparel_excludes_protective_unless_asked():
    fc = fc_table()
    prot = fc[fc["garment_family"] == "Tops"].copy()
    prot["garment_family"] = "Protective & medical"
    prot["value_usd"] = prot["value_usd"] * 10
    fc = pd.concat([fc, prot], ignore_index=True)
    assert an.families(fc)[:2] == ["All apparel", "All apparel incl. protective & medical"]
    base = an.family_country(fc, "All apparel").groupby("year")["value_usd"].sum()
    incl = an.family_country(fc, "All apparel incl. protective & medical").groupby("year")["value_usd"].sum()
    assert (incl > base).all() and base.loc[2013] == pytest.approx(1500.0)        # Tops 1000 + Bottoms 500
    assert an.family_country(fc, "Protective & medical")["value_usd"].sum() > 0
