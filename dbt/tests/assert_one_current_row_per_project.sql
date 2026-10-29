select project_id, count(*) as current_rows
from {{ ref('dim_project') }}
where is_current
group by 1
having count(*) <> 1
