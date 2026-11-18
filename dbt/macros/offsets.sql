{# Helpers for the WA offsets models (stg_offset_rows, stg_offsets).
   Offsets source cells use a single space for blank; clean_text is not used because it also
   nulls 'n/a', which is real text in this dataset. #}

{% macro offset_blank(col) -%}
    nullif(trim({{ col }}), '')
{%- endmacro %}

{# Source cells for bioregions and the assessment criterion arrive wrapped in single quotes, and a blank can be a bare pair of quotes. Strips outer quotes only, so inner commas stay; a bare pair becomes null. #}
{% macro offset_unquote(col) -%}
    {{ offset_blank("trim(trim(" ~ col ~ "), '''')") }}
{%- endmacro %}

{# The seven offset type tokens the source is known to use. stg_offset_rows builds one is_<token>
   flag per entry, and dbt/tests/warn_unknown_offset_type_token.sql reads the same list. #}
{% macro offset_type_tokens() -%}
    {{ return([
        'Land acquisition',
        'Rehabilitation',
        'Onground management',
        'Restoration',
        'Offset funds',
        'Other',
        'Research'
    ]) }}
{%- endmacro %}

{# Cleaned stg_offset_rows columns expected to agree across the polygon rows of one offset;
   dbt/tests/assert_offset_attributes_agree_across_polygon_rows.sql fails the build when they do not. Excluded: residual_impact
   (differs between rows of a few real offsets), source_objectid, as_of and offset_id (the grain). #}
{% macro offset_attribute_columns() -%}
    {{ return([
        'project_ref',
        'project_number',
        'project_name',
        'proponent',
        'project_status',
        'statutory_process',
        'statutory_part',
        'offset_type',
        'condition_status',
        'stated_area_ha',
        'project_area_ha',
        'security_arrangements',
        'governance_arrangements',
        'delivery_agent',
        'decision_id',
        'decision_date',
        'decision_date_is_placeholder',
        'decision_number',
        'offset_bioregions',
        'offset_location',
        'project_location',
        'project_bioregions',
        'assessment_criterion',
        'offset_conditions',
        'rationale',
        'published_status',
        'is_land_acquisition',
        'is_rehabilitation',
        'is_onground_management',
        'is_restoration',
        'is_offset_funds',
        'is_other',
        'is_research',
        'is_fund_only'
    ]) }}
{%- endmacro %}
