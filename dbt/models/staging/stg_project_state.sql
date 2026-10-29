-- One row per (project, state); `Project location` is a comma-separated list of state names.
with split as (

    select
        project_id,
        trim(unnest(string_split(project_location, ','))) as state
    from {{ ref('stg_register_current') }}
    where project_location is not null

)

select distinct project_id, state
from split
where state <> ''
