{#- Cross-check two different pulls: twelve months of monthly totals should equal the December year-to-date total.
    (This is the check that exposed the wrong 2023 column in OTEXA's historical report.) A gap above 0.5% warns. -#}
{{ config(severity='warn') }}
with m as (
    select year, sum(value_usd) as monthly_usd, count(distinct period) as months
    from {{ ref('stg_census_imports_monthly') }} where is_total group by year
), a as (
    select year, sum(value_usd) as annual_usd
    from {{ ref('stg_census_imports_annual') }} where is_total and period like '%-12' group by year
)
select m.year, m.monthly_usd, a.annual_usd, m.monthly_usd / a.annual_usd - 1 as gap
from m join a on m.year = a.year
where m.months = 12 and abs(m.monthly_usd - a.annual_usd) > 0.005 * a.annual_usd
