{% snapshot snap_project %}

{{
    config(
        unique_key='project_id',
        strategy='check',
        check_cols=var('tracked_columns'),
        updated_at='snapshot_at',
    )
}}

{#- stg_register_tracked writes values back into captures whose layout lacks a tracked column; see the comment there. -#}
{#- For method, proponent, agent and method_type a format-only change opens no history row in history rebuilt by `accu-tracker dbt snapshot-all` (the monthly run does this), and a history row shows the last spelling of its run; a plain `dbt build` on a new capture opens a row until the next rebuild. Compilation-number changes and source corrections still open rows. See stg_register_tracked. -#}
{#- Replay one register snapshot at a time: `--vars '{"as_of": "YYYY-MM-DD"}'`; default latest. -#}
{%- set as_of = var('as_of', none) %}

select
    project_id,
    as_of,
    cast(as_of as timestamp) as snapshot_at,
    is_revoked,
    proponent,
    agent,
    method,
    method_type,
    contract_id,
    contracted_on,
    crediting_period_end,
    permanence_period,
    permanence_start,
    permanence_finish,
    project_suppressors
from {{ ref('stg_register_tracked') }}
where as_of = {% if as_of is not none %}cast('{{ as_of }}' as date){% else %}(select max(as_of) from {{ ref('stg_register_tracked') }}){% endif %}

{% endsnapshot %}
