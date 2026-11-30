select
    year, garment_family,
    max(family_value_usd)                                                       as family_value_usd,
    sum(power(share_of_family * 100, 2))                                        as hhi,
    max(share_of_family)                                                        as top1_share,
    sum(case when rank_in_family <= 3 then share_of_family else 0 end)          as top3_share,
    sum(case when rank_in_family <= 5 then share_of_family else 0 end)          as top5_share,
    max(case when rank_in_family = 1 then country end)                          as top_supplier,
    sum(case when share_of_family >= 0.01 then 1 else 0 end)                    as suppliers_over_1pct,
    count(*)                                                                    as suppliers_total,
    sum(case when country = 'China' then share_of_family else 0 end)            as share_china,
    sum(case when country = 'Vietnam' then share_of_family else 0 end)          as share_vietnam,
    sum(case when country = 'India' then share_of_family else 0 end)            as share_india,
    sum(case when country = 'Bangladesh' then share_of_family else 0 end)       as share_bangladesh,
    sum(case when country = 'Mexico' then share_of_family else 0 end)           as share_mexico
from {{ ref('mart_family_country_year') }}
group by year, garment_family
