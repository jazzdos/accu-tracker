-- Projects with at least one CEA polygon lying (partly) outside the project-area polygon.
-- The overlap is measured at `accu-tracker curate cea` time in EPSG:3577 (hectares) and read
-- here as area_outside_project_ha_3577; this model only applies the tolerance and aggregates
-- to one row per project. CEAs of projects with no polygon have a null outside area and are
-- not listed (missing_boundaries covers those projects).
{% set tolerance_ha = var('cea_outside_tolerance_ha', 0.1) %}

with outside as (

    select
        project_id,
        count(*) as cea_features_outside,
        list(feature_index order by feature_index) as feature_indexes,
        sum(area_outside_project_ha_3577) as area_outside_ha_3577,
        max(area_outside_project_ha_3577) as max_outside_ha_3577
    from {{ ref('stg_cea') }}
    where area_outside_project_ha_3577 > {{ tolerance_ha }}
    group by project_id

),

totals as (

    select
        project_id,
        any_value(project_name) as project_name,
        sum(area_ha_3577) as cea_area_ha_3577,
        max(as_of) as cea_as_of,
        max(project_area_as_of) as project_area_as_of
    from {{ ref('stg_cea') }}
    group by project_id

)

select
    o.project_id,
    t.project_name,
    o.cea_features_outside,
    o.feature_indexes,
    o.area_outside_ha_3577,
    o.max_outside_ha_3577,
    t.cea_area_ha_3577,
    b.area_ha_3577 as project_area_ha_3577,
    t.cea_as_of,
    t.project_area_as_of
from outside o
join totals t using (project_id)
left join {{ ref('stg_boundaries') }} b using (project_id)
