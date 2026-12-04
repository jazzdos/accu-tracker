with src as (

    select * from {{ source('raw', 'register_snapshots') }}

)

select
    as_of,
    source_file,
    trim(project_id) as project_id,
    {{ clean_text('proponent') }} as proponent,
    {{ clean_text('agent') }} as agent,
    {{ clean_text('significantly_involved_persons') }} as significantly_involved_persons,
    {{ clean_text('project_name') }} as project_name,
    {{ clean_text('method') }} as method,
    {{ clean_text('method_url') }} as method_url,
    {{ clean_text('method_type') }} as method_type,
    {{ clean_text('estimation_approach') }} as estimation_approach,
    {{ clean_text('project_description') }} as project_description,
    {{ clean_text('project_activities') }} as project_activities,
    {{ clean_text('project_suppressors') }} as project_suppressors,
    {{ to_date('date_registered') }} as date_registered,
    {{ to_date('crediting_period_start') }} as crediting_period_start,
    {{ to_date('crediting_period_end') }} as crediting_period_end,
    {{ clean_text('project_location') }} as project_location,
    {{ clean_text('project_postcode') }} as project_postcode,
    {{ clean_text('project_areas') }} as project_areas,
    {{ clean_text('mapping_file_url') }} as mapping_file_url,
    {{ clean_text('cea_mapping_file_url') }} as cea_mapping_file_url,
    {{ clean_text('vegetation_fuel_mapping_file_url') }} as vegetation_fuel_mapping_file_url,
    {{ clean_text('supplementary_information') }} as supplementary_information,
    {{ clean_text('model_start_dates') }} as model_start_dates,
    {{ clean_text('nrm_plan_consistent') }} as nrm_plan_consistent,
    {{ clean_text('joint_implementation') }} as joint_implementation,
    {{ clean_text('carbon_maintenance_obligation') }} as carbon_maintenance_obligation,
    {{ clean_text('conditional_regulatory_approvals') }} as conditional_regulatory_approvals,
    {{ clean_text('conditional_interest_holder_consent') }} as conditional_interest_holder_consent,
    {{ clean_text('declaration_statements') }} as declaration_statements,
    {{ clean_text('permanence_period') }} as permanence_period,
    {{ to_date('permanence_start') }} as permanence_start,
    {{ to_date('permanence_finish') }} as permanence_finish,
    {{ to_contract_dates('contracted_on') }} as contracted_on,
    {{ clean_text('contract_id') }} as contract_id,
    {{ to_bigint('accu_total_issued') }} as accu_total_issued,
    {{ to_bigint('kaccu_total_issued') }} as kaccu_total_issued,
    {{ clean_text('kaccu_issued_to') }} as kaccu_issued_to,
    {{ to_bigint('kaccu_relinquished') }} as kaccu_relinquished,
    {{ to_bigint('nkaccu_total_issued') }} as nkaccu_total_issued,
    {{ clean_text('nkaccu_issued_to') }} as nkaccu_issued_to,
    {{ to_bigint('nkaccu_relinquished') }} as nkaccu_relinquished,
    {% for y in financial_years() %}
    {%- set fy = fy_suffix(y) %}
    coalesce({{ to_bigint('kaccu_' ~ fy) }}, 0) as kaccu_{{ fy }},
    coalesce({{ to_bigint('nkaccu_' ~ fy) }}, 0) as nkaccu_{{ fy }},
    {% endfor %}
    {{ clean_text('enforceable_undertaking_urls') }} as enforceable_undertaking_urls,
    {{ clean_text('enforceable_undertakings') }} as enforceable_undertakings,
    {{ clean_text('notes') }} as notes,
    {{ clean_text('project_revoked') }} as project_revoked,
    coalesce(lower({{ clean_text('project_revoked') }}) in ('yes', 'y', 'true'), false) as is_revoked
from src
