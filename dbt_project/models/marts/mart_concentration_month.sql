select
    period, year, month_number, garment_family,
    max(family_value_usd)                           as family_value_usd,
    sum(power(share_of_family * 100, 2))            as hhi,
    max(share_of_family)                            as top1_share,
    sum(case when country = 'China' then share_of_family else 0 end)   as share_china,
    sum(case when country = 'Vietnam' then share_of_family else 0 end) as share_vietnam
from {{ ref('mart_family_country_month') }}
group by period, year, month_number, garment_family
