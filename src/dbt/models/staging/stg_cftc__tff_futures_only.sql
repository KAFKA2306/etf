{{ config(enabled=var('daily_prices_enabled', false), materialized='ephemeral') }}

with snapshot as (
    select * from read_json('{{ env_var("ETF_CFTC_SNAPSHOT", "target/cftc.json") }}',
        columns={schema_version: 'VARCHAR', retrieved_at: 'VARCHAR', source_url: 'VARCHAR',
                 source_sha256: 'VARCHAR', raw_response: 'VARCHAR'})
)
select
    json_extract_string(r.value, '$.cftc_contract_market_code') as contract_code,
    json_extract_string(r.value, '$.market_and_exchange_names') as contract_name,
    cast(json_extract_string(r.value, '$.report_date_as_yyyy_mm_dd') as timestamp)::date as report_date,
    cast(json_extract_string(r.value, '$.open_interest_all') as bigint) as open_interest,
    r.value as positions,
    cast(retrieved_at as timestamptz) as retrieved_at, source_url, source_sha256
from snapshot, json_each(cast(raw_response as json)) r
where case when schema_version = 'etf.cftc-tff-futures-only.v1'
                and sha256(raw_response) = source_sha256 then true
           else error('unsupported or altered CFTC TFF snapshot') end
