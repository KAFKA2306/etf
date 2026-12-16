{{ config(enabled=var('daily_prices_enabled', false)) }}

select series_id
from {{ ref('etf_market_liquidity_observations') }}
group by series_id
having count(*) <> 1
    or series_id is null
    or count(observation_date) <> 1
    or count(value) <> 1 or not isfinite(min(value))
    or count(unit) <> 1 or count(frequency) <> 1
    or count(source_retrieved_at) <> 1
    or count(observation_cutoff) <> 1
    or max(observation_date) > min(observation_cutoff)
    or count(source_url) <> 1 or count(source_sha256) <> 1 or length(min(source_sha256)) <> 64
    or count(source_commit) <> 1 or length(min(source_commit)) <> 40
    or count(snapshot_sha256) <> 1 or length(min(snapshot_sha256)) <> 64

union all
select 'required_series_missing'
where (select count(distinct series_id) from {{ ref('etf_market_liquidity_observations') }}
    where series_id in ('WALCL', 'WTREGEN', 'RRPONTSYD', 'BAMLH0A0HYM2', 'BAMLC0A0CM')) <> 5

union all
select a.series_id
from {{ ref('etf_market_liquidity_observations') }} a
left join {{ ref('etf_market_liquidity_observations') }} b
    on b.series_id = 'VXVCLS' and a.observation_date = b.observation_date
    and a.snapshot_sha256 = b.snapshot_sha256
where a.series_id = 'VIXCLS'
    and a.vix_vix3m_ratio is distinct from
        case when a.stale = false and b.stale = false then a.value / nullif(b.value, 0) end
