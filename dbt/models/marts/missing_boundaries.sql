-- Register says a mapping file exists, but no polygon is in the project-areas layer.
select
    c.project_id,
    c.project_name,
    c.project_location,
    c.mapping_file_url,
    c.as_of
from {{ ref('stg_register_current') }} c
left join {{ ref('stg_boundaries') }} b using (project_id)
where c.mapping_file_url is not null
  and b.project_id is null
