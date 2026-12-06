{{ config(tags=['offsets']) }}

-- The ring trend columns of fct_offset_surroundings (st-5a0c) are all filled for every compared
-- offset and all null for every offset that is not compared.
select offset_id, comparison_class, ring_trend_class, ring_slope_per_year, ring_mk_p_value
from {{ ref('fct_offset_surroundings') }}
where (
        comparison_class = 'not_compared'
        and (
            ring_trend_class is not null
            or ring_slope_per_year is not null
            or ring_mk_p_value is not null
        )
    )
    or (
        comparison_class <> 'not_compared'
        and (ring_trend_class is null or ring_slope_per_year is null or ring_mk_p_value is null)
    )
