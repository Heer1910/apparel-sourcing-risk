"""
load_otexa.py
Tidy OTEXA annual exports (dollars + dozens), repair the 2023 column using
monthly data, and run reconciliation tests.

Why the repair: in the OTEXA "Annual Data (Historical)" export pulled in
Nov 2026, the 2023 column was effectively a copy of 2024. Summing the monthly
report for 2023 gave values 3.8% (cat 338) and 8.2% (cat 339) lower than the
annual file's World total, while 2024 matched the monthly sum within 0.5%.

Inputs (put in data/raw/):
  otexa_338_339_dollars.xlsx   annual export, Display In = DOLLARS
  otexa_338_339_units.xlsx     annual export, Display In = UNITS
  2023.csv                     monthly export, 2023, World + top suppliers
  data-2.csv                   monthly export, World only, 2023 and 2024

Output (data/processed/):
  fct_imports_annual.csv       one row per year x category x country
"""
from pathlib import Path
import sys
import pandas as pd

RAW = Path("data/raw")
OUT = Path("data/processed")
OUT.mkdir(parents=True, exist_ok=True)

ANNUAL_USD = RAW / "otexa_338_339_dollars.xlsx"
ANNUAL_UNITS = RAW / "otexa_338_339_units.xlsx"
MONTHLY_2023 = RAW / "2023.csv"          # all top suppliers, 2023 only
MONTHLY_WORLD = RAW / "data-2.csv"       # World only, 2023 and 2024

REPAIR_YEAR = 2023
CATEGORY_DESC = {338: "Men's & boys' cotton knit shirts", 339: "Women's & girls' cotton knit shirts/blouses"}
TOLERANCE = 0.01   # 1% allowed gap between annual and monthly-sum World totals

problems = []


def check(ok: bool, msg: str) -> None:
    print(("PASS  " if ok else "FAIL  ") + msg)
    if not ok:
        problems.append(msg)


def read_annual(path: Path, measure: str) -> pd.DataFrame:
    """Read an OTEXA 'data with current layout' export and return it long."""
    raw = pd.read_excel(path, header=None)
    years = [int(y) for y in raw.iloc[0, 3:].tolist()]
    body = raw.iloc[2:].copy()
    body.columns = ["country", "category", "unit"] + years
    body = body[pd.to_numeric(body["category"], errors="coerce").notna()]  # drops footer row
    body["category"] = body["category"].astype(int)
    long = body.melt(id_vars=["country", "category"], value_vars=years,
                     var_name="year", value_name=measure)
    long["year"] = long["year"].astype(int)
    long[measure] = pd.to_numeric(long[measure], errors="coerce")
    return long


def main() -> None:
    usd = read_annual(ANNUAL_USD, "value_usd")
    units = read_annual(ANNUAL_UNITS, "quantity_doz")
    annual = usd.merge(units, on=["country", "category", "year"], how="outer", validate="1:1")
    check(annual[["value_usd", "quantity_doz"]].notna().all().all(), "annual files have no missing values")
    check((annual[["value_usd", "quantity_doz"]] >= 0).all().all(), "no negative values in annual files")

    # Monthly data, summed to annual
    m23 = pd.read_csv(MONTHLY_2023)
    mworld = pd.read_csv(MONTHLY_WORLD)
    check(not m23.duplicated(["Country", "Category", "Year", "Month"]).any(), "2023 monthly file has no duplicate rows")
    check(m23.groupby(["Country", "Category"]).size().eq(12).all(), "every 2023 country-category has 12 months")

    def to_annual(df):
        g = df.groupby(["Country", "Category", "Year"], as_index=False)[["Value", "Quantity"]].sum()
        return g.rename(columns={"Country": "country", "Category": "category", "Year": "year",
                                 "Value": "value_usd", "Quantity": "quantity_doz"})

    m23a = to_annual(m23)
    mwa = to_annual(mworld)

    # Test: is the annual file's 2024 consistent with monthly data? (2023 is expected to fail)
    for year in (2023, 2024):
        for cat in (338, 339):
            a = annual.query("country == 'World' and category == @cat and year == @year")["value_usd"].iloc[0]
            m = mwa.query("category == @cat and year == @year")["value_usd"].iloc[0]
            gap = a / m - 1
            label = f"annual World {year} cat {cat} vs monthly sum: {gap:+.2%}"
            if year == REPAIR_YEAR:
                print(f"INFO  {label}  (known issue, repaired below)")
            else:
                check(abs(gap) <= TOLERANCE, label)

    # Build the analysis table: World + top suppliers present in the monthly file + 'Other'
    top = sorted(set(m23a["country"]) - {"World"})
    keep = annual[annual["country"].isin(top + ["World"])].copy()
    keep["source"] = "annual_report"

    fix = m23a[m23a["country"].isin(top + ["World"])].copy()
    fix["source"] = "monthly_sum"
    keep = keep[keep["year"] != REPAIR_YEAR]
    tidy = pd.concat([keep, fix], ignore_index=True)

    # 'Other' = World minus the listed suppliers, so shares always sum to 100%
    world = tidy[tidy["country"] == "World"].set_index(["category", "year"])[["value_usd", "quantity_doz"]]
    listed = (tidy[tidy["country"] != "World"].groupby(["category", "year"])[["value_usd", "quantity_doz"]].sum())
    other = (world - listed).reset_index()
    other["country"] = "Other"
    src = tidy.drop_duplicates(["year"]).set_index("year")["source"]
    other["source"] = other["year"].map(src)
    tidy = pd.concat([tidy, other], ignore_index=True)

    check((other[["value_usd", "quantity_doz"]] >= 0).all().all(), "'Other' is never negative (listed suppliers <= World)")
    cov = 1 - other["value_usd"].sum() / world["value_usd"].sum()
    print(f"INFO  listed suppliers cover {cov:.1%} of World value across all years")

    tidy["unit_value_usd_per_doz"] = (tidy["value_usd"] / tidy["quantity_doz"]).where(tidy["quantity_doz"] > 0)
    tidy["category_desc"] = tidy["category"].map(CATEGORY_DESC)
    tidy["is_total"] = tidy["country"].eq("World")
    tidy["is_other"] = tidy["country"].eq("Other")
    tidy = tidy[["year", "category", "category_desc", "country", "value_usd", "quantity_doz",
                 "unit_value_usd_per_doz", "source", "is_total", "is_other"]]
    tidy = tidy.sort_values(["category", "country", "year"]).reset_index(drop=True)

    # Final reconciliation: suppliers + Other == World
    parts = tidy[~tidy["is_total"]].groupby(["category", "year"])["value_usd"].sum()
    tots = tidy[tidy["is_total"]].set_index(["category", "year"])["value_usd"]
    check(((parts - tots).abs() < 1).all(), "suppliers + Other equal World for every year and category")

    out = OUT / "fct_imports_annual.csv"
    tidy.to_csv(out, index=False)
    print(f"\nWrote {out}  ({len(tidy)} rows)")
    if problems:
        print(f"\n{len(problems)} check(s) failed")
        sys.exit(1)


if __name__ == "__main__":
    main()
