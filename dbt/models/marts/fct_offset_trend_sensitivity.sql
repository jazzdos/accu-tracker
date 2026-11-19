{{ config(tags=['offsets']) }}

-- How the offset trend classes move with the method settings, for the method section of the
-- offsets page. One row per (method, parameter, trend_class). The mann_kendall rows re-class
-- fct_offset_vegetation_summary at each alpha in var('offset_sensitivity_alphas') with the
-- summary's var('offset_trend_min_years'). The slope_cutoff rows apply the pre-v2 Theil-Sen
-- cut-off rule at each cut-off in var('offset_sensitivity_cutoffs'). Classes with no offsets
-- appear with a count of 0.
{% set alphas = var('offset_sensitivity_alphas', [0.05, 0.10, 0.20]) %}
{% set cutoffs = var('offset_sensitivity_cutoffs', [0.003, 0.005, 0.0075, 0.01]) %}
{% set min_years = var('offset_trend_min_years', 4) %}

with settings as (

    select 'mann_kendall' as method, unnest({{ alphas }}::double[]) as parameter
    union all
    select 'slope_cutoff' as method, unnest({{ cutoffs }}::double[]) as parameter

),

classes as (

    select 'mann_kendall' as method, unnest(['rising', 'falling', 'no_clear_trend', 'not_tested']) as trend_class
    union all
    select 'slope_cutoff' as method, unnest(['rising', 'falling', 'flat', 'none']) as trend_class

),

summary as (

    select offset_id, slope_per_year, n_years, fitted_years, mk_p_value
    from {{ ref('fct_offset_vegetation_summary') }}

),

classified as (

    select
        g.method,
        g.parameter,
        case g.method
            when 'mann_kendall' then {{ offset_trend_class('s.mk_p_value', 's.slope_per_year', 's.fitted_years', 'g.parameter', min_years) }}
            else {{ offset_slope_class('s.slope_per_year', 's.n_years', 'g.parameter') }}
        end as trend_class
    from settings g
    cross join summary s

)

select
    g.method,
    g.parameter,
    c.trend_class,
    count(k.trend_class) as offset_count
from settings g
join classes c on c.method = g.method
left join classified k
    on k.method = g.method
    and k.parameter = g.parameter
    and k.trend_class = c.trend_class
group by g.method, g.parameter, c.trend_class
order by g.method, g.parameter, c.trend_class
