{#- Maps a 10-digit HS/HTS code to a garment family. Mirrors garment_family() in build_gold.py;
    the singular test assert_garment_family_macro_matches_python checks the two agree. -#}
{% macro garment_family(hs10) %}
{%- set hs4 = "substr(" ~ hs10 ~ ", 1, 4)" -%}
{%- set hs6 = "cast(substr(" ~ hs10 ~ ", 1, 6) as " ~ dbt.type_int() ~ ")" -%}
case
  when {{ hs6 }} = 621010 then 'Protective & medical'
  when {{ hs4 }} = '6103' then case when {{ hs6 }} >= 610341 then 'Bottoms' else 'Tailoring & sets' end
  when {{ hs4 }} = '6203' then case when {{ hs6 }} >= 620341 then 'Bottoms' else 'Tailoring & sets' end
  when {{ hs4 }} = '6104' then case when {{ hs6 }} >= 610461 then 'Bottoms' when {{ hs6 }} >= 610441 then 'Dresses & skirts' else 'Tailoring & sets' end
  when {{ hs4 }} = '6204' then case when {{ hs6 }} >= 620461 then 'Bottoms' when {{ hs6 }} >= 620441 then 'Dresses & skirts' else 'Tailoring & sets' end
  when {{ hs4 }} = '6211' then case when {{ hs6 }} <= 621120 then 'Activewear & swimwear' else 'Other apparel' end
  when {{ hs4 }} in ('6101', '6102', '6113', '6201', '6202', '6210') then 'Outerwear'
  when {{ hs4 }} in ('6105', '6106', '6109', '6205', '6206') then 'Tops'
  when {{ hs4 }} = '6110' then 'Sweaters & knitwear'
  when {{ hs4 }} in ('6107', '6108', '6207', '6208', '6212') then 'Underwear & sleepwear'
  when {{ hs4 }} in ('6111', '6209') then 'Babies & infants'
  when {{ hs4 }} = '6112' then 'Activewear & swimwear'
  when {{ hs4 }} = '6115' then 'Hosiery & socks'
  when {{ hs4 }} in ('6116', '6117', '6213', '6214', '6215', '6216', '6217') then 'Accessories'
  else 'Other apparel'
end
{% endmacro %}
