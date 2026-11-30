"""Offline tests for ingest_census.py (no network; the API is mocked)."""
import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ingest_census as ic  # noqa: E402

HEADER = ["CTY_CODE", "CTY_NAME", "SUMMARY_LVL", "I_COMMODITY", "GEN_VAL_MO", "GEN_QY1_MO", "UNIT_QY1", "time"]
SAMPLE = [
    HEADER,
    ["5800", "CHINA", "DET", "610910", "1000", "50", "DOZ", "2024-06"],
    ["5520", "VIETNAM", "DET", "610910", "2500", "120", "DOZ", "2024-06"],
    ["-", "ASIA", "CGP", "610910", "3500", "170", "DOZ", "2024-06"],
]


class FakeResponse:
    def __init__(self, payload, status=200):
        self.status_code = status
        self.text = json.dumps(payload)
        self._payload = payload

    def json(self):
        return self._payload


@pytest.fixture(autouse=True)
def workdir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ic, "BRONZE", tmp_path / "data/bronze/census_imports")
    monkeypatch.setattr(ic, "SILVER", tmp_path / "data/silver")
    monkeypatch.setattr(ic.time, "sleep", lambda *_: None)
    monkeypatch.setenv("CENSUS_API_KEY", "test-key")


def test_query_sends_expected_params():
    with patch.object(ic.requests, "get", return_value=FakeResponse(SAMPLE)) as g:
        rows = ic.query_month("2024-06", "6109", ["CTY_CODE", "GEN_VAL_MO"])
    params = g.call_args.kwargs["params"]
    assert params["time"] == "2024-06"
    assert params["I_COMMODITY"] == "6109*"
    assert params["COMM_LVL"] == "HS6"
    assert rows == SAMPLE


def test_empty_response_is_no_data():
    with patch.object(ic.requests, "get", return_value=FakeResponse([], status=204)):
        assert ic.get_json({"time": "2013-01"}) == []


def test_retries_then_succeeds():
    seq = [FakeResponse({}, status=503), FakeResponse(SAMPLE)]
    with patch.object(ic.requests, "get", side_effect=seq) as g:
        assert ic.get_json({"x": 1}) == SAMPLE
    assert g.call_count == 2


def test_gives_up_after_retries():
    with patch.object(ic.requests, "get", return_value=FakeResponse({}, status=503)):
        with pytest.raises(RuntimeError):
            ic.get_json({"x": 1}, retries=2)


def test_client_error_is_not_retried():
    with patch.object(ic.requests, "get", return_value=FakeResponse({}, status=400)) as g:
        with pytest.raises(RuntimeError):
            ic.get_json({"x": 1})
    assert g.call_count == 1   # client errors fail fast, no retries


def test_validate_fields_drops_unknown(capsys):
    keep = ic.validate_fields(["A", "B"], {"A"})
    assert keep == ["A"]
    assert "dropped" in capsys.readouterr().err


def test_validate_fields_fails_if_none_exist():
    with pytest.raises(RuntimeError):
        ic.validate_fields(["A"], {"Z"})


def test_pull_is_resumable():
    with patch.object(ic.requests, "get", return_value=FakeResponse(SAMPLE)) as g:
        ic.pull("2024-06", "2024-07", ["6109"], HEADER)
        first = g.call_count
        ic.pull("2024-06", "2024-07", ["6109"], HEADER)
    assert first == 2            # two months x one prefix
    assert g.call_count == first  # nothing re-fetched


def test_build_silver_types_and_aggregates():
    with patch.object(ic.requests, "get", return_value=FakeResponse(SAMPLE)):
        ic.pull("2024-06", "2024-06", ["6109"], HEADER)
    df = ic.build_silver()
    assert df["GEN_VAL_MO"].dtype.kind in "if"
    assert set(df["year"]) == {2024}
    assert not df.loc[df["CTY_NAME"] == "CHINA", "is_aggregate"].item()
    assert df.loc[df["SUMMARY_LVL"] == "CGP", "is_aggregate"].all()
    assert df["chapter"].iloc[0] == "61"


