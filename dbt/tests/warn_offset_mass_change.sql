{{ config(severity='warn', store_failures=true, tags=['offsets']) }}

-- One row per kind of change between the last two offsets snapshots that meets both thresholds:
-- offsets_changed >= offset_mass_change_min_count and offsets_changed is more than
-- offset_mass_change_min_share of offsets_compared. change_kind 'appeared_or_vanished' counts the
-- offsets on exactly one of the two snapshots, out of the offsets on either. Every other change_kind
-- is a tracked column and counts the offsets on both snapshots whose value differs, out of the
-- offsets on both. A bulk relabel or a register that loses or gains many offsets would otherwise
-- flood fct_offset_changes unnoticed. This reads stg_offsets, not snap_offset, so the result does
-- not depend on whether history has been replayed. With one snapshot there is nothing to compare
-- and no row is returned. The failing rows are kept in dbt_test__audit.warn_offset_mass_change in
-- the DuckDB file and replaced on every dbt build, so a warned run can be read afterwards.

with latest as (

    select max(as_of) as as_of from {{ ref('stg_offsets') }}

),

previous as (

    select max(as_of) as as_of
    from {{ ref('stg_offsets') }}
    where as_of < (select as_of from latest)

),

compared as (

    select
        coalesce(l.offset_id, p.offset_id) as offset_id,
        l.offset_id is not null and p.offset_id is not null as on_both,
        {%- for c in var('offset_tracked_columns') %}
        l.{{ c }} is distinct from p.{{ c }} as {{ c }}_differs{{ "," if not loop.last }}
        {%- endfor %}
    from (
        select * from {{ ref('stg_offsets') }} where as_of = (select as_of from latest)
    ) l
    full outer join (
        select * from {{ ref('stg_offsets') }} where as_of = (select as_of from previous)
    ) p using (offset_id)

),

counted as (

    select
        'appeared_or_vanished' as change_kind,
        count(*) filter (where not on_both) as offsets_changed,
        count(*) as offsets_compared
    from compared
    {%- for c in var('offset_tracked_columns') %}

    union all

    select
        '{{ c }}' as change_kind,
        count(*) filter (where {{ c }}_differs) as offsets_changed,
        count(*) as offsets_compared
    from compared
    where on_both
    {%- endfor %}

)

select change_kind, offsets_changed, offsets_compared
from counted
where (select as_of from previous) is not null
    and offsets_changed >= {{ var('offset_mass_change_min_count') }}
    and offsets_changed > {{ var('offset_mass_change_min_share') }} * offsets_compared
