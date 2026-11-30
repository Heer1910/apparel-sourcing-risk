{#- Median of a column over a partition (ignores nulls). Same result as pandas groupby(...).median(). -#}
{% macro median_over(col, partition_cols) %}
  {%- set parts = partition_cols | join(', ') -%}
  {%- if target.type == 'bigquery' -%}
    percentile_cont({{ col }}, 0.5 ignore nulls) over (partition by {{ parts }})
  {%- else -%}
    median({{ col }}) over (partition by {{ parts }})
  {%- endif -%}
{% endmacro %}
