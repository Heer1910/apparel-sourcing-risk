"""
quality_checks.py
Data-quality gate for the silver table built by ingest_census.py.
Writes reports/quality_report_<level>_<measure>.md and exits 1 if any check FAILS.

  python3 quality_checks.py --level HS10 --measure annual

Checks
  1  grain            one row per period x country x product
  2  nulls            no missing keys or values
  3  negatives        value, charges, quantity, duty should not be negative (warn)
  4  CIF identity     CIF value = customs value + charges (Census definition; verified on live data)
  5  reconciliation   detail countries add up to Census's own 'TOTAL FOR ALL COUNTRIES' row
  6  quantity         share of trade value that has a quantity, and units seen
  7  duty sanity      calculated duty / dutiable value stays in a plausible range
  8  unit values      extreme dollars-per-unit outliers vs the product's own median
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

SILVER = Path("data/silver")
REPORTS = Path("reports")
KEYS = ["month", "CTY_CODE", "I_COMMODITY"]

RECON_FAIL, RECON_WARN = 0.01, 0.001     # value-weighted gap vs the Census total row
CIF_TOL_USD = 2                          # rounding allowance per row


def duty_outliers(df: pd.DataFrame, suffix: str) -> pd.DataFrame:
    """Rows where calculated duty / dutiable value is outside 0 to 150%."""
    dut, cal = f"DUT_VAL_{suffix}", f"CAL_DUT_{suffix}"
    if dut not in df.columns or cal not in df.columns:
        return df.iloc[0:0]
    r = df[df[dut] > 0].copy()
    r["duty_rate"] = r[cal] / r[dut]
    return r[(r["duty_rate"] < 0) | (r["duty_rate"] > 1.5)]


def price_outliers(df: pd.DataFrame, suffix: str) -> pd.DataFrame:
    """Large detail rows whose price per unit is >50x or <1/50 of the same product's median that period."""
    val, qty = f"GEN_VAL_{suffix}", f"GEN_QY1_{suffix}"
    if qty not in df.columns or "UNIT_QY1" not in df.columns:
        return df.iloc[0:0]
    r = df[(~df["is_aggregate"]) & (df[qty] > 0) & (df[val] > 100_000)].copy()
    r["unit_value"] = r[val] / r[qty]
    r["product_median_unit_value"] = r.groupby(["month", "I_COMMODITY"])["unit_value"].transform("median")
    return r[(r["unit_value"] > 50 * r["product_median_unit_value"]) | (r["unit_value"] < r["product_median_unit_value"] / 50)]


def run_checks(df: pd.DataFrame, suffix: str) -> list[tuple[str, str, str]]:
    """Return (status, check, detail) rows; status is PASS, WARN, FAIL or INFO."""
    val, cif, cha = f"GEN_VAL_{suffix}", f"GEN_CIF_{suffix}", f"GEN_CHA_{suffix}"
    qty, dut, cal = f"GEN_QY1_{suffix}", f"DUT_VAL_{suffix}", f"CAL_DUT_{suffix}"
    out: list[tuple[str, str, str]] = []

    need = KEYS + ["CTY_NAME", "is_aggregate", val]
    missing = [c for c in need if c not in df.columns]
    if missing:
        return [("FAIL", "columns", f"missing columns: {missing}")]

    out.append(("INFO", "coverage", f"{len(df):,} rows; {df['month'].nunique()} periods; "
                f"{df.loc[~df['is_aggregate'], 'CTY_CODE'].nunique()} detail countries; "
                f"{df['I_COMMODITY'].nunique():,} products"))

    d = int(df.duplicated(KEYS).sum())
    out.append(("FAIL" if d else "PASS", "grain", f"{d} duplicate period-country-product rows"))

    nulls = int(df[KEYS + [val]].isna().sum().sum())
    out.append(("FAIL" if nulls else "PASS", "nulls", f"{nulls} missing values in keys or {val}"))

    neg = {c: int((df[c] < 0).sum()) for c in (val, cha, qty, cal) if c in df.columns}
    neg = {c: n for c, n in neg.items() if n}
    out.append(("WARN" if neg else "PASS", "negatives", f"negative values: {neg}" if neg else "none"))

    if cif in df.columns and cha in df.columns:
        bad = ((df[cif] - df[val] - df[cha]).abs() > CIF_TOL_USD)
        share = bad.mean()
        status = "PASS" if bad.sum() == 0 else ("WARN" if share < 0.005 else "FAIL")
        out.append((status, "CIF identity", f"{int(bad.sum()):,} rows ({share:.3%}) where CIF != value + charges"))

    total_mask = df["CTY_NAME"].str.contains("TOTAL", case=False, na=False)
    tot = df[total_mask].groupby(["month", "I_COMMODITY"])[val].sum().rename("total")
    det = df[~df["is_aggregate"]].groupby(["month", "I_COMMODITY"])[val].sum().rename("detail")
    if tot.empty:
        out.append(("WARN", "reconciliation", "no 'TOTAL FOR ALL COUNTRIES' rows found; cannot reconcile"))
    else:
        j = pd.concat([tot, det], axis=1).fillna(0)
        gap = (j["detail"] - j["total"]).abs()
        ratio = gap.sum() / j["total"].sum() if j["total"].sum() else float("nan")
        status = "PASS" if ratio <= RECON_WARN else ("WARN" if ratio <= RECON_FAIL else "FAIL")
        worst = gap.sort_values(ascending=False).head(3)
        detail = f"detail countries vs Census total: value-weighted gap {ratio:.4%} across {len(j):,} period-products"
        if gap.max() > 0:
            detail += "; largest gaps " + ", ".join(f"{i[0]} {i[1]} ${v:,.0f}" for i, v in worst.items())
        out.append((status, "reconciliation", detail))

    if qty in df.columns:
        det_rows = df[~df["is_aggregate"]]
        has_q = det_rows[qty] > 0
        cover = det_rows.loc[has_q, val].sum() / det_rows[val].sum() if det_rows[val].sum() else float("nan")
        units = det_rows.loc[has_q, "UNIT_QY1"].value_counts().to_dict() if "UNIT_QY1" in det_rows else {}
        out.append(("PASS" if cover >= 0.9 else "WARN", "quantity",
                    f"{cover:.1%} of detail trade value has a quantity; units: {units}"))

    if dut in df.columns and cal in df.columns:
        r = df[df[dut] > 0]
        rate = r[cal] / r[dut]
        odd = len(duty_outliers(df, suffix))
        out.append(("WARN" if odd else "PASS", "duty sanity",
                    f"{odd} rows with calculated duty / dutiable value outside 0 to 150%; median rate {rate.median():.1%}"))

    if qty in df.columns and "UNIT_QY1" in df.columns:
        wild = price_outliers(df, suffix)
        out.append(("WARN" if len(wild) else "PASS", "unit values",
                    f"{len(wild)} large rows whose price per unit is >50x or <1/50 of the product median"))
    return out


