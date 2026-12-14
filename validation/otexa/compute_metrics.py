"""
compute_metrics.py
Reads data/processed/fct_imports_annual.csv (from load_otexa.py) and writes
data/processed/metrics_country_year.csv and metrics_concentration.csv.

Definitions
  share         = country value / World value (same category and year)
  HHI           = sum of squared shares (in percent points) across the LISTED
                  suppliers only, 0 to 10,000. 'Other' is excluded because it
                  lumps many countries together, so this HHI is a lower bound.
  top3_share    = combined share of the three largest listed suppliers
  unit value    = value / dozens (dollars per dozen)
"""
from pathlib import Path
import pandas as pd

PROC = Path("data/processed")


def main() -> None:
    t = pd.read_csv(PROC / "fct_imports_annual.csv")
    world = t[t["is_total"]].set_index(["category", "year"])[["value_usd", "quantity_doz"]]

    s = t[~t["is_total"]].copy()
    s = s.join(world.rename(columns={"value_usd": "world_value", "quantity_doz": "world_qty"}),
               on=["category", "year"])
    s["value_share"] = s["value_usd"] / s["world_value"]
    s["qty_share"] = s["quantity_doz"] / s["world_qty"]
    s["yoy_value_pct"] = s.sort_values("year").groupby(["category", "country"])["value_usd"].pct_change()
    s["yoy_unit_value_pct"] = s.sort_values("year").groupby(["category", "country"])["unit_value_usd_per_doz"].pct_change()

    listed = s[~s["is_other"]]

    def hhi(g):
        return ((g["value_share"] * 100) ** 2).sum()

    def top3(g):
        return g["value_share"].nlargest(3).sum()

    conc = pd.DataFrame({
        "hhi_listed_suppliers": listed.groupby(["category", "year"]).apply(hhi),
        "top3_share": listed.groupby(["category", "year"]).apply(top3),
        "other_share": s[s["is_other"]].set_index(["category", "year"])["value_share"],
        "world_unit_value": t[t["is_total"]].set_index(["category", "year"])["unit_value_usd_per_doz"],
    }).reset_index()

    cols = ["year", "category", "country", "value_usd", "quantity_doz", "unit_value_usd_per_doz",
            "value_share", "qty_share", "yoy_value_pct", "yoy_unit_value_pct", "source", "is_other"]
    s[cols].sort_values(["category", "country", "year"]).to_csv(PROC / "metrics_country_year.csv", index=False)
    conc.to_csv(PROC / "metrics_concentration.csv", index=False)
    print("Wrote metrics_country_year.csv and metrics_concentration.csv")


if __name__ == "__main__":
    main()
