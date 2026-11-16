{{ config(tags=['offsets']) }}

-- One row per current offset in dim_offset, measured or not. slope_per_year is a Theil-Sen slope
-- (median of pairwise slopes) of the annual median NDVI over the years at or after the decision
-- year, or over all years when there is no decision year. The site map uses a least-squares slope
-- for ACCU projects, so the two are not the same estimator. Years with fewer than
-- var('min_observations') clear observations are dropped first.
{% set min_obs = var('min_observations', 3) %}
{% set threshold = var('offset_trend_threshold', 0.005) %}
{% set min_pixels = var('offset_min_pixels', 50) %}
-- The 1e-9 tolerance matches SLOPE_EPSILON in site/dashboard.js, so a slope of exactly the
-- threshold that carries float error stays flat.

with current_offsets as (

    select
        offset_id,
        offset_type,
        year(decision_date) as decision_year
    from {{ ref('dim_offset') }}
    where is_current

),

attrs as (

    select offset_id, statutory_part, offset_bioregions, polygon_count, is_fund_only
    from {{ ref('stg_offsets') }}
    qualify row_number() over (partition by offset_id order by as_of desc) = 1

),

usable as (

    select
        t.offset_id,
        t.year,
        t.ndvi_median,
        c.decision_year
    from {{ ref('fct_offset_vegetation_trend') }} t
    join current_offsets c using (offset_id)
    where t.observation_count >= {{ min_obs }}
      and t.ndvi_median is not null

),

in_window as (

    select * from usable
    where decision_year is null or year >= decision_year

),

pairs as (

    select
        a.offset_id,
        (b.ndvi_median - a.ndvi_median) / (b.year - a.year) as slope
    from in_window a
    join in_window b
        on a.offset_id = b.offset_id
        and b.year > a.year

),

slopes as (

    select offset_id, median(slope) as slope_per_year
    from pairs
    group by 1

),

window_stats as (

    select offset_id, count(*) as n_years, avg(ndvi_median) as mean_after
    from in_window
    group by 1

),

before_stats as (

    select offset_id, avg(ndvi_median) as mean_before
    from usable
    where decision_year is not null and year < decision_year
    group by 1

),

activity as (

    select
        offset_id,
        count(*) as result_rows,
        count(*) filter (where status = 'ok') as ok_rows,
        coalesce(bool_or(status <> 'ok' and failure like '%no_valid_pixels%'), false)
            as has_no_valid_pixels,
        max(pixel_count) filter (where status = 'ok') as pixel_count
    from {{ source('raw', 'offset_vegetation_trend') }}
    group by 1

),

joined as (

    select
        c.offset_id,
        c.decision_year,
        s.slope_per_year,
        coalesce(w.n_years, 0) as n_years,
        b.mean_before,
        w.mean_after,
        a.pixel_count,
        a.pixel_count < {{ min_pixels }} as is_small_site,
        c.offset_type,
        t.statutory_part,
        t.offset_bioregions,
        t.polygon_count,
        coalesce(t.is_fund_only, false) as is_fund_only,
        coalesce(a.result_rows, 0) as result_rows,
        coalesce(a.ok_rows, 0) as ok_rows,
        coalesce(a.has_no_valid_pixels, false) as has_no_valid_pixels
    from current_offsets c
    left join attrs t using (offset_id)
    left join slopes s using (offset_id)
    left join window_stats w using (offset_id)
    left join before_stats b using (offset_id)
    left join activity a using (offset_id)

)

select
    offset_id,
    decision_year,
    slope_per_year,
    n_years,
    mean_before,
    mean_after,
    pixel_count,
    is_small_site,
    case
        when n_years < 2 then 'none'
        when slope_per_year > {{ threshold }} + 1e-9 then 'rising'
        when slope_per_year < -({{ threshold }} + 1e-9) then 'falling'
        else 'flat'
    end as trend_class,
    case
        when n_years >= 2 then null
        when is_fund_only then 'fund_only'
        when polygon_count is null or polygon_count = 0 then 'no_geometry'
        when result_rows = 0 then 'not_measured'
        when ok_rows = 0 and has_no_valid_pixels then 'no_valid_pixels'
        when ok_rows = 0 then 'not_measured'
        else 'too_few_years'
    end as no_trend_reason,
    offset_type,
    statutory_part,
    offset_bioregions
from joined