def flagged_rows(df: pd.DataFrame, suffix: str) -> pd.DataFrame:
    """Rows behind the duty-sanity and unit-value warnings, with the reason, so they can be reviewed."""
    val, qty = f"GEN_VAL_{suffix}", f"GEN_QY1_{suffix}"
    dut, cal = f"DUT_VAL_{suffix}", f"CAL_DUT_{suffix}"
    keep = ["month", "CTY_NAME", "I_COMMODITY", "I_COMMODITY_SDESC", val, qty, "UNIT_QY1", dut, cal]
    keep = [c for c in keep if c in df.columns]
    parts = []
    if dut in df.columns and cal in df.columns:
        r = df[df[dut] > 0].copy()
        r["duty_rate"] = r[cal] / r[dut]
        odd = r[(r["duty_rate"] < 0) | (r["duty_rate"] > 1.5)]
        parts.append(odd[keep + ["duty_rate"]].assign(reason="duty rate outside 0 to 150%"))
    if qty in df.columns and "UNIT_QY1" in df.columns:
        r = df[(~df["is_aggregate"]) & (df[qty] > 0) & (df[val] > 100_000)].copy()
        r["unit_value"] = r[val] / r[qty]
        r["product_median_unit_value"] = r.groupby(["month", "I_COMMODITY"])["unit_value"].transform("median")
        wild = r[(r["unit_value"] > 50 * r["product_median_unit_value"]) |
                 (r["unit_value"] < r["product_median_unit_value"] / 50)]
        parts.append(wild[keep + ["unit_value", "product_median_unit_value"]].assign(reason="unit value >50x or <1/50 of product median"))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def write_report(results, path: Path, title: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"# Data quality report: {title}", "", "| Status | Check | Detail |", "|---|---|---|"]
    lines += [f"| {s} | {c} | {d} |" for s, c, d in results]
    path.write_text("\n".join(lines) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", choices=["HS6", "HS10"], default="HS10")
    ap.add_argument("--measure", choices=["monthly", "annual"], default="annual")
    args = ap.parse_args()
    suffix = "MO" if args.measure == "monthly" else "YR"
    name = f"census_imports_{args.level.lower()}" + ("" if args.measure == "monthly" else f"_{args.measure}")
    df = pd.read_csv(SILVER / f"{name}.csv", dtype={"CTY_CODE": str, "I_COMMODITY": str})
    results = run_checks(df, suffix)
    for s, c, d in results:
        print(f"{s:5} {c:15} {d}")
    write_report(results, REPORTS / f"quality_report_{args.level.lower()}_{args.measure}.md", name)
    flagged = flagged_rows(df, suffix)
    flag_path = REPORTS / f"flagged_rows_{args.level.lower()}_{args.measure}.csv"
    flagged.to_csv(flag_path, index=False)
    print(f"\n{len(flagged)} flagged rows written to {flag_path}")
    REPORTS.mkdir(parents=True, exist_ok=True)
    keep = ["month", "CTY_CODE", "CTY_NAME", "I_COMMODITY", "I_COMMODITY_SDESC", "UNIT_QY1"]
    for label, found in (("duty", duty_outliers(df, suffix)), ("price", price_outliers(df, suffix))):
        cols = [c for c in keep if c in found.columns] + [c for c in found.columns if c.endswith(f"_{suffix}")] + \
               [c for c in ("duty_rate", "unit_value", "product_median_unit_value") if c in found.columns]
        path = REPORTS / f"outliers_{label}_{args.level.lower()}_{args.measure}.csv"
        found[cols].to_csv(path, index=False)
        print(f"      wrote {len(found)} flagged rows -> {path}")
    return 1 if any(s == "FAIL" for s, _, _ in results) else 0


if __name__ == "__main__":
    sys.exit(main())
