{{ config(materialized='table') }}
select
    coalesce(c.fund, p.fund) as fund,
    coalesce(c.security, p.security) as security,
    case
        when p.security is null then 'addition'
        when c.security is null then 'removal'
        else 'weight_change'
    end as change_type,
    p.weight_pct as previous_weight,
    c.weight_pct as weight
from {{ source('ark_comparison', 'comparison_holdings') }} c
full outer join {{ source('ark_comparison', 'previous_holdings') }} p
    on c.fund = p.fund and c.security = p.security
where p.security is null or c.security is null or c.weight_pct is distinct from p.weight_pct
