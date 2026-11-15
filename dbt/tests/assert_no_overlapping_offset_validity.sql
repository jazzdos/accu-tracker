{{ config(tags=['offsets']) }}

-- No two rows of one offset are valid over the same dates.
select a.offset_id, a.valid_from, b.valid_from as other_valid_from
from {{ ref('dim_offset') }} a
join {{ ref('dim_offset') }} b
    on a.offset_id = b.offset_id
    and a.offset_sk <> b.offset_sk
    and a.valid_from < coalesce(b.valid_to, date '9999-12-31')
    and b.valid_from < coalesce(a.valid_to, date '9999-12-31')
