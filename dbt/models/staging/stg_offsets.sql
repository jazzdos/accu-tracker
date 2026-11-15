{{ config(tags=['offsets']) }}

-- One row per offset and snapshot, taken from the polygon rows of stg_offset_rows with
-- any_value, so a polygon row that disagrees with its siblings is not detected here. The
-- residual_impact column is not carried: it differs between the rows of a few real offsets.
with rows_by_offset as (

    select
        as_of,
        offset_id,
        {% for col in offset_attribute_columns() -%}
        any_value({{ col }}) as {{ col }},
        {% endfor -%}
        count(*) as polygon_row_count
    from {{ ref('stg_offset_rows') }}
    group by as_of, offset_id

)

select
    r.*,
    g.polygon_count,
    g.repaired_count,
    g.computed_area_ha,
    g.area_crs,
    g.geometry_fingerprint
from rows_by_offset r
left join {{ source('raw', 'offset_geometry') }} g
    on g.as_of = r.as_of and g.offset_id = r.offset_id
