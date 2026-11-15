{{ config(tags=['offsets']) }}

-- Every validity date is an offsets snapshot date: dbt's check strategy honours updated_at (snapshot_at).
select offset_id, 'snap_offset dbt_valid_from differs from as_of' as failure, cast(dbt_valid_from as varchar) as value
from {{ ref('snap_offset') }}
where cast(dbt_valid_from as date) <> as_of

union all

select offset_id, 'dim_offset valid_from is not a snapshot date' as failure, cast(valid_from as varchar) as value
from {{ ref('dim_offset') }}
where valid_from not in (select distinct as_of from {{ ref('stg_offsets') }})

union all

select offset_id, 'dim_offset valid_to is not a snapshot date' as failure, cast(valid_to as varchar) as value
from {{ ref('dim_offset') }}
where valid_to is not null
  and valid_to not in (select distinct as_of from {{ ref('stg_offsets') }})
