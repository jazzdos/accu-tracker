-- Annual NDVI zonal statistics per project, as written by `accu-tracker s2 run`
-- (grid EPSG:3577 at 10 m, August to October window, Theil-Sen downstream).
select
    project_id,
    year,
    ndvi_median,
    ndvi_mean,
    valid_fraction,
    pixel_count,
    observation_count,
    item_ids,
    crs,
    resolution_m,
    window_start,
    window_end,
    run_at
from {{ source('raw', 'vegetation_trend') }}
