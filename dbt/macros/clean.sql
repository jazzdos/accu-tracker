{# Register cells use 'n/a' and blanks for missing, d/mm/yyyy dates and thousands commas. #}

{% macro clean_text(col) -%}
    nullif(nullif(trim({{ col }}), 'n/a'), '')
{%- endmacro %}

{% macro to_date(col) -%}
    cast(try_strptime({{ clean_text(col) }}, ['%d/%m/%Y', '%-d/%-m/%Y']) as date)
{%- endmacro %}

{% macro to_bigint(col) -%}
    try_cast(replace({{ clean_text(col) }}, ',', '') as bigint)
{%- endmacro %}

{% macro financial_years() -%}
    {{ return(range(2012, 2027) | list) }}
{%- endmacro %}

{% macro fy_suffix(start_year) -%}
    {{ return('fy' ~ start_year ~ '_' ~ ('%02d' % ((start_year + 1) % 100))) }}
{%- endmacro %}

{% macro fy_label(start_year) -%}
    {{ return(start_year ~ '/' ~ ('%02d' % ((start_year + 1) % 100))) }}
{%- endmacro %}
