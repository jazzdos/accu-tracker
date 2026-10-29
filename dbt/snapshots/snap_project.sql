{% snapshot snap_project %}

{{
    config(
        unique_key='project_id',
        strategy='check',
        check_cols=[
            'is_revoked', 'proponent', 'agent', 'method', 'method_type',
            'contract_id', 'contracted_on', 'crediting_period_end',
            'permanence_period', 'permanence_start', 'permanence_finish',
            'project_suppressors'
        ],
        updated_at='snapshot_at',
    )
}}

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
from {{ ref('stg_register') }}
where as_of = {% if as_of is not none %}cast('{{ as_of }}' as date){% else %}(select max(as_of) from {{ ref('stg_register') }}){% endif %}

{% endsnapshot %}
