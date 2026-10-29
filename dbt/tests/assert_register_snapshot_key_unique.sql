select as_of, project_id, count(*) as n
from {{ ref('stg_register') }}
group by 1, 2
having count(*) > 1
