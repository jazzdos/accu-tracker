-- The tracked register attributes snap_project replays, one row per (as_of, project_id).
--
-- This model writes data back into earlier captures, in two steps.
--
-- Step 1, columns a layout lacks. A column that a capture's header layout lacks
-- (raw.register_snapshots.absent_columns) loads as null, which would open a history row at the
-- capture that first adds the column although the project did not change. Jarrod decided on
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
-- Step 2, runs of one key. Jarrod decided on 2026-11-05 (Option 2) that a change of text format in
-- the method title, the proponent and agent names or the Savanna method_type label opens no
-- history row, and that compilation number changes and source corrections keep opening rows. So
-- after step 1, for method, proponent, agent and method_type, the consecutive captures of a project
-- with one key (macros in dbt/macros/history_keys.sql) form a run, and every capture in a run holds
-- the text of the run's last capture. A history row therefore shows the last spelling of its run,
-- not the text the register had at that capture. A key change still differs in text and opens a
-- row, and the current row still equals the latest capture. The other eight tracked columns stay
-- exact.
--
-- The keys stay out of check_cols and snap_project: a key-only check would freeze the display text
-- at a run's first spelling, and the current row would stop matching the latest capture.
--
-- The written-back values reach snap_project and the dim_project history rows. The raw snapshot
-- files, raw.register_snapshots, stg_register and dim_method keep the source text and the null. A
-- real change in another tracked column at the capture that adds the column, and any change after
-- it, still opens a row. Existing history picks up new rules only through
-- `accu-tracker dbt snapshot-all`, which rebuilds it from empty; a plain `dbt build` snapshots only
-- the latest capture.
{%- set run_columns = ['method', 'proponent', 'agent', 'method_type'] %}
with captures as (

    select distinct as_of, absent_columns
    from {{ source('raw', 'register_snapshots') }}

),

carried as (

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

),

parsed as (

    select
        *,
        {{ determination_key('method') }} as method_determination,
        {{ compilation_number('method') }} as method_compilation
    from carried

),

keyed as (

    select
        *,
        -- A capture with no suffix takes the next suffix of the same project and determination,
        -- so a first suffix opens no row, N to M opens one and a different determination opens one.
        method_determination || ' #' || coalesce(
            method_compilation,
            first_value(method_compilation ignore nulls) over (
                partition by project_id, method_determination
                order by as_of
                rows between current row and unbounded following
            ),
            ''
        ) as method_key,
        {{ name_key('proponent') }} as proponent_key,
        {{ name_key('agent') }} as agent_key,
        {{ method_type_key('method_type') }} as method_type_key
    from parsed

),

run_starts as (

    select
        *,
        {%- for c in run_columns %}
        lag({{ c }}_key) over (partition by project_id order by as_of)
            is distinct from {{ c }}_key as {{ c }}_starts_run{{ "," if not loop.last }}
        {%- endfor %}
    from keyed

),

runs as (

    select
        *,
        {%- for c in run_columns %}
        sum(cast({{ c }}_starts_run as integer)) over (
            partition by project_id order by as_of
        ) as {{ c }}_run{{ "," if not loop.last }}
        {%- endfor %}
    from run_starts

)

select
    project_id,
    as_of,
    {%- for c in var('tracked_columns') %}
    {%- if c in run_columns %}
    last_value({{ c }}) over (
        partition by project_id, {{ c }}_run
        order by as_of
        rows between unbounded preceding and unbounded following
    ) as {{ c }}{{ "," if not loop.last }}
    {%- else %}
    {{ c }}{{ "," if not loop.last }}
    {%- endif %}
    {%- endfor %}
from runs
