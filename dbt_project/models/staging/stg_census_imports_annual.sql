{#- One row per period x country x 10-digit product, year-to-date measures renamed to plain names.
    Annual periods are December (full year) plus the latest month of a partial year. -#}
select
    cast(month as {{ dbt.type_string() }})              as period,
    cast(year as {{ dbt.type_int() }})                  as year,
    cast(month as {{ dbt.type_string() }}) not like '%-12' as is_partial_year,
    cast(CTY_CODE as {{ dbt.type_string() }})           as country_code,
    CTY_NAME                                            as country_name,
    is_aggregate                                        as is_aggregate,
    upper(CTY_NAME) like '%TOTAL%'                      as is_total,
    cast(I_COMMODITY as {{ dbt.type_string() }})        as hs10,
    I_COMMODITY_SDESC                                   as description,
    GEN_VAL_YR                                          as value_usd,
    CON_VAL_YR                                          as consumption_value_usd,
    GEN_CIF_YR                                          as cif_usd,
    GEN_CHA_YR                                          as freight_usd,
    GEN_QY1_YR                                          as quantity,
    UNIT_QY1                                            as unit,
    DUT_VAL_YR                                          as dutiable_value_usd,
    CAL_DUT_YR                                          as calculated_duty_usd
from {{ raw_census('annual') }}
