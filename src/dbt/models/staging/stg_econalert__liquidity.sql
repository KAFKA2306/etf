{{ config(enabled=var('daily_prices_enabled', false), materialized='ephemeral') }}

-- 取得時刻を観測可能時点の保守的な上限とし、過去時点へ遡及しない。
with snapshot as (
    select * from read_json('{{ env_var("ETF_LIQUIDITY_SNAPSHOT", "target/liquidity.json") }}',
        columns={schema_version: 'INTEGER', retrieved_at: 'VARCHAR',
                 observation_cutoff: 'VARCHAR', source_commit: 'VARCHAR',
                 snapshot_path: 'VARCHAR', snapshot_sha256: 'VARCHAR', series: 'JSON'})
)
select s.key as series_id,
    json_extract_string(s.value, '$.unit') as unit,
    json_extract_string(s.value, '$.frequency') as frequency,
    cast(json_extract_string(s.value, '$.latest.date') as date) as observation_date,
    cast(json_extract_string(s.value, '$.latest.value') as double) as value,
    cast(json_extract_string(s.value, '$.stale') as boolean) as stale,
    cast(retrieved_at as timestamptz) as source_retrieved_at,
    cast(observation_cutoff as date) as observation_cutoff,
    json_extract_string(s.value, '$.source_url') as source_url,
    json_extract_string(s.value, '$.source_sha256') as source_sha256,
    source_commit, snapshot_path, snapshot_sha256
from snapshot, json_each(series) s
where case when schema_version = 1 then true else error('unsupported liquidity snapshot') end
