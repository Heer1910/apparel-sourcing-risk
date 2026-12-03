"""
analysis.py
Pure functions behind the dashboard. They read the gold tables built by build_gold.py,
so every number in the app can be reproduced and tested outside Streamlit.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ALL = "All apparel"
ALL_INCL = "All apparel incl. protective & medical"
PROTECTIVE = "Protective & medical"     # nonwoven disposable clinical garments; 2020 pandemic surge distorts trends
def default_gold_dir(root: Path) -> Path:
    """Local build output if present, otherwise the small committed copy in app_data/ (used when the app is deployed)."""
    local = root / "data" / "gold"
    return local if (local / "mart_family_country.csv").exists() else root / "app_data"


GOLD_DEFAULT = default_gold_dir(Path(__file__).resolve().parent.parent)


def load_gold(path: Path = GOLD_DEFAULT) -> dict[str, pd.DataFrame]:
    names = ["mart_family_country", "mart_concentration", "mart_unit_value", "mart_duty_freight"]
    return {n: pd.read_csv(Path(path) / f"{n}.csv") for n in names}


def full_years(fc: pd.DataFrame) -> list[int]:
    """Years that are complete (not year-to-date)."""
    partial = set(fc.loc[fc["is_partial_year"], "year"])
    return sorted(set(fc["year"]) - partial)


def families(fc: pd.DataFrame) -> list[str]:
    totals = fc.groupby("garment_family")["value_usd"].sum().sort_values(ascending=False)
    names = totals.index.tolist()
    return [ALL] + ([ALL_INCL] if PROTECTIVE in names else []) + names


def family_country(fc: pd.DataFrame, family: str) -> pd.DataFrame:
    """Year x country values and shares for one family, or all apparel combined."""
    if family == ALL:
        d = fc[fc["garment_family"] != PROTECTIVE]
    elif family == ALL_INCL:
        d = fc
    else:
        d = fc[fc["garment_family"] == family]
    g = d.groupby(["year", "is_partial_year", "country"], as_index=False)["value_usd"].sum()
    g["total_usd"] = g.groupby("year")["value_usd"].transform("sum")
    g["share"] = g["value_usd"] / g["total_usd"]
    return g


def share_wide(fc: pd.DataFrame, family: str, top_n: int = 8, include_partial: bool = False) -> pd.DataFrame:
    """Years in rows; top suppliers (ranked in the latest included year) plus 'All other' in columns, as shares."""
    g = family_country(fc, family)
    if not include_partial:
        g = g[~g["is_partial_year"]]
    last = g["year"].max()
    top = g[g["year"] == last].nlargest(top_n, "value_usd")["country"].tolist()
    g = g.assign(group=np.where(g["country"].isin(top), g["country"], "All other"))
    w = g.groupby(["year", "group"])["share"].sum().unstack(fill_value=0.0)
    return w[top + (["All other"] if "All other" in w.columns else [])]


def hhi_series(fc: pd.DataFrame, family: str, include_partial: bool = False) -> pd.Series:
    g = family_country(fc, family)
    if not include_partial:
        g = g[~g["is_partial_year"]]
    return g.groupby("year")["share"].apply(lambda s: float(((s * 100) ** 2).sum()))


def concentration_table(fc: pd.DataFrame, year: int) -> pd.DataFrame:
    """One row per family for a year: HHI, top supplier, top-3 share, supplier count."""
    rows = []
    for fam in families(fc):
        g = family_country(fc, fam)
        g = g[g["year"] == year].sort_values("share", ascending=False)
        if g.empty:
            continue
        rows.append({"family": fam, "imports_usd": g["total_usd"].iloc[0],
                     "hhi": float(((g["share"] * 100) ** 2).sum()),
                     "top_supplier": g["country"].iloc[0], "top1_share": g["share"].iloc[0],
                     "top3_share": g["share"].head(3).sum(), "suppliers_over_1pct": int((g["share"] >= 0.01).sum())})
    return pd.DataFrame(rows)


def share_change(fc: pd.DataFrame, family: str, start: int, end: int, min_share: float = 0.01) -> pd.DataFrame:
    """Percentage-point change in share between two full years, for countries above min_share in either year."""
    g = family_country(fc, family)
    a = g[g["year"] == start].set_index("country")["share"]
    b = g[g["year"] == end].set_index("country")["share"]
    d = pd.concat([a.rename("start_share"), b.rename("end_share")], axis=1).fillna(0.0)
    d = d[(d["start_share"] >= min_share) | (d["end_share"] >= min_share)]
    d["change_pp"] = (d["end_share"] - d["start_share"]) * 100
    return d.sort_values("change_pp")


def headline_stats(fc: pd.DataFrame) -> dict:
    ys = full_years(fc)
    first, last = ys[0], ys[-1]
    ch = share_change(fc, ALL, first, last)
    s_first = family_country(fc, ALL).query("year == @first").set_index("country")["share"]
    s_last = family_country(fc, ALL).query("year == @last").set_index("country")["share"]
    h = hhi_series(fc, ALL)
    return {"first_year": first, "last_year": last,
            "china_first": float(s_first.get("China", 0)), "china_last": float(s_last.get("China", 0)),
            "top_gainer": ch.index[-1], "top_gainer_pp": float(ch["change_pp"].iloc[-1]),
            "top_loser": ch.index[0], "top_loser_pp": float(ch["change_pp"].iloc[0]),
            "hhi_first": float(h.loc[first]), "hhi_last": float(h.loc[last]),
            "total_usd_last": float(family_country(fc, ALL).query("year == @last")["total_usd"].iloc[0])}


def unit_value_series(uv: pd.DataFrame, family: str, unit: str, countries: list[str], include_partial=False) -> pd.DataFrame:
    d = uv[(uv["garment_family"] == family) & (uv["unit"] == unit) & (uv["country"].isin(countries))]
    if not include_partial:
        d = d[~d["is_partial_year"].astype(bool)]
    return d.pivot_table(index="year", columns="country", values="unit_value_usd")


def landed_cost(uv: pd.DataFrame, df: pd.DataFrame, family: str, unit: str, country: str, year: int,
                extra_tariff_pts: float = 0.0, freight_multiplier: float = 1.0) -> dict | None:
    """Landed cost per unit = price x (1 + reported duty % + extra tariff + freight %).
    Duty and freight come from what was actually reported for that family and country; they are
    averages over the products in the family, not the statutory rate of any one product."""
    u = uv[(uv["garment_family"] == family) & (uv["unit"] == unit) & (uv["country"] == country) & (uv["year"] == year)]
    d = df[(df["garment_family"] == family) & (df["country"] == country) & (df["year"] == year)]
    if u.empty or d.empty:
        return None
    price = float(u["unit_value_usd"].iloc[0])
    duty = float(d["duty_pct_of_value"].iloc[0]) if pd.notna(d["duty_pct_of_value"].iloc[0]) else 0.0
    freight = float(d["freight_pct_of_value"].iloc[0]) if pd.notna(d["freight_pct_of_value"].iloc[0]) else 0.0
    freight_adj = freight * freight_multiplier
    duty_adj = duty + extra_tariff_pts / 100
    return {"price": price, "duty_pct": duty, "freight_pct": freight, "duty_pct_adj": duty_adj,
            "freight_pct_adj": freight_adj, "landed": price * (1 + duty_adj + freight_adj),
            "landed_base": price * (1 + duty + freight)}


def scenario(uv, df, family, unit, from_country, to_country, year, extra_tariff_pts=0.0,
             to_extra_tariff_pts=0.0, freight_multiplier=1.0):
    a = landed_cost(uv, df, family, unit, from_country, year, extra_tariff_pts, freight_multiplier)
    b = landed_cost(uv, df, family, unit, to_country, year, to_extra_tariff_pts, freight_multiplier)
    if a is None or b is None:
        return None
    return {"from": a, "to": b, "change_pct": b["landed"] / a["landed_base"] - 1,
            "gap_usd": b["landed"] - a["landed"]}



# ---------- helpers used by the redesigned dashboard ----------

def leaders(fc: pd.DataFrame, family: str, year: int, n: int = 8) -> list[str]:
    g = family_country(fc, family)
    return g[g["year"] == year].nlargest(n, "value_usd")["country"].tolist()


def share_lines(fc: pd.DataFrame, family: str, countries: list[str], include_partial: bool = False) -> pd.DataFrame:
    """Years in rows, one column per country, share of the family in percent (0 where a country has no trade)."""
    g = family_country(fc, family)
    if not include_partial:
        g = g[~g["is_partial_year"]]
    w = g[g["country"].isin(countries)].pivot(index="year", columns="country", values="share").reindex(g["year"].unique()).fillna(0.0) * 100
    return w.sort_index()[[c for c in countries if c in w.columns]]


def family_dumbbell(fc: pd.DataFrame, country: str, start: int, end: int) -> pd.DataFrame:
    """One row per garment family: the country's share of that family in two years (percent) and the change.
    Shares are computed from values, so the function does not depend on a precomputed share column."""
    d = fc[fc["garment_family"] != PROTECTIVE]
    d = d[d["year"].isin([start, end])]
    totals = d.groupby(["year", "garment_family"])["value_usd"].sum().rename("total")
    mine = d[d["country"] == country].groupby(["year", "garment_family"])["value_usd"].sum().rename("mine")
    j = pd.concat([totals, mine], axis=1).fillna({"mine": 0.0})
    j["share"] = j["mine"] / j["total"] * 100
    w = j["share"].unstack("year").reindex(columns=[start, end]).fillna(0.0)
    w.columns = ["start", "end"]
    w["change_pp"] = w["end"] - w["start"]
    w["family_value_usd"] = totals.xs(end, level="year")
    return w.dropna(subset=["family_value_usd"]).sort_values("family_value_usd", ascending=False)


def _duty_frame(df: pd.DataFrame, family: str) -> pd.DataFrame:
    if family == ALL:
        df = df[df["garment_family"] != PROTECTIVE]
    elif family != ALL_INCL:
        df = df[df["garment_family"] == family]
    return df


def duty_total(df: pd.DataFrame, family: str = ALL, include_partial: bool = False) -> pd.DataFrame:
    """Whole-market duty and freight by year: duty as % of value, effective rate on dutiable value, freight % of value."""
    d = _duty_frame(df, family)
    if not include_partial:
        d = d[~d["is_partial_year"]]
    g = d.groupby("year")[["value_usd", "freight_usd", "dutiable_value_usd", "calculated_duty_usd"]].sum()
    return pd.DataFrame({"duty_pct": g["calculated_duty_usd"] / g["value_usd"] * 100,
                         "effective_pct": g["calculated_duty_usd"] / g["dutiable_value_usd"] * 100,
                         "freight_pct": g["freight_usd"] / g["value_usd"] * 100})


def duty_by_country(df: pd.DataFrame, family: str, y0: int, y1: int, top_n: int = 10) -> pd.DataFrame:
    """Top suppliers (by value in y1): duty and freight as % of import value in both years."""
    d = _duty_frame(df, family)
    d = d[d["year"].isin([y0, y1])]
    g = d.groupby(["year", "country"])[["value_usd", "freight_usd", "calculated_duty_usd"]].sum()
    g["duty_pct"] = g["calculated_duty_usd"] / g["value_usd"] * 100
    g["freight_pct"] = g["freight_usd"] / g["value_usd"] * 100
    top = g.xs(y1, level="year")["value_usd"].nlargest(top_n).index
    out = pd.DataFrame({"duty_start": g.xs(y0, level="year")["duty_pct"], "duty_end": g.xs(y1, level="year")["duty_pct"],
                        "freight_start": g.xs(y0, level="year")["freight_pct"], "freight_end": g.xs(y1, level="year")["freight_pct"],
                        "value_end_usd": g.xs(y1, level="year")["value_usd"]}).reindex(top)
    return out.sort_values("value_end_usd", ascending=False)


def headline(fc: pd.DataFrame, df: pd.DataFrame) -> dict:
    """Numbers for the page's opening, all computed from the gold tables."""
    ys = full_years(fc)
    first, last, prev = ys[0], ys[-1], ys[-2]
    g = family_country(fc, ALL)
    s = g.pivot(index="year", columns="country", values="share").fillna(0.0) * 100
    leader_last, leader_prev = s.loc[last].idxmax(), s.loc[prev].idxmax()
    h = hhi_series(fc, ALL)
    duty = duty_total(df, ALL)
    return {"first": first, "last": last, "prev": prev,
            "china_first": float(s.loc[first].get("China", 0)), "china_last": float(s.loc[last].get("China", 0)),
            "china_yoy_pp": float(s.loc[last].get("China", 0) - s.loc[prev].get("China", 0)),
            "vietnam_first": float(s.loc[first].get("Vietnam", 0)), "vietnam_last": float(s.loc[last].get("Vietnam", 0)),
            "leader_last": leader_last, "leader_prev": leader_prev, "leader_share_last": float(s.loc[last, leader_last]),
            "total_usd_last": float(g[g["year"] == last]["total_usd"].iloc[0]),
            "total_usd_first": float(g[g["year"] == first]["total_usd"].iloc[0]),
            "hhi_first": float(h.loc[first]), "hhi_last": float(h.loc[last]),
            "duty_prev": float(duty.loc[prev, "duty_pct"]), "duty_last": float(duty.loc[last, "duty_pct"])}


def cost_stack(uv: pd.DataFrame, df: pd.DataFrame, family: str, unit: str, country: str, year: int,
               extra_tariff_pts: float = 0.0, freight_multiplier: float = 1.0) -> dict | None:
    """Price, duty and freight per unit in dollars, for a stacked-bar view of landed cost."""
    lc = landed_cost(uv, df, family, unit, country, year, extra_tariff_pts, freight_multiplier)
    if lc is None:
        return None
    return {"price": lc["price"], "duty": lc["price"] * lc["duty_pct_adj"], "freight": lc["price"] * lc["freight_pct_adj"],
            "landed": lc["landed"]}


ASIA6 = ["Vietnam", "Bangladesh", "Cambodia", "India", "Indonesia", "Pakistan"]


def group_share(fc: pd.DataFrame, family: str, countries: list[str], year: int) -> float:
    g = family_country(fc, family)
    return float(g[(g["year"] == year) & g["country"].isin(countries)]["share"].sum() * 100)
