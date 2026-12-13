{{ config(materialized='table') }}

with changes as (
    select
        coalesce(new.fund, old.fund) as fund,
        coalesce(new.security, old.security) as security,
        old.security is null as added,
        new.security is null as removed,
        old.weight as previous_weight,
        cast(new.weight_pct as double) as weight
    from {{ source('ark_snapshot', 'holdings') }} as new
    full outer join {{ source('ark_snapshot', 'previous_holdings') }} as old
        on new.fund = old.fund and new.security = old.security
)
select
    funds.fund,
    coalesce(list(security order by security) filter (where added), []) as additions,
    coalesce(list(security order by security) filter (where removed), []) as removals,
    coalesce(list(struct_pack(security := security, previous_weight := previous_weight, weight := weight)
        order by security) filter (where not added and not removed and previous_weight is distinct from weight), []) as weight_changes
from {{ source('ark_snapshot', 'funds') }} as funds
left join changes on funds.fund = changes.fund
group by funds.fund
