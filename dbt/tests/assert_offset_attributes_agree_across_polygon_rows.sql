{{ config(tags=['offsets']) }}

-- One row per snapshot, offset and column where the polygon rows of one offset hold more than one
-- value for a column in offset_attribute_columns(). stg_offsets takes these columns with
-- any_value, so a disagreement would otherwise be hidden. Null counts as a value, so a null beside
-- a text is a disagreement. residual_impact is excluded by design (see the macro). project_ref is
-- also covered by assert_offset_maps_to_one_project, which names that case on its own.
with counted as (
    {%- for c in offset_attribute_columns() %}

    select
        as_of,
        offset_id,
        '{{ c }}' as column_name,
        count(distinct {{ c }}) as distinct_values
    from {{ ref('stg_offset_rows') }}
    group by as_of, offset_id
    having count(distinct {{ c }}) > 1
        or (count(*) filter (where {{ c }} is null) > 0 and count({{ c }}) > 0)
    {{ "union all" if not loop.last }}
    {%- endfor %}

)

select as_of, offset_id, column_name, distinct_values
from counted
