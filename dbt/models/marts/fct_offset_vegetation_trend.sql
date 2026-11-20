{{ config(tags=['offsets']) }}

-- Annual NDVI statistics per offset and year, as written by `accu-tracker s2 run --subject offsets`
-- (grid EPSG:3577 at 10 m, August to October window). The valid pixels of all of an offset's load
-- units are pooled before the median and mean; `extent` names the geometry they were masked to.
-- Failed offset-years (status 'failed') are excluded; they stay in raw.offset_vegetation_trend.
-- Rows at any other extent, such as the V4 ring `offset_ring`, are left out so they are never read
-- as site rows; the literal matches `s2_trend.EXTENT_OFFSET_SITE`.
select
    offset_id,
    year,
    extent,
    load_units,
    ndvi_median,
    ndvi_mean,
    valid_fraction,
    pixel_count,
    valid_pixels,
    observation_count,
    item_ids,
    crs,
    resolution_m,
    window_start,
    window_end,
    run_at
from {{ source('raw', 'offset_vegetation_trend') }}
where status = 'ok' and extent = 'offset_site'
