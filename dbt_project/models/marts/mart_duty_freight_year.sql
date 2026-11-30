with g as (
    select year, is_partial_year, garment_family, country,
           sum(value_usd) as value_usd, sum(freight_usd) as freight_usd,
           sum(dutiable_value_usd) as dutiable_value_usd, sum(calculated_duty_usd) as calculated_duty_usd
    from {{ ref('fct_imports_annual') }}
    group by year, is_partial_year, garment_family, country
)
select g.*,
    case when value_usd > 0 then freight_usd / value_usd end                 as freight_pct_of_value,
    case when value_usd > 0 then calculated_duty_usd / value_usd end         as duty_pct_of_value,
    case when dutiable_value_usd > 0 then calculated_duty_usd / dutiable_value_usd end as effective_duty_rate,
    case when value_usd > 0 then dutiable_value_usd / value_usd end          as dutiable_share_of_value
from g
