# Data dictionary

Layers: **bronze** (raw API responses) -> **silver** (typed, flagged Parquet) -> **gold** (business tables, built both in
Python and in dbt with identical results).

## Silver: `census_imports` (one row per period x country x 10-digit product)

| Column | Meaning |
|---|---|
| `month` / `period` | `YYYY-MM`. In the annual dataset, December holds the full-year (year-to-date) figure; a non-December period is a partial year |
| `year` | Calendar year |
| `CTY_CODE`, `CTY_NAME` | Census country code and name |
| `SUMMARY_LVL` | `DET` for individual countries, `CGP` for Census country groupings (EU, CAFTA-DR, USMCA ...) |
| `is_aggregate` | True for groupings and for the "TOTAL FOR ALL COUNTRIES" row. These are never mixed with detail rows |
| `I_COMMODITY`, `I_COMMODITY_SDESC` | 10-digit HS/HTS product code and short description |
| `GEN_VAL_*` | General imports, customs value (USD). `_MO` monthly, `_YR` year-to-date |
| `CON_VAL_*` | Imports for consumption, value |
| `GEN_CIF_*` | CIF value = customs value + freight and insurance charges |
| `GEN_CHA_*` | Freight and insurance charges (USD) |
| `GEN_QY1_*`, `UNIT_QY1` | Quantity and its unit: `DOZ` dozens, `NO` pieces, `DPR` dozen pairs |
| `DUT_VAL_*` | Dutiable value |
| `CAL_DUT_*` | Duty calculated by Customs |
| `month_date` | First day of the month; partition column in BigQuery |

## dbt models

| Model | Grain | Purpose |
|---|---|---|
| `stg_census_imports_annual` / `_monthly` | period x country x product | Typed and renamed silver data, all rows including aggregates |
| `dim_country` | country code | Display name (`title_case` macro) and aggregate flag |
| `dim_product` | 10-digit product | Description, HS4/HS6/chapter, `garment_family` |
| `fct_imports_annual` / `_monthly` | period x country x product | Detail countries only, with unit value, freight share, effective duty rate. The annual fact also carries `is_price_outlier` |
| `mart_family_country_year` | year x family x country | Value, share of family, rank |
| `mart_concentration_year` | year x family | HHI, top-1/3/5 share, supplier counts, named-country shares |
| `mart_unit_value_year` | year x family x unit x country | Price per unit, plus a `World` row |
| `mart_duty_freight_year` | year x family x country | Freight share, duty share, effective duty rate |
| `mart_family_country_month` | month x family x country | Monthly value and share |
| `mart_concentration_month` | month x family | Monthly HHI and named-country shares |

## Metric definitions

| Metric | Definition |
|---|---|
| Share of family | Country value divided by the family's total import value in the same year |
| HHI | Sum of squared shares in percentage points, over all detail countries. 0 to 10,000. Rule of thumb: the 2023 US merger guidelines treat above 1,800 as highly concentrated (2010: 2,500); applied here to suppliers |
| Top-N share | Combined share of the N largest suppliers |
| Unit value | Value divided by quantity, computed only within one unit |
| Freight share | Freight and insurance charges divided by customs value |
| Duty share of value | Calculated duty divided by customs value |
| Effective duty rate | Calculated duty divided by dutiable value (duty-free flows excluded from the denominator) |
| Landed cost (dashboard) | Price x (1 + duty share + extra tariff + freight share) |

## Garment families

Defined by HS4 heading with HS6 splits for mixed headings, in `macros/garment_family.sql` and
`build_gold.garment_family()`. A test (`assert_garment_family_macro_matches_python`) keeps the two in agreement.
Families: Tops, Bottoms, Dresses & skirts, Tailoring & sets, Outerwear, Sweaters & knitwear, Underwear & sleepwear,
Babies & infants, Activewear & swimwear, Hosiery & socks, Accessories, Protective & medical, Other apparel.

**Protective & medical** is HS6 621010 (garments of felt or nonwovens, in practice disposable clinical apparel). It surged from
about $0.8 billion (2019) to $4.5 billion (2020), mostly from China. It is its own family and is left out of the dashboard's
"All apparel" unless selected, so the pandemic spike does not distort the trends.

## Country names

Display names use one rule in both pipelines: capitalise the first letter at the start and after a space, hyphen,
parenthesis or slash; lowercase the rest.

## Price outliers

`is_price_outlier` is true for a row worth at least $100,000 whose price per unit is more than 50x or less than 1/50 of the
median for the same product in the same period (median over detail countries with value of at least $100,000). Such rows
are left out of the price marts only; they stay in every value and share table. They are mostly quantity-unit reporting
problems (for example pieces reported as dozens).
