# Data quality

## Checks and what each protects against

| Check | Where | Protects against |
|---|---|---|
| Grain is unique | `quality_checks.py`, dbt `unique` | Double counting after a bad join or repeated pull |
| No nulls in keys or values | both | Silent drops |
| Detail countries add up to Census's own total | both, every period and product | Missing countries, country groupings leaking into totals |
| CIF = value + freight | both | Corrupted or mis-mapped columns |
| Monthly sums match annual totals | dbt (`assert_monthly_sums_match_annual`) | Revisions, truncated pulls, a wrong period |
| Garment-family SQL matches Python | dbt singular test | Two implementations drifting apart |
| SQL marts equal Python marts | `tests/test_dbt_parity.py` | Logic errors in either pipeline |
| Duty rate within 0 to 150% | `quality_checks.py` (warn) | Odd duty records |
| Price per unit vs the product median | `quality_checks.py` (warn) | Quantity or value reporting errors |

## Results on the full data set (November 2026)

- 1,017,973 annual rows; 227 detail countries; 2,526 products; 14 periods. Reconciliation gap 0.0000%.
- dbt: 12 models, 32 data tests, 1 seed. PASS=45, WARN=0, ERROR=0 with all 165 months loaded.
- Two warnings were reviewed row by row (see below) and each has a documented decision.

## A second source had an error

While validating against the Office of Textiles and Apparel (OTEXA) Annual Data (Historical) report, the 2023 column
turned out to be effectively a copy of 2024. For category 338 (men's and boys' cotton knit shirts) the World value
was $7.84B in the annual file versus $7.56B when the monthly report was summed (+3.8%); for category 339 it was
$5.23B versus $4.83B (+8.2%). The 2024 column matched within 0.2%. In dollars, 218 of 259 nonzero rows had a
2023 value identical to 2024. This is why monthly and annual totals are reconciled
for every year, and why the final pipeline uses the Census API as the primary source with OTEXA only as a cross-check.

## Known limitations

- Revisions: Census revises recent months. The refresh job re-pulls the last three months for that reason.
- Quantities exist for apparel at 10-digit level only; not every product reports the same unit.
- Calculated duty is what Customs derives from the tariff schedule and may not include every additional tariff.

## Review of the flagged rows (November 2026)

**Duty rate above 150% of dutiable value (12 rows).** Three rows are regional groupings (Pacific Rim, Asia, APEC) repeating one
China flow; they are aggregates and never enter the detail tables. The other nine are tiny flows of $323 to $16,994 (seven from
Hong Kong, one from Macau, one from China) in December 2025. Rates of 150% to 171% fit stacked additional tariffs on goods from
those origins. **Decision: keep.** They are immaterial and consistent with the 2025 tariff changes seen across the data.

**Price per unit more than 50x above or below the product median (40 rows).** Twenty are in Accessories. The largest group
is one Mexican product line (HS 6217109530, accessories of man-made fibres) reported every year from 2015 to 2025 with 13 to 22
million "dozens" for about $6 to $12 million, under $1 per dozen against a typical $25 to $50: almost certainly pieces reported as
dozens. Thailand shows the same pattern on that code. Other rows are very small flows from Israel, Italy, France or Austria
with prices far above the median (premium goods or misreported quantities), and a few China silk garment lines priced far below.
**Decision: exclude from price tables only; keep in all value and share tables.** Effect: the world price per dozen for
Accessories changes by up to 30% in some years; for every other family, by 0.4% or less. The rule is implemented in both the
Python and dbt pipelines and covered by a parity test.

**Pandemic protective garments.** HS6 621010 (nonwoven garments, mostly disposable clinical apparel) jumped from about $0.8 billion
in 2019 to $4.5 billion in 2020. Left in "Outerwear" it cut that family's price per dozen from about $52 to $27 in 2020 and lifted
China's overall 2020 share by about 3.4 points. **Decision: separate family, excluded from "All apparel" by default.**
