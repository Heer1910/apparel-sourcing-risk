"""
load_to_bigquery.py
Load the Parquet silver files into BigQuery as month-partitioned raw tables, which the dbt `prod` target reads.

  python3 load_to_bigquery.py --project my-gcp-project --measure monthly --months 2026-07 2026-08 2026-09
  python3 load_to_bigquery.py --project my-gcp-project --measure annual
  python3 load_to_bigquery.py --project my-gcp-project --measure monthly --dry-run     # show the plan only

Design
  * Tables: <dataset>.census_imports_hs10_monthly and ..._annual, partitioned by month_date (MONTH).
  * Idempotent: each month is written with WRITE_TRUNCATE to its own partition ($YYYYMM), so re-running a month
    replaces it, which also picks up Census revisions. No DML is used, so it works without a billing account in the
    sandbox (but sandbox tables expire after 60 days; enable the free tier with billing for permanent tables).
  * Auth: `gcloud auth application-default login`, or a service account in CI.
NOTE: written against the documented client API but not run against a live BigQuery project in development.
The planning logic is unit tested; run with --dry-run first.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path

PARQUET_ROOT = Path("data/silver/parquet")


def plan_loads(parquet_dir: Path, months: list[str] | None = None) -> dict[str, list[Path]]:
    """Group Parquet files by month (file names look like 2024-06__6109.parquet)."""
    plan: dict[str, list[Path]] = defaultdict(list)
    for f in sorted(Path(parquet_dir).glob("*.parquet")):
        month = f.name.split("__")[0]
        if months is None or month in months:
            plan[month].append(f)
    return dict(plan)


def table_name(level: str, measure: str) -> str:
    return f"census_imports_{level.lower()}_{measure}"


def load(project: str, dataset: str, level: str, measure: str, months: list[str] | None, dry_run: bool) -> None:
    folder = PARQUET_ROOT / f"{level}_{measure}"
    plan = plan_loads(folder, months)
    if not plan:
        raise SystemExit(f"no Parquet files found in {folder}" + (f" for {months}" if months else ""))
    table = table_name(level, measure)
    print(f"{project}.{dataset}.{table}: {len(plan)} month(s), {sum(len(v) for v in plan.values())} file(s)")
    if dry_run:
        for month, files in plan.items():
            print(f"  would replace partition {month.replace('-', '')} with {len(files)} file(s)")
        return

    from google.cloud import bigquery                       # imported here so the rest of the project does not need it

    client = bigquery.Client(project=project)
    client.create_dataset(bigquery.Dataset(f"{project}.{dataset}"), exists_ok=True)
    for month, files in plan.items():
        partition = f"{project}.{dataset}.{table}${month.replace('-', '')}"
        for i, f in enumerate(files):
            cfg = bigquery.LoadJobConfig(
                source_format=bigquery.SourceFormat.PARQUET,
                write_disposition=("WRITE_TRUNCATE" if i == 0 else "WRITE_APPEND"),
                time_partitioning=bigquery.TimePartitioning(type_=bigquery.TimePartitioningType.MONTH, field="month_date"),
            )
            with open(f, "rb") as fh:
                client.load_table_from_file(fh, partition, job_config=cfg).result()
        print(f"  loaded {month}: {len(files)} file(s)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--dataset", default="apparel_raw")
    ap.add_argument("--level", choices=["HS10"], default="HS10")
    ap.add_argument("--measure", choices=["monthly", "annual"], required=True)
    ap.add_argument("--months", nargs="*", help="only these months, e.g. 2026-07 2026-08")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    load(a.project, a.dataset, a.level, a.measure, a.months, a.dry_run)


if __name__ == "__main__":
    main()
