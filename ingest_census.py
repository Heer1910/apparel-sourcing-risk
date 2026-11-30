"""
ingest_census.py
Pull US import data from the US Census Bureau International Trade API (HS level)
into a bronze (raw JSON) layer and build a silver (typed, tidy) table.

Verified on a live run (Nov 2026):
  * Endpoint imports/hs works with a free key; 70 variables; all FIELDS below exist
  * A trailing wildcard on I_COMMODITY works (e.g. 6109*)
  * SUMMARY_LVL = 'CGP' marks country groupings (EU, CAFTA-DR, USMCA ...);
    the grand total row has CTY_NAME 'TOTAL FOR ALL COUNTRIES'
  * At HS6 level quantity is not reported (GEN_QY1_MO = 0, UNIT_QY1 = '-') because one
    HS6 code mixes units. Use --level HS10 to get quantities (to be confirmed by `smoke`).
  * The API echoes predicates back, so some columns appear twice in the header
  * The server can be slow: timeouts are retried

Setup:  export CENSUS_API_KEY=your_key      (free: https://api.census.gov/data/key_signup.html)

Commands
  python3 ingest_census.py discover
  python3 ingest_census.py smoke --month 2024-06 --prefix 6109 --level HS10 [--measure monthly|annual]
  python3 ingest_census.py pull --start 2013-01 --end 2025-12 --level HS10 --measure annual --workers 3
  python3 ingest_census.py silver --level HS10 --measure annual [--format parquet]

Measures
  monthly : one request per month x HS heading (156 months x 34 headings = ~5,300 requests)
  annual  : uses the year-to-date (_YR) fields and only December of each year (plus the last month of a
            partial year), so ~13 months x 34 headings = ~440 requests. Start here.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

DATASET = os.environ.get("CENSUS_DATASET", "imports/hs")
BASE_URL = f"https://api.census.gov/data/timeseries/intltrade/{DATASET}"
BRONZE = Path("data/bronze/census_imports")      # a subfolder per level: HS6 / HS10
SILVER = Path("data/silver")
HEADERS = {"User-Agent": "apparel-sourcing-risk/0.1 (portfolio research project)", "Accept": "application/json"}
TIMEOUT = 180

FIELDS = [
    "CTY_CODE", "CTY_NAME", "SUMMARY_LVL", "I_COMMODITY", "I_COMMODITY_SDESC",
    "GEN_VAL_MO",    # general imports, total value (USD)
    "CON_VAL_MO",    # imports for consumption, total value
    "GEN_CIF_MO",    # general imports, CIF value
    "GEN_CHA_MO",    # general imports, charges (freight and insurance)
    "GEN_QY1_MO",    # general imports, quantity 1
    "UNIT_QY1",      # unit of quantity 1 (DOZ, NO, KG ...)
    "DUT_VAL_MO",    # imports for consumption, dutiable value
    "CAL_DUT_MO",    # imports for consumption, calculated duty
]
# Year-to-date twins of the monthly fields. In December, YTD = the full year.
FIELDS_ANNUAL = [f[:-3] + "_YR" if f.endswith("_MO") else f for f in FIELDS]
NUMERIC = ["GEN_VAL_MO", "CON_VAL_MO", "GEN_CIF_MO", "GEN_CHA_MO", "GEN_QY1_MO", "DUT_VAL_MO", "CAL_DUT_MO",
           "GEN_VAL_YR", "CON_VAL_YR", "GEN_CIF_YR", "GEN_CHA_YR", "GEN_QY1_YR", "DUT_VAL_YR", "CAL_DUT_YR"]
KEY_COLS = ["month", "CTY_CODE", "I_COMMODITY"]

# Phase 1 = apparel: HS chapters 61 (knitted) and 62 (woven), by 4-digit heading. Whole-chapter requests
# proved too slow on the live API, so requests are split by heading.
APPAREL_PREFIXES = [f"61{n:02d}" for n in range(1, 18)] + [f"62{n:02d}" for n in range(1, 18)]


RETRYABLE = {429, 500, 502, 503, 504, 520, 521, 522, 523, 524}   # 52x = Cloudflare gateway timeouts


class RetriesExhausted(RuntimeError):
    """A request kept timing out or failing with a retryable error."""


def api_key() -> str:
    key = os.environ.get("CENSUS_API_KEY")
    if not key:
        raise SystemExit("CENSUS_API_KEY is not set. Census requires a key: https://api.census.gov/data/key_signup.html")
    return key


def bronze_dir(level: str, measure: str = "monthly") -> Path:
    return BRONZE / (level if measure == "monthly" else f"{level}_{measure}")


def fields_for(measure: str, fields: list[str]) -> list[str]:
    """Swap monthly field names for their year-to-date twins when measure == 'annual'."""
    return [f[:-3] + "_YR" if (measure == "annual" and f.endswith("_MO")) else f for f in fields]


def periods(start: str, end: str, measure: str) -> list[str]:
    """Months to request. Annual: every December in range, plus the end month if it is mid-year."""
    allm = list(months(start, end))
    if measure == "monthly":
        return allm
    keep = [m for m in allm if m.endswith("-12")]
    if allm and allm[-1] not in keep:
        keep.append(allm[-1])
    return keep


def get_json(params: dict, retries: int = 6, pause: float = 0.4):
    """GET with retries and exponential backoff. Returns parsed JSON, or [] for no data.
    Client errors (4xx other than 429) fail immediately with the API's message."""
    params = {**params, "key": api_key()}
    last = ""
    for attempt in range(retries):
        try:
            r = requests.get(BASE_URL, params=params, headers=HEADERS, timeout=TIMEOUT)
            if r.status_code == 204 or not r.text.strip():
                return []
            if r.status_code == 200:
                time.sleep(pause)
                return r.json()
            if r.status_code in RETRYABLE:
                raise requests.HTTPError(f"retryable status {r.status_code}")
            raise RuntimeError(f"API error {r.status_code}: {r.text[:300]}")
        except (requests.RequestException, ValueError) as exc:
            last = str(exc)[:200]
            wait = 2 ** attempt
            print(f"  attempt {attempt + 1}/{retries} failed ({last}); retrying in {wait}s", file=sys.stderr)
            time.sleep(wait)
    raise RetriesExhausted(f"gave up after {retries} attempts: {last}")


