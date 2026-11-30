"""
build_gold.py
Turn the silver table (ingest_census.py) into business-ready tables in data/gold/.

  python3 build_gold.py --level HS10 --measure annual

Reads  data/silver/census_imports_<level>[_annual].csv
Writes data/gold/
  dim_garment_family.csv      HS code -> garment family (documented mapping)
  fct_imports.csv             one row per year x country x HS10 product, with unit value, freight %, duty rate
  mart_family_country.csv     year x family x country: value, share of family, rank
  mart_concentration.csv      year x family: HHI, top-1/3/5 share, supplier counts, named-country shares
  mart_unit_value.csv         year x family x unit x country: dollars per unit (units are never mixed)
  mart_duty_freight.csv       year x family x country: effective duty rate, duty % of value, freight % of value

Conventions
  * Only detail countries are used. Census country groupings (EU, CAFTA-DR ...) and the grand total row are
    dropped here, because adding them to detail rows would double count.
  * Dollars per unit is only computed within one unit (DOZ, NO, DPR ...), never across units.
  * Price outliers (is_price_outlier) are left out of price calculations only. They stay in all value and share
    tables. A row is an outlier when its value is at least $100,000 and its price per unit is more than 50x or
    less than 1/50 of the median price of the same product in the same period (median over detail countries with
    value of at least $100,000). These are mostly quantity-unit reporting problems, e.g. pieces reported as dozens.
  * A period that is not December is a partial (year-to-date) year; it is flagged and excluded from trends.
  * Effective duty rate = calculated duty / dutiable value. It reflects the duty Census calculates from the
    tariff schedule; do not assume it captures every additional tariff. Treat it as a reported rate.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

SILVER = Path("data/silver")
GOLD = Path("data/gold")

HS4_FAMILY = {
    "6101": "Outerwear", "6102": "Outerwear", "6113": "Outerwear",
    "6201": "Outerwear", "6202": "Outerwear", "6210": "Outerwear",
    "6105": "Tops", "6106": "Tops", "6109": "Tops", "6205": "Tops", "6206": "Tops",
    "6110": "Sweaters & knitwear",
    "6107": "Underwear & sleepwear", "6108": "Underwear & sleepwear", "6207": "Underwear & sleepwear",
    "6208": "Underwear & sleepwear", "6212": "Underwear & sleepwear",
    "6111": "Babies & infants", "6209": "Babies & infants",
    "6112": "Activewear & swimwear",
    "6115": "Hosiery & socks",
    "6116": "Accessories", "6117": "Accessories", "6213": "Accessories", "6214": "Accessories",
    "6215": "Accessories", "6216": "Accessories", "6217": "Accessories",
    "6114": "Other apparel",
}
NAMED = ["China", "Vietnam", "India", "Bangladesh", "Mexico"]       # shares reported in the concentration mart
PRICE_MIN_VALUE = 100_000      # a row is only judged on price if its value is at least this (USD)
PRICE_BAND = 50                # ...and is an outlier if its price is >50x or <1/50 of the product's median that year


def title_case(name: str) -> str:
    """Capitalise the first letter at the start and after a space, hyphen, '(' or '/'; lowercase the rest.
    The dbt macro title_case() implements the same rule, so both pipelines produce identical country names."""
    out, prev = [], " "
    for ch in str(name):
        out.append(ch.upper() if prev in " -(/" else ch.lower())
        prev = ch
    return "".join(out)


def garment_family(hs10: str) -> str:
    """Map a 10-digit HS/HTS code to a garment family (HS4 headings, with HS6 splits for mixed headings)."""
    hs4, hs6 = hs10[:4], int(hs10[:6])
    if hs6 == 621010:                                 # nonwoven/felt garments: mostly disposable clinical apparel (PPE)
        return "Protective & medical"
    if hs4 in ("6103", "6203"):                       # men's suits, jackets, trousers
        return "Bottoms" if hs6 >= int(hs4 + "41") else "Tailoring & sets"
    if hs4 in ("6104", "6204"):                       # women's suits, dresses, skirts, trousers
        base = int(hs4 + "00")
        if hs6 >= base + 61:
            return "Bottoms"
        if hs6 >= base + 41:
            return "Dresses & skirts"
        return "Tailoring & sets"
    if hs4 == "6211":                                  # track/ski/swim suits vs other garments
        return "Activewear & swimwear" if hs6 <= 621120 else "Other apparel"
    return HS4_FAMILY.get(hs4, "Other apparel")


def load_silver(level: str, measure: str) -> tuple[pd.DataFrame, str]:
    suffix = "MO" if measure == "monthly" else "YR"
    name = f"census_imports_{level.lower()}" + ("" if measure == "monthly" else f"_{measure}")
    df = pd.read_csv(SILVER / f"{name}.csv", dtype={"CTY_CODE": str, "I_COMMODITY": str})
    return df, suffix


def build_fct(df: pd.DataFrame, suffix: str) -> pd.DataFrame:
    v, c, ch = f"GEN_VAL_{suffix}", f"GEN_CIF_{suffix}", f"GEN_CHA_{suffix}"
    q, dv, cd = f"GEN_QY1_{suffix}", f"DUT_VAL_{suffix}", f"CAL_DUT_{suffix}"
    d = df[~df["is_aggregate"]].copy()
    f = pd.DataFrame({
        "period": d["month"], "year": d["year"],
        "is_partial_year": ~d["month"].str.endswith("-12"),
        "country_code": d["CTY_CODE"], "country": d["CTY_NAME"].map(title_case),
        "hs10": d["I_COMMODITY"], "hs4": d["I_COMMODITY"].str[:4], "chapter": d["I_COMMODITY"].str[:2],
        "description": d.get("I_COMMODITY_SDESC"),
        "value_usd": d[v], "cif_usd": d[c], "freight_usd": d[ch],
        "quantity": d[q], "unit": d["UNIT_QY1"],
        "dutiable_value_usd": d[dv], "calculated_duty_usd": d[cd],
    })
    f["garment_family"] = f["hs10"].map(garment_family)
    f["unit_value_usd"] = (f["value_usd"] / f["quantity"]).where(f["quantity"] > 0)
    f["freight_pct_of_value"] = (f["freight_usd"] / f["value_usd"]).where(f["value_usd"] > 0)
    f["effective_duty_rate"] = (f["calculated_duty_usd"] / f["dutiable_value_usd"]).where(f["dutiable_value_usd"] > 0)
    f["is_price_outlier"] = price_outliers(f)
    return f


def price_outliers(f: pd.DataFrame) -> pd.Series:
    """True for large rows whose price per unit is far from the product's median in the same period."""
    judged = (f["quantity"] > 0) & (f["value_usd"] >= PRICE_MIN_VALUE)
    uv = f["unit_value_usd"].where(judged)
    med = uv.groupby([f["period"], f["hs10"]]).transform("median")
    return judged & ((uv > PRICE_BAND * med) | (uv < med / PRICE_BAND))


