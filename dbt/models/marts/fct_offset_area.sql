{{ config(tags=['offsets']) }}

-- One row per offsets snapshot and offset. Areas are in hectares. stated_area_ha is the
-- register's o_area; computed_area_ha is the repaired dissolved geometry measured in area_crs
-- (EPSG:3577). The two are not required to agree, because some polygons may not be managed sites.
-- area_ratio is computed over stated and is null when no area is stated.
select
    as_of,
    offset_id,
    stated_area_ha,
    computed_area_ha,
    area_crs,
    case when stated_area_ha > 0 then computed_area_ha / stated_area_ha end as area_ratio,
    polygon_count,
    repaired_count,
    offset_bioregions
from {{ ref('stg_offsets') }}
