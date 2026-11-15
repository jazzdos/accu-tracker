{{ config(tags=['offsets']) }}

-- At most one current row per offset; a removed offset has none.
select offset_id, count(*) as current_rows
from {{ ref('dim_offset') }}
where is_current
group by 1
having count(*) > 1
