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


def duty_table():
    rows = []
    for y, partial in [(2024, False), (2025, False), (2026, True)]:
        for c, v, fr, du, dv in [("China", 1000, 70, 220 if y < 2025 else 440, 1000), ("Vietnam", 2000, 60, 370 if y < 2025 else 570, 2000)]:
            rows.append([y, partial, "Tops", c, v, fr, dv, du])
    for r in list(rows):
        rows.append([r[0], r[1], "Protective & medical", r[3], r[4] * 10, 0, r[6] * 10, 0])
    return pd.DataFrame(rows, columns=["year", "is_partial_year", "garment_family", "country", "value_usd",
                                       "freight_usd", "dutiable_value_usd", "calculated_duty_usd"])


def test_duty_total_excludes_protective_and_partial_year():
    d = an.duty_total(duty_table(), "All apparel")
    assert list(d.index) == [2024, 2025]
    assert d.loc[2024, "duty_pct"] == pytest.approx((220 + 370) / 3000 * 100)
    assert d.loc[2025, "duty_pct"] == pytest.approx((440 + 570) / 3000 * 100)
    assert d.loc[2024, "freight_pct"] == pytest.approx(130 / 3000 * 100)
    incl = an.duty_total(duty_table(), "All apparel incl. protective & medical")
    assert incl.loc[2024, "duty_pct"] < d.loc[2024, "duty_pct"]       # protective lines carry no duty and dilute it


def test_duty_by_country_orders_by_value_and_reports_both_years():
    out = an.duty_by_country(duty_table(), "Tops", 2024, 2025, top_n=2)
    assert out.index.tolist() == ["Vietnam", "China"]
    assert out.loc["China", "duty_start"] == pytest.approx(22.0) and out.loc["China", "duty_end"] == pytest.approx(44.0)


def test_family_dumbbell_and_share_lines():
    fc = fc_table()
    d = an.family_dumbbell(fc, "China", 2013, 2014)
    assert set(d.index) == {"Tops", "Bottoms"}
    assert d.loc["Tops", "start"] == pytest.approx(60.0) and d.loc["Tops", "end"] == pytest.approx(40.0)
    assert d.loc["Tops", "change_pp"] == pytest.approx(-20.0)
    lines = an.share_lines(fc, "Tops", ["China", "Vietnam", "Nowhere"])
    assert list(lines.columns) == ["China", "Vietnam"] and list(lines.index) == [2013, 2014]
    assert an.leaders(fc, "Tops", 2014, 2) == ["China", "Vietnam"]


def test_headline_reports_leader_change():
    fc = fc_table()
    # make Vietnam the leader in 2014
    fc.loc[(fc["country"] == "Vietnam") & (fc["year"] == 2014), "value_usd"] = 900.0
    h = an.headline(fc, duty_table().assign(year=lambda d: d["year"].replace({2024: 2013, 2025: 2014, 2026: 2026})))
    assert h["leader_prev"] == "China" and h["leader_last"] == "Vietnam"
    assert h["china_first"] > h["china_last"]                          # China fell between the two years


def test_cost_stack_adds_up():
    cs = an.cost_stack(uv_df(), duty_df(), "Tops", "DOZ", "China", 2014)
    assert cs["price"] + cs["duty"] + cs["freight"] == pytest.approx(cs["landed"])


def test_default_gold_dir_prefers_local_build_then_committed_copy(tmp_path):
    assert an.default_gold_dir(tmp_path) == tmp_path / "app_data"
    (tmp_path / "data" / "gold").mkdir(parents=True)
    assert an.default_gold_dir(tmp_path) == tmp_path / "app_data"          # folder exists but is empty
    (tmp_path / "data" / "gold" / "mart_family_country.csv").write_text("x")
    assert an.default_gold_dir(tmp_path) == tmp_path / "data" / "gold"
