with src as (

    select * from {{ source('raw', 'boundaries') }}

)

select
    project_id,
    proponent,
    project_name,
    method,
    method_type,
    project_description,
    cast(date_registered as date) as date_registered,
    project_location,
    cast(postcode as varchar) as postcode,
    permanence_period,
    status,
    cast(area_ha as double) as area_ha,
    cast(area_ha_3577 as double) as area_ha_3577,
    area_crs,
    geometry_repaired,
    global_id,
    shape_length_deg,
    shape_area_deg2,
    cast(as_of as date) as as_of,
    source_file
from src
where cast(as_of as date) = (select max(cast(as_of as date)) from src)
