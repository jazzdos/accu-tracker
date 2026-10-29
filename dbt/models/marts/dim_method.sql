-- `Method Type` is coarse (Vegetation covers plantings, HIR and plantations), so the
-- family is derived from the method title. Determination year comes from the title too.
-- dim_project keeps historic rows, so a method that a project has since left must stay in
-- this dimension: the list comes from every register snapshot, with each method's attributes
-- taken from the latest as_of that carries it.
with methods as (

    select method, method_type, method_url
    from {{ ref('stg_register') }}
    where method is not null
    qualify row_number() over (partition by method order by as_of desc, project_id) = 1

)

select
    md5(method) as method_sk,
    method,
    method_type,
    method_url,
    case
        when method ilike '%Human-Induced Regeneration%' then 'HIR'
        when method ilike '%Savanna%' then 'savanna'
        when method ilike '%Soil%' then 'soil carbon'
        when method ilike '%Plantation Forestry%'
            or method ilike '%Farm Forestry%'
            or method ilike '%Reforestation and Afforestation%' then 'plantation forestry'
        when method ilike '%Environmental or Mallee Plantings%'
            or method ilike '%Permanent Environmental Plantings%'
            or method ilike '%Permanent Mallee Plantings%' then 'environmental plantings'
        when method_type = 'Vegetation' then 'other vegetation'
        else 'other'
    end as method_family,
    try_cast(regexp_extract(method, 'Determination (\d{4})', 1) as integer) as determination_year
from methods
