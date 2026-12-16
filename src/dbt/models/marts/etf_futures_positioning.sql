{{ config(enabled=var('daily_prices_enabled', false), materialized='external',
          location=env_var('ETF_CFTC_OUT', 'target/etf_futures_positioning.parquet'),
          format='parquet', options={'compression': 'zstd'}) }}

-- report_dateは建玉基準日。公表時点の代用にせず、取得時刻以降のみ利用する。
with categories(participant, long_key, short_key, spread_key) as (
    values
        ('dealer', 'dealer_positions_long_all', 'dealer_positions_short_all', 'dealer_positions_spread_all'),
        ('asset_manager', 'asset_mgr_positions_long', 'asset_mgr_positions_short', 'asset_mgr_positions_spread'),
        ('leveraged_money', 'lev_money_positions_long', 'lev_money_positions_short', 'lev_money_positions_spread'),
        ('other_reportable', 'other_rept_positions_long', 'other_rept_positions_short', 'other_rept_positions_spread'),
        ('nonreportable', 'nonrept_positions_long_all', 'nonrept_positions_short_all', null)
), positions as (
    select contract_code, contract_name, report_date, participant, open_interest,
        cast(json_extract_string(positions, '$.' || long_key) as bigint) as long_contracts,
        cast(json_extract_string(positions, '$.' || short_key) as bigint) as short_contracts,
        cast(json_extract_string(positions, '$.' || spread_key) as bigint) as spread_contracts,
        retrieved_at, source_url, source_sha256
    from {{ ref('stg_cftc__tff_futures_only') }}
    cross join categories
)
select *, long_contracts - short_contracts as net_contracts,
    (long_contracts - short_contracts)::double / nullif(open_interest, 0) as net_share_open_interest
from positions
order by participant
