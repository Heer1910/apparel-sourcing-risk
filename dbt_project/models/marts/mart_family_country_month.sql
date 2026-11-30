{#- Monthly supplier values and shares; the basis for event-style looks at tariff dates. -#}
with base as (
    select period, year, month_number, garment_family, country, sum(value_usd) as value_usd
    from {{ ref('fct_imports_monthly') }}
    group by period, year, month_number, garment_family, country
)
select *,
    sum(value_usd) over (partition by period, garment_family)                     as family_value_usd,
    value_usd / sum(value_usd) over (partition by period, garment_family)         as share_of_family
from base
