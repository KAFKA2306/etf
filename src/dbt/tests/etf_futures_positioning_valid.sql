{{ config(enabled=var('daily_prices_enabled', false)) }}

select contract_code, report_date
from {{ ref('etf_futures_positioning') }}
group by contract_code, report_date
having contract_code is distinct from '209742' or report_date is null
    or count(*) <> 5 or count(distinct participant) <> 5
    or count(long_contracts) <> 5 or count(short_contracts) <> 5
    or count(spread_contracts) <> 4 or min(open_interest) <= 0
    or count(distinct open_interest) <> 1
    or sum(long_contracts + coalesce(spread_contracts, 0)) <> max(open_interest)
    or sum(short_contracts + coalesce(spread_contracts, 0)) <> max(open_interest)
    or count(retrieved_at) <> 5 or max(report_date) > min(retrieved_at)::date
    or count(source_sha256) <> 5 or length(min(source_sha256)) <> 64
union all
select null, null
where not exists (select 1 from {{ ref('etf_futures_positioning') }})