def available_variables() -> set[str]:
    """Field list from the live dataset. Raises RuntimeError showing the server's actual reply."""
    r = requests.get(BASE_URL + "/variables.json", params={"key": api_key()}, headers=HEADERS, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"variables.json returned HTTP {r.status_code}: {r.text[:300]!r}")
    try:
        return set(r.json().get("variables", {}).keys())
    except ValueError:
        raise RuntimeError(f"variables.json was not JSON (HTTP {r.status_code}): {r.text[:300]!r}")


def validate_fields(wanted: list[str], available: set[str]) -> list[str]:
    missing = [f for f in wanted if f not in available]
    if missing:
        print(f"WARNING: not in this dataset, dropped: {missing}", file=sys.stderr)
    keep = [f for f in wanted if f in available]
    if not keep:
        raise RuntimeError("none of the requested fields exist; run `discover` and edit FIELDS")
    return keep


def checked_fields() -> list[str]:
    """Validate FIELDS against the live dataset; if the field list cannot be read, warn and continue."""
    try:
        return validate_fields(FIELDS, available_variables())
    except RuntimeError as exc:
        if "none of the requested fields" in str(exc):
            raise
        print(f"WARNING: could not validate fields ({exc}); using FIELDS as written", file=sys.stderr)
        return list(FIELDS)


def query_month(month: str, prefix: str, fields: list[str], level: str = "HS6", retries: int = 6) -> list[list[str]]:
    """One month, one HS prefix via trailing wildcard, all countries, at the given detail level."""
    return get_json({"get": ",".join(fields), "time": month, "COMM_LVL": level, "I_COMMODITY": f"{prefix}*"},
                    retries=retries)


def fetch_adaptive(month: str, prefix: str, fields: list[str], level: str, retries: int = 2) -> list[list[str]]:
    """Fetch a prefix; if the server keeps timing out, split it by the next digit (6104 -> 61040..61049),
    fetch the pieces, and stitch them into one table. Stops splitting at 6 digits."""
    try:
        return query_month(month, prefix, fields, level, retries=retries)
    except RetriesExhausted:
        if len(prefix) >= 6:
            raise
        print(f"  {month} {prefix}: too heavy for one request, splitting into {prefix}0 to {prefix}9", file=sys.stderr)
    header, body = None, []
    for digit in "0123456789":
        part = fetch_adaptive(month, prefix + digit, fields, level, retries=3)
        if len(part) >= 2:
            header = header or part[0]
            body.extend(part[1:])
    return [header] + body if header else []


def query_month_all(month: str, fields: list[str], level: str = "HS6") -> list[list[str]]:
    """Fallback: one month, ALL products, all countries (large). Filter locally."""
    return get_json({"get": ",".join(fields), "time": month, "COMM_LVL": level})


def months(start: str, end: str):
    cur, last = pd.Period(start, "M"), pd.Period(end, "M")
    while cur <= last:
        yield str(cur)
        cur += 1


def _save(level: str, month: str, prefix: str, rows: list, measure: str = "monthly") -> None:
    path = bronze_dir(level, measure) / month / f"{prefix}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows))


LOG_COLUMNS = ["timestamp_utc", "month", "prefix", "level", "measure", "status", "rows", "seconds", "error"]


