{{ config(tags=['offsets']) }}

-- V4: one row per current offset comparing its NDVI trend with its 500 m ring. The gap is site
-- ndvi_median minus ring ndvi_median over the years where both have at least
-- var('min_observations') clear observations, from the decision year on (all years without one),
-- the fitted-year rule of fct_offset_vegetation_summary. The gap is tested with the same
-- Mann-Kendall macro, alpha and minimum years as the site trend: greener when p < alpha and the
-- Theil-Sen gap slope > 0, browner when < 0, no_clear_difference otherwise. not_compared reasons,
-- in order: no_ring (no ring result or land fraction), ring_mostly_water (land fraction under
-- var('offset_ring_land_fraction_min'), or ring yearly median NDVI below
-- var('offset_ring_water_ndvi_cutoff') in at least var('offset_ring_water_year_share') of its ok
-- years; s2_trend.water_dominated_rings uses the same rule), too_few_years.
-- The ring's own trend over the same compared years (st-5a0c) follows the site trend rule: the
-- same macro on the ring's yearly ndvi_median, the Theil-Sen slope as the median pairwise slope,
-- and offset_trend_class at the same alpha and minimum years. ring_trend_class,
-- ring_slope_per_year and ring_mk_p_value are null when the offset is not compared.
{% set min_obs = var('min_observations', 3) %}
{% set alpha = var('offset_trend_alpha', 0.10) %}
{% set min_years = var('offset_trend_min_years', 4) %}
{% set land_min = var('offset_ring_land_fraction_min', 0.9) %}
{% set water_cutoff = var('offset_ring_water_ndvi_cutoff', 0.0) %}
{% set water_share = var('offset_ring_water_year_share', 0.5) %}

with current_offsets as (

    select offset_id, year(decision_date) as decision_year
    from {{ ref('dim_offset') }}
    where is_current

),

site as (

    select offset_id, year, ndvi_median
    from {{ ref('fct_offset_vegetation_trend') }}
    where observation_count >= {{ min_obs }}
      and ndvi_median is not null

),

ring as (

    select offset_id, year, ndvi_median, observation_count
    from {{ ref('fct_offset_ring_trend') }}
    where ndvi_median is not null

),

ring_water as (

    select
        offset_id,
        count(*) as ring_years,
        count(*) filter (where ndvi_median < {{ water_cutoff }}) as low_years
    from ring
    group by 1

),

land as (

    select offset_id, land_fraction
    from {{ source('raw', 'offset_ring_land_fraction') }}

),

paired as (

    select
        s.offset_id,
        s.year,
        s.ndvi_median - r.ndvi_median as ndvi_median,
        r.ndvi_median as ring_ndvi_median
    from site s
    join ring r on r.offset_id = s.offset_id and r.year = s.year
    join current_offsets c on c.offset_id = s.offset_id
    where r.observation_count >= {{ min_obs }}
      and (c.decision_year is null or s.year >= c.decision_year)

),

gap_pairs as (

    select a.offset_id, (b.ndvi_median - a.ndvi_median) / (b.year - a.year) as slope
    from paired a
    join paired b on a.offset_id = b.offset_id and b.year > a.year

),

gap_slopes as (

    select offset_id, median(slope) as gap_slope_per_year
    from gap_pairs
    group by 1

),

gap_years as (

    select offset_id, count(*) as compared_years
    from paired
    group by 1

),

gap_p as (

    {{ mann_kendall_p_values('paired', 'offset_id', ref('offset_mann_kendall_null'), min_years) }}

),

ring_series as (

    -- the ring's own yearly NDVI over the compared years
    select offset_id, year, ring_ndvi_median as ndvi_median
    from paired

),

ring_pairs as (

    select a.offset_id, (b.ndvi_median - a.ndvi_median) / (b.year - a.year) as slope
    from ring_series a
    join ring_series b on a.offset_id = b.offset_id and b.year > a.year

),

ring_slopes as (

    select offset_id, median(slope) as ring_slope_per_year
    from ring_pairs
    group by 1

),

ring_p as (

    {{ mann_kendall_p_values('ring_series', 'offset_id', ref('offset_mann_kendall_null'), min_years) }}

),

joined as (

    select
        c.offset_id,
        l.land_fraction as ring_land_fraction,
        coalesce(w.ring_years, 0) as ring_years,
        coalesce(w.low_years, 0) as low_years,
        coalesce(y.compared_years, 0) as compared_years,
        g.gap_slope_per_year,
        p.mk_p_value as gap_mk_p_value,
        rs.ring_slope_per_year,
        rp.mk_p_value as ring_mk_p_value,
        rp.fitted_years as ring_fitted_years
    from current_offsets c
    left join land l using (offset_id)
    left join ring_water w using (offset_id)
    left join gap_years y using (offset_id)
    left join gap_slopes g using (offset_id)
    left join gap_p p using (offset_id)
    left join ring_slopes rs using (offset_id)
    left join ring_p rp using (offset_id)

),

reasoned as (

    select
        *,
        case
            when ring_years = 0 or ring_land_fraction is null then 'no_ring'
            when ring_land_fraction < {{ land_min }}
                or low_years >= {{ water_share }} * ring_years then 'ring_mostly_water'
            when compared_years < {{ min_years }} or gap_mk_p_value is null then 'too_few_years'
        end as not_compared_reason
    from joined

)

select
    offset_id,
    case
        when not_compared_reason is not null then 'not_compared'
        when gap_mk_p_value < {{ alpha }} and gap_slope_per_year > 0 then 'greener'
        when gap_mk_p_value < {{ alpha }} and gap_slope_per_year < 0 then 'browner'
        else 'no_clear_difference'
    end as comparison_class,
    not_compared_reason,
    case when not_compared_reason is null then gap_slope_per_year end as gap_slope_per_year,
    case when not_compared_reason is null then gap_mk_p_value end as gap_mk_p_value,
    compared_years,
    ring_land_fraction,
    case
        when not_compared_reason is null
            then {{ offset_trend_class('ring_mk_p_value', 'ring_slope_per_year', 'ring_fitted_years', alpha, min_years) }}
    end as ring_trend_class,
    case when not_compared_reason is null then ring_slope_per_year end as ring_slope_per_year,
    case when not_compared_reason is null then ring_mk_p_value end as ring_mk_p_value
from reasoned
