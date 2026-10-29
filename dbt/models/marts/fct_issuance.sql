select
    md5(project_id || '|' || unit_type || '|' || financial_year) as issuance_sk,
    project_id,
    unit_type,
    financial_year,
    fy_start_year,
    units_issued,
    as_of
from {{ ref('stg_issuance') }}
