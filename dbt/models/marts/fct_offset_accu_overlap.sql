{{ config(tags=['offsets']) }}

-- Geometry only: the area shared by an offset polygon and an ACCU project polygon, measured in
-- EPSG:3577, with project and offset attributes added for reading. It states no other relationship.
-- project_name comes from the raw boundaries snapshot the overlap was computed against
-- (boundaries_as_of), so it does not depend on which models are built. method_family comes from
-- fct_project_area. The offsets build (`dbt build --select tag:offsets`) runs without the register
-- models, so when that table has not been built yet method_family is null instead of the build
-- failing.
{% set project_area = ref('fct_project_area') %}
{% set has_project_area = execute and adapter.get_relation(
    database=project_area.database,
    schema=project_area.schema,
    identifier=project_area.identifier
) is not none %}
select
    o.*,
    b.project_name,
    {% if has_project_area -%}
    p.method_family,
    {%- else -%}
    cast(null as varchar) as method_family,
    {%- endif %}
    s.offset_type,
    s.statutory_part
from {{ source('raw', 'offset_accu_overlap') }} o
left join {{ source('raw', 'boundaries') }} b
    on b.project_id = o.project_id and cast(b.as_of as date) = o.boundaries_as_of
{% if has_project_area -%}
left join {{ project_area }} p on p.project_id = o.project_id
{% endif -%}
left join {{ ref('stg_offsets') }} s on s.as_of = o.offsets_as_of and s.offset_id = o.offset_id
