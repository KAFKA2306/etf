{{ config(enabled=var('daily_prices_enabled', false), materialized='external',
          location=env_var('ETF_LIQUIDITY_OUT', 'target/etf_market_liquidity_observations.parquet'),
          format='parquet', options={'compression': 'zstd'}) }}

with observations as (select * from {{ ref('stg_econalert__liquidity') }})
select a.*,
    case when a.series_id = 'VIXCLS' and a.stale = false and b.stale = false
         then a.value / nullif(b.value, 0) end as vix_vix3m_ratio
from observations a
left join observations b
    on a.series_id = 'VIXCLS' and b.series_id = 'VXVCLS'
    and a.observation_date = b.observation_date
    and a.snapshot_sha256 = b.snapshot_sha256
order by a.series_id
