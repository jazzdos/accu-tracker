{{ config(tags=['offsets']) }}

-- One row per current offset in dim_offset, measured or not. slope_per_year is a Theil-Sen slope
-- (median of pairwise slopes) of the annual median NDVI over the years at or after the decision
-- year, or over all years when there is no decision year. The site map uses a least-squares slope
-- for ACCU projects, so the two are not the same estimator. Years with fewer than
-- var('min_observations') clear observations are dropped first.
--
-- The trend test is Mann-Kendall over the same fitted years: S is the sum of sign(later - earlier)
-- over the same pairs. The two-sided p is exact, read from ref('offset_mann_kendall_null'), for 4
-- to 10 fitted years without ties. Otherwise it is the tie-corrected normal approximation without
-- continuity correction, which matches scipy.stats.kendalltau. A trend is rising or falling when
-- p is below var('offset_trend_alpha') and the Theil-Sen slope is positive or negative; with
-- fewer than var('offset_trend_min_years') fitted years p is null and the offset is not tested.
{% set min_obs = var('min_observations', 3) %}
{% set min_pixels = var('offset_min_pixels', 50) %}
{% set alpha = var('offset_trend_alpha', 0.10) %}
{% set min_years = var('offset_trend_min_years', 4) %}
{% set exact_max_years = 10 %}
{% if min_years < 4 %}
    {{ exceptions.raise_compiler_error("offset_trend_min_years must be at least 4, the first series length in offset_mann_kendall_null; got " ~ min_years) }}
{% endif %}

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
        (b.ndvi_median - a.ndvi_median) / (b.year - a.year) as slope,
        sign(b.ndvi_median - a.ndvi_median) as pair_sign
    from in_window a
    join in_window b
        on a.offset_id = b.offset_id
        and b.year > a.year

),

slopes as (

    select offset_id, median(slope) as slope_per_year, sum(pair_sign) as mk_s
    from pairs
    group by 1

),

window_stats as (

    select offset_id, count(*) as n_years, avg(ndvi_median) as mean_after
    from in_window
    group by 1

),

tie_groups as (

    select offset_id, count(*) as tied
    from in_window
    group by offset_id, ndvi_median
    having count(*) > 1

),

-- Years are unique, so only NDVI ties count.
ties as (

    select offset_id, sum(tied * (tied - 1) * (2 * tied + 5)) as tie_term
    from tie_groups
    group by 1

),

mann_kendall as (

    select
        w.offset_id,
        w.n_years as fitted_years,
        s.mk_s,
        t.tie_term is not null as has_ties,
        (w.n_years * (w.n_years - 1) * (2 * w.n_years + 5) - coalesce(t.tie_term, 0)) / 18.0 as mk_var
    from window_stats w
    join slopes s using (offset_id)
    left join ties t using (offset_id)
    where w.n_years >= {{ min_years }}

),

exact_p as (

    select
        m.offset_id,
        cast(sum(k.permutations) filter (where abs(k.s) >= abs(m.mk_s)) as double)
            / cast(sum(k.permutations) as double) as p_exact
    from mann_kendall m
    join {{ ref('offset_mann_kendall_null') }} k on k.n = m.fitted_years
    where not m.has_ties
    group by 1

),

p_values as (

    select
        m.offset_id,
        case
            when m.mk_s = 0 then 1.0::double
            when m.has_ties or m.fitted_years > {{ exact_max_years }}
                then {{ offset_normal_two_sided_p('m.mk_s / sqrt(m.mk_var)') }}
            else e.p_exact
        end as mk_p_value
    from mann_kendall m
    left join exact_p e using (offset_id)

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
        coalesce(w.n_years, 0) as fitted_years,
        p.mk_p_value,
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
    left join p_values p using (offset_id)
    left join before_stats b using (offset_id)
    left join activity a using (offset_id)

)

select
    offset_id,
    decision_year,
    slope_per_year,
    n_years,
    fitted_years,
    mk_p_value,
    mean_before,
    mean_after,
    pixel_count,
    is_small_site,
    {{ offset_trend_class('mk_p_value', 'slope_per_year', 'fitted_years', alpha, min_years) }} as trend_class,
    case
        when fitted_years >= {{ min_years }} then null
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
