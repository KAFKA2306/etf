with snapshot as (
    select * from read_json_auto('data/prices/current.json')
), series as (
    select provider, retrieved_at, snapshot_sha256, unnest(series) as item
    from snapshot
), prices as (
    select provider, retrieved_at, snapshot_sha256, item, unnest(item.records) as observation
    from series
)
select
    cast(item.symbol as varchar) as symbol,
    cast(item.exchange as varchar) as exchange,
    cast(item.currency as varchar) as currency,
    cast(observation.date as date) as price_date,
    cast(observation.raw_close as double) as raw_close,
    item.price_field_semantics as price_field_semantics,
    provider,
    retrieved_at,
    snapshot_sha256
from prices