def mart_family_country(f: pd.DataFrame) -> pd.DataFrame:
    g = f.groupby(["year", "is_partial_year", "garment_family", "country"], as_index=False)["value_usd"].sum()
    tot = g.groupby(["year", "garment_family"])["value_usd"].transform("sum")
    g["family_value_usd"] = tot
    g["share_of_family"] = g["value_usd"] / tot
    g["rank_in_family"] = g.groupby(["year", "garment_family"])["value_usd"].rank(ascending=False, method="first").astype(int)
    return g.sort_values(["garment_family", "year", "rank_in_family"]).reset_index(drop=True)


def mart_concentration(m: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (year, fam), g in m.groupby(["year", "garment_family"]):
        s = g.sort_values("share_of_family", ascending=False)["share_of_family"].to_numpy()
        top = g.sort_values("share_of_family", ascending=False).iloc[0]
        row = {"year": year, "garment_family": fam, "family_value_usd": g["family_value_usd"].iloc[0],
               "hhi": float(((s * 100) ** 2).sum()), "top1_share": s[:1].sum(), "top3_share": s[:3].sum(),
               "top5_share": s[:5].sum(), "top_supplier": top["country"],
               "suppliers_over_1pct": int((s >= 0.01).sum()), "suppliers_total": len(s)}
        shares = g.set_index("country")["share_of_family"]
        for n in NAMED:
            row[f"share_{n.lower()}"] = float(shares.get(n, 0.0))
        rows.append(row)
    return pd.DataFrame(rows).sort_values(["garment_family", "year"]).reset_index(drop=True)


def mart_unit_value(f: pd.DataFrame) -> pd.DataFrame:
    d = f[(f["quantity"] > 0) & (~f["is_price_outlier"])]
    g = d.groupby(["year", "is_partial_year", "garment_family", "unit", "country"], as_index=False)[["value_usd", "quantity"]].sum()
    g["unit_value_usd"] = g["value_usd"] / g["quantity"]
    w = d.groupby(["year", "garment_family", "unit"], as_index=False)[["value_usd", "quantity"]].sum()
    w["country"] = "World"
    w["is_partial_year"] = w["year"].map(d.groupby("year")["is_partial_year"].first())
    w["unit_value_usd"] = w["value_usd"] / w["quantity"]
    return pd.concat([g, w], ignore_index=True).sort_values(["garment_family", "unit", "country", "year"]).reset_index(drop=True)


def mart_duty_freight(f: pd.DataFrame) -> pd.DataFrame:
    g = f.groupby(["year", "is_partial_year", "garment_family", "country"], as_index=False)[
        ["value_usd", "freight_usd", "dutiable_value_usd", "calculated_duty_usd"]].sum()
    g["freight_pct_of_value"] = (g["freight_usd"] / g["value_usd"]).where(g["value_usd"] > 0)
    g["duty_pct_of_value"] = (g["calculated_duty_usd"] / g["value_usd"]).where(g["value_usd"] > 0)
    g["effective_duty_rate"] = (g["calculated_duty_usd"] / g["dutiable_value_usd"]).where(g["dutiable_value_usd"] > 0)
    g["dutiable_share_of_value"] = (g["dutiable_value_usd"] / g["value_usd"]).where(g["value_usd"] > 0)
    return g.sort_values(["garment_family", "country", "year"]).reset_index(drop=True)


def dim_family() -> pd.DataFrame:
    rows = [{"hs4": k, "garment_family": v, "note": "heading-level mapping"} for k, v in sorted(HS4_FAMILY.items())]
    rows += [{"hs4": h, "garment_family": "split by HS6", "note": "men's/women's suits, dresses, skirts, trousers"}
             for h in ("6103", "6104", "6203", "6204")]
    rows.append({"hs4": "6211", "garment_family": "split by HS6", "note": "swim/ski/track suits vs other garments"})
    rows.append({"hs4": "6210", "garment_family": "split by HS6", "note": "HS6 621010 (nonwoven/felt, mostly disposable clinical apparel) is Protective & medical; the rest is Outerwear"})
    return pd.DataFrame(rows)


def build_all(df: pd.DataFrame, suffix: str, out: Path = GOLD) -> dict[str, pd.DataFrame]:
    out.mkdir(parents=True, exist_ok=True)
    fct = build_fct(df, suffix)
    fam = mart_family_country(fct)
    tables = {"dim_garment_family": dim_family(), "fct_imports": fct, "mart_family_country": fam,
              "mart_concentration": mart_concentration(fam), "mart_unit_value": mart_unit_value(fct),
              "mart_duty_freight": mart_duty_freight(fct)}
    for name, t in tables.items():
        t.to_csv(out / f"{name}.csv", index=False)
        print(f"{name}: {len(t):,} rows")
    return tables


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", choices=["HS6", "HS10"], default="HS10")
    ap.add_argument("--measure", choices=["monthly", "annual"], default="annual")
    args = ap.parse_args()
    df, suffix = load_silver(args.level, args.measure)
    build_all(df, suffix)


if __name__ == "__main__":
    main()
