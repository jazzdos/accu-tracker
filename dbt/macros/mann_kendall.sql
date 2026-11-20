{# Mann-Kendall trend test shared by fct_vegetation_summary (ACCU projects) and
   fct_offset_vegetation_summary (offsets), so the two pages mean the same by rising and falling.

   mann_kendall_p_values(series, id_col, null_seed, min_years, exact_max_years=10) returns a
   SELECT, to be used as `p_values as ( {{ mann_kendall_p_values(...) }} )`, with one row per id
   that has at least min_years fitted years and the columns <id_col>, fitted_years, mk_s and
   mk_p_value.

   series is the name of a CTE or relation with the columns <id_col>, year and ndvi_median,
   already restricted to the fitted years. null_seed is a relation expression such as
   ref('mann_kendall_null'), the exact null of S for 4 to 10 distinct values.

   S is the sum of sign(later - earlier) over year pairs. The variance is
   (n(n-1)(2n+5) - tie_term) / 18, where tie_term sums t(t-1)(2t+5) over groups of t equal NDVI
   values (years are unique, so only NDVI ties count). p is 1.0 when S is 0. Without ties and with
   at most exact_max_years fitted years p is exact, read from the seed as the permutations with
   abs(s) >= abs(S) over all permutations. Otherwise it is the tie-corrected normal approximation
   without continuity correction, which matches scipy.stats.kendalltau. CTE names are prefixed mk_
   so they cannot clash with the caller's. #}
{% macro mann_kendall_p_values(series, id_col, null_seed, min_years, exact_max_years=10) -%}
{% if min_years < 4 %}
    {{ exceptions.raise_compiler_error("the Mann-Kendall minimum fitted years must be at least 4, the first series length in the null seed; got " ~ min_years) }}
{% endif %}
with mk_pairs as (

    select
        a.{{ id_col }},
        sign(b.ndvi_median - a.ndvi_median) as pair_sign
    from {{ series }} a
    join {{ series }} b
        on a.{{ id_col }} = b.{{ id_col }}
        and b.year > a.year

),

mk_s_values as (

    select {{ id_col }}, sum(pair_sign) as mk_s
    from mk_pairs
    group by 1

),

mk_window_stats as (

    select {{ id_col }}, count(*) as n_years
    from {{ series }}
    group by 1

),

mk_tie_groups as (

    select {{ id_col }}, count(*) as tied
    from {{ series }}
    group by {{ id_col }}, ndvi_median
    having count(*) > 1

),

mk_ties as (

    select {{ id_col }}, sum(tied * (tied - 1) * (2 * tied + 5)) as tie_term
    from mk_tie_groups
    group by 1

),

mk_stats as (

    select
        w.{{ id_col }},
        w.n_years as fitted_years,
        s.mk_s,
        t.tie_term is not null as has_ties,
        (w.n_years * (w.n_years - 1) * (2 * w.n_years + 5) - coalesce(t.tie_term, 0)) / 18.0 as mk_var
    from mk_window_stats w
    join mk_s_values s using ({{ id_col }})
    left join mk_ties t using ({{ id_col }})
    where w.n_years >= {{ min_years }}

),

mk_exact_p as (

    select
        m.{{ id_col }},
        cast(sum(k.permutations) filter (where abs(k.s) >= abs(m.mk_s)) as double)
            / cast(sum(k.permutations) as double) as p_exact
    from mk_stats m
    join {{ null_seed }} k on k.n = m.fitted_years
    where not m.has_ties
    group by 1

)

select
    m.{{ id_col }},
    m.fitted_years,
    m.mk_s,
    case
        when m.mk_s = 0 then 1.0::double
        when m.has_ties or m.fitted_years > {{ exact_max_years }}
            then {{ offset_normal_two_sided_p('m.mk_s / sqrt(m.mk_var)') }}
        else e.p_exact
    end as mk_p_value
from mk_stats m
left join mk_exact_p e using ({{ id_col }})
{%- endmacro %}
