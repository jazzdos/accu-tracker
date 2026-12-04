{{ config(tags=['offsets']) }}

-- The 500 m context ring's yearly NDVI per offset (V4), ok rows only. The ring is the offset
-- polygon buffered by 500 m in EPSG:3577 minus every offset polygon (st-b15f).
select offset_id, year, ndvi_median, observation_count
from {{ source('raw', 'offset_ring_vegetation_trend') }}
where extent = 'offset_ring' and status = 'ok'
