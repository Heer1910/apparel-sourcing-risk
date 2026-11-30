with detail as (
    select period, hs10, sum(value_usd) as detail_usd
    from {{ ref('stg_census_imports_monthly') }} where not is_aggregate group by period, hs10
), total as (
    select period, hs10, sum(value_usd) as total_usd
    from {{ ref('stg_census_imports_monthly') }} where is_total group by period, hs10
)
select d.period, d.hs10, d.detail_usd, t.total_usd
from detail d join total t on d.period = t.period and d.hs10 = t.hs10
where abs(d.detail_usd - t.total_usd) > greatest(1, 0.001 * t.total_usd)
