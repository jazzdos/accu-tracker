-- The EPSG:3577 area must agree with the published AREA_HA within 1%.
select project_id, area_ha, area_ha_3577
from {{ ref('stg_boundaries') }}
where abs(area_ha_3577 - area_ha) > 0.01 * greatest(area_ha, 1)
