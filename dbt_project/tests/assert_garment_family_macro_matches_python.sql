{#- The SQL macro and build_gold.garment_family() must agree. The seed is generated from the Python function
    by tests/test_dbt_parity.py (python3 -m tests.make_seed regenerates it). -#}
select hs10, expected_family, {{ garment_family('hs10') }} as macro_family
from {{ ref('garment_family_cases') }}
where {{ garment_family('hs10') }} != expected_family
