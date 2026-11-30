select * from {{ ref('mart_unit_value_year') }} where unit_value_usd <= 0
