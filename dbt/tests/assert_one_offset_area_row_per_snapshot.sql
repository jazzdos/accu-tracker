{{ config(tags=['offsets']) }}

-- Exactly one fct_offset_area row per as_of and offset_id.
select as_of, offset_id, count(*) as row_count
from {{ ref('fct_offset_area') }}
group by 1, 2
having count(*) > 1
