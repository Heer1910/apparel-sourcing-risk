{% macro hash_key(columns) %}
  {%- set joined = dbt.concat(columns) -%}
  {%- if target.type == 'bigquery' -%} to_hex(md5({{ joined }})) {%- else -%} md5({{ joined }}) {%- endif -%}
{% endmacro %}
