-- Type-2 project dimension. Tracked attributes come from the snapshot rows; attributes
-- that never open a history row (name, dates, URLs, notes) come from the latest register.
-- valid_from/valid_to are derived from snapshot_at so the dimension does not depend on
-- dbt's own validity columns; a singular test checks the two agree.
-- History rows from before the capture that added a tracked column hold values written back by
-- stg_register_tracked; see the comment there.
-- For method, proponent, agent and method_type a format-only change opens no history row in history
-- rebuilt by `accu-tracker dbt snapshot-all` (the monthly run does this), and a history row shows
-- the last spelling of its run, not the text the register had at that capture (st-2b96, Option 2).
-- A plain `dbt build` on a new capture opens a row until the next rebuild; see stg_register_tracked.
with history as (

    select
        dbt_scd_id as project_sk,
        project_id,
        as_of,
        snapshot_at,
        dbt_valid_from,
        dbt_valid_to,
        cast(snapshot_at as date) as valid_from,
        cast(lead(snapshot_at) over (partition by project_id order by snapshot_at) as date) as valid_to,
        lead(snapshot_at) over (partition by project_id order by snapshot_at) is null as is_current,
        is_revoked,
        proponent,
        agent,
        method,
        method_type,
        contract_id,
        contracted_on,
        crediting_period_end,
        permanence_period,
        permanence_start,
        permanence_finish,
        project_suppressors
    from {{ ref('snap_project') }}

),

current_register as (

    select
        project_id,
        project_name,
        date_registered,
        extract(year from date_registered) as registration_year,
        crediting_period_start,
        project_location,
        project_postcode,
        project_areas,
        mapping_file_url,
        cea_mapping_file_url,
        estimation_approach,
        project_description,
        project_activities,
        notes
    from {{ ref('stg_register_current') }}

)

select
    h.*,
    c.project_name,
    c.date_registered,
    cast(c.registration_year as integer) as registration_year,
    c.crediting_period_start,
    c.project_location,
    c.project_postcode,
    c.project_areas,
    c.mapping_file_url,
    c.cea_mapping_file_url,
    c.estimation_approach,
    c.project_description,
    c.project_activities,
    c.notes
from history h
left join current_register c using (project_id)
