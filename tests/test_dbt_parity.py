"""
End-to-end parity test: the same synthetic Census data goes through
  (a) the Python pipeline  (ingest_census silver -> build_gold)  and
  (b) the dbt/DuckDB pipeline (Parquet silver -> dbt build),
and the business marts must agree. Also runs every dbt data test. Skipped if dbt or duckdb is missing.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

duckdb = pytest.importorskip("duckdb")
if shutil.which("dbt") is None:
    pytest.skip("dbt not installed", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build_gold as bg  # noqa: E402
import ingest_census as ic  # noqa: E402

HEADER = ["CTY_CODE", "CTY_NAME", "SUMMARY_LVL", "I_COMMODITY", "I_COMMODITY_SDESC", "GEN_VAL_{s}", "CON_VAL_{s}",
          "GEN_CIF_{s}", "GEN_CHA_{s}", "GEN_QY1_{s}", "UNIT_QY1", "DUT_VAL_{s}", "CAL_DUT_{s}", "time", "COMM_LVL", "I_COMMODITY"]
PRODUCTS = {"6109100004": "DOZ", "6104420010": "NO", "6203420010": "NO", "6110200000": "DOZ",
            "6211110000": "DOZ", "6115950000": "DPR", "6217100000": "NO"}
COUNTRIES = {"5700": "CHINA", "5520": "VIETNAM", "5330": "INDIA", "2010": "MEXICO", "5380": "BANGLADESH"}
rng = np.random.default_rng(7)


def make_rows(period, scale, suffix):
    """Detail rows, one country-group row and a TOTAL row (= sum of detail) for every product."""
    out = {}
    for hs10, unit in PRODUCTS.items():
        rows, tot = [], np.zeros(7)
        for code, name in COUNTRIES.items():
            val = float(rng.integers(50_000, 5_000_000)) * scale
            if hs10 == "6217100000" and name == "MEXICO":
                val = max(val, 400_000.0)                      # large row...
            cha = round(val * rng.uniform(0.02, 0.12))
            qty = round(val / rng.uniform(15, 60)) or 1
            if hs10 == "6217100000" and name == "MEXICO":
                qty *= 5000                                    # ...with pieces reported as dozens -> price outlier
            dut = round(val * rng.uniform(0.5, 1.0)); cal = round(dut * rng.uniform(0.0, 0.3))
            vec = np.array([val, val, val + cha, cha, qty, dut, cal])
            tot += vec
            rows.append([code, name, "DET", hs10, f"PRODUCT {hs10}", *vec[:4].astype(int).astype(str), str(int(vec[4])), unit,
                         str(int(vec[5])), str(int(vec[6])), period, "HS10", hs10])
        rows.append(["0017", "CAFTA-DR", "CGP", hs10, f"PRODUCT {hs10}", "1000", "1000", "1100", "100", "10", unit, "900", "90", period, "HS10", hs10])
        rows.append(["-", "TOTAL FOR ALL COUNTRIES", "DET", hs10, f"PRODUCT {hs10}", *tot[:4].astype(int).astype(str), str(int(tot[4])), unit,
                     str(int(tot[5])), str(int(tot[6])), period, "HS10", hs10])
        out[hs10[:4]] = out.get(hs10[:4], []) + rows
    return out


def write_bronze(root, measure, period, rows_by_prefix, suffix):
    header = [h.format(s=suffix) for h in HEADER]
    for prefix, rows in rows_by_prefix.items():
        d = root / ("HS10_annual" if measure == "annual" else "HS10") / period
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{prefix}.json").write_text(json.dumps([header] + rows))


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("parity")
    ic.BRONZE, ic.SILVER = tmp / "bronze", tmp / "silver"
    ic.NUMERIC = ic.NUMERIC                     # unchanged; kept explicit for readers
    # annual periods: three December years and one partial year; monthly: all of 2023 so it reconciles
    annual = {}
    for per, scale in [("2022-12", 1.0), ("2023-12", 1.2), ("2024-12", 1.1), ("2026-09", 0.8)]:
        annual[per] = make_rows(per, scale, "YR")
        write_bronze(ic.BRONZE, "annual", per, annual[per], "YR")
    # monthly 2023 = annual 2023 split into twelve parts that sum back exactly
    for m in range(1, 13):
        per = f"2023-{m:02d}"
        rows_by_prefix = {}
        for prefix, rows in annual["2023-12"].items():
            share = [1 / 12] * 12
            part = []
            for r in rows:
                nr = list(r)
                for i in (5, 6, 7, 8, 9, 11, 12):          # value, consumption, cif, charges, qty, dutiable, duty
                    nr[i] = str(int(round(float(r[i]) * share[m - 1], 0))) if m < 12 else str(int(r[i]) - 11 * int(round(float(r[i]) / 12)))
                nr[7] = str(int(nr[5]) + int(nr[8]))        # keep CIF = value + charges exactly after rounding
                nr[13] = per
                part.append(nr)
            rows_by_prefix[prefix] = part
        write_bronze(ic.BRONZE, "monthly", per, rows_by_prefix, "MO")
    ic.build_silver_parquet("HS10", "annual")
    ic.build_silver_parquet("HS10", "monthly")
    annual_df = ic.build_silver("HS10", "annual")
    gold = bg.build_all(annual_df, "YR", out=tmp / "gold")
    db = tmp / "wh.duckdb"
    env = {**os.environ, "DBT_DUCKDB_PATH": str(db)}
    cmd = ["dbt", "build", "--project-dir", str(ROOT / "dbt_project"), "--profiles-dir", str(ROOT / "dbt_project"),
           "--target-path", str(tmp / "target"), "--log-path", str(tmp / "logs"),
           "--vars", json.dumps({"silver_dir": (ic.SILVER / "parquet").as_posix()})]
    res = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=ROOT)
    (tmp / "dbt_stdout.txt").write_text(res.stdout + res.stderr)
    return {"gold": gold, "db": db, "dbt": res}


def test_dbt_build_and_all_data_tests_pass(built):
    r = built["dbt"]
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-1000:]
    assert "ERROR" not in r.stdout.replace("ERROR=0", "")


def q(built, sql):
    return duckdb.connect(str(built["db"]), read_only=True).execute(sql).df()


def same(a, b, keys, cols):
    a, b = a.sort_values(keys).reset_index(drop=True), b.sort_values(keys).reset_index(drop=True)
    assert len(a) == len(b), (len(a), len(b))
    for k in keys:
        assert a[k].tolist() == b[k].tolist(), k
    for c in cols:
        np.testing.assert_allclose(a[c].astype(float), b[c].astype(float), rtol=1e-9, atol=1e-6, err_msg=c)


def test_family_country_parity(built):
    py = built["gold"]["mart_family_country"]
    sql = q(built, "select * from mart_family_country_year")
    same(py, sql, ["year", "garment_family", "country"], ["value_usd", "family_value_usd", "share_of_family", "rank_in_family"])


def test_concentration_parity(built):
    py = built["gold"]["mart_concentration"]
    sql = q(built, "select * from mart_concentration_year")
    same(py, sql, ["year", "garment_family"],
         ["family_value_usd", "hhi", "top1_share", "top3_share", "top5_share", "suppliers_over_1pct", "suppliers_total",
          "share_china", "share_vietnam", "share_india", "share_bangladesh", "share_mexico"])
    assert py.sort_values(["year", "garment_family"])["top_supplier"].tolist() == \
        sql.sort_values(["year", "garment_family"])["top_supplier"].tolist()


def test_unit_value_parity(built):
    py = built["gold"]["mart_unit_value"]
    sql = q(built, "select * from mart_unit_value_year")
    same(py, sql, ["year", "garment_family", "unit", "country"], ["value_usd", "quantity", "unit_value_usd"])


def test_duty_freight_parity(built):
    py = built["gold"]["mart_duty_freight"]
    sql = q(built, "select * from mart_duty_freight_year")
    same(py, sql, ["year", "garment_family", "country"],
         ["value_usd", "freight_pct_of_value", "duty_pct_of_value", "effective_duty_rate", "dutiable_share_of_value"])


def test_monthly_marts_exist_and_monthly_total_reconciles(built):
    m = q(built, "select sum(value_usd) v from fct_imports_monthly where year = 2023").iloc[0, 0]
    a = q(built, "select sum(value_usd) v from fct_imports_annual where year = 2023").iloc[0, 0]
    assert m == pytest.approx(a, rel=1e-4)
    assert len(q(built, "select * from mart_concentration_month")) == 12 * q(built, "select count(distinct garment_family) c from dim_product").iloc[0, 0]


def test_price_outlier_flag_matches_and_only_prices_exclude_it(built):
    py = built["gold"]["fct_imports"]
    py_flag = set(map(tuple, py.loc[py["is_price_outlier"], ["period", "country", "hs10"]].values))
    sql = q(built, "select period, country, hs10 from fct_imports_annual where is_price_outlier")
    assert py_flag and py_flag == set(map(tuple, sql.values))
    assert {c for _, c, _ in py_flag} == {"Mexico"}
    # excluded from prices ...
    assert q(built, "select count(*) c from mart_unit_value_year where country = 'Mexico' and garment_family = 'Accessories'").iloc[0, 0] == 0
    # ... but still in value shares
    assert q(built, "select count(*) c from mart_family_country_year where country = 'Mexico' and garment_family = 'Accessories'").iloc[0, 0] > 0
