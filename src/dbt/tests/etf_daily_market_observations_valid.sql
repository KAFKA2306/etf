{{ config(enabled=var('daily_prices_enabled', false)) }}

select symbol, trade_date
from {{ ref('etf_daily_market_observations') }}
group by symbol, trade_date
having symbol is null or trade_date is null or count(*) <> 1
    or count(raw_close) <> 1 or min(raw_close) <= 0 or not isfinite(min(raw_close))
    or (count(adjusted_close) > 0 and (min(adjusted_close) <= 0 or not isfinite(min(adjusted_close))))
    or min(volume) < 0
    or count(snapshot_sha256) <> 1 or length(min(snapshot_sha256)) <> 64
    or count(retrieved_at) <> 1

union all
select null, null
where not exists (select 1 from {{ ref('etf_daily_market_observations') }})
