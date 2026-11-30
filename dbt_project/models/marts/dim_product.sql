{#- One row per 10-digit product. If a description changed over the years, the alphabetically last one is kept
    so the result is deterministic. -#}
select
    hs10,
    substr(hs10, 1, 6)                       as hs6,
    substr(hs10, 1, 4)                       as hs4,
    substr(hs10, 1, 2)                       as chapter,
    max(description)                         as description,
    {{ garment_family('hs10') }}             as garment_family
from (
    select hs10, description from {{ ref('stg_census_imports_annual') }}
    union all
    select hs10, description from {{ ref('stg_census_imports_monthly') }}
) p
group by hs10
