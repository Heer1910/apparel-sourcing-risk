select
    cast(month as {{ dbt.type_string() }})              as period,
    cast(year as {{ dbt.type_int() }})                  as year,
    cast(substr(cast(month as {{ dbt.type_string() }}), 6, 2) as {{ dbt.type_int() }}) as month_number,
    cast(CTY_CODE as {{ dbt.type_string() }})           as country_code,
    CTY_NAME                                            as country_name,
    is_aggregate                                        as is_aggregate,
    upper(CTY_NAME) like '%TOTAL%'                      as is_total,
    cast(I_COMMODITY as {{ dbt.type_string() }})        as hs10,
    I_COMMODITY_SDESC                                   as description,
    GEN_VAL_MO                                          as value_usd,
    CON_VAL_MO                                          as consumption_value_usd,
    GEN_CIF_MO                                          as cif_usd,
    GEN_CHA_MO                                          as freight_usd,
    GEN_QY1_MO                                          as quantity,
    UNIT_QY1                                            as unit,
    DUT_VAL_MO                                          as dutiable_value_usd,
    CAL_DUT_MO                                          as calculated_duty_usd
from {{ raw_census('monthly') }}
