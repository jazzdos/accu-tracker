-- One row per project polygon (the whole registered project area, not the credited CEAs).
with states as (

    select project_id, string_agg(state, ',' order by state) as states
    from {{ ref('stg_project_state') }}
    group by 1

),

current_project as (

    select d.project_id, d.method, d.registration_year, d.is_revoked, m.method_family
    from {{ ref('dim_project') }} d
    left join {{ ref('dim_method') }} m using (method)
    where d.is_current

)

select
    b.project_id,
    b.proponent as boundary_proponent,
    b.project_name as boundary_project_name,
    b.method as boundary_method,
    b.method_type as boundary_method_type,
    b.status as boundary_status,
    b.permanence_period as boundary_permanence_period,
    b.date_registered as boundary_date_registered,
    b.area_ha,
    b.area_ha_3577,
    b.area_crs,
    b.geometry_repaired,
    b.as_of as boundary_as_of,
    p.method,
    p.method_family,
    p.registration_year,
    p.is_revoked,
    s.states
from {{ ref('stg_boundaries') }} b
left join current_project p using (project_id)
left join states s using (project_id)
