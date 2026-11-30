import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import load_to_bigquery as lb  # noqa: E402


def make_files(folder, names):
    folder.mkdir(parents=True, exist_ok=True)
    for n in names:
        (folder / n).write_bytes(b"x")


def test_plan_groups_files_by_month_and_filters(tmp_path):
    make_files(tmp_path, ["2024-06__6109.parquet", "2024-06__6203.parquet", "2024-07__6109.parquet"])
    plan = lb.plan_loads(tmp_path)
    assert {m: len(f) for m, f in plan.items()} == {"2024-06": 2, "2024-07": 1}
    assert list(lb.plan_loads(tmp_path, ["2024-07"])) == ["2024-07"]


def test_table_names():
    assert lb.table_name("HS10", "monthly") == "census_imports_hs10_monthly"


def test_dry_run_prints_plan_and_does_not_need_google_libraries(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "data/silver/parquet/HS10_monthly"
    make_files(folder, ["2024-06__6109.parquet", "2024-07__6109.parquet"])
    monkeypatch.setattr(lb, "PARQUET_ROOT", tmp_path / "data/silver/parquet")
    lb.load("proj", "ds", "HS10", "monthly", None, dry_run=True)
    out = capsys.readouterr().out
    assert "2 month(s)" in out and "partition 202406" in out and "partition 202407" in out


def test_missing_files_stop_with_a_clear_message(tmp_path, monkeypatch):
    monkeypatch.setattr(lb, "PARQUET_ROOT", tmp_path)
    with pytest.raises(SystemExit):
        lb.load("p", "d", "HS10", "annual", None, dry_run=True)
