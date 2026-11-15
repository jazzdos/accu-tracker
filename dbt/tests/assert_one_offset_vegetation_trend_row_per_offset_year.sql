{{ config(tags=['offsets']) }}

-- At most one trend row per offset and year.
select offset_id, year, count(*) as row_count
from {{ ref('fct_offset_vegetation_trend') }}
group by 1, 2
having count(*) > 1
