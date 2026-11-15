{% snapshot snap_offset %}

{{
    config(
        unique_key='offset_id',
        strategy='check',
        check_cols=var('offset_tracked_columns') + ['on_register'],
        updated_at='snapshot_at',
        tags=['offsets'],
    )
}}

{#- Replay one offsets snapshot at a time: `--vars '{"offsets_as_of": "YYYY-MM-DD"}'`; default latest. -#}
{#- An offset seen in an earlier snapshot and absent from this one gets a removal row: on_register false and the values of its latest earlier snapshot. on_register is a checked column, so the removal row closes the open row at this as_of, a later removal row changes nothing, and an offset that returns opens a new row. dbt's hard_deletes is not used because it stamps the closing time from the clock (snapshot_get_time), not from as_of. dim_offset leaves removal rows out. -#}
{%- set as_of = var('offsets_as_of', none) %}
{%- set tracked = var('offset_tracked_columns') %}

with target as (

    select {% if as_of is not none %}cast('{{ as_of }}' as date){% else %}(select max(as_of) from {{ ref('stg_offsets') }}){% endif %} as as_of

),

present as (

    select
        s.offset_id,
        t.as_of,
        true as on_register,
        {% for col in tracked -%}
        s.{{ col }}{% if not loop.last %},{% endif %}
        {% endfor %}
    from {{ ref('stg_offsets') }} s
    join target t on s.as_of = t.as_of

),

removed as (

    select
        e.offset_id,
        t.as_of,
        false as on_register,
        {% for col in tracked -%}
        e.{{ col }}{% if not loop.last %},{% endif %}
        {% endfor %}
    from {{ ref('stg_offsets') }} e
    join target t on e.as_of < t.as_of
    where not exists (
        select 1 from {{ ref('stg_offsets') }} p
        where p.as_of = t.as_of and p.offset_id = e.offset_id
    )
    qualify row_number() over (partition by e.offset_id order by e.as_of desc) = 1

)

select
    offset_id,
    as_of,
    cast(as_of as timestamp) as snapshot_at,
    on_register,
    {% for col in tracked -%}
    {{ col }}{% if not loop.last %},{% endif %}
    {% endfor %}
from (
    select * from present
    union all by name
    select * from removed
)

{% endsnapshot %}
