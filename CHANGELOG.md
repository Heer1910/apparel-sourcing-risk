# Changelog

## 0.7 (December 2026)
- README: banner, six dashboard images, working CI badge and clone URL, corrected duty caveat.
- OTEXA scripts moved to `validation/otexa/` with their own README.
- Dashboard: left margin, legend spacing and label clipping fixes found while rendering the README images.

## 0.6 (November 2026)
- Dashboard redesigned as an editorial page: fixed light theme (`.streamlit/config.toml`), colour tokens in `app/theme.py`,
  direct line labels, event bands (2018-19, 2020, 2025), dumbbell charts, controls inside each section, and takeaways
  computed from the data. A contrast test keeps every text colour at WCAG AA or better.
- Label and layout fixes after review on real data; deployable app (`app_data/`, `app/requirements.txt`, `make publish-data`).
- 113 tests.

## 0.5 (November 2026)
- Reviewed all 52 flagged rows; added the price-outlier rule (Python and dbt, parity tested).
- New garment family "Protective & medical" (HS6 621010) removes the 2020 pandemic spike from "All apparel".
- Dashboard caption updated to the 2023 merger-guideline HHI threshold; findings write-up added (`docs/findings.md`).
- 92 tests.

## 0.4 (November 2026)
- Full history: 165 months (2013-01 to 2026-09) at 10-digit product by country, annual and monthly.
- dbt project: 12 models, 32 data tests, DuckDB for development; BigQuery production target and loader.
- Parquet silver layer; Python and SQL marts verified identical by a parity test.
- Quality gate with reconciliation against Census totals and monthly-vs-annual checks.
- Streamlit dashboard; CI workflow; scheduled refresh workflow (needs secrets).
- Documentation: README, data dictionary, data-quality notes, runbook.

## 0.3
- Switched primary source from manual OTEXA exports to the Census API; OTEXA kept as a validation source.
- Found an error in OTEXA's 2023 historical column (the 2023 values duplicate 2024).

## 0.2
- Added the 2023 data issue and reconciliation requirement to the PRD.

## 0.1
- Initial PRD and scope (cotton knit shirts, categories 338 and 339).
