{#- Census definition: CIF value = customs value + freight and insurance charges. -#}
select period, country_code, hs10, cif_usd, value_usd, freight_usd
from {{ ref('stg_census_imports_annual') }}
where abs(cif_usd - value_usd - freight_usd) > 2
union all
select period, country_code, hs10, cif_usd, value_usd, freight_usd
from {{ ref('stg_census_imports_monthly') }}
where abs(cif_usd - value_usd - freight_usd) > 2
