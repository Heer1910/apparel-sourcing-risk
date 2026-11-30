select year, garment_family, hhi from {{ ref('mart_concentration_year') }} where hhi < 0 or hhi > 10000
union all
select year, garment_family, hhi from (
    select year, garment_family, hhi from {{ ref('mart_concentration_month') }}
) m where hhi < 0 or hhi > 10000
