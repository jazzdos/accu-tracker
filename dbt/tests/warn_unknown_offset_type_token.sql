{{ config(severity='warn', store_failures=true, tags=['offsets']) }}

-- A new register category should warn, not fail: stg_offsets leaves every type flag false for a
-- token outside offset_type_tokens(), so the list needs extending, but the build should continue.
-- The failing rows are kept in dbt_test__audit.warn_unknown_offset_type_token in the DuckDB file
-- and replaced on every dbt build.
select
    as_of,
    offset_id,
    offset_type,
    token as unknown_token
from (
    select
        as_of,
        offset_id,
        offset_type,
        trim(unnest(string_split(offset_type, ','))) as token
    from {{ ref('stg_offsets') }}
)
where token not in (
    {%- for t in offset_type_tokens() %}
    '{{ t }}'{{ "," if not loop.last }}
    {%- endfor %}
)
