select year, garment_family, sum(share_of_family) as total_share
from {{ ref('mart_family_country_year') }}
group by year, garment_family
having abs(sum(share_of_family) - 1) > 0.000001
