select
    {{ hash_key(['s.period', "'|'", 's.country_code', "'|'", 's.hs10']) }} as import_key,
    s.period, s.year, s.month_number,
    s.country_code, c.country, s.hs10, p.hs4, p.chapter, s.description, p.garment_family,
    s.value_usd, s.cif_usd, s.freight_usd, s.quantity, s.unit, s.dutiable_value_usd, s.calculated_duty_usd,
    case when s.quantity > 0 then s.value_usd / s.quantity end                          as unit_value_usd,
    case when s.value_usd > 0 then s.freight_usd / s.value_usd end                      as freight_pct_of_value,
    case when s.dutiable_value_usd > 0 then s.calculated_duty_usd / s.dutiable_value_usd end as effective_duty_rate
from {{ ref('stg_census_imports_monthly') }} s
join {{ ref('dim_country') }} c on c.country_code = s.country_code
join {{ ref('dim_product') }} p on p.hs10 = s.hs10
where not s.is_aggregate
