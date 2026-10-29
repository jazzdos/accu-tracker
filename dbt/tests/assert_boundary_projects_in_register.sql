{{ config(severity='warn') }}
-- Every polygon should belong to a registered project. Warn-only: on the real data
-- (2,557 polygons) this held on 2026-10-29, but a boundary release can lead the register.
select b.project_id
from {{ ref('stg_boundaries') }} b
left join {{ ref('stg_register_current') }} c using (project_id)
where c.project_id is null
