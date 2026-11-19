{# Helpers for the offset trend classes in fct_offset_vegetation_summary and
   fct_offset_trend_sensitivity. #}

{# Two-sided normal p = erfc(|z| / sqrt 2) by Abramowitz and Stegun 7.1.26, absolute error below
   1.5e-7, because DuckDB has no erf. #}
{% macro offset_normal_two_sided_p(z) -%}
    {%- set x = "(abs(" ~ z ~ ") / sqrt(2.0))" -%}
    {%- set t = "(1.0 / (1.0 + 0.3275911 * " ~ x ~ "))" -%}
    ({{ t }} * (0.254829592 + {{ t }} * (-0.284496736 + {{ t }} * (1.421413741 + {{ t }} * (-1.453152027 + {{ t }} * 1.061405429)))) * exp(-{{ x }} * {{ x }}))
{%- endmacro %}

{# The offset trend class: not_tested below min_years fitted years or without a p; rising or
   falling when p is below alpha and the Theil-Sen slope is positive or negative; no_clear_trend
   otherwise. #}
{% macro offset_trend_class(p_value, slope, fitted_years, alpha, min_years) -%}
    case
        when {{ fitted_years }} < {{ min_years }} or {{ p_value }} is null then 'not_tested'
        when {{ p_value }} < {{ alpha }} and {{ slope }} > 0 then 'rising'
        when {{ p_value }} < {{ alpha }} and {{ slope }} < 0 then 'falling'
        else 'no_clear_trend'
    end
{%- endmacro %}

{# The pre-v2 class, kept only for the sensitivity mart. The 1e-9 tolerance matches
   SLOPE_EPSILON in site/dashboard.js, so a slope of exactly the cut-off that carries float error
   stays flat. #}
{% macro offset_slope_class(slope, n_years, cutoff) -%}
    case
        when {{ n_years }} < 2 then 'none'
        when {{ slope }} > {{ cutoff }} + 1e-9 then 'rising'
        when {{ slope }} < -({{ cutoff }} + 1e-9) then 'falling'
        else 'flat'
    end
{%- endmacro %}
