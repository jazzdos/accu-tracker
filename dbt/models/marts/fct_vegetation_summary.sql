-- Theil-Sen slope (median of pairwise slopes) of the annual NDVI median per project over
-- the years at or after registration, plus pre/post registration means. Years with fewer
-- than var('min_observations') clear observations are dropped first.
--
-- trend_class is the same rule as the offsets summary (fct_offset_vegetation_summary), through
-- the shared macros mann_kendall_p_values and offset_trend_class: rising or falling when the
-- Mann-Kendall p is below var('offset_trend_alpha') on at least var('offset_trend_min_years')
-- fitted years and the Theil-Sen slope is positive or negative, no_clear_trend otherwise, and
-- not_tested below the minimum. fitted_years is post_years, the post-registration years with
-- enough observations. A project with no row here has no measured years and is treated as
-- not_tested by the export.
{% set min_obs = var('min_observations', 3) %}
{% set alpha = var('offset_trend_alpha', 0.10) %}
{% set min_years = var('offset_trend_min_years', 4) %}

with obs as (

    select
        t.project_id,
        t.year,
        t.ndvi_median,
        d.registration_year
    from {{ ref('fct_vegetation_trend') }} t
    left join (
        select project_id, registration_year
        from {{ ref('dim_project') }}
        where is_current
    ) d using (project_id)
    where t.observation_count >= {{ min_obs }}
      and t.ndvi_median is not null

),

post as (

    select * from obs
    where registration_year is null or year >= registration_year

),

pairs as (

    select
        a.project_id,
        (b.ndvi_median - a.ndvi_median) / (b.year - a.year) as slope
    from post a
    join post b
        on a.project_id = b.project_id
        and b.year > a.year

),

slopes as (

    select project_id, median(slope) as ndvi_slope_per_year, count(*) as pair_count
    from pairs
    group by 1

),

p_values as (

    {{ mann_kendall_p_values('post', 'project_id', ref('mann_kendall_null'), min_years) }}

),

summary as (

    select
        project_id,
        min(registration_year) as registration_year,
        min(year) as first_year,
        max(year) as last_year,
        count(*) filter (where registration_year is not null and year < registration_year) as pre_years,
        count(*) filter (where registration_year is null or year >= registration_year) as post_years,
        avg(ndvi_median) filter (where registration_year is not null and year < registration_year) as ndvi_pre_mean,
        avg(ndvi_median) filter (where registration_year is null or year >= registration_year) as ndvi_post_mean
    from obs
    group by 1

)

select
    s.project_id,
    s.registration_year,
    s.first_year,
    s.last_year,
    s.pre_years,
    s.post_years,
    s.ndvi_pre_mean,
    s.ndvi_post_mean,
    sl.ndvi_slope_per_year,
    sl.pair_count,
    s.post_years >= 3 as has_trend_coverage,
    s.post_years as fitted_years,
    p.mk_p_value,
    {{ offset_trend_class('p.mk_p_value', 'sl.ndvi_slope_per_year', 's.post_years', alpha, min_years) }} as trend_class
from summary s
left join slopes sl using (project_id)
left join p_values p using (project_id)
