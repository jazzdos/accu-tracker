{# Register cells use 'n/a' and blanks for missing, d/mm/yyyy dates and thousands commas.
   Some register captures hold dates as Excel serial numbers: 5 digits, counted from 1899-12-30.
   Contract dates also appear as mon-yy (Apr-15) and, in some cells, as several comma-separated values.
   Limit: Apr-15 has no day, so it resolves to day 1; a source moving from 15/04/2015 to Apr-15
   would still read as a change. The register data has none: all 5950 parsed values are day 1. #}

{% macro clean_text(col) -%}
    nullif(nullif(trim({{ col }}), 'n/a'), '')
{%- endmacro %}

{% macro to_date(col) -%}
    coalesce(
        cast(try_strptime({{ clean_text(col) }}, ['%d/%m/%Y', '%-d/%-m/%Y']) as date),
        case when regexp_full_match({{ clean_text(col) }}, '[0-9]{5}')
            then date '1899-12-30' + cast({{ clean_text(col) }} as integer) end
    )
{%- endmacro %}

{% macro to_contract_dates(col) -%}
    array_to_string(
        list_transform(
            string_split({{ clean_text(col) }}, ','),
            lambda part: coalesce(
                strftime(
                    coalesce(
                        cast(try_strptime(trim(part), ['%d/%m/%Y', '%-d/%-m/%Y', '%b-%y']) as date),
                        case when regexp_full_match(trim(part), '[0-9]{5}')
                            then date '1899-12-30' + cast(trim(part) as integer) end
                    ),
                    '%Y-%m-%d'
                ),
                trim(part)
            )
        ),
        ', '
    )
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
