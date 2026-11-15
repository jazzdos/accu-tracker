{{ config(tags=['offsets']) }}

-- Offset changes at the latest offsets as_of, in the shape of fct_register_changes: every
-- dim_offset row that started or ended on that date. An offset with a row on both sides is
-- 'changed' and lists the tracked columns that differ; only a start is 'new'; only an end is
-- 'removed'. The tracked columns come from the var offset_tracked_columns that snap_offset and
-- dim_offset also read, so they cannot drift apart. dim_offset is the history input rather than
-- snap_offset because it already collapses same-snapshot duplicates and leaves removal rows out.
-- An offset that returns after a gap starts a new dim_offset row and so is 'new' again.
with latest as (

    select max(as_of) as as_of from {{ ref('stg_offsets') }}

),

started as (

    select * from {{ ref('dim_offset') }}
    where valid_from = (select as_of from latest)

),

ended as (

    select * from {{ ref('dim_offset') }}
    where valid_to = (select as_of from latest)

)

select
    coalesce(s.offset_id, e.offset_id) as offset_id,
    coalesce(s.project_name, e.project_name) as project_name,
    case
        when s.offset_id is null then 'removed'
        when e.offset_id is null then 'new'
        else 'changed'
    end as change_type,
    case
        when s.offset_id is null or e.offset_id is null then ''
        else array_to_string(
            list_filter(
                [
                    {%- for c in var('offset_tracked_columns') %}
                    case when s.{{ c }} is distinct from e.{{ c }} then '{{ c }}' end{{ "," if not loop.last }}
                    {%- endfor %}
                ],
                lambda x: x is not null
            ),
            ','
        )
    end as changed_columns,
    (select as_of from latest) as as_of
from started s
full outer join ended e on s.offset_id = e.offset_id
