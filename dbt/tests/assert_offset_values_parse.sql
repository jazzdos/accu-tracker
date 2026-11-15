{{ config(tags=['offsets']) }}

-- stg_offset_rows reads o_area, p_area and d_date with try_cast, which turns a changed format
-- into a silent null. This fails when the trimmed source text is not blank but does not parse.
-- The placeholder date 2100-01-01 parses and is not a failure.
select
    as_of,
    objectid,
    o_id as offset_id,
    o_area,
    p_area,
    d_date
from {{ source('raw', 'offsets_rows') }}
where ({{ offset_blank('o_area') }} is not null
        and try_cast({{ offset_blank('o_area') }} as double) is null)
    or ({{ offset_blank('p_area') }} is not null
        and try_cast({{ offset_blank('p_area') }} as double) is null)
    or ({{ offset_blank('d_date') }} is not null
        and try_cast({{ offset_blank('d_date') }} as date) is null)
