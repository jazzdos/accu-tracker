-- dbt's check strategy honours updated_at (snapshot_at), so its validity must equal as_of.
select project_id, as_of, dbt_valid_from, dbt_valid_to
from {{ ref('snap_project') }}
where cast(dbt_valid_from as date) <> as_of
