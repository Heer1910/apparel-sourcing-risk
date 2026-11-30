{#- Prices are computed within one unit (dozens, pieces, dozen pairs) and never mixed across units.
    Rows flagged is_price_outlier (mostly quantity-unit reporting problems) are left out of prices only. -#}
with priced as (
    select * from {{ ref('fct_imports_annual') }} where quantity > 0 and not is_price_outlier
), by_country as (
    select year, is_partial_year, garment_family, unit, country,
           sum(value_usd) as value_usd, sum(quantity) as quantity
    from priced group by year, is_partial_year, garment_family, unit, country
), world as (
    select year, is_partial_year, garment_family, unit, 'World' as country,
           sum(value_usd) as value_usd, sum(quantity) as quantity
    from priced group by year, is_partial_year, garment_family, unit
), unioned as (
    select * from by_country union all select * from world
)
select year, is_partial_year, garment_family, unit, country, value_usd, quantity,
       value_usd / quantity as unit_value_usd
from unioned
