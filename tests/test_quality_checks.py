"""Tests for quality_checks.py using small synthetic tables."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import quality_checks as qc  # noqa: E402


def make(**over):
    rows = [
        # month, code, name, commodity, agg, val, cha, cif, qty, unit, dut, cal
        ["2024-12", "-",    "TOTAL FOR ALL COUNTRIES", "6109100004", True,  1000, 100, 1100, 50, "DOZ", 800, 80],
        ["2024-12", "0003", "EUROPEAN UNION",          "6109100004", True,   100,  10,  110,  5, "DOZ",  90,  9],
        ["2024-12", "5330", "INDIA",                    "6109100004", False,  600,  60,  660, 30, "DOZ", 500, 50],
        ["2024-12", "5380", "BANGLADESH",               "6109100004", False,  400,  40,  440, 20, "DOZ", 300, 30],
    ]
    df = pd.DataFrame(rows, columns=["month", "CTY_CODE", "CTY_NAME", "I_COMMODITY", "is_aggregate",
                                     "GEN_VAL_YR", "GEN_CHA_YR", "GEN_CIF_YR", "GEN_QY1_YR", "UNIT_QY1",
                                     "DUT_VAL_YR", "CAL_DUT_YR"])
    for k, v in over.items():
        df[k] = v
    return df


def status(results, check):
    return next(s for s, c, _ in results if c == check)


def test_clean_table_passes_everything():
    res = qc.run_checks(make(), "YR")
    assert not [r for r in res if r[0] in ("FAIL", "WARN")], res


def test_duplicate_rows_fail():
    df = pd.concat([make(), make().iloc[[2]]], ignore_index=True)
    assert status(qc.run_checks(df, "YR"), "grain") == "FAIL"


def test_country_sum_not_matching_total_fails():
    df = make()
    df.loc[df.CTY_CODE == "5330", ["GEN_VAL_YR", "GEN_CIF_YR"]] = [300, 360]   # countries now 700 vs total 1000
    assert status(qc.run_checks(df, "YR"), "reconciliation") == "FAIL"


def test_cif_identity_violation_is_flagged():
    df = make()
    df["GEN_CIF_YR"] = df["GEN_CIF_YR"] + 50
    assert status(qc.run_checks(df, "YR"), "CIF identity") in ("WARN", "FAIL")


def test_negative_values_warn():
    df = make()
    df.loc[2, "GEN_CHA_YR"] = -5
    assert status(qc.run_checks(df, "YR"), "negatives") == "WARN"


def test_missing_total_row_warns_not_crashes():
    df = make()
    df = df[~df.CTY_NAME.str.contains("TOTAL")]
    assert status(qc.run_checks(df, "YR"), "reconciliation") == "WARN"


def test_missing_columns_fail_fast():
    assert qc.run_checks(make().drop(columns=["GEN_VAL_YR"]), "YR")[0][0] == "FAIL"


def test_report_is_written(tmp_path):
    path = tmp_path / "r.md"
    qc.write_report(qc.run_checks(make(), "YR"), path, "demo")
    assert "| PASS | grain" in path.read_text()


def test_duty_outlier_finder_flags_impossible_rate():
    df = make()
    df.loc[2, "CAL_DUT_YR"] = 5000          # 1000% of dutiable value
    found = qc.duty_outliers(df, "YR")
    assert list(found["CTY_NAME"]) == ["INDIA"] and found["duty_rate"].iloc[0] > 1.5


def test_price_outlier_finder_flags_extreme_unit_value():
    rows = [["2024-12", f"{i}", f"C{i}", "6109100004", False, 200000, 0, 200000, 20000, "DOZ", 1, 0] for i in range(5)]
    rows.append(["2024-12", "99", "ODD", "6109100004", False, 900000, 0, 900000, 100, "DOZ", 1, 0])   # $9,000 per dozen vs $10
    df = pd.DataFrame(rows, columns=make().columns)
    found = qc.price_outliers(df, "YR")
    assert list(found["CTY_NAME"]) == ["ODD"]
    assert qc.run_checks(df, "YR") and status(qc.run_checks(df, "YR"), "unit values") == "WARN"


def test_main_writes_outlier_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data/silver").mkdir(parents=True)
    make().to_csv(tmp_path / "data/silver/census_imports_hs10_annual.csv", index=False)
    monkeypatch.setattr(qc, "SILVER", tmp_path / "data/silver")
    monkeypatch.setattr(qc, "REPORTS", tmp_path / "reports")
    monkeypatch.setattr(sys, "argv", ["quality_checks.py", "--level", "HS10", "--measure", "annual"])
    assert qc.main() == 0
    assert (tmp_path / "reports/outliers_duty_hs10_annual.csv").exists()
    assert (tmp_path / "reports/outliers_price_hs10_annual.csv").exists()


def test_flagged_rows_lists_odd_duty_and_price_outliers():
    df = make()
    extra = df[df.CTY_CODE == "5330"].copy()
    extra1, extra2 = extra.copy(), extra.copy()
    extra1["CTY_NAME"], extra1["CTY_CODE"] = "VIETNAM", "5520"
    extra2["CTY_NAME"], extra2["CTY_CODE"] = "PERU", "3330"
    df = pd.concat([df, extra1, extra2], ignore_index=True)
    df["GEN_VAL_YR"] = df["GEN_VAL_YR"] * 1000           # make rows "large"
    df["GEN_QY1_YR"] = df["GEN_QY1_YR"].astype(float)
    df.loc[df.CTY_NAME == "BANGLADESH", "GEN_QY1_YR"] = 0.01   # absurd price per unit
    df.loc[df.CTY_NAME == "INDIA", "CAL_DUT_YR"] = 5000        # duty 10x its dutiable value
    out = qc.flagged_rows(df, "YR")
    assert set(out["reason"]) == {"duty rate outside 0 to 150%", "unit value >50x or <1/50 of product median"}
    assert "INDIA" in set(out.loc[out["reason"].str.startswith("duty"), "CTY_NAME"])
    assert "BANGLADESH" in set(out.loc[out["reason"].str.startswith("unit"), "CTY_NAME"])


def test_flagged_rows_empty_for_clean_table():
    assert qc.flagged_rows(make(), "YR").empty
