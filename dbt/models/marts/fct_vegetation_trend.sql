-- Annual NDVI statistics per project and year, as written by `accu-tracker s2 run`
-- (grid EPSG:3577 at 10 m, August to October window, Theil-Sen downstream). The valid
-- pixels of all of a project's load units are pooled before the median and mean; `extent`
-- names the geometry they were masked to. baseline_available is false when the project was
-- registered before the first Sentinel-2 year (accu_tracker.budget.YEARS[0]), so no window
-- before registration exists, and false when the registration year is unknown. Failed
-- project-years (status 'failed' from `s2 run`) are excluded; they stay in raw.vegetation_trend.
{% set first_year = var('first_sentinel2_year', 2017) %}

select
    t.project_id,
    t.year,
    t.extent,
    t.load_units,
    t.ndvi_median,
    t.ndvi_mean,
    t.valid_fraction,
    t.pixel_count,
    t.valid_pixels,
    t.observation_count,
    t.item_ids,
    t.crs,
    t.resolution_m,
    t.window_start,
    t.window_end,
    t.run_at,
    coalesce(d.registration_year >= {{ first_year }}, false) as baseline_available
from {{ source('raw', 'vegetation_trend') }} t
left join (
    select project_id, registration_year
    from {{ ref('dim_project') }}
    where is_current
) d using (project_id)
where t.status = 'ok'