def test_months_range():
    assert list(ic.months("2023-11", "2024-02")) == ["2023-11", "2023-12", "2024-01", "2024-02"]


def test_missing_api_key_stops_with_message(monkeypatch):
    monkeypatch.delenv("CENSUS_API_KEY", raising=False)
    with pytest.raises(SystemExit):
        ic.get_json({"time": "2024-06"})


def test_duplicate_keys_are_summed_in_silver():
    split = [HEADER,
             ["5800", "CHINA", "DET", "610910", "400", "20", "DOZ", "2024-06"],
             ["5800", "CHINA", "DET", "610910", "600", "30", "DOZ", "2024-06"]]
    with patch.object(ic.requests, "get", return_value=FakeResponse(split)):
        ic.pull("2024-06", "2024-06", ["6109"], HEADER)
    df = ic.build_silver()
    assert len(df) == 1
    assert df["GEN_VAL_MO"].item() == 1000


def test_month_mode_filters_locally():
    mixed = [HEADER,
             ["5800", "CHINA", "DET", "610910", "1000", "50", "DOZ", "2024-06"],
             ["5800", "CHINA", "DET", "870321", "9999", "1", "NO", "2024-06"]]
    with patch.object(ic.requests, "get", return_value=FakeResponse(mixed)) as g:
        ic.pull("2024-06", "2024-06", ["6109", "6203"], HEADER, mode="month")
    assert g.call_count == 1                      # one request for the month
    saved = json.loads((ic.BRONZE / "HS6" / "2024-06" / "6109.json").read_text())
    assert [r[3] for r in saved[1:]] == ["610910"]  # car row filtered out


def test_duplicate_header_columns_are_dropped():
    echoed = [HEADER + ["COMM_LVL", "I_COMMODITY"],
              ["5800", "CHINA", "DET", "610910", "1000", "50", "DOZ", "2024-06", "HS6", "610910"]]
    with patch.object(ic.requests, "get", return_value=FakeResponse(echoed)):
        ic.pull("2024-06", "2024-06", ["6109"], HEADER)
    df = ic.build_silver()
    assert list(df.columns).count("I_COMMODITY") == 1
    assert df["I_COMMODITY"].item() == "610910"


def test_variables_failure_shows_server_message():
    bad = FakeResponse({}, status=403)
    bad.text = "Forbidden by upstream"
    with patch.object(ic.requests, "get", return_value=bad):
        with pytest.raises(RuntimeError, match="403"):
            ic.available_variables()


def test_checked_fields_falls_back_when_field_list_unreadable(capsys):
    with patch.object(ic, "available_variables", side_effect=RuntimeError("not JSON")):
        assert ic.checked_fields() == ic.FIELDS
    assert "could not validate" in capsys.readouterr().err


def test_level_is_sent_and_stored_separately():
    with patch.object(ic.requests, "get", return_value=FakeResponse(SAMPLE)) as g:
        ic.pull("2024-06", "2024-06", ["6109"], HEADER, level="HS10")
    assert g.call_args.kwargs["params"]["COMM_LVL"] == "HS10"
    assert (ic.BRONZE / "HS10" / "2024-06" / "6109.json").exists()
    assert not (ic.BRONZE / "HS6").exists()
    df = ic.build_silver("HS10")
    assert len(df) == 3
    assert (ic.SILVER / "census_imports_hs10.csv").exists()


def test_default_prefixes_are_apparel_headings():
    assert len(ic.APPAREL_PREFIXES) == 34
    assert ic.APPAREL_PREFIXES[0] == "6101" and ic.APPAREL_PREFIXES[-1] == "6217"


