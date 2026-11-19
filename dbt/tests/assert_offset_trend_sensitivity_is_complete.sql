{{ config(tags=['offsets']) }}

-- The sensitivity mart has one row per (method, parameter, trend_class), four classes for each
-- (method, parameter), and the offset counts of each (method, parameter) add up to the number of
-- rows in fct_offset_vegetation_summary.
with per_setting as (

    select
        method,
        parameter,
        count(*) as row_count,
        count(distinct trend_class) as distinct_classes,
        sum(offset_count) as total
    from {{ ref('fct_offset_trend_sensitivity') }}
    group by 1, 2

),

summary_rows as (

    select count(*) as n from {{ ref('fct_offset_vegetation_summary') }}

)

select p.method, p.parameter, p.row_count, p.distinct_classes, p.total
from per_setting p
cross join summary_rows s
where p.row_count <> 4
   or p.distinct_classes <> p.row_count
   or p.total <> s.n
