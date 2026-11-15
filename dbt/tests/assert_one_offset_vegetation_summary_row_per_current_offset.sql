{{ config(tags=['offsets']) }}

-- Exactly one summary row for each current offset in dim_offset, and no summary row for an offset
-- that is not current there.
with current_offsets as (

    select offset_id, count(*) as current_rows
    from {{ ref('dim_offset') }}
    where is_current
    group by 1

),

summary_rows as (

    select offset_id, count(*) as summary_rows
    from {{ ref('fct_offset_vegetation_summary') }}
    group by 1

)

select
    coalesce(c.offset_id, s.offset_id) as offset_id,
    c.current_rows,
    s.summary_rows
from current_offsets c
full outer join summary_rows s on c.offset_id = s.offset_id
where c.offset_id is null
   or s.offset_id is null
   or s.summary_rows <> 1
