{{ config(tags=['offsets']) }}

-- The Mann-Kendall null seed holds every n from 4 to 10 and no other, each n sums to n! orderings
-- with n(n-1)/2 + 1 distinct S values, and no (n, s) pair repeats.
with expected as (

    select unnest(range(4, 11)) as n

),

per_n as (

    select
        n,
        count(*) as row_count,
        count(distinct s) as distinct_s,
        sum(permutations::bigint) as total
    from {{ ref('offset_mann_kendall_null') }}
    group by 1

)

select
    coalesce(e.n, p.n) as n,
    p.row_count,
    p.distinct_s,
    p.total
from expected e
full outer join per_n p on e.n = p.n
where e.n is null
   or p.n is null
   or p.total <> factorial(e.n::integer)::bigint
   or p.row_count <> e.n * (e.n - 1) / 2 + 1
   or p.row_count <> p.distinct_s
