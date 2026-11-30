{#- Capitalise the first letter at the start and after space, hyphen, '(' and '/'; lowercase the rest.
    Same rule as title_case() in build_gold.py, so SQL and Python agree. -#}
{% macro title_case(col) %}
  {%- if target.type == 'bigquery' -%}
    initcap(lower({{ col }}), ' -(/')
  {%- else -%}
    array_to_string(list_transform(range(1, length({{ col }}) + 1),
      lambda i: case when i = 1 or substr({{ col }}, i - 1, 1) in (' ', '-', '(', '/')
                     then upper(substr({{ col }}, i, 1)) else lower(substr({{ col }}, i, 1)) end), '')
  {%- endif -%}
{% endmacro %}
