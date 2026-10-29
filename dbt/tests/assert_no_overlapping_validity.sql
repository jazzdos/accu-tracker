select a.project_id, a.valid_from, b.valid_from as other_valid_from
from {{ ref('dim_project') }} a
join {{ ref('dim_project') }} b
    on a.project_id = b.project_id
    and a.project_sk <> b.project_sk
    and a.valid_from < coalesce(b.valid_to, date '9999-12-31')
    and b.valid_from < coalesce(a.valid_to, date '9999-12-31')
