-- The tracked register attributes snap_project replays, one row per (as_of, project_id).
--
-- This model writes data back into earlier captures. A column that a capture's header layout
-- lacks (raw.register_snapshots.absent_columns) loads as null, which would open a history row at
-- the capture that first adds the column although the project did not change. Jarrod decided on
-- 2026-11-04 to suppress those rows. So for a capture that lacks a tracked column, the column here
-- holds the project's value from its earliest capture that has the column, null included; it is
-- not anything the register said at that date. On the real captures this fills agent,
-- crediting_period_end, permanence_start and project_suppressors in every capture before
-- 2025-07-01. A project with no capture that has the column keeps null.
--
-- This assumes layouts only add tracked columns. A later layout that dropped one would give its
-- captures the project's earliest value, not its latest, and open false rows. check_header refuses
-- an unknown layout, so adding such a layout is the point to revisit this. It also assumes a
-- tracked column keeps its raw name: is_revoked comes from project_revoked, which every layout
-- has, and would not be carried if a layout lacked it.
--
-- The written-back values reach snap_project and the dim_project history rows. The raw snapshot
-- files, raw.register_snapshots and stg_register keep the null. A real change in another tracked
-- column at the capture that adds the column, and any change after it, still opens a row.
with captures as (

    select distinct as_of, absent_columns
    from {{ source('raw', 'register_snapshots') }}

)

select
    r.project_id,
    r.as_of,
    {%- for c in var('tracked_columns') %}
    case
        when list_contains(l.absent_columns, '{{ c }}')
            then first_value(r.{{ c }}) over (
                partition by r.project_id
                order by list_contains(l.absent_columns, '{{ c }}'), r.as_of
            )
        else r.{{ c }}
    end as {{ c }}{{ "," if not loop.last }}
    {%- endfor %}
from {{ ref('stg_register') }} r
join captures l using (as_of)
