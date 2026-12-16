{{ config(enabled=var('daily_prices_enabled', false), materialized='external',
          location=env_var('ETF_PRICE_OUT', 'target/etf_daily_market_observations.parquet'),
          format='parquet', options={'compression': 'zstd'}) }}

with observations as (
    select *,
        lag(trade_date, 1) over w as start_1,
        lag(trade_date, 5) over w as start_5,
        lag(trade_date, 20) over w as start_20,
        lag(adjusted_close, 1) over w as previous_1,
        lag(adjusted_close, 5) over w as previous_5,
        lag(adjusted_close, 20) over w as previous_20
    from {{ ref('stg_yfinance__daily_prices') }}
    window w as (partition by symbol order by trade_date)
), returns as (
    select symbol, trade_date, exchange, currency, raw_close, adjusted_close, volume,
        provider, retrieved_at, snapshot_sha256, start_1, start_5, start_20,
        adjusted_close / previous_1 - 1 as adjusted_return_1,
        adjusted_close / previous_5 - 1 as adjusted_return_5,
        adjusted_close / previous_20 - 1 as adjusted_return_20
    from observations
), risk as (
    select *, case when count(adjusted_return_1) over w = 20
        then stddev_samp(adjusted_return_1) over w end as daily_volatility_20,
        case when count(volume) over prior_volume = 30
            then volume / nullif(avg(volume) over prior_volume, 0) end as volume_ratio_prior_30
    from returns
    window w as (partition by symbol order by trade_date rows between 19 preceding and current row),
        prior_volume as (partition by symbol order by trade_date rows between 30 preceding and 1 preceding)
)
select a.*,
    case when a.start_1 = b.start_1 then a.adjusted_return_1 - b.adjusted_return_1 end as excess_return_1,
    case when a.start_5 = b.start_5 then a.adjusted_return_5 - b.adjusted_return_5 end as excess_return_5,
    case when a.start_20 = b.start_20 then a.adjusted_return_20 - b.adjusted_return_20 end as excess_return_20
from risk a left join returns b
    on b.symbol = 'SPY' and a.trade_date = b.trade_date and a.currency = b.currency
order by a.symbol, a.trade_date
