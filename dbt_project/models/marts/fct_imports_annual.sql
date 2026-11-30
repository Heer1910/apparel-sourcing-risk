{#- Detail countries only (groupings and Census total rows are excluded to avoid double counting).
    is_price_outlier marks large rows whose price per unit is >50x or <1/50 of the product's median in the same
    period (median over rows worth at least $100,000). They are excluded from price marts only. -#}
with joined as (
    select
        {{ hash_key(['s.period', "'|'", 's.country_code', "'|'", 's.hs10']) }} as import_key,
        s.period, s.year, s.is_partial_year,
        s.country_code, c.country, s.hs10, p.hs4, p.chapter, s.description, p.garment_family,
        s.value_usd, s.cif_usd, s.freight_usd, s.quantity, s.unit, s.dutiable_value_usd, s.calculated_duty_usd,
        case when s.quantity > 0 then s.value_usd / s.quantity end                          as unit_value_usd,
        case when s.value_usd > 0 then s.freight_usd / s.value_usd end                      as freight_pct_of_value,
        case when s.dutiable_value_usd > 0 then s.calculated_duty_usd / s.dutiable_value_usd end as effective_duty_rate
    from {{ ref('stg_census_imports_annual') }} s
    join {{ ref('dim_country') }} c on c.country_code = s.country_code
    join {{ ref('dim_product') }} p on p.hs10 = s.hs10
    where not s.is_aggregate
), judged as (
    select *, case when quantity > 0 and value_usd >= 100000 then unit_value_usd end as judged_unit_value
    from joined
), with_median as (
    select *, {{ median_over('judged_unit_value', ['period', 'hs10']) }} as product_median_unit_value
    from judged
)
select
    import_key, period, year, is_partial_year, country_code, country, hs10, hs4, chapter, description, garment_family,
    value_usd, cif_usd, freight_usd, quantity, unit, dutiable_value_usd, calculated_duty_usd,
    unit_value_usd, freight_pct_of_value, effective_duty_rate,
    coalesce(judged_unit_value > 50 * product_median_unit_value
             or judged_unit_value < product_median_unit_value / 50, false) as is_price_outlier
from with_median