def _log(out_dir: Path, **row) -> None:
    """Append one line to the pull log so every number can be traced to a request."""
    path = out_dir / "_pull_log.csv"
    new = not path.exists()
    with path.open("a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=LOG_COLUMNS)
        if new:
            w.writeheader()
        w.writerow({"timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), **row})


def _fetch_one(month: str, prefix: str, fields: list[str], level: str, measure: str):
    t0 = time.time()
    rows = fetch_adaptive(month, prefix, fields, level)
    _save(level, month, prefix, rows, measure)
    return month, prefix, max(len(rows) - 1, 0), time.time() - t0


def pull(start: str, end: str, prefixes: list[str], fields: list[str], mode: str = "wildcard",
         level: str = "HS6", measure: str = "monthly", workers: int = 1, order: str = "oldest") -> None:
    out_dir = bronze_dir(level, measure)
    out_dir.mkdir(parents=True, exist_ok=True)
    fields = fields_for(measure, fields)
    todo = [(m, p) for m in periods(start, end, measure) for p in prefixes
            if not (out_dir / m / f"{p}.json").exists()]                 # resumable
    todo.sort(key=lambda t: t[0], reverse=(order == "newest"))          # newest first lands recent data early
    print(f"{len(todo)} requests to make ({measure}, {level}, {workers} workers, {order} first)")
    if mode == "month":                                                  # fallback, sequential
        for month in sorted({m for m, _ in todo}):
            rows = query_month_all(month, fields, level)
            header, body = (rows[0], rows[1:]) if rows else ([], [])
            idx = header.index("I_COMMODITY") if header else None
            for p in [p for m, p in todo if m == month]:
                part = [r for r in body if r[idx].startswith(p)] if idx is not None else []
                _save(level, month, p, [header] + part if part else [], measure)
                print(f"{month} {p} {level}: {len(part)} rows (month mode)")
        return
    failed, done = [], 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(_fetch_one, m, p, fields, level, measure): (m, p) for m, p in todo}
        for fut in as_completed(futures):
            m, p = futures[fut]
            try:
                _, _, n, secs = fut.result()
                done += 1
                print(f"[{done}/{len(todo)}] {m} {p}: {n} rows in {secs:.0f}s")
                _log(out_dir, month=m, prefix=p, level=level, measure=measure, status="ok", rows=n,
                     seconds=round(secs, 1), error="")
            except Exception as exc:                                     # keep going; rerun retries failures
                failed.append((m, p))
                print(f"FAILED {m} {p}: {exc}", file=sys.stderr)
                _log(out_dir, month=m, prefix=p, level=level, measure=measure, status="failed", rows=0,
                     seconds=0, error=str(exc)[:200])
    if failed:
        print(f"\n{len(failed)} request(s) failed. Run the same command again to retry only those.", file=sys.stderr)


def _frame(rows: list, prefix: str) -> pd.DataFrame:
    df = pd.DataFrame(rows[1:], columns=rows[0])
    df = df.loc[:, ~df.columns.duplicated()]          # the API echoes predicates, e.g. I_COMMODITY twice
    df["prefix"] = prefix
    return df


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Type, flag and de-duplicate one or more raw frames (bronze -> silver)."""
    df = df.rename(columns={"time": "month"})
    for col in NUMERIC:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # Country groupings are not countries. SUMMARY_LVL is 'CGP' for groupings; the grand total has TOTAL in its name.
    if "SUMMARY_LVL" in df.columns:
        df["is_aggregate"] = df["SUMMARY_LVL"].ne("DET")
    else:
        df["is_aggregate"] = ~df["CTY_CODE"].astype(str).str.fullmatch(r"\d{4}")
    df["is_aggregate"] |= df["CTY_NAME"].str.contains("TOTAL", case=False, na=False)

    # Extra dimensions (e.g. rate provision, district) can split a month-country-product into several rows.
    dupes = df.duplicated(KEY_COLS).sum()
    if dupes:
        print(f"NOTE: {dupes} rows share a month-country-commodity key; summing them", file=sys.stderr)
        text = [c for c in df.columns if c not in NUMERIC and c not in KEY_COLS]
        agg = {c: "sum" for c in NUMERIC if c in df.columns} | {c: "first" for c in text}
        df = df.groupby(KEY_COLS, as_index=False).agg(agg)

    df["year"] = df["month"].str[:4].astype(int)
    df["chapter"] = df["I_COMMODITY"].str[:2]
    df["month_date"] = pd.to_datetime(df["month"] + "-01")        # partition column in the warehouse
    return df


def build_silver(level: str = "HS6", measure: str = "monthly") -> pd.DataFrame:
    frames = []
    for path in sorted(bronze_dir(level, measure).glob("*/*.json")):
        rows = json.loads(path.read_text())
        if len(rows) >= 2:
            frames.append(_frame(rows, path.stem))
    if not frames:
        raise RuntimeError(f"no bronze data found for {level} {measure}; run `pull` first")
    df = clean(pd.concat(frames, ignore_index=True))
    SILVER.mkdir(parents=True, exist_ok=True)
    suffix = "" if measure == "monthly" else f"_{measure}"
    out = SILVER / f"census_imports_{level.lower()}{suffix}.csv"
    df.to_csv(out, index=False)
    print(f"silver: {len(df):,} rows, {df['month'].nunique()} periods -> {out}")
    return df


def silver_parquet_dir(level: str, measure: str) -> Path:
    return SILVER / "parquet" / f"{level}_{measure}"


def build_silver_parquet(level: str = "HS10", measure: str = "monthly") -> int:
    """Bronze JSON -> one compressed Parquet file per request, processed one file at a time so memory stays
    small even for the full monthly history. Files already converted (and newer than their JSON) are skipped."""
    import duckdb                                       # only needed for this path
    out_dir = silver_parquet_dir(level, measure)
    out_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    made = skipped = 0
    for path in sorted(bronze_dir(level, measure).glob("*/*.json")):
        target = out_dir / f"{path.parent.name}__{path.stem}.parquet"
        if target.exists() and target.stat().st_mtime >= path.stat().st_mtime:
            skipped += 1
            continue
        rows = json.loads(path.read_text())
        if len(rows) < 2:
            continue
        df = clean(_frame(rows, path.stem))
        con.register("df_view", df)
        con.execute(f"COPY df_view TO '{target.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")
        con.unregister("df_view")
        made += 1
    print(f"silver parquet: {made} written, {skipped} up to date -> {out_dir}")
    return made


def describe(rows: list[list[str]]) -> None:
    """Print what a smoke query returned: size, header, units and quantity coverage."""
    if not rows:
        print("0 data rows")
        return
    header, body = rows[0], rows[1:]
    print(f"{len(body)} data rows; header: {header}")
    qcol = next((c for c in ("GEN_QY1_MO", "GEN_QY1_YR") if c in header), None)
    if "UNIT_QY1" in header and qcol:
        u, q = header.index("UNIT_QY1"), header.index(qcol)
        print("units seen:", dict(Counter(r[u] for r in body)))
        nonzero = sum(1 for r in body if r[q] not in ("0", "", None))
        print(f"rows with a nonzero quantity: {nonzero} of {len(body)}")
    for r in body[:5]:
        print(r)


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("discover")
    sm = sub.add_parser("smoke"); sm.add_argument("--month", required=True); sm.add_argument("--prefix", default="6109")
    sm.add_argument("--level", choices=["HS6", "HS10"], default="HS6")
    sm.add_argument("--measure", choices=["monthly", "annual"], default="monthly")
    pl = sub.add_parser("pull"); pl.add_argument("--start", required=True); pl.add_argument("--end", required=True)
    pl.add_argument("--prefixes", nargs="*", default=APPAREL_PREFIXES)
    pl.add_argument("--mode", choices=["wildcard", "month"], default="wildcard")
    pl.add_argument("--level", choices=["HS6", "HS10"], default="HS6")
    pl.add_argument("--measure", choices=["monthly", "annual"], default="monthly")
    pl.add_argument("--workers", type=int, default=4)
    pl.add_argument("--order", choices=["newest", "oldest"], default="newest")
    sv = sub.add_parser("silver"); sv.add_argument("--level", choices=["HS6", "HS10"], default="HS6")
    sv.add_argument("--measure", choices=["monthly", "annual"], default="monthly")
    sv.add_argument("--format", choices=["csv", "parquet"], default="csv")
    args = ap.parse_args()

    if args.cmd == "discover":
        try:
            avail = available_variables()
        except RuntimeError as exc:
            raise SystemExit(f"discover failed: {exc}")
        print(f"dataset: {BASE_URL}\n{len(avail)} variables available")
        for f in FIELDS:
            print(("  ok       " if f in avail else "  MISSING  ") + f)
        print("others:", ", ".join(sorted(avail - set(FIELDS)))[:1500])
    elif args.cmd == "smoke":
        fields = checked_fields()
        t0 = time.time()
        try:
            rows = query_month(args.month, args.prefix, fields_for(args.measure, fields), args.level)
        except RuntimeError as exc:
            print(f"Query failed: {exc}\nIf this was the wildcard, try: pull --mode month ...")
            return
        print(f"({time.time() - t0:.0f}s)")
        describe(rows)
    elif args.cmd == "pull":
        pull(args.start, args.end, args.prefixes, checked_fields(), args.mode, args.level, args.measure, args.workers, args.order)
    elif args.cmd == "silver":
        if args.format == "parquet":
            build_silver_parquet(args.level, args.measure)
        else:
            build_silver(args.level, args.measure)


if __name__ == "__main__":
    main()
