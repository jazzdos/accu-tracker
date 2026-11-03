with src as (

    select * from {{ source('raw', 'cea') }}

)

select
    project_id,
    r.project_name,
    r.project_location,
    cast(feature_index as integer) as feature_index,
    cast(area_ha_3577 as double) as area_ha_3577,
    cast(area_outside_project_ha_3577 as double) as area_outside_project_ha_3577,
    cast(project_area_as_of as date) as project_area_as_of,
    cast(as_of as date) as as_of,
    geometry_repaired,
    source_crs,
    storage_crs,
    area_crs,
    area_units,
    source_file
from src
-- left join on purpose: a CEA whose project left the current register stays, so the
-- relationships test on project_id reports it
left join (
    select project_id, project_name, project_location from {{ ref('stg_register_current') }}
) r using (project_id)
