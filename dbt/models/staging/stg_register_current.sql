select *
from {{ ref('stg_register') }}
where as_of = (select max(as_of) from {{ ref('stg_register') }})
