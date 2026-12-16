{{ config(enabled=var('daily_prices_enabled', false), materialized='external',
          location=env_var('ETF_LIQUIDITY_OUT', 'target/etf_market_liquidity_observations.parquet'),
          format='parquet', options={'compression': 'zstd'}) }}

select *
from {{ ref('stg_econalert__liquidity') }}
order by series_id
