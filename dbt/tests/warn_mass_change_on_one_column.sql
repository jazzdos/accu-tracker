-- One row per tracked column whose value differs between the last two captures for more than
-- mass_change_min_share of the projects in both and at least mass_change_min_projects of them.
-- history_keys.sql covers the format changes seen so far, so a future relabel by the regulator
-- would otherwise flood fct_register_changes unnoticed. This reads stg_register_tracked, not
-- snap_project, so the result does not depend on whether history has been replayed. A change the
-- keys absorb does not count, because both captures then hold the same text. The failing rows are
-- kept in dbt_test__audit.warn_mass_change_on_one_column in the DuckDB file and replaced on every
-- dbt build, so a warned run can be read afterwards.
{{ config(severity='warn', store_failures=true) }}

with latest as (

    select max(as_of) as as_of from {{ ref('stg_register_tracked') }}

),

previous as (

    select max(as_of) as as_of
    from {{ ref('stg_register_tracked') }}
    where as_of < (select as_of from latest)

),

compared as (

    select
        l.project_id,
        {%- for c in var('tracked_columns') %}
        l.{{ c }} is distinct from p.{{ c }} as {{ c }}_differs{{ "," if not loop.last }}
        {%- endfor %}
    from {{ ref('stg_register_tracked') }} l
    join {{ ref('stg_register_tracked') }} p using (project_id)
    where l.as_of = (select as_of from latest)
        and p.as_of = (select as_of from previous)

),

counted as (
    {%- for c in var('tracked_columns') %}

    select
        '{{ c }}' as column_name,
        count(*) filter (where {{ c }}_differs) as projects_differing,
        count(*) as projects_compared
    from compared
    {{ "union all" if not loop.last }}
    {%- endfor %}

)

select column_name, projects_differing, projects_compared
from counted
where projects_differing >= {{ var('mass_change_min_projects') }}
    and projects_differing > {{ var('mass_change_min_share') }} * projects_compared
