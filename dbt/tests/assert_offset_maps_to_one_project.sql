{{ config(tags=['offsets']) }}

-- Each offset must belong to exactly one project in a snapshot, and every polygon row must say
-- which. stg_offsets takes project_ref with any_value, so a second project or a blank p_id on
-- one polygon row would otherwise pass unseen.
select
    as_of,
    offset_id,
    count(distinct project_ref) as distinct_projects,
    count(*) filter (where project_ref is null) as null_project_rows
from {{ ref('stg_offset_rows') }}
group by as_of, offset_id
having count(distinct project_ref) > 1
    or count(*) filter (where project_ref is null) > 0
