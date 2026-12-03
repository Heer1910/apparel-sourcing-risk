# Common tasks. Requires CENSUS_API_KEY in the environment for the pull targets.
PY ?= python3
START ?= 2013-01
END ?= 2026-09
WORKERS ?= 4
DBT = dbt --project-dir dbt_project --profiles-dir dbt_project

.PHONY: test pull-annual pull-monthly silver quality gold dbt app publish-data all

test:            ## run unit, data and dbt parity tests
	$(PY) -m pytest tests -q

pull-annual:     ## full-year figures (December year-to-date), about 476 requests
	$(PY) ingest_census.py pull --start $(START) --end $(END) --level HS10 --measure annual --workers $(WORKERS)

pull-monthly:    ## monthly history, about 5,300 requests, newest first, resumable
	$(PY) ingest_census.py pull --start $(START) --end $(END) --level HS10 --measure monthly --workers $(WORKERS) --order newest

silver:          ## bronze JSON -> Parquet (memory safe) and a CSV for the Python path
	$(PY) ingest_census.py silver --level HS10 --measure annual --format parquet
	$(PY) ingest_census.py silver --level HS10 --measure monthly --format parquet
	$(PY) ingest_census.py silver --level HS10 --measure annual

quality:         ## data-quality gate on the annual table
	$(PY) quality_checks.py --level HS10 --measure annual

gold:            ## Python gold tables (used by the dashboard)
	$(PY) build_gold.py --level HS10 --measure annual

dbt:             ## dbt models and data tests on DuckDB
	$(DBT) build

app:
	python -m streamlit run app/app.py

publish-data:    ## copy the four small dashboard tables into app_data/ so they can be committed and the app deployed
	mkdir -p app_data
	cp data/gold/mart_family_country.csv data/gold/mart_concentration.csv data/gold/mart_unit_value.csv data/gold/mart_duty_freight.csv app_data/

all: silver quality gold dbt
