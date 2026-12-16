{{ config(enabled=var('daily_prices_enabled', false), materialized='ephemeral') }}

-- 価格原本の版・取得時刻を維持する。旧版の調整済み価格・出来高はnull。
with snapshot as (
    select * from read_json(
        '{{ env_var("ETF_PRICE_SNAPSHOT", "data/prices/current.json") }}',
        columns={schema_version: 'VARCHAR', provider: 'VARCHAR', retrieved_at: 'VARCHAR',
                 snapshot_sha256: 'VARCHAR', series: 'JSON'}
    )
)
select
    json_extract_string(s.value, '$.symbol') as symbol,
    cast(json_extract_string(r.value, '$.date') as date) as trade_date,
    json_extract_string(s.value, '$.exchange') as exchange,
    json_extract_string(s.value, '$.currency') as currency,
    cast(json_extract_string(r.value, '$.raw_close') as double) as raw_close,
    cast(json_extract_string(r.value, '$.adjusted_close') as double) as adjusted_close,
    cast(json_extract_string(r.value, '$.volume') as bigint) as volume,
    provider, cast(retrieved_at as timestamptz) as retrieved_at, snapshot_sha256
from snapshot, json_each(series) s, json_each(s.value, '$.records') r
where case when schema_version = 'etf.daily-prices.v1' then true
           else error('unsupported price snapshot schema') end
