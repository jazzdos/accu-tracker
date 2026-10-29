-- Financial-year cells must add up to the register totals; ACCU total = KACCU + NKACCU.
with sums as (

    select
        project_id,
        sum(units_issued) filter (where unit_type = 'KACCU') as kaccu_sum,
        sum(units_issued) filter (where unit_type = 'NKACCU') as nkaccu_sum
    from {{ ref('fct_issuance') }}
    group by 1

)

select c.project_id, c.accu_total_issued, c.kaccu_total_issued, c.nkaccu_total_issued, s.kaccu_sum, s.nkaccu_sum
from {{ ref('stg_register_current') }} c
join sums s using (project_id)
where coalesce(c.kaccu_total_issued, 0) <> s.kaccu_sum
   or coalesce(c.nkaccu_total_issued, 0) <> s.nkaccu_sum
   or coalesce(c.accu_total_issued, 0) <> coalesce(c.kaccu_total_issued, 0) + coalesce(c.nkaccu_total_issued, 0)