def test_group_rows_and_total_are_flagged_aggregates():
    rows = [HEADER,
            ["-", "TOTAL FOR ALL COUNTRIES", "DET", "610910", "9", "1", "DOZ", "2024-06"],
            ["0003", "EUROPEAN UNION", "CGP", "610910", "5", "1", "DOZ", "2024-06"],
            ["5330", "INDIA", "DET", "610910", "4", "1", "DOZ", "2024-06"]]
    with patch.object(ic.requests, "get", return_value=FakeResponse(rows)):
        ic.pull("2024-06", "2024-06", ["61"], HEADER)
    df = ic.build_silver().set_index("CTY_NAME")
    assert df.loc["TOTAL FOR ALL COUNTRIES", "is_aggregate"]
    assert df.loc["EUROPEAN UNION", "is_aggregate"]
    assert not df.loc["INDIA", "is_aggregate"]


def test_describe_reports_units_and_zero_quantities(capsys):
    rows = [["CTY_CODE", "GEN_QY1_MO", "UNIT_QY1"], ["5330", "0", "-"], ["5380", "120", "DOZ"]]
    ic.describe(rows)
    out = capsys.readouterr().out
    assert "'DOZ': 1" in out and "nonzero quantity: 1 of 2" in out


def test_annual_periods_are_decembers_plus_partial_year():
    assert ic.periods("2013-01", "2015-12", "annual") == ["2013-12", "2014-12", "2015-12"]
    assert ic.periods("2024-01", "2026-09", "annual") == ["2024-12", "2025-12", "2026-09"]
    assert len(ic.periods("2013-01", "2025-12", "monthly")) == 156


def test_annual_measure_uses_year_to_date_fields_and_separate_folder():
    with patch.object(ic.requests, "get", return_value=FakeResponse(SAMPLE)) as g:
        ic.pull("2023-01", "2023-12", ["6109"], ["GEN_VAL_MO", "CTY_CODE"], level="HS10", measure="annual")
    assert g.call_count == 1                                   # only December
    assert g.call_args.kwargs["params"]["get"] == "GEN_VAL_YR,CTY_CODE"
    assert g.call_args.kwargs["params"]["time"] == "2023-12"
    assert (ic.BRONZE / "HS10_annual" / "2023-12" / "6109.json").exists()


def test_parallel_pull_continues_after_a_failure(capsys):
    calls = {"n": 0}

    def flaky(*a, **k):
        calls["n"] += 1
        if k["params"]["I_COMMODITY"] == "6110*":
            return FakeResponse({}, status=400)               # fails fast, not retried
        return FakeResponse(SAMPLE)

    with patch.object(ic.requests, "get", side_effect=flaky):
        ic.pull("2024-06", "2024-06", ["6109", "6110", "6111"], HEADER, workers=3)
    err = capsys.readouterr().err
    assert "FAILED 2024-06 6110" in err and "failed. Run the same command again" in err
    assert (ic.BRONZE / "HS6" / "2024-06" / "6109.json").exists()
    assert (ic.BRONZE / "HS6" / "2024-06" / "6111.json").exists()
    assert not (ic.BRONZE / "HS6" / "2024-06" / "6110.json").exists()


def test_annual_silver_name_and_numeric_cast():
    hdr = ["CTY_CODE", "CTY_NAME", "SUMMARY_LVL", "I_COMMODITY", "GEN_VAL_YR", "time"]
    rows = [hdr, ["5330", "INDIA", "DET", "610910", "123", "2023-12"]]
    with patch.object(ic.requests, "get", return_value=FakeResponse(rows)):
        ic.pull("2023-12", "2023-12", ["6109"], ["GEN_VAL_MO"], measure="annual")
    df = ic.build_silver("HS6", "annual")
    assert df["GEN_VAL_YR"].item() == 123
    assert (ic.SILVER / "census_imports_hs6_annual.csv").exists()


def test_pull_log_records_successes_and_failures():
    def flaky(*a, **k):
        return FakeResponse({}, status=400) if k["params"]["I_COMMODITY"] == "6110*" else FakeResponse(SAMPLE)

    with patch.object(ic.requests, "get", side_effect=flaky):
        ic.pull("2024-06", "2024-06", ["6109", "6110"], HEADER, workers=2)
    import pandas as pd
    log = pd.read_csv(ic.BRONZE / "HS6" / "_pull_log.csv").set_index("prefix")
    assert log.loc[6109, "status"] == "ok" and log.loc[6109, "rows"] == 3
    assert log.loc[6110, "status"] == "failed" and "400" in log.loc[6110, "error"]
    assert ic.build_silver("HS6") is not None      # the log file must not break the silver build


