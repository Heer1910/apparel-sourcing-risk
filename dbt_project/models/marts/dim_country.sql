select
    country_code,
    max(country_name)                                           as country_name,
    {{ title_case('max(country_name)') }}                       as country,
    max(cast(is_aggregate as {{ dbt.type_int() }})) = 1         as is_aggregate
from (
    select country_code, country_name, is_aggregate from {{ ref('stg_census_imports_annual') }}
    union all
    select country_code, country_name, is_aggregate from {{ ref('stg_census_imports_monthly') }}
) c
group by country_code
