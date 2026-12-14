# Apparel Sourcing Risk Analytics

[![CI](https://github.com/Heer1910/apparel-sourcing-risk/actions/workflows/ci.yml/badge.svg)](https://github.com/Heer1910/apparel-sourcing-risk/actions/workflows/ci.yml)

![China supplied 37% of the clothes America imported in 2013. By 2025, it was 14%.](docs/images/00_banner.png)

**Live dashboard:** [https://apparel-sourcing-risk.streamlit.app/](https://apparel-sourcing-risk.streamlit.app/)

**Where do America's clothes come from, how concentrated is that sourcing, and what would a shock cost?**
An end-to-end analytics pipeline on official US customs data: 165 months (2013 to 2026) of imports for every
trading partner at 10-digit product level, from ingestion through tested models to an interactive dashboard.

## What the data shows

| | |
|---|---|
| Imports of knitted and woven apparel, 2025 (excluding protective and medical garments) | about $78 billion |
| China's share of US apparel imports, 2013 to 2025 | 37% to 14% (-23.4 points); Vietnam became the largest supplier in 2025 |
| Largest gain in share, 2013 to 2025 | Vietnam (+11.1 points), then Bangladesh, Cambodia and India |
| Average duty as a share of import value, 2024 to 2025 | 15.0% to 25.0% |

These figures come from the gold tables and are shown live in the dashboard. Full results and caveats are in
`docs/findings.md`; validation is in `docs/data_quality.md`.

## The dashboard

<img src="docs/images/01_supplier_share.png" width="880" alt="Share of US apparel imports by supplier, 2013 to 2025: China falls from 37% to 14% and Vietnam rises to first place">

**Who supplies the US.** China's share fell from 37% to 14%; Vietnam passed it in 2025. Shaded bands mark the 2018-19 tariffs, the 2020 pandemic and the 2025 tariffs.

<img src="docs/images/02_concentration.png" width="880" alt="Supplier concentration (HHI) fell from 1,667 to 928">

**Concentration.** The Herfindahl-Hirschman Index of suppliers fell 44%. Over the same years six Asian suppliers went from 31% to 53% of imports.

<img src="docs/images/03_china_by_garment.png" width="880" alt="China's share of each garment family in 2013 and 2025">

**Garment by garment.** China's share fell furthest in sweaters, outerwear and underwear, and least in hosiery and accessories.

<img src="docs/images/04_duty_by_supplier.png" width="880" alt="Duty as a share of import value by supplier, 2024 versus 2025">

**The 2025 duty step.** Duty paid rose from 15% to 25% of import value across all apparel, and for China from 22% to 43%.

<img src="docs/images/05_price_tops.png" width="880" alt="Price per dozen of tops by supplier, 2013 to 2025">

**What suppliers charge.** Price per dozen of tops, within one garment family and unit. Prices are customs values and mix products inside a family.

<img src="docs/images/06_landed_cost_scenario.png" width="880" alt="Landed cost of a dozen tops from Vietnam versus Bangladesh in 2025, split into price, duty and freight">

**A scenario tool.** Landed cost per dozen of tops in 2025: price, reported duty and freight, with sliders for extra tariffs and freight cost.

## Architecture

```mermaid
flowchart LR
  A["US Census Bureau<br/>International Trade API<br/>(imports by HS10 x country)"] -->|"ingest_census.py<br/>retries, auto-split, parallel"| B[("Bronze<br/>raw JSON + pull log")]
  B -->|"clean: type, flag aggregates,<br/>de-duplicate"| C[("Silver<br/>Parquet")]
  C --> D["dbt + DuckDB<br/>staging, dimensions, facts, marts<br/>32 data tests"]
  C --> E["quality_checks.py<br/>reconciliation gate"]
  C --> F["build_gold.py<br/>Python marts"]
  D <-->|"parity test:<br/>identical outputs"| F
  F --> G["Streamlit dashboard"]
  C -.->|"load_to_bigquery.py"| H[("BigQuery<br/>prod target")]
  H -.-> D
  I["OTEXA exports<br/>(independent source)"] -.->|"cross-check"| E
```

Solid lines run today. Dotted lines (BigQuery production target and the scheduled refresh) are implemented and
unit tested but have not been run against a live project.

## Engineering practices

- **Resumable, fault-tolerant ingestion.** About 5,600 API requests, newest first, four at a time. Gateway
  timeouts are retried; requests that are still too heavy split themselves by product prefix and are stitched back
  together. Every request is logged.
- **Reconciliation over trust.** Detail countries must add up to Census's own total row for every month and product.
  Monthly totals must match annual totals for every full year. This style of check caught an error in a second
  government source (see `docs/data_quality.md`).
- **Two implementations, one answer.** The marts are built in Python (pandas) and in SQL (dbt). A parity test runs the
  same data through both and compares the results.
- **Layered storage.** Bronze (raw, immutable), silver (typed Parquet, memory safe for 8 million rows), gold
  (business tables).
- **Tests everywhere.** 113 automated tests (API client with mocked responses, transformations, SQL parity, quality
  gate), run on every push by GitHub Actions. No API key is needed to run them.
- **Documented.** Data dictionary, runbook, and data-quality notes in `docs/`.

## Quick start

```bash
git clone https://github.com/Heer1910/apparel-sourcing-risk.git && cd apparel-sourcing-risk
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m pytest tests -q                       # 113 tests, no key needed
export CENSUS_API_KEY=your_free_key             # https://api.census.gov/data/key_signup.html
make pull-annual                                # ~480 requests, about an hour
make silver quality gold dbt
python -m streamlit run app/app.py       # set GOLD_DIR to point at another gold folder
```

The full monthly history (`make pull-monthly`) is about 5,600 requests and runs for several hours. It is resumable.
See `docs/runbook.md`.

## Repository layout

| Path | What it is |
|---|---|
| `ingest_census.py` | API client: discover, pull, Parquet/CSV silver build |
| `quality_checks.py` | Data-quality gate with a written report |
| `build_gold.py` | Python business tables (garment families, concentration, prices, duty, freight) |
| `dbt_project/` | dbt models and data tests (DuckDB for development, BigQuery as production target) |
| `app/` | Streamlit dashboard and the pure functions behind it |
| `load_to_bigquery.py` | Loads Parquet into month-partitioned BigQuery tables |
| `validation/otexa/` | Cross-check against an independent source (OTEXA exports); how the 2023 error was found |
| `tests/` | 113 tests |
| `.github/workflows/` | CI on every push; monthly refresh (needs secrets) |
| `docs/` | Findings, data dictionary, runbook, data-quality notes |

## Limitations

- Trade data shows where goods were shipped from, not where every input was made, and it cannot show brands or factories.
- Prices are customs values per unit, not retail prices, and are only compared within one unit (dozens, pieces, dozen pairs).
- Duty is the calculated duty Customs reports as a share of value. It rises in the years tariff measures took effect (China in
  2019, every major supplier in 2025), so it appears to include additional tariffs, but this was not checked rate by rate. Treat it
  as a reported average, not a statutory tariff rate.
- The latest year is partial and is excluded from trends by default.
- The dashboard reads the Python gold tables. Pointing it at the dbt marts or BigQuery is a small change not yet made.

## Data source

US Census Bureau, International Trade API (imports by 10-digit HS product and country). Public domain US
government data.