def test_gateway_timeout_524_is_retried():
    seq = [FakeResponse({}, status=524), FakeResponse(SAMPLE)]
    with patch.object(ic.requests, "get", side_effect=seq) as g:
        assert ic.get_json({"x": 1}) == SAMPLE
    assert g.call_count == 2


def test_exhausted_retries_raise_a_specific_error():
    with patch.object(ic.requests, "get", return_value=FakeResponse({}, status=524)):
        with pytest.raises(ic.RetriesExhausted, match="524"):
            ic.get_json({"x": 1}, retries=2)


def test_heavy_heading_is_split_and_stitched():
    def server(*a, **k):
        pre = k["params"]["I_COMMODITY"]
        if pre == "6104*":
            return FakeResponse({}, status=524)                     # too heavy as a whole
        if pre == "61041*":
            return FakeResponse([HEADER, ["5330", "INDIA", "DET", "6104410010", "5", "1", "NO", "2023-12"]])
        if pre == "61046*":
            return FakeResponse([HEADER, ["5380", "BANGLADESH", "DET", "6104620010", "7", "1", "NO", "2023-12"]])
        return FakeResponse([], status=204)                         # empty pieces
    with patch.object(ic.requests, "get", side_effect=server):
        ic.pull("2023-12", "2023-12", ["6104"], HEADER, measure="annual", workers=1)
    saved = json.loads((ic.BRONZE / "HS6_annual" / "2023-12" / "6104.json").read_text())
    assert saved[0] == HEADER
    assert sorted(r[3] for r in saved[1:]) == ["6104410010", "6104620010"]
    df = ic.build_silver("HS6", "annual")
    assert len(df) == 2


def test_client_error_is_not_split():
    with patch.object(ic.requests, "get", return_value=FakeResponse({}, status=400)) as g:
        with pytest.raises(RuntimeError):
            ic.fetch_adaptive("2023-12", "6104", HEADER, "HS6")
    assert g.call_count == 1


def test_newest_first_ordering():
    seen = []

    def server(*a, **k):
        seen.append(k["params"]["time"])
        return FakeResponse(SAMPLE)

    with patch.object(ic.requests, "get", side_effect=server):
        ic.pull("2024-01", "2024-03", ["6109"], HEADER, workers=1, order="newest")
    assert seen == ["2024-03", "2024-02", "2024-01"]
    seen.clear()
    with patch.object(ic.requests, "get", side_effect=server):
        ic.pull("2023-01", "2023-03", ["6109"], HEADER, workers=1, order="oldest")
    assert seen == ["2023-01", "2023-02", "2023-03"]


def test_parquet_silver_is_incremental_and_matches_csv_silver():
    duckdb = pytest.importorskip("duckdb")

    def server(*a, **k):                                   # each month returns rows stamped with that month
        month = k["params"]["time"]
        return FakeResponse([SAMPLE[0]] + [r[:-1] + [month] for r in SAMPLE[1:]])

    with patch.object(ic.requests, "get", side_effect=server):
        ic.pull("2024-06", "2024-07", ["6109"], HEADER, level="HS10", measure="monthly")
    assert ic.build_silver_parquet("HS10", "monthly") == 2
    assert ic.build_silver_parquet("HS10", "monthly") == 0               # nothing new -> nothing rewritten
    glob = (ic.silver_parquet_dir("HS10", "monthly") / "*.parquet").as_posix()
    n, v = duckdb.connect().execute(f"select count(*), sum(GEN_VAL_MO) from read_parquet('{glob}')").fetchone()
    csv_df = ic.build_silver("HS10", "monthly")
    assert n == len(csv_df) == 6 and v == csv_df["GEN_VAL_MO"].sum()
    row = duckdb.connect().execute(f"select year, chapter from read_parquet('{glob}') limit 1").fetchone()
    assert row == (2024, "61")
