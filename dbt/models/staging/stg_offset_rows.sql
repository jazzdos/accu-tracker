{{ config(tags=['offsets']) }}

-- One row per source polygon row of the WA offsets layer, cleaned. Source blanks are a single
-- space and become null. o_type, o_bioreg, p_bioreg and p_ass_crt arrive wrapped in single quotes
-- (the criterion only sometimes), and a bare pair of quotes is blank. p_version, o_loc_id and the
-- regenerated id are always blank or meaningless and are not carried.
with src as (

    select * from {{ source('raw', 'offsets_rows') }}

),

cleaned as (

    select
        cast(as_of as date) as as_of,
        o_id as offset_id,
        {{ offset_blank('p_id') }} as project_ref,
        {{ offset_blank('p_number') }} as project_number,
        {{ offset_blank('p_name') }} as project_name,
        {{ offset_blank('p_propnent') }} as proponent,
        {{ offset_blank('p_p_status') }} as project_status,
        {{ offset_blank('p_s_proc') }} as statutory_process,
        case
            when {{ offset_blank('p_s_proc') }} like '%(Part IV)%' then 'Part IV'
            when {{ offset_blank('p_s_proc') }} like '%(Part V)%' then 'Part V'
        end as statutory_part,
        {{ offset_blank("trim(trim(o_type), '''')") }} as offset_type,
        {{ offset_blank('o_con_st') }} as condition_status,
        try_cast({{ offset_blank('o_area') }} as double) as stated_area_ha,
        try_cast({{ offset_blank('p_area') }} as double) as project_area_ha,
        {{ offset_blank('o_sec_arg') }} as security_arrangements,
        {{ offset_blank('o_gov_argmt') }} as governance_arrangements,
        {{ offset_blank('o_del_agent') }} as delivery_agent,
        {{ offset_blank('d_id') }} as decision_id,
        {{ offset_blank('d_date') }} as decision_date_text,
        {{ offset_blank('d_mstmtno') }} as decision_number,
        {{ offset_unquote('o_bioreg') }} as offset_bioregions,
        {{ offset_blank('o_loc_text') }} as offset_location,
        {{ offset_blank('p_location') }} as project_location,
        {{ offset_unquote('p_bioreg') }} as project_bioregions,
        {{ offset_unquote('p_ass_crt') }} as assessment_criterion,
        {{ offset_blank('p_rimpact') }} as residual_impact,
        {{ offset_blank('p_off_con') }} as offset_conditions,
        {{ offset_blank('o_rationle') }} as rationale,
        {{ offset_blank('p_status') }} as published_status,
        objectid as source_objectid
    from src

),

typed as (

    select
        *,
        try_cast(decision_date_text as date) as parsed_decision_date,
        list_transform(string_split(offset_type, ','), lambda t: trim(t)) as type_tokens
    from cleaned

)

select
    as_of,
    offset_id,
    project_ref,
    project_number,
    project_name,
    proponent,
    project_status,
    statutory_process,
    statutory_part,
    offset_type,
    condition_status,
    stated_area_ha,
    project_area_ha,
    security_arrangements,
    governance_arrangements,
    delivery_agent,
    decision_id,
    case when parsed_decision_date = date '2100-01-01' then null else parsed_decision_date end
        as decision_date,
    coalesce(parsed_decision_date = date '2100-01-01', false) as decision_date_is_placeholder,
    decision_number,
    offset_bioregions,
    offset_location,
    project_location,
    project_bioregions,
    assessment_criterion,
    residual_impact,
    offset_conditions,
    rationale,
    published_status,
    {% for token in offset_type_tokens() -%}
    coalesce(list_contains(type_tokens, '{{ token }}'), false)
        as is_{{ token | lower | replace(' ', '_') }},
    {% endfor -%}
    coalesce(type_tokens = ['Offset funds'], false) as is_fund_only,
    source_objectid
from typed
