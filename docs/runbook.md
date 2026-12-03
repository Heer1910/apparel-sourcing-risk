# Runbook

## Setup
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export CENSUS_API_KEY=...          # free: https://api.census.gov/data/key_signup.html (never commit it)
python -m pytest tests -q          # expect 87 passed
```
Use `python -m streamlit ...`, not bare `streamlit`, so the environment's own version runs.

## Build order
1. `make pull-annual` (about 480 requests) and/or `make pull-monthly` (about 5,600, hours, resumable).
2. `make silver` (bronze JSON to Parquet and an annual CSV). Rerun after any new pull; only new files are converted.
3. `make quality` then `make gold` (Python tables for the dashboard).
4. `make dbt` (models and data tests on DuckDB).
5. `python -m streamlit run app/app.py`.

## Troubleshooting
| Symptom | Cause and fix |
|---|---|
| `CENSUS_API_KEY is not set` | Each new terminal needs `export CENSUS_API_KEY=...` |
| `retryable status 524` | Census gateway timeout on a heavy request. Retried automatically; heavy headings split themselves |
| `FAILED ...` lines at the end of a pull | Run the same command again; only missing requests are fetched |
| `0 requests to make` | Everything in the date range is already downloaded |
| `TypeError: 'stretch' ...` on the dashboard | An older Streamlit was used. Run `python -m streamlit run app/app.py` inside the venv |
| dbt cannot find Parquet files | Run `make silver` first; check `silver_dir` in `dbt_project/dbt_project.yml` |
| Tests fail on `dbt` | `pip install -r requirements.txt` inside the venv |

## Monthly refresh
`.github/workflows/refresh.yml` runs on the 12th of each month: pulls the latest three months (captures revisions),
loads those partitions to BigQuery, rebuilds the models, and runs the data tests. It stays idle until these are set:
secrets `CENSUS_API_KEY` and `GCP_SA_KEY`, variable `GCP_PROJECT`. Locally, use
`python load_to_bigquery.py --project YOUR_PROJECT --measure monthly --dry-run` to preview a load.

## BigQuery (production target)
1. Create a Google Cloud project; for permanent tables attach a billing account (free tier limits still apply;
   the no-billing sandbox expires tables after 60 days).
2. `gcloud auth application-default login`, `pip install -r requirements-bigquery.txt`.
3. `python load_to_bigquery.py --project YOUR_PROJECT --measure annual` and `--measure monthly`.
4. `GCP_PROJECT=YOUR_PROJECT dbt build --target prod` from `dbt_project/` (use `--profiles-dir .`).
The BigQuery path is written to the documented API but has not been run against a live project; use `--dry-run` first.

## Deploy the dashboard (Streamlit Community Cloud)
Community Cloud runs the app from the repository root and reads `.streamlit/config.toml` from the root; a dependency file next to the
entrypoint (`app/requirements.txt`) is used in preference to the root `requirements.txt`, so the deployed app does not install dbt.
1. After `make gold`, run `make publish-data` (copies the four small gold tables, a few MB, into `app_data/`) and commit them:
   `git add app_data && git commit -m "Publish dashboard data" && git push`.
2. On share.streamlit.io choose "Create app", pick this repository and branch `main`, and set the main file path to `app/app.py`.
3. The app uses `data/gold` when it exists and `app_data/` otherwise, or the folder named in the `GOLD_DIR` environment variable.
Refresh the published numbers by rerunning `make gold publish-data` and pushing.
