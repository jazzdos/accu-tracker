-- Unpivot the 30 financial-year issuance cells (KACCU and NKACCU, FY 2012/13 to 2026/27).
{% set units = ['kaccu', 'nkaccu'] %}
{% for unit in units %}
{%- set outer = loop %}
{%- for y in financial_years() %}
{%- set fy = fy_suffix(y) %}
select
    project_id,
    as_of,
    '{{ unit | upper }}' as unit_type,
    '{{ fy_label(y) }}' as financial_year,
    {{ y }} as fy_start_year,
    {{ unit }}_{{ fy }} as units_issued
from {{ ref('stg_register_current') }}
{% if not (outer.last and loop.last) %}union all{% endif %}
{% endfor %}
{%- endfor %}
