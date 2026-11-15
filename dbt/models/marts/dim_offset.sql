{{ config(tags=['offsets']) }}

-- Type-2 history per WA offset, keyed on offset_id; the tracked columns are the var
-- offset_tracked_columns, so a geometry_fingerprint change opens a row. valid_from and valid_to
-- come from snapshot_at as in dim_project. The removal rows of snap_offset (on_register false)
-- set the valid_to of the row before them and are then left out, so a removed offset has no
-- current row and an offset that returns starts a new row. History starts at the first snapshot.
-- A plain `dbt build` that re-snapshots an as_of whose rows changed since the last snapshot of it
-- leaves two snap_offset rows with one snapshot_at (same dbt_scd_id); the open row is kept.
{%- set tracked = var('offset_tracked_columns') %}

with latest_per_snapshot as (

    select *
    from {{ ref('snap_offset') }}
    qualify row_number() over (
        partition by offset_id, snapshot_at order by dbt_valid_to desc nulls first
    ) = 1

),

history as (

    select
        dbt_scd_id as offset_sk,
        offset_id,
        on_register,
        {% for col in tracked -%}
        {{ col }},
        {% endfor -%}
        cast(snapshot_at as date) as valid_from,
        cast(lead(snapshot_at) over (partition by offset_id order by snapshot_at) as date) as valid_to
    from latest_per_snapshot

)

select
    offset_sk,
    offset_id,
    {% for col in tracked -%}
    {{ col }},
    {% endfor -%}
    valid_from,
    valid_to,
    valid_to is null as is_current
from history
where on_register
