with base as (
    select year, is_partial_year, garment_family, country, sum(value_usd) as value_usd
    from {{ ref('fct_imports_annual') }}
    group by year, is_partial_year, garment_family, country
), totals as (
    select *, sum(value_usd) over (partition by year, garment_family) as family_value_usd from base
)
select
    year, is_partial_year, garment_family, country, value_usd, family_value_usd,
    value_usd / family_value_usd as share_of_family,
    row_number() over (partition by year, garment_family order by value_usd desc, country) as rank_in_family
from totals
