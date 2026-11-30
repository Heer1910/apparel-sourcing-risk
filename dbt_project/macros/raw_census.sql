{#- Where the cleaned (silver) data lives. DuckDB reads the Parquet files directly; BigQuery reads tables
    loaded by load_to_bigquery.py and declared in sources.yml. -#}
{% macro raw_census(measure) %}
  {%- if target.type == 'duckdb' -%}
    read_parquet('{{ var("silver_dir") }}/HS10_{{ measure }}/*.parquet', union_by_name = true)
  {%- else -%}
    {{ source('raw', 'census_imports_hs10_' ~ measure) }}
  {%- endif -%}
{% endmacro %}
