-- Register changes at the latest as_of: every snap_project row that started or ended on that
-- date. A project with a row on both sides is 'changed' and lists the tracked columns that
-- differ; only a start is 'new'; only an end is 'removed'. The tracked columns come from the
-- `tracked_columns` var that snap_project also reads, so the two cannot drift apart.
with latest as (

    select max(as_of) as as_of from {{ ref('stg_register') }}

),

started as (

    select * from {{ ref('snap_project') }}
    where cast(dbt_valid_from as date) = (select as_of from latest)

),

ended as (

    select * from {{ ref('snap_project') }}
    where cast(dbt_valid_to as date) = (select as_of from latest)

)

select
    coalesce(s.project_id, e.project_id) as project_id,
    r.project_name,
    case
        when s.project_id is null then 'removed'
        when e.project_id is null then 'new'
        else 'changed'
    end as change_type,
    case
        when s.project_id is null or e.project_id is null then ''
        else array_to_string(
            list_filter(
                [
                    {%- for c in var('tracked_columns') %}
                    case when s.{{ c }} is distinct from e.{{ c }} then '{{ c }}' end{{ "," if not loop.last }}
                    {%- endfor %}
                ],
                lambda x: x is not null
            ),
            ','
        )
    end as changed_columns,
    (select as_of from latest) as as_of,
    coalesce(s.method, e.method) as method,
    coalesce(s.proponent, e.proponent) as proponent,
    coalesce(s.is_revoked, e.is_revoked) as is_revoked
from started s
full outer join ended e on s.project_id = e.project_id
left join {{ ref('stg_register_current') }} r
    on r.project_id = coalesce(s.project_id, e.project_id)
